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

import json
import logging
import math
import re
import time

from PIL import Image, ImageDraw

from .config import CROP_SIZE, DILATION_PX, NMS_IOU_THRESHOLD
from .llm import invoke_with_image, planner_llm, validator_llm
from .schemas import BoundingBox, GroundingResult, PixelBox, PlannerCandidate, ValidationResult

log = logging.getLogger(__name__)
MAX_STAGE2_CANDIDATES = 3

# ── Helpers ─────────────────────────────────────────────────────────────────────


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

def ground_region(
    img: Image.Image,
    instruction: str,
    role: str = "Grounder",
) -> PixelBox | None:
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
        raw = invoke_with_image(planner_llm, prompt, img, role).strip()

        # Strip markdown fences if present
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()
        data = json.loads(raw)

        if not data.get("found", False):
            return None

        bbox = BoundingBox.from_gemini(data["box_2d"])
        return bbox.to_pixel(img_w, img_h)

    except Exception as e:
        log.warning("[GROUND] %s failed: %s", role, e)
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
        raw = invoke_with_image(planner_llm, prompt, img, "Stage 2 Planner").strip()
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()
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

        log.info("[GROUND] Stage 2 Planner returned %d candidate(s)", len(candidates))
        return candidates

    except Exception as e:
        log.warning("[GROUND] Stage 2 Planner failed: %s", e)
        return []


# ── Role 3: Validator ───────────────────────────────────────────────────────────

def validate(
    img: Image.Image,
    box: PixelBox,
    instruction: str,
    role: str = "Validator",
) -> ValidationResult:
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
        raw = invoke_with_image(validator_llm, prompt, annotated, role).strip()
        raw = re.sub(r"```(?:json)?|```", "", raw).strip()
        data = json.loads(raw)
        return ValidationResult(result=data["result"])
    except Exception as e:
        log.warning("[GROUND] %s failed: %s", role, e)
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
    started = time.perf_counter()
    log.info("[GROUND] Stage 1/3 ReGround started")

    rough_box = ground_region(img, instruction, "Stage 1 Grounder (rough)")
    if rough_box is None:
        log.info("[GROUND] Stage 1 failed: rough Grounder found no target")
        return None
    log.info("[GROUND] Stage 1 rough box=%s", rough_box.model_dump())

    cx, cy = rough_box.center()
    crop_box = _center_crop_box(cx, cy, CROP_SIZE, img_w, img_h)
    crop_img = _crop(img, crop_box)

    precise_box = ground_region(crop_img, instruction, "Stage 1 Grounder (crop)")
    if precise_box is None:
        log.info("[GROUND] Stage 1 failed: crop Grounder found no target")
        return None

    global_box = _remap_to_global(precise_box, crop_box)
    log.info("[GROUND] Stage 1 precise box=%s", global_box.model_dump())
    verdict = validate(img, global_box, instruction, "Stage 1 Validator")

    if verdict.result == "is_target":
        gx, gy = global_box.center()
        log.info(
            "[GROUND] Stage 1 succeeded at (%d, %d) in %.1fs",
            gx,
            gy,
            time.perf_counter() - started,
        )
        return GroundingResult(x=gx, y=gy, box=global_box, stage="reground",
                               confidence=0.9, depth=0)

    log.info("[GROUND] Stage 1 failed: Validator returned %s", verdict.result)
    return None


# ── Stage 2: bounded ScreenSeekeR fallback ──────────────────────────────────────

def _stage2_screen_seeker(img: Image.Image, instruction: str) -> GroundingResult | None:
    """Search a bounded set of planner-proposed regions using scoring and NMS."""
    img_w, img_h = img.size
    started = time.perf_counter()
    log.info("[GROUND] Stage 2/3 ScreenSeekeR started")

    candidates = planner_infer(img, instruction)[:MAX_STAGE2_CANDIDATES]
    if not candidates:
        log.info("[GROUND] Stage 2 failed: Planner returned no candidates")
        return None

    grounded: list[tuple[PlannerCandidate, PixelBox]] = []
    for index, candidate in enumerate(candidates, start=1):
        patch = candidate.box.dilate(DILATION_PX, img_w, img_h)
        log.info(
            "[GROUND] Stage 2 candidate %d/%d: %s",
            index,
            len(candidates),
            candidate.description,
        )
        vote_box = ground_region(
            _crop(img, patch),
            instruction,
            f"Stage 2 Grounder ({index}/{len(candidates)})",
        )
        if vote_box is not None:
            grounded.append((candidate, _remap_to_global(vote_box, patch)))

    if not grounded:
        log.info("[GROUND] Stage 2 failed: Grounder found nothing in all candidates")
        return None

    votes = [box for _, box in grounded]
    ranked = _nms(_score_candidates([candidate for candidate, _ in grounded], votes),
                  NMS_IOU_THRESHOLD)

    for index, candidate in enumerate(ranked, start=1):
        box = next(box for source, box in grounded if source is candidate)
        log.info("[GROUND] Stage 2 validating candidate %d | score=%.2f", index, candidate.score)
        verdict = validate(img, box, instruction, f"Stage 2 Validator ({index}/{len(ranked)})")
        if verdict.result == "is_target":
            gx, gy = box.center()
            log.info(
                "[GROUND] Stage 2 succeeded at (%d, %d) in %.1fs",
                gx,
                gy,
                time.perf_counter() - started,
            )
            return GroundingResult(
                x=gx,
                y=gy,
                box=box,
                stage="screenSeeker",
                confidence=0.75,
                depth=1,
            )

    log.info("[GROUND] Stage 2 failed: Validator rejected all candidates")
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

    started = time.perf_counter()
    log.info("[GROUND] Stage 3/3 Grid Sweep started")
    for i, quad in enumerate(quadrants):
        log.info("[GROUND] Stage 3 scanning quadrant %d/%d", i + 1, len(quadrants))
        quad_img = _crop(img, quad)
        box = ground_region(quad_img, instruction, f"Stage 3 Grounder ({i + 1}/4)")
        if box is None:
            continue

        global_box = _remap_to_global(box, quad)
        verdict = validate(img, global_box, instruction, f"Stage 3 Validator ({i + 1}/4)")

        if verdict.result == "is_target":
            gx, gy = global_box.center()
            log.info(
                "[GROUND] Stage 3 succeeded at (%d, %d) in %.1fs",
                gx,
                gy,
                time.perf_counter() - started,
            )
            return GroundingResult(x=gx, y=gy, box=global_box, stage="grid_sweep",
                                   confidence=0.6, depth=0)

    log.info("[GROUND] Stage 3 failed: target not confirmed")
    return None


# ── Public API ───────────────────────────────────────────────────────────────────

def locate_icon(img: Image.Image, instruction: str) -> GroundingResult | None:
    """
    Main entry point. Attempts to locate an on-screen element matching `instruction`.

    Stages:
      1. ReGround   — fast single-pass crop + re-ground
      2. ScreenSeekeR — bounded planner-guided candidate search
      3. Grid Sweep — brute-force quadrant scan

    Returns GroundingResult with absolute screen coordinates, or None if all fail.
    """
    started = time.perf_counter()
    log.info("[GROUND] Target: %s", instruction)

    result = _stage1_reground(img, instruction)
    if result:
        return result

    log.info("[GROUND] Moving to Stage 2")

    result = _stage2_screen_seeker(img, instruction)
    if result:
        return result

    log.info("[GROUND] Moving to Stage 3")

    result = _stage3_grid_sweep(img, instruction)
    if result is None:
        log.error("[GROUND] All stages failed in %.1fs", time.perf_counter() - started)
    return result
