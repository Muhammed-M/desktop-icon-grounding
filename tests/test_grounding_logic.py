from __future__ import annotations

import unittest
from unittest.mock import patch

from PIL import Image

from src.actions import minimize_all_windows
from src.data_source import load_posts
from src.grounding import (
    ground_region,
    planner_infer,
    _screen_seeker_search,
    _stage1_reground,
    _stage3_grid_sweep,
)
from src.schemas import BoundingBox, PixelBox, PlannerCandidate


class GroundingTests(unittest.TestCase):
    @patch("src.actions.time.sleep")
    @patch("src.actions.hotkey")
    def test_desktop_preparation_presses_win_m_twice(self, hotkey, _sleep) -> None:
        minimize_all_windows()
        self.assertEqual(hotkey.call_count, 2)
        hotkey.assert_called_with("win", "m")

    def test_normalized_box_converts_to_pixels(self) -> None:
        box = BoundingBox.from_gemini([100, 200, 300, 400]).to_pixel(1920, 1080)
        self.assertEqual(box, PixelBox(x1=384, y1=108, x2=768, y2=324))

    @patch("src.grounding.invoke_with_image")
    def test_grounding_calls_the_grounder_model(self, invoke_with_image) -> None:
        invoke_with_image.return_value = (
            '{"found": true, "box_2d": [100, 200, 300, 400]}'
        )
        with patch("src.grounding.grounder_llm", object()) as grounder:
            result = ground_region(Image.new("RGB", (1000, 1000)), "target")

        self.assertIsNotNone(result)
        self.assertIs(invoke_with_image.call_args.args[0], grounder)

    @patch("src.grounding.invoke_with_image")
    def test_planning_calls_the_planner_model(self, invoke_with_image) -> None:
        invoke_with_image.return_value = (
            '{"candidates": [{"description": "area", '
            '"box_2d": [100, 200, 300, 400]}]}'
        )
        with patch("src.grounding.planner_llm", object()) as planner:
            candidates = planner_infer(Image.new("RGB", (1000, 1000)), "target")

        self.assertEqual(len(candidates), 1)
        self.assertIs(invoke_with_image.call_args.args[0], planner)

    @patch("src.grounding.ground_region")
    def test_reground_uses_two_grounder_calls(self, ground_region) -> None:
        ground_region.side_effect = [
            PixelBox(x1=100, y1=100, x2=160, y2=160),
            PixelBox(x1=300, y1=300, x2=360, y2=360),
        ]
        result = _stage1_reground(Image.new("RGB", (1920, 1080)), "target icon")
        self.assertIsNotNone(result)
        self.assertEqual(ground_region.call_count, 2)
        self.assertEqual(result.stage, "reground")

    @patch("src.grounding.ground_region")
    @patch("src.grounding.planner_infer")
    def test_screen_seeker_remaps_recursive_crop(self, planner_infer, ground_region) -> None:
        planner_infer.return_value = [
            PlannerCandidate(
                description="candidate",
                box=PixelBox(x1=100, y1=100, x2=1100, y2=900),
            )
        ]
        ground_region.side_effect = [
            PixelBox(x1=10, y1=10, x2=30, y2=30),
            PixelBox(x1=50, y1=60, x2=100, y2=120),
        ]
        image = Image.new("RGB", (1920, 1080))
        viewport = PixelBox(x1=0, y1=0, x2=1920, y2=1080)

        found = _screen_seeker_search(image, "target", viewport, depth=0)

        self.assertIsNotNone(found)
        box, depth = found
        self.assertEqual(box, PixelBox(x1=130, y1=140, x2=180, y2=200))
        self.assertEqual(depth, 1)

    @patch("src.grounding.ground_region")
    def test_grid_sweep_remaps_bottom_right_quadrant(self, ground_region) -> None:
        ground_region.side_effect = [
            None,
            None,
            None,
            PixelBox(x1=10, y1=20, x2=30, y2=40),
        ]
        result = _stage3_grid_sweep(Image.new("RGB", (1920, 1080)), "target")
        self.assertEqual(result.box, PixelBox(x1=970, y1=560, x2=990, y2=580))
        self.assertEqual((result.x, result.y), (980, 570))

    def test_local_post_limit_is_validated(self) -> None:
        self.assertEqual(len(load_posts(1)), 1)
        with self.assertRaises(ValueError):
            load_posts(0)
        with self.assertRaises(ValueError):
            load_posts(101)


if __name__ == "__main__":
    unittest.main()
