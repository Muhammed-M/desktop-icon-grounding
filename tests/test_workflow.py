from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import orchestrator
from src.schemas import GroundingResult, PixelBox, Post


RESULT = GroundingResult(
    x=100,
    y=200,
    box=PixelBox(x1=80, y1=180, x2=120, y2=220),
    stage="reground",
    confidence=0.85,
)
POST = Post(id=1, title="title", body="body")


class WorkflowTests(unittest.TestCase):
    @patch("src.orchestrator.time.sleep")
    @patch("src.orchestrator.close_new_windows")
    @patch("src.orchestrator._focus", return_value=True)
    @patch("src.orchestrator.wait_for_new_window", return_value=123)
    @patch("src.orchestrator.snapshot_window_handles", return_value={1, 2})
    @patch("src.orchestrator.double_click")
    @patch("src.orchestrator.ground_desktop_icon", side_effect=[None, RESULT])
    def test_open_failure_regrounds_with_fresh_call(
        self,
        ground_desktop_icon,
        _double_click,
        _snapshot,
        _wait,
        _focus,
        _close_new,
        _sleep,
    ) -> None:
        handle = orchestrator._ground_and_open_notepad("Notepad icon", POST, 1, 1)
        self.assertEqual(handle, 123)
        self.assertEqual(ground_desktop_icon.call_count, 2)

    @patch("src.orchestrator._focus", return_value=True)
    @patch("src.orchestrator.replace_text", side_effect=[False, True])
    def test_paste_retries_once(self, replace_text, _focus) -> None:
        self.assertTrue(orchestrator._paste_post(123, POST))
        self.assertEqual(replace_text.call_count, 2)

    @patch("src.orchestrator.wait_for_handle_to_close", return_value=True)
    @patch("src.orchestrator._wait_for_file_created", return_value=True)
    @patch("src.orchestrator.press")
    @patch("src.orchestrator.type_text")
    @patch("src.orchestrator.hotkey")
    @patch("src.orchestrator._focus", return_value=True)
    @patch("src.orchestrator.snapshot_window_handles", return_value={1, 2})
    @patch("src.orchestrator.wait_for_new_window", return_value=456)
    def test_save_uses_exact_output_path(
        self,
        _wait_window,
        _snapshot,
        _focus,
        _hotkey,
        type_text,
        _press,
        _wait_file,
        _wait_close,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(orchestrator, "OUTPUT_DIR", Path(directory)):
                self.assertTrue(orchestrator._save_post(123, POST))
                type_text.assert_called_once_with(str(Path(directory) / "post_1.txt"))

    def test_save_retries_before_popup_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(orchestrator, "OUTPUT_DIR", Path(directory)),
                patch("src.orchestrator._focus", return_value=True),
                patch("src.orchestrator.snapshot_window_handles", return_value={1, 2}),
                patch("src.orchestrator.wait_for_new_window", side_effect=[None, 456]) as wait_window,
                patch("src.orchestrator._wait_for_file_created", return_value=True),
                patch("src.orchestrator.wait_for_handle_to_close", return_value=True),
                patch("src.orchestrator.hotkey"),
                patch("src.orchestrator.type_text"),
                patch("src.orchestrator.press"),
                patch("src.orchestrator._recover") as recover,
            ):
                self.assertTrue(orchestrator._save_post(123, POST))

        self.assertEqual(wait_window.call_count, 2)
        recover.assert_not_called()

    @patch("src.orchestrator.wait_for_handle_to_close", return_value=True)
    @patch("src.orchestrator.close_window_handle", return_value=True)
    def test_close_uses_exact_handle(self, close_window_handle, _wait_close) -> None:
        self.assertTrue(orchestrator._close_notepad(789))
        close_window_handle.assert_called_once_with(789)

    @patch("src.orchestrator.minimize_all_windows")
    @patch("src.orchestrator._close_notepad", return_value=True)
    @patch("src.orchestrator._save_post", return_value=True)
    @patch("src.orchestrator._paste_post", return_value=True)
    @patch("src.orchestrator._ground_and_open_notepad", return_value=123)
    @patch("src.orchestrator.load_posts", return_value=[POST])
    def test_complete_single_post_run_writes_summary(
        self,
        _load_posts,
        _open,
        _paste,
        _save,
        _close,
        minimize,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                patch.object(orchestrator, "OUTPUT_DIR", root / "output"),
                patch.object(orchestrator, "EVIDENCE_DIR", root / "evidence"),
                patch.object(orchestrator, "LOGS_DIR", root / "logs"),
                patch.object(orchestrator, "POST_LIMIT", 1),
            ):
                orchestrator.run("Notepad desktop icon")
                summaries = list((root / "logs").glob("run_*.json"))

        self.assertEqual(len(summaries), 1)
        minimize.assert_called_once()


if __name__ == "__main__":
    unittest.main()
