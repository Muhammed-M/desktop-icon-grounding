from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from PIL import Image

from src.actions import minimize_all_windows
from src.data_source import load_posts
from src.grounding import (
    _screen_seeker_search,
    _stage1_reground,
    _stage3_grid_sweep,
    ground_region,
    planner_infer,
    validate_grounding,
)
from src.schemas import BoundingBox, GroundingValidation, PixelBox, PlannerReference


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
        raw_output = (
            "The target is in the <area>upper-left desktop shortcut grid</area>."
        )
        invoke_with_image.return_value = raw_output
        output_handler = Mock()
        with patch("src.grounding.planner_llm", object()) as planner:
            references = planner_infer(
                Image.new("RGB", (1000, 1000)),
                "target",
                planner_output_handler=output_handler,
            )

        self.assertEqual(
            references,
            [PlannerReference(kind="area", description="upper-left desktop shortcut grid")],
        )
        self.assertIs(invoke_with_image.call_args.args[0], planner)
        output_handler.assert_called_once_with("Stage 2 Planner", raw_output)

    @patch("src.grounding.invoke_with_image")
    def test_planner_uses_only_first_six_references(self, invoke_with_image) -> None:
        invoke_with_image.return_value = " ".join(
            f"<element>item {index}</element>" for index in range(8)
        )

        references = planner_infer(Image.new("RGB", (1000, 1000)), "target")

        self.assertEqual(len(references), 6)
        self.assertEqual(references[-1].description, "item 5")

    @patch("src.grounding.invoke_with_image")
    def test_stage2_validator_uses_the_planner_model(self, invoke_with_image) -> None:
        invoke_with_image.return_value = (
            '{"result": "is_target", "new_instruction": null}'
        )
        with patch("src.grounding.planner_llm", object()) as planner:
            decision = validate_grounding(
                Image.new("RGB", (300, 300)),
                "target",
                PixelBox(x1=10, y1=10, x2=30, y2=30),
            )

        self.assertEqual(decision, GroundingValidation(result="is_target"))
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
    @patch(
        "src.grounding.validate_grounding",
        return_value=GroundingValidation(result="is_target"),
    )
    @patch("src.grounding.planner_infer")
    def test_screen_seeker_remaps_recursive_crop(
        self,
        planner_infer,
        _validate,
        ground_region,
    ) -> None:
        planner_infer.return_value = [
            PlannerReference(kind="area", description="upper-left icon grid")
        ]
        ground_region.side_effect = [
            PixelBox(x1=100, y1=100, x2=1100, y2=900),
            PixelBox(x1=50, y1=60, x2=100, y2=120),
        ]
        image = Image.new("RGB", (1920, 1080))
        viewport = PixelBox(x1=0, y1=0, x2=1920, y2=1080)

        found = _screen_seeker_search(image, "target", viewport, depth=0)

        self.assertIsNotNone(found)
        box, depth = found
        self.assertEqual(box, PixelBox(x1=130, y1=140, x2=180, y2=200))
        self.assertEqual(depth, 1)
        self.assertEqual(ground_region.call_args_list[0].args[1], "upper-left icon grid")
        self.assertEqual(ground_region.call_args_list[1].args[1], "target")

    @patch("src.grounding.ground_region")
    @patch(
        "src.grounding.validate_grounding",
        return_value=GroundingValidation(result="is_target"),
    )
    @patch("src.grounding.planner_infer")
    def test_screen_seeker_alternates_planner_and_grounder_across_depths(
        self,
        planner_infer,
        _validate,
        ground_region,
    ) -> None:
        planner_infer.side_effect = [
            [PlannerReference(kind="area", description="desktop icon area")],
            [PlannerReference(kind="area", description="right-side icon group")],
        ]
        ground_region.side_effect = [
            PixelBox(x1=100, y1=50, x2=1800, y2=1000),
            PixelBox(x1=800, y1=100, x2=1600, y2=800),
            PixelBox(x1=100, y1=200, x2=140, y2=240),
        ]
        image = Image.new("RGB", (1920, 1080))
        viewport = PixelBox(x1=0, y1=0, x2=1920, y2=1080)

        found = _screen_seeker_search(image, "target icon", viewport, depth=0)

        self.assertEqual(
            found,
            (PixelBox(x1=960, y1=310, x2=1000, y2=350), 2),
        )
        self.assertEqual(planner_infer.call_count, 2)
        self.assertEqual(
            [call.args[1] for call in ground_region.call_args_list],
            ["desktop icon area", "right-side icon group", "target icon"],
        )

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
