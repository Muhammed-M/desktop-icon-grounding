"""
grounding.py — the core visual grounding pipeline.

Three Gemini-powered roles:
  1. planner_infer()   → spatial reasoning, returns candidate regions
  2. ground_region()   → returns a bounding box from a (possibly cropped) image
  3. validate()        → confirms whether the detected element matches the instruction

Orchestration:
  locate_icon()        → runs Stage 1 → Stage 2 → Stage 3 with automatic fallback
"""
from __future__ import annotations

import io
import json
import logging
import math
import re
from pathlib import Path

import google.generativeai as genai
from PIL import Image, ImageDraw

from .config import settings
from .schemas import BoundingBox, GroundingResult, PixelBox, PlannerCandidate, ValidationResult

log = logging.getLogger(__name__)

# ── Gemini client setup ─────────────────────────────────────────────────────────
genai.configure(api_key=settings.gemini_api_key)

_planner_model = genai.GenerativeModel(settings.planner_model)
_validator_model = genai.GenerativeModel(settings.validator_model)


# ── Helpers ─────────────────────────────────────────────────────────────────────

def _pil_to_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _crop(img: Image.Image, box: PixelBox) -> Image.Image:
    return img.crop((box.x1, box.y1, box.x2, box.y2))


def _remap_to_global(relative_box: PixelBox, crop_box: PixelBox) -> PixelBox:
    """Convert a box found inside a crop back to global screen coordinates."""
    return PixelBox(
        x1=crop_box.x1 + relative_box.x1,
        y1=crop_box.y1 + relative_box.y1,
        x2=crop_box.x1 + relative_box.x2,
        y2=crop_box.y1 + relative_box.y2,
    )


def _draw_red_box(img: Image.Image, box: PixelBox) -> Image.Image:
    """Return a copy of img with a red rectangle drawn around box."""
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)
    draw.rectangle([box.x1, box.y1, box.x2, box.y2], outline="red", width=3)
    return annotated


def _center_crop_box(center_x: int, center_y: int,
                     size: int, img_w: int, img_h: int) -> PixelBox:
    """Build a square crop box centred on (center_x, center_y), clamped to image."""
    half = size // 2
    x1 = max(0, center_x - half)
    y1 = max(0, center_y - half)
    x2 = min(img_w, x1 + size)
    y2 = min(img_h, y1 + size)
    # Re-anchor x1/y1 if clamped at right/bottom edge
    x1 = max(0, x2 - size)
    y1 = max(0, y2 - size)
    return PixelBox(x1=x1, y1=y1, x2=x2, y2=y2)


# ── Role 1: Grounder ────────────────────────────────────────────────────────────

def ground_region(img: Image.Image, instruction: str) -> PixelBox | None:
    """
    Ask Gemini to locate `instruction` in `img`.
    Returns an absolute PixelBox on `img`, or None if not found.

    Gemini returns box_2d as [y_min, x_min, y_max, x_max] normalised 0–1000.
    """
    prompt = (
        f"You are a precise GUI element detector.\n"
        f"Locate: '{instruction}'\n\n"
        f"Return ONLY valid JSON in this exact format:\n"
        f'  {{"box_2d": [y_min, x_min, y_max, x_max], "found": true}}\n'
        f"If the element is not visible return:\n"
        f'  {{"found": false}}\n\n'
        f"Coordinates are integers 0–1000 relative to the image dimensions.\n"
        f"box_2d format: [top, left, bottom, right]"
    )

    img_w, img_h = img.size
    try:
        response = _planner_model.generate_content(
            [prompt, {"mime_type": "image/png", "data": _pil_to_bytes(img)}]
        )
        raw = response.text.strip()

        # Strip markdown fences if present
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()
        data = json.loads(raw)

        if not data.get("found", False):
            return None

        bbox = BoundingBox.from_gemini(data["box_2d"])
        return bbox.to_pixel(img_w, img_h)

    except Exception as e:
        log.warning("ground_region failed: %s", e)
        return None


# ── Role 2: Planner ─────────────────────────────────────────────────────────────

def planner_infer(img: Image.Image, instruction: str) -> list[PlannerCandidate]:
    """
    Ask Gemini to reason about where `instruction` likely appears.
    Returns a list of candidate regions (with approximate bounding boxes).
    """
    prompt = (
        f"You are a desktop UI layout analyst.\n"
        f"I need to find this element: '{instruction}'\n\n"
        f"Identify up to 4 screen regions where it might be located.\n"
        f"For each region, provide a bounding box estimate.\n\n"
        f"Return ONLY valid JSON:\n"
        f'{{"candidates": [\n'
        f'  {{"description": "region description", "box_2d": [y_min, x_min, y_max, x_max]}},\n'
        f'  ...\n'
        f']}}\n\n'
        f"Coordinates are integers 0–1000 (0=top/left, 1000=bottom/right).\n"
        f"Order candidates from most to least likely."
    )

    img_w, img_h = img.size
    try:
        response = _planner_model.generate_content(
            [prompt, {"mime_type": "image/png", "data": _pil_to_bytes(img)}]
        )
        raw = re.sub(r"```(?:json)?|```", "", response.text.strip()).strip()
        data = json.loads(raw)

        candidates: list[PlannerCandidate] = []
        for item in data.get("candidates", []):
            try:
                bbox = BoundingBox.from_gemini(item["box_2d"])
                pixel_box = bbox.to_pixel(img_w, img_h)
                candidates.append(PlannerCandidate(
                    description=item["description"],
                    box=pixel_box,
                ))
            except Exception:
                continue

        return candidates

    except Exception as e:
        log.warning("planner_infer failed: %s", e)
        return []


# ── Role 3: Validator ───────────────────────────────────────────────────────────

def validate(img: Image.Image, box: PixelBox, instruction: str) -> ValidationResult:
    """
    Ask Gemini: does the red-boxed element in `img` match `instruction`?
    Uses the cheaper validator model.
    """
    annotated = _draw_red_box(img, box)

    prompt = (
        f"You are a GUI verification assistant.\n"
        f"Target instruction: '{instruction}'\n\n"
        f"The element inside the red rectangle is highlighted in this screenshot.\n"
        f"Determine which applies:\n"
        f"  - 'is_target':          The red box contains exactly the target element.\n"
        f"  - 'target_elsewhere':   Target exists in image but NOT in the red box.\n"
        f"  - 'target_not_found':   Target is not visible anywhere in this image.\n\n"
        f'Return ONLY: {{"result": "is_target" | "target_elsewhere" | "target_not_found"}}'
    )

    try:
        response = _validator_model.generate_content(
            [prompt, {"mime_type": "image/png", "data": _pil_to_bytes(annotated)}]
        )
        raw = re.sub(r"```(?:json)?|```", "", response.text.strip()).strip()
        data = json.loads(raw)
        return ValidationResult(result=data["result"])
    except Exception as e:
        log.warning("validate failed: %s — defaulting to target_not_found", e)
        return ValidationResult(result="target_not_found")


# ── NMS + Centrality Scoring (ScreenSeekeR paper §4B) ───────────────────────────

def _centrality_score(vote_center: tuple[int, int], candidate: PixelBox, sigma: float = 0.3) -> float:
    """Score how centred a vote is within the candidate box (paper eq.)."""
    vx, vy = vote_center
    w = candidate.x2 - candidate.x1
    h = candidate.y2 - candidate.y1
    if w == 0 or h == 0:
        return 0.0
    x_prime = (vx - candidate.x1) / w
    y_prime = (vy - candidate.y1) / h
    if not (0 <= x_prime <= 1 and 0 <= y_prime <= 1):
        return 0.0
    return math.exp(-((x_prime - 0.5) ** 2 + (y_prime - 0.5) ** 2) / (2 * sigma ** 2))


def _nms(candidates: list[PlannerCandidate], iou_threshold: float) -> list[PlannerCandidate]:
    """Non-maximum suppression: remove heavily overlapping lower-scored boxes."""
    sorted_cands = sorted(candidates, key=lambda c: c.score, reverse=True)
    kept: list[PlannerCandidate] = []
    for cand in sorted_cands:
        if all(cand.box.iou(k.box) < iou_threshold for k in kept):
            kept.append(cand)
    return kept


def _score_candidates(candidates: list[PlannerCandidate],
                       votes: list[PixelBox]) -> list[PlannerCandidate]:
    """Assign centrality scores to candidates using vote boxes."""
    for cand in candidates:
        total_score = 0.0
        for vote in votes:
            cx, cy = vote.center()
            total_score += _centrality_score((cx, cy), cand.box)
        cand.score = total_score
    return candidates


# ── Stage 1: ReGround ───────────────────────────────────────────────────────────

def _stage1_reground(img: Image.Image, instruction: str) -> GroundingResult | None:
    """
    Fast path: one rough ground → crop → precise ground → validate.
    Returns GroundingResult on success, None on failure.
    """
    img_w, img_h = img.size
    log.info("[Stage 1] ReGround starting")

    rough_box = ground_region(img, instruction)
    if rough_box is None:
        log.info("[Stage 1] No rough box found")
        return None

    cx, cy = rough_box.center()
    crop_box = _center_crop_box(cx, cy, settings.crop_size, img_w, img_h)
    crop_img = _crop(img, crop_box)

    precise_box = ground_region(crop_img, instruction)
    if precise_box is None:
        log.info("[Stage 1] Precise grounding failed on crop")
        return None

    global_box = _remap_to_global(precise_box, crop_box)
    verdict = validate(img, global_box, instruction)

    if verdict.result == "is_target":
        gx, gy = global_box.center()
        log.info("[Stage 1] ✓ Confirmed at (%d, %d)", gx, gy)
        return GroundingResult(x=gx, y=gy, box=global_box, stage="reground",
                               confidence=0.9, depth=0)

    log.info("[Stage 1] Validation failed: %s", verdict.result)
    return None


# ── Stage 2: ScreenSeekeR (recursive) ───────────────────────────────────────────

def _stage2_screenSeeker(img: Image.Image, instruction: str,
                          depth: int = 0,
                          crop_origin: PixelBox | None = None) -> GroundingResult | None:
    """
    Recursive planner-guided search.
    `crop_origin` tracks the PixelBox on the ORIGINAL screen that `img` came from.
    """
    img_w, img_h = img.size

    if depth >= settings.max_depth:
        log.info("[Stage 2] Max depth reached, attempting direct ground")
        box = ground_region(img, instruction)
        if box is None:
            return None
        global_box = _remap_to_global(box, crop_origin) if crop_origin else box
        verdict = validate(img, box, instruction)
        if verdict.result == "is_target":
            gx, gy = global_box.center()
            return GroundingResult(x=gx, y=gy, box=global_box, stage="screenSeeker",
                                   confidence=0.75, depth=depth)
        return None

    log.info("[Stage 2] depth=%d — asking planner", depth)
    candidates = planner_infer(img, instruction)
    if not candidates:
        return None

    # Use ground_region boxes as "votes" to score candidates
    votes: list[PixelBox] = []
    for cand in candidates:
        vote_box = ground_region(_crop(img, cand.box.dilate(settings.dilation_px, img_w, img_h)), instruction)
        if vote_box is not None:
            # Remap vote back to img space
            dilated = cand.box.dilate(settings.dilation_px, img_w, img_h)
            votes.append(_remap_to_global(vote_box, dilated))

    candidates = _score_candidates(candidates, votes)
    candidates = _nms(candidates, settings.nms_iou_threshold)

    for cand in candidates:
        if cand.score == 0.0:
            continue

        patch = cand.box.dilate(settings.dilation_px, img_w, img_h)
        patch_img = _crop(img, patch)

        # Map this patch's origin back to the global screen
        global_patch_origin = _remap_to_global(patch, crop_origin) if crop_origin else patch

        result = _stage2_screenSeeker(patch_img, instruction, depth + 1, global_patch_origin)
        if result:
            return result

    return None


# ── Stage 3: Grid Sweep ──────────────────────────────────────────────────────────

def _stage3_grid_sweep(img: Image.Image, instruction: str) -> GroundingResult | None:
    """
    Last resort: divide screen into quadrants and ground each one.
    """
    img_w, img_h = img.size
    mx, my = img_w // 2, img_h // 2

    quadrants = [
        PixelBox(x1=0, y1=0, x2=mx, y2=my),          # top-left
        PixelBox(x1=mx, y1=0, x2=img_w, y2=my),       # top-right
        PixelBox(x1=0, y1=my, x2=mx, y2=img_h),       # bottom-left
        PixelBox(x1=mx, y1=my, x2=img_w, y2=img_h),   # bottom-right
    ]

    log.info("[Stage 3] Grid sweep across %d quadrants", len(quadrants))
    for i, quad in enumerate(quadrants):
        quad_img = _crop(img, quad)
        box = ground_region(quad_img, instruction)
        if box is None:
            continue

        global_box = _remap_to_global(box, quad)
        verdict = validate(img, global_box, instruction)

        if verdict.result == "is_target":
            gx, gy = global_box.center()
            log.info("[Stage 3] ✓ Found in quadrant %d at (%d, %d)", i, gx, gy)
            return GroundingResult(x=gx, y=gy, box=global_box, stage="grid_sweep",
                                   confidence=0.6, depth=0)

    return None


# ── Public API ───────────────────────────────────────────────────────────────────

def locate_icon(img: Image.Image, instruction: str) -> GroundingResult | None:
    """
    Main entry point. Attempts to locate an on-screen element matching `instruction`.

    Stages:
      1. ReGround   — fast single-pass crop + re-ground
      2. ScreenSeekeR — recursive planner-guided search
      3. Grid Sweep — brute-force quadrant scan

    Returns GroundingResult with absolute screen coordinates, or None if all fail.
    """
    # Stage 1 — fast path
    result = _stage1_reground(img, instruction)
    if result:
        return result

    log.info("Stage 1 failed → trying ScreenSeekeR")

    # Stage 2 — recursive
    result = _stage2_screenSeeker(img, instruction, depth=0, crop_origin=None)
    if result:
        return result

    log.info("Stage 2 failed → trying Grid Sweep")

    # Stage 3 — last resort
    return _stage3_grid_sweep(img, instruction)
