"""
annotate.py — draw bounding box annotations on screenshots for evidence.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .schemas import GroundingResult


def draw_annotation(
    img: Image.Image,
    result: GroundingResult,
    label: str = "",
) -> Image.Image:
    """
    Draw a red bounding box + crosshair + label on a copy of `img`.

    Args:
        img:    The screenshot to annotate.
        result: The grounding result with box and click coordinates.
        label:  Optional text label (e.g. instruction or stage).

    Returns:
        Annotated PIL Image.
    """
    annotated = img.copy()
    draw = ImageDraw.Draw(annotated)
    box = result.box

    # Red bounding box
    draw.rectangle([box.x1, box.y1, box.x2, box.y2], outline="red", width=3)

    # Crosshair at click point
    cx, cy = result.x, result.y
    size = 12
    draw.line([(cx - size, cy), (cx + size, cy)], fill="lime", width=2)
    draw.line([(cx, cy - size), (cx, cy + size)], fill="lime", width=2)

    # Label background + text
    text = label or f"[{result.stage}] conf={result.confidence:.2f}"
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except Exception:
        font = ImageFont.load_default()

    text_bbox = draw.textbbox((box.x1, box.y1 - 24), text, font=font)
    draw.rectangle(text_bbox, fill="red")
    draw.text((box.x1, box.y1 - 24), text, fill="white", font=font)

    return annotated


def save_annotation(
    img: Image.Image,
    result: GroundingResult,
    output_path: Path,
    label: str = "",
) -> Path:
    """Annotate and save to `output_path`. Returns the saved path."""
    annotated = draw_annotation(img, result, label)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    annotated.save(output_path)
    return output_path
