"""Sequential Notepad automation using the shared desktop grounder."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path

from .actions import double_click, hotkey, minimize_all_windows, press, replace_text, type_text
from .app_state import (
    close_new_windows,
    close_window_handle,
    focus_window_handle,
    snapshot_window_handles,
    wait_for_handle_to_close,
    wait_for_new_window,
)
from .config import (
    ENABLE_LLM_POPUP_RECOVERY,
    EVIDENCE_DIR,
    LOGS_DIR,
    OUTPUT_DIR,
    POST_LIMIT,
    WINDOW_TIMEOUT,
)
from .data_source import load_posts
from .desktop_grounding import ground_desktop_icon
from .popup_recovery import recover_unexpected_popup
from .schemas import Post

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

NOTEPAD_WINDOW_TITLE = "Notepad"
OPEN_RETRIES = 2
FILE_TIMEOUT = 2.0
CLOSE_TIMEOUT = 2.0


def _wait_for_file_created(path: Path, timeout: float = FILE_TIMEOUT) -> bool:
    """Poll until Notepad creates a non-empty output file."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if path.stat().st_size > 0:
                return True
        except OSError:
            pass
        time.sleep(0.05)
    return False


def _prepare_output_path(path: Path) -> None:
    """Remove only the current generated target to prevent overwrite dialogs."""
    if not path.exists():
        return
    try:
        path.unlink()
        log.info("[SAVE] Replacing previous output: %s", path.name)
    except OSError as exc:
        raise RuntimeError(f"Could not replace existing output {path}: {exc}") from exc


def _recover(expected_state: str) -> bool:
    if not ENABLE_LLM_POPUP_RECOVERY:
        return False
    log.warning("[RECOVERY] Deterministic action failed; checking once for a popup")
    return recover_unexpected_popup(expected_state)


def _focus(handle: int) -> bool:
    """Focus an exact handle with one short retry."""
    if focus_window_handle(handle):
        return True
    time.sleep(0.2)
    return focus_window_handle(handle)


def _ground_and_open_notepad(
    instruction: str,
    post: Post,
    post_number: int,
    total_posts: int,
) -> int | None:
    """Ground from a fresh desktop and return the newly opened Notepad handle."""
    for attempt in range(OPEN_RETRIES + 1):
        attempt_number = attempt + 1
        log.info(
            "[POST %d/%d] Ground/open attempt %d/%d",
            post_number,
            total_posts,
            attempt_number,
            OPEN_RETRIES + 1,
        )
        evidence_path = EVIDENCE_DIR / f"post_{post.id}_attempt_{attempt_number}.png"
        result = ground_desktop_icon(
            instruction,
            evidence_path=evidence_path,
            evidence_label=f"Post {post.id} — attempt {attempt_number}",
        )
        if result is None:
            log.warning("[GROUND] Icon not found on attempt %d", attempt_number)
            continue

        previous_handles = snapshot_window_handles()
        log.info("[APP] Double-clicking grounded icon at (%d, %d)", result.x, result.y)
        double_click(result.x, result.y)
        handle = wait_for_new_window(
            previous_handles,
            NOTEPAD_WINDOW_TITLE,
            timeout=WINDOW_TIMEOUT,
        )
        if handle is not None and _focus(handle):
            log.info("[APP] Notepad ready | handle=%d", handle)
            return handle

        log.warning("[APP] Grounded click did not produce a usable Notepad window")
        close_new_windows(previous_handles)
        time.sleep(0.2)

    return None


def _paste_post(handle: int, post: Post) -> bool:
    content = post.format_content()
    if not _focus(handle):
        log.error("[EDIT] Could not focus Notepad | handle=%d", handle)
        return False

    log.info("[EDIT] Pasting and verifying post %d (%d characters)", post.id, len(content))
    if replace_text(content):
        log.info("[EDIT] Paste verified for post %d", post.id)
        return True

    log.warning("[EDIT] Paste verification failed; retrying once")
    if _focus(handle) and replace_text(content):
        log.info("[EDIT] Paste verified on retry")
        return True

    log.error("[EDIT] Could not verify pasted content for post %d", post.id)
    return False


def _save_post(handle: int, post: Post) -> bool:
    path = OUTPUT_DIR / post.filename()
    try:
        _prepare_output_path(path)
    except RuntimeError as exc:
        log.error("[SAVE] %s", exc)
        return False

    log.info("[SAVE] Opening Save As for post %d", post.id)
    dialog_handle = None
    for attempt in range(2):
        if not _focus(handle):
            log.error("[SAVE] Could not focus Notepad before Save As")
            return False
        previous_handles = snapshot_window_handles()
        hotkey("ctrl", "shift", "s")
        dialog_handle = wait_for_new_window(
            previous_handles,
            "Save As",
            timeout=WINDOW_TIMEOUT,
        )
        if dialog_handle is not None:
            break
        log.warning("[SAVE] Save As did not open%s", "; retrying once" if attempt == 0 else "")

    if dialog_handle is None and _recover("The Notepad Save As dialog should be open"):
        if _focus(handle):
            previous_handles = snapshot_window_handles()
            hotkey("ctrl", "shift", "s")
            dialog_handle = wait_for_new_window(
                previous_handles,
                "Save As",
                timeout=WINDOW_TIMEOUT,
            )
    if dialog_handle is None:
        log.error("[SAVE] Save As dialog did not open")
        return False

    if not _focus(dialog_handle):
        log.error("[SAVE] Could not focus Save As dialog")
        return False

    log.info("[SAVE] Entering path: %s", path)
    hotkey("ctrl", "a")
    type_text(str(path))
    press("enter")

    saved = _wait_for_file_created(path)
    if not saved and _focus(dialog_handle):
        log.warning("[SAVE] File not detected; pressing Save once more")
        press("enter")
        saved = _wait_for_file_created(path)
    if not saved and _recover(f"Post {post.id} should be saved to {path}"):
        saved = _wait_for_file_created(path)
    if not saved:
        log.error("[SAVE] File was not created: %s", path)
        return False

    dialog_closed = wait_for_handle_to_close(dialog_handle, timeout=1.0)
    if not dialog_closed and _focus(dialog_handle):
        log.warning("[SAVE] Save As still open; pressing Save once more")
        press("enter")
        dialog_closed = wait_for_handle_to_close(dialog_handle, timeout=1.0)
    if not dialog_closed and _recover("The Save As dialog should be closed after saving"):
        dialog_closed = wait_for_handle_to_close(dialog_handle, timeout=1.0)
    if not dialog_closed:
        log.error("[SAVE] Save As dialog remained open")
        return False
    log.info("[SAVE] Post %d saved: %s", post.id, path)
    return True


def _close_notepad(handle: int) -> bool:
    """Close the exact Notepad window with one direct retry and one recovery."""
    log.info("[APP] Closing Notepad | handle=%d", handle)
    for _ in range(2):
        close_window_handle(handle)
        if wait_for_handle_to_close(handle, timeout=CLOSE_TIMEOUT):
            return True

    if _recover("Notepad should be closed with no blocking dialog"):
        close_window_handle(handle)
        if wait_for_handle_to_close(handle, timeout=CLOSE_TIMEOUT):
            return True

    log.error("[APP] Notepad could not be closed safely | handle=%d", handle)
    return False


def _write_summary(
    requested_posts: int,
    completed: list[int],
    skipped: list[int],
    errors: list[str],
    duration: float,
) -> Path:
    summary_path = LOGS_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    summary_path.write_text(
        json.dumps(
            {
                "requested_posts": requested_posts,
                "completed": completed,
                "skipped": skipped,
                "errors": errors,
                "duration_seconds": round(duration, 1),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return summary_path


def run(instruction: str) -> None:
    """Run the configured local posts through the complete Notepad workflow."""
    instruction = instruction.strip()
    if not instruction:
        raise ValueError("A Notepad desktop icon instruction is required")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    posts = load_posts(POST_LIMIT)

    completed: list[int] = []
    skipped: list[int] = []
    errors: list[str] = []
    started = time.perf_counter()
    log.info("[SETUP] Output directory: %s", OUTPUT_DIR)
    log.info("[RUN] Starting %d posts | target=%s", len(posts), instruction)

    for post_number, post in enumerate(posts, start=1):
        log.info("[POST %d/%d] Starting post ID %d", post_number, len(posts), post.id)
        handle = _ground_and_open_notepad(instruction, post, post_number, len(posts))
        if handle is None:
            error = f"Post {post.id}: Notepad did not open after {OPEN_RETRIES + 1} attempts"
            errors.append(error)
            skipped.append(post.id)
            log.error("[POST] %s", error)
            minimize_all_windows()
            continue

        successful = _paste_post(handle, post) and _save_post(handle, post)
        closed = _close_notepad(handle)
        minimize_all_windows()

        if not closed:
            errors.append(f"Post {post.id}: Notepad could not be closed")
            skipped.append(post.id)
            log.error("[RUN] Aborting because cleanup failed")
            break

        if successful:
            completed.append(post.id)
            log.info("[POST %d/%d] Completed post ID %d", post_number, len(posts), post.id)
        else:
            errors.append(f"Post {post.id}: paste or save failed")
            skipped.append(post.id)
            log.error("[POST %d/%d] Skipped post ID %d", post_number, len(posts), post.id)

    duration = time.perf_counter() - started
    summary_path = _write_summary(len(posts), completed, skipped, errors, duration)
    log.info("[RUN] Finished in %.1fs | completed=%s | skipped=%s", duration, completed, skipped)
    log.info("[RUN] Summary saved: %s", summary_path)
