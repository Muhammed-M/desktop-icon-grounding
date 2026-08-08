"""
grounding.py — the core visual grounding pipeline.

Two Gemini-powered operations:
  1. planner_infer()   → spatial reasoning, returns candidate regions
  2. ground_region()   → returns a bounding box from a (possibly cropped) image

Orchestration:
  locate_icon()        → runs Stage 1 → Stage 2 → Stage 3 with automatic fallback
"""
from __future__ import annotations

import json
import logging
import math
import re
import time

from PIL import Image

from .config import (
    CROP_SIZE,
    DILATION_PX,
    NMS_IOU_THRESHOLD,
    SCREEN_SEEKER_MAX_DEPTH,
)
from .llm import grounder_llm, invoke_with_image, planner_llm
from .schemas import BoundingBox, GroundingResult, PixelBox, PlannerCandidate

log = logging.getLogger(__name__)
MAX_SCREEN_SEEKER_CANDIDATES = 3
DIRECT_GROUNDING_SIZE = 1280

# ── Helpers ─────────────────────────────────────────────────────────────────────


def _crop(img: Image.Image, box: PixelBox) -> Image.Image:
    return img.crop((box.x1, box.y1, box.x2, box.y2))


def _parse_json(raw: str) -> dict:
    """Parse the first JSON object from a model response."""
    cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("Model response did not contain a JSON object")
    value, _ = json.JSONDecoder().raw_decode(cleaned[start:])
    if not isinstance(value, dict):
        raise ValueError("Model response JSON must be an object")
    return value


def _remap_to_global(relative_box: PixelBox, crop_box: PixelBox) -> PixelBox:
    """Convert a box found inside a crop back to global screen coordinates."""
    return PixelBox(
        x1=crop_box.x1 + relative_box.x1,
        y1=crop_box.y1 + relative_box.y1,
        x2=crop_box.x1 + relative_box.x2,
        y2=crop_box.y1 + relative_box.y2,
    )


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
        raw = invoke_with_image(grounder_llm, prompt, img, role)
        data = _parse_json(raw)

        if not data.get("found", False):
            return None

        bbox = BoundingBox.from_gemini(data["box_2d"])
        return bbox.to_pixel(img_w, img_h)

    except Exception as e:
        log.warning("[GROUND] %s failed: %s", role, e)
        return None


# ── Role 2: Planner ─────────────────────────────────────────────────────────────

def planner_infer(
    img: Image.Image,
    instruction: str,
    role: str = "Stage 2 Planner",
) -> list[PlannerCandidate]:
    """
    Ask Gemini to reason about where `instruction` likely appears.
    Returns a list of candidate regions (with approximate bounding boxes).
    """
    prompt = (
        f"You are a desktop UI layout analyst.\n"
        f"I need to find this element: '{instruction}'\n\n"
        f"Identify up to {MAX_SCREEN_SEEKER_CANDIDATES} screen regions where it might be located.\n"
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
        raw = invoke_with_image(planner_llm, prompt, img, role)
        data = _parse_json(raw)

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
        return candidates[:MAX_SCREEN_SEEKER_CANDIDATES]

    except Exception as e:
        log.warning("[GROUND] Stage 2 Planner failed: %s", e)
        return []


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
    Fast path: one rough ground → crop → precise ground.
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
    gx, gy = global_box.center()
    log.info(
        "[GROUND] Stage 1 succeeded at (%d, %d) in %.1fs",
        gx,
        gy,
        time.perf_counter() - started,
    )
    return GroundingResult(x=gx, y=gy, box=global_box, stage="reground",
                           confidence=0.85, depth=0)


# ── Stage 2: bounded ScreenSeekeR fallback ──────────────────────────────────────

def _screen_seeker_search(
    img: Image.Image,
    instruction: str,
    viewport: PixelBox,
    depth: int,
) -> tuple[PixelBox, int] | None:
    """Recursively narrow planner candidates within strict depth and count limits."""
    img_w, img_h = img.size
    if depth >= SCREEN_SEEKER_MAX_DEPTH or max(img.size) <= DIRECT_GROUNDING_SIZE:
        box = ground_region(img, instruction, f"Stage 2 Direct Grounder (depth {depth})")
        return (_remap_to_global(box, viewport), depth) if box is not None else None

    candidates = planner_infer(img, instruction, f"Stage 2 Planner (depth {depth})")
    if not candidates:
        return None

    grounded: list[tuple[PlannerCandidate, PixelBox]] = []
    for index, candidate in enumerate(candidates, start=1):
        patch = candidate.box.dilate(DILATION_PX, img_w, img_h)
        log.info(
            "[GROUND] Stage 2 depth %d candidate %d/%d: %s",
            depth,
            index,
            len(candidates),
            candidate.description,
        )
        vote = ground_region(
            _crop(img, patch),
            instruction,
            f"Stage 2 Candidate Grounder ({index}/{len(candidates)})",
        )
        if vote is not None:
            grounded.append((candidate, _remap_to_global(vote, patch)))

    if not grounded:
        return None

    votes = [vote for _, vote in grounded]
    scored = _score_candidates([candidate for candidate, _ in grounded], votes)
    ranked = _nms(scored, NMS_IOU_THRESHOLD)

    for candidate in ranked:
        search_box = candidate.box.dilate(DILATION_PX, img_w, img_h)
        child_viewport = _remap_to_global(search_box, viewport)
        result = _screen_seeker_search(
            _crop(img, search_box),
            instruction,
            child_viewport,
            depth + 1,
        )
        if result is not None:
            return result
    return None


def _stage2_screen_seeker(img: Image.Image, instruction: str) -> GroundingResult | None:
    """Run bounded recursive ScreenSeekeR and return full-screen coordinates."""
    started = time.perf_counter()
    log.info("[GROUND] Stage 2/3 ScreenSeekeR started")
    viewport = PixelBox(x1=0, y1=0, x2=img.width, y2=img.height)
    found = _screen_seeker_search(img, instruction, viewport, depth=0)
    if found is None:
        log.info("[GROUND] Stage 2 failed: bounded search found no target")
        return None

    box, depth = found
    x, y = box.center()
    log.info(
        "[GROUND] Stage 2 succeeded at (%d, %d), depth=%d in %.1fs",
        x,
        y,
        depth,
        time.perf_counter() - started,
    )
    return GroundingResult(
        x=x,
        y=y,
        box=box,
        stage="screen_seeker",
        confidence=0.7,
        depth=depth,
    )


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
        gx, gy = global_box.center()
        log.info(
            "[GROUND] Stage 3 succeeded at (%d, %d) in %.1fs",
            gx,
            gy,
            time.perf_counter() - started,
        )
        return GroundingResult(x=gx, y=gy, box=global_box, stage="grid_sweep",
                               confidence=0.55, depth=0)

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
