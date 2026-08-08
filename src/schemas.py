"""
schemas.py — Pydantic models for every input/output boundary in the project.

Having a single source of truth for data shapes means:
- Validation is automatic at every module boundary
- IDE auto-complete works everywhere
- Bad API responses are caught early with clear error messages
"""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, model_validator


# ── Bounding Box ────────────────────────────────────────────────────────────────

class BoundingBox(BaseModel):
    """Normalised bounding box in 0–1000 scale (Gemini native format).

    Gemini returns coordinates as [y_min, x_min, y_max, x_max].
    We store them in the more intuitive x-first order.
    """
    x1: float = Field(..., ge=0, le=1000, description="Left edge (0–1000)")
    y1: float = Field(..., ge=0, le=1000, description="Top edge (0–1000)")
    x2: float = Field(..., ge=0, le=1000, description="Right edge (0–1000)")
    y2: float = Field(..., ge=0, le=1000, description="Bottom edge (0–1000)")

    @model_validator(mode="after")
    def check_ordering(self) -> "BoundingBox":
        if self.x1 >= self.x2 or self.y1 >= self.y2:
            raise ValueError("x1 < x2 and y1 < y2 required")
        return self

    @classmethod
    def from_gemini(cls, raw: list[int | float]) -> "BoundingBox":
        """Parse Gemini's [y_min, x_min, y_max, x_max] → BoundingBox."""
        y1, x1, y2, x2 = raw
        return cls(x1=x1, y1=y1, x2=x2, y2=y2)

    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    def area(self) -> float:
        return (self.x2 - self.x1) * (self.y2 - self.y1)

    def to_pixel(self, img_w: int, img_h: int) -> "PixelBox":
        """Convert normalised (0–1000) → absolute pixel coordinates."""
        return PixelBox(
            x1=int(self.x1 / 1000 * img_w),
            y1=int(self.y1 / 1000 * img_h),
            x2=int(self.x2 / 1000 * img_w),
            y2=int(self.y2 / 1000 * img_h),
        )


class PixelBox(BaseModel):
    """Absolute pixel bounding box for a specific image resolution."""
    x1: int = Field(..., ge=0)
    y1: int = Field(..., ge=0)
    x2: int = Field(..., ge=0)
    y2: int = Field(..., ge=0)

    @model_validator(mode="after")
    def check_ordering(self) -> "PixelBox":
        if self.x1 >= self.x2 or self.y1 >= self.y2:
            raise ValueError("x1 < x2 and y1 < y2 required")
        return self

    def center(self) -> tuple[int, int]:
        return ((self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2)

    def width(self) -> int:
        return self.x2 - self.x1

    def height(self) -> int:
        return self.y2 - self.y1

    def dilate(self, px: int, max_w: int, max_h: int) -> "PixelBox":
        """Expand box by `px` on each side, clamped to image bounds."""
        return PixelBox(
            x1=max(0, self.x1 - px),
            y1=max(0, self.y1 - px),
            x2=min(max_w, self.x2 + px),
            y2=min(max_h, self.y2 + px),
        )

    def iou(self, other: "PixelBox") -> float:
        """Intersection-over-Union with another box."""
        ix1 = max(self.x1, other.x1)
        iy1 = max(self.y1, other.y1)
        ix2 = min(self.x2, other.x2)
        iy2 = min(self.y2, other.y2)
        inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
        if inter == 0:
            return 0.0
        union = self.area() + other.area() - inter
        return inter / union

    def area(self) -> int:
        return (self.x2 - self.x1) * (self.y2 - self.y1)


# ── Grounding Results ───────────────────────────────────────────────────────────

class GroundingResult(BaseModel):
    """Output of the grounder: a confirmed pixel coordinate on the screen."""
    x: int = Field(..., description="Absolute pixel x (click target)")
    y: int = Field(..., description="Absolute pixel y (click target)")
    box: PixelBox = Field(..., description="Full bounding box in screen pixels")
    stage: Literal["reground", "screen_seeker", "grid_sweep"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    depth: int = Field(0, description="Recursion depth where target was found")


class PlannerCandidate(BaseModel):
    """A planner reference after the Grounder resolves it to a region box."""
    kind: Literal["element", "area", "neighbor"]
    description: str
    box: PixelBox
    score: float = Field(0.0, ge=0.0)


class PlannerReference(BaseModel):
    """One text-only tagged reference returned by the ScreenSeekeR planner."""
    kind: Literal["element", "area", "neighbor"]
    description: str = Field(..., min_length=1)


class GroundingValidation(BaseModel):
    """Planner decision for a final ScreenSeekeR grounding box."""
    result: Literal["is_target", "target_elsewhere", "target_not_found"]
    new_instruction: str | None = None


# ── API / Data ──────────────────────────────────────────────────────────────────

class Post(BaseModel):
    """A validated blog post from the embedded local data."""
    id: int
    title: str
    body: str

    def format_content(self) -> str:
        return f"Title: {self.title}\n\n{self.body}"

    def filename(self) -> str:
        return f"post_{self.id}.txt"



