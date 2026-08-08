"""
orchestrator.py — sequential desktop automation loop.

Workflow:
  1. Loads 10 embedded posts
  2. For each post: desktop → screenshot → ground icon → launch → type → save → close
  3. Handles errors per-iteration without crashing the full run

Run: uv run python -m src.orchestrator
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import TypedDict

from .actions import double_click, hotkey, press, replace_text, show_desktop, type_text
from .annotate import save_annotation
from .app_state import close_window, focus_window, wait_for_window, wait_for_window_to_close
from .capture import take_screenshot
from .config import EVIDENCE_DIR, LOGS_DIR
from .data_source import load_posts
from .grounding import locate_icon
from .schemas import GroundingResult, Post

# ── Logging setup ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

NOTEPAD_ICON_INSTRUCTION = "Notepad desktop icon shortcut"
DESKTOP_DIR = Path.home() / "Desktop" / "tjm-project"
NOTEPAD_WINDOW_TITLE = "Notepad"


def _wait_for_file_created(path: Path, timeout: float = 1.0) -> bool:
    """Poll briefly until Notepad creates a non-empty output file."""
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
    """Remove this run's exact output target so Save As cannot ask to overwrite."""
    if not path.exists():
        return
    try:
        path.unlink()
        log.info("[SAVE] Replacing previous output: %s", path.name)
    except OSError as exc:
        raise RuntimeError(f"Could not replace existing output {path}: {exc}") from exc


# ── Workflow state ───────────────────────────────────────────────────────────────

class State(TypedDict):
    posts: list[Post]
    current_index: int
    grounding_result: GroundingResult | None
    errors: list[str]
    completed: list[int]
    abort: bool


# ── Node: load posts ─────────────────────────────────────────────────────────────

def node_load_posts(state: State) -> State:
    log.info("[DATA] Loading the first 10 local posts")
    posts = load_posts(limit=10)
    log.info("[DATA] Ready: %d posts", len(posts))
    return {**state, "posts": posts}


# ── Node: capture and ground icon ────────────────────────────────────────────────

def node_ground_icon(state: State) -> State:
    post = state["posts"][state["current_index"]]
    post_number = state["current_index"] + 1
    started = time.perf_counter()
    log.info("[POST %d/%d] Capturing desktop screenshot", post_number, len(state["posts"]))

    img = take_screenshot()
    log.info("[POST %d/%d] Screenshot captured: %dx%d", post_number, len(state["posts"]), *img.size)
    result = locate_icon(img, NOTEPAD_ICON_INSTRUCTION)

    if result is None:
        error = f"Post {post.id}: Could not locate Notepad icon"
        log.error("[GROUND] %s", error)
        return {**state, "grounding_result": None, "errors": state["errors"] + [error]}

    log.info(
        "[POST %d/%d] Icon found at (%d, %d) via %s in %.1fs",
        post_number,
        len(state["posts"]),
        result.x,
        result.y,
        result.stage,
        time.perf_counter() - started,
    )

    # Save annotated evidence screenshot
    evidence_path = EVIDENCE_DIR / f"post_{post.id}_icon_detected.png"
    save_annotation(img, result, evidence_path, label=f"Post {post.id} — {result.stage}")
    log.info("[POST %d/%d] Evidence saved: %s", post_number, len(state["posts"]), evidence_path)

    return {**state, "grounding_result": result}


# ── Node: launch Notepad ─────────────────────────────────────────────────────────

def node_launch_notepad(state: State) -> State:
    result = state["grounding_result"]
    post = state["posts"][state["current_index"]]

    if result is None:
        return state  # Will be routed to skip node

    started = time.perf_counter()
    log.info("[APP] Opening Notepad at (%d, %d)", result.x, result.y)
    double_click(result.x, result.y)

    launched = wait_for_window(NOTEPAD_WINDOW_TITLE, timeout=4)
    if not launched:
        # Retry once
        log.warning("[APP] Notepad did not open; retrying once")
        double_click(result.x, result.y)
        launched = wait_for_window(NOTEPAD_WINDOW_TITLE, timeout=4)

    if not launched:
        error = f"Post {post.id}: Notepad failed to launch"
        log.error("[APP] %s", error)
        return {**state, "errors": state["errors"] + [error], "grounding_result": None}

    focus_window(NOTEPAD_WINDOW_TITLE)
    log.info("[APP] Notepad ready and focused in %.1fs", time.perf_counter() - started)
    return state


# ── Node: type and save content ──────────────────────────────────────────────────

def node_type_and_save(state: State) -> State:
    post = state["posts"][state["current_index"]]
    content = post.format_content()
    save_path = DESKTOP_DIR / post.filename()
    try:
        _prepare_output_path(save_path)
    except RuntimeError as exc:
        log.error("[SAVE] %s", exc)
        return {**state, "errors": state["errors"] + [str(exc)], "grounding_result": None}
    started = time.perf_counter()

    log.info("[EDIT] Post %d: pasting and verifying %d characters", post.id, len(content))
    paste_started = time.perf_counter()
    pasted = replace_text(content)
    if not pasted:
        log.warning("[EDIT] Post %d: paste check failed; focusing and retrying once", post.id)
        focus_window(NOTEPAD_WINDOW_TITLE)
        pasted = replace_text(content)
    if not pasted:
        error = f"Post {post.id}: Could not verify pasted content"
        log.error("[EDIT] %s", error)
        return {**state, "errors": state["errors"] + [error], "grounding_result": None}
    log.info("[EDIT] Post %d: paste verified in %.1fs", post.id, time.perf_counter() - paste_started)

    log.info("[SAVE] Post %d: opening Save As", post.id)
    hotkey("ctrl", "shift", "s")
    if not wait_for_window("Save As", timeout=3):
        error = f"Post {post.id}: Save As dialog did not open"
        log.error("[SAVE] %s", error)
        return {**state, "errors": state["errors"] + [error], "grounding_result": None}
    focus_window("Save As")

    log.info("[SAVE] Post %d: entering path %s", post.id, save_path)
    hotkey("ctrl", "a")
    type_text(str(save_path))
    press("enter")

    saved = _wait_for_file_created(save_path)

    if not saved:
        error = f"Post {post.id}: Could not confirm saved file {save_path}"
        log.error("[SAVE] %s", error)
        return {**state, "errors": state["errors"] + [error], "grounding_result": None}

    wait_for_window_to_close("Save As", timeout=1)
    log.info("[SAVE] Post %d saved in %.1fs: %s", post.id, time.perf_counter() - started, save_path)
    return state


# ── Node: close Notepad ──────────────────────────────────────────────────────────

def node_close_notepad(state: State) -> State:
    post = state["posts"][state["current_index"]]
    log.info("[APP] Closing Notepad for post %d", post.id)

    if state["grounding_result"] is None:
        press("esc")
    close_window(NOTEPAD_WINDOW_TITLE)

    if state["grounding_result"] is None:
        time.sleep(0.3)
        press("right")
        press("enter")

    closed = wait_for_window_to_close(NOTEPAD_WINDOW_TITLE, timeout=1.5)
    if not closed:
        log.warning("[APP] Notepad still open; sending one more direct close request")
        press("esc")
        close_window(NOTEPAD_WINDOW_TITLE)
        if state["grounding_result"] is None:
            time.sleep(0.3)
            press("right")
            press("enter")
        closed = wait_for_window_to_close(NOTEPAD_WINDOW_TITLE, timeout=1.5)

    if not closed:
        error = f"Post {post.id}: Notepad did not close"
        log.error("[APP] %s", error)
        state = {
            **state,
            "errors": state["errors"] + [error],
            "grounding_result": None,
            "abort": True,
        }

    log.info("[DESKTOP] Pressing Win+D before the next post")
    show_desktop()
    time.sleep(0.3)
    return state


# ── Node: mark complete / advance ────────────────────────────────────────────────

def node_advance(state: State) -> State:
    post = state["posts"][state["current_index"]]
    completed = state["completed"] + [post.id]
    log.info("[POST] Completed post %d | progress=%d/%d", post.id, len(completed), len(state["posts"]))
    return {**state, "completed": completed, "current_index": state["current_index"] + 1}


# ── Node: skip failed iteration ──────────────────────────────────────────────────

def node_skip(state: State) -> State:
    post = state["posts"][state["current_index"]]
    log.warning("[POST] Skipping post %d because an operation failed", post.id)
    return {**state, "current_index": state["current_index"] + 1}


# ── Entry point ──────────────────────────────────────────────────────────────────

def main() -> None:
    DESKTOP_DIR.mkdir(parents=True, exist_ok=True)
    log.info("[SETUP] Output directory ready: %s", DESKTOP_DIR)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    run_started = time.perf_counter()
    log.info("[RUN] Full automation started: 10 posts will be created")
    log.info("[DESKTOP] Pressing Win+D before the first screenshot")
    show_desktop()
    time.sleep(0.3)

    state: State = {
        "posts": [],
        "current_index": 0,
        "grounding_result": None,
        "errors": [],
        "completed": [],
        "abort": False,
    }
    state = node_load_posts(state)

    while state["current_index"] < len(state["posts"]):
        state = node_ground_icon(state)
        if state["grounding_result"] is None:
            state = node_skip(state)
            continue

        state = node_launch_notepad(state)
        if state["grounding_result"] is None:
            state = node_skip(state)
            continue

        state = node_type_and_save(state)
        state = node_close_notepad(state)
        if state["abort"]:
            log.error("[RUN] Stopping because Notepad could not be closed safely")
            break
        state = node_advance(state) if state["grounding_result"] else node_skip(state)

    log.info("[RUN] Finished in %.1fs", time.perf_counter() - run_started)
    log.info("[RUN] Completed posts: %s", state["completed"])
    if state["errors"]:
        log.warning("[RUN] Errors:\n%s", "\n".join(state["errors"]))

    # Save run summary
    summary_path = LOGS_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    summary_path.write_text(json.dumps({
        "completed": state["completed"],
        "errors": state["errors"],
    }, indent=2))
    log.info("[RUN] Summary saved: %s", summary_path)


if __name__ == "__main__":
    main()
