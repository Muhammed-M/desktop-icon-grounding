"""
orchestrator.py — LangGraph automation loop.

State machine that:
  1. Fetches 10 posts
  2. For each post: screenshot → ground Notepad icon → launch → type → save → close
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

from langgraph.graph import END, StateGraph

from .actions import double_click, hotkey, press, type_text, click
from .annotate import save_annotation
from .app_state import wait_for_window, window_exists
from .capture import take_screenshot, save_screenshot
from .config import settings
from .data_source import fetch_posts
from .grounding import locate_icon
from .popup_handler import resolve_popups
from .schemas import GroundingResult, Post

# ── Logging setup ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

NOTEPAD_ICON_INSTRUCTION = "Notepad desktop icon shortcut"
DESKTOP_DIR = Path.home() / "Desktop" / "tjm-project"
NOTEPAD_WINDOW_TITLE = "Notepad"


# ── LangGraph State ──────────────────────────────────────────────────────────────

class State(TypedDict):
    posts: list[Post]
    current_index: int
    grounding_result: GroundingResult | None
    errors: list[str]
    completed: list[int]


# ── Node: fetch posts ────────────────────────────────────────────────────────────

def node_fetch_posts(state: State) -> State:
    log.info("=== Fetching posts ===")
    posts = fetch_posts(limit=10)
    return {**state, "posts": posts}


# ── Node: capture and ground icon ────────────────────────────────────────────────

def node_ground_icon(state: State) -> State:
    post = state["posts"][state["current_index"]]
    log.info("=== Post %d/%d: grounding icon ===", state["current_index"] + 1, len(state["posts"]))

    img = take_screenshot()
    result = locate_icon(img, NOTEPAD_ICON_INSTRUCTION)

    if result is None:
        error = f"Post {post.id}: Could not locate Notepad icon"
        log.error(error)
        return {**state, "grounding_result": None, "errors": state["errors"] + [error]}

    log.info("Icon found at (%d, %d) via %s", result.x, result.y, result.stage)

    # Save annotated evidence screenshot
    evidence_path = settings.evidence_dir / f"post_{post.id}_icon_detected.png"
    save_annotation(img, result, evidence_path, label=f"Post {post.id} — {result.stage}")

    return {**state, "grounding_result": result}


# ── Node: launch Notepad ─────────────────────────────────────────────────────────

def node_launch_notepad(state: State) -> State:
    result = state["grounding_result"]
    post = state["posts"][state["current_index"]]

    if result is None:
        return state  # Will be routed to skip node

    log.info("Double-clicking Notepad icon at (%d, %d)", result.x, result.y)
    double_click(result.x, result.y)

    launched = wait_for_window(NOTEPAD_WINDOW_TITLE)
    if not launched:
        # Retry once
        log.warning("Notepad didn't open — retrying double-click")
        double_click(result.x, result.y)
        launched = wait_for_window(NOTEPAD_WINDOW_TITLE)

    if not launched:
        error = f"Post {post.id}: Notepad failed to launch"
        log.error(error)
        return {**state, "errors": state["errors"] + [error], "grounding_result": None}

    time.sleep(0.5)
    resolve_popups("Notepad is open and ready for text input")
    return state


# ── Node: type and save content ──────────────────────────────────────────────────

def node_type_and_save(state: State) -> State:
    post = state["posts"][state["current_index"]]
    log.info("Typing content for post %d", post.id)

    # Type post content
    type_text(post.format_content())
    time.sleep(0.3)

    # Open Save As dialog
    hotkey("ctrl", "shift", "s")
    time.sleep(1.0)

    # Handle Save As dialog via grounding
    img = take_screenshot()
    resolve_popups("Save As dialog is open with a filename input field")

    # Ground the filename field and type the filename
    filename_result = locate_icon(img, "filename text input field in Save As dialog")
    if filename_result:
        click(filename_result.x, filename_result.y)
        hotkey("ctrl", "a")   # clear existing text
        time.sleep(0.1)
        type_text(post.filename())
    else:
        # Fallback: just type the filename (focus is usually on filename field)
        log.warning("Could not locate filename field — typing directly")
        hotkey("ctrl", "a")
        type_text(post.filename())

    time.sleep(0.3)

    # Ground and click the Save button
    img = take_screenshot()
    save_btn = locate_icon(img, "Save button in Save As dialog")
    if save_btn:
        click(save_btn.x, save_btn.y)
    else:
        press("enter")   # fallback: Enter confirms save

    time.sleep(0.5)

    # Handle any "overwrite?" dialog
    resolve_popups("File has been saved, Save As dialog is closed")

    log.info("Post %d saved as %s", post.id, post.filename())
    return state


# ── Node: close Notepad ──────────────────────────────────────────────────────────

def node_close_notepad(state: State) -> State:
    post = state["posts"][state["current_index"]]
    log.info("Closing Notepad for post %d", post.id)
    hotkey("alt", "f4")
    time.sleep(0.5)
    resolve_popups("Desktop is visible with no Notepad window open")
    return state


# ── Node: mark complete / advance ────────────────────────────────────────────────

def node_advance(state: State) -> State:
    post = state["posts"][state["current_index"]]
    completed = state["completed"] + [post.id]
    log.info("✓ Post %d complete. Progress: %d/%d", post.id, len(completed), len(state["posts"]))
    return {**state, "completed": completed, "current_index": state["current_index"] + 1}


# ── Node: skip failed iteration ──────────────────────────────────────────────────

def node_skip(state: State) -> State:
    post = state["posts"][state["current_index"]]
    log.warning("⚠ Skipping post %d due to errors", post.id)
    return {**state, "current_index": state["current_index"] + 1}


# ── Routing ──────────────────────────────────────────────────────────────────────

def route_after_ground(state: State) -> str:
    return "launch" if state["grounding_result"] else "skip"


def route_after_launch(state: State) -> str:
    return "type_save" if state["grounding_result"] else "skip"


def route_loop(state: State) -> str:
    """Continue loop or end."""
    if state["current_index"] >= len(state["posts"]):
        return END
    return "ground_icon"


# ── Build Graph ──────────────────────────────────────────────────────────────────

def build_graph() -> StateGraph:
    g = StateGraph(State)

    g.add_node("fetch_posts", node_fetch_posts)
    g.add_node("ground_icon", node_ground_icon)
    g.add_node("launch", node_launch_notepad)
    g.add_node("type_save", node_type_and_save)
    g.add_node("close", node_close_notepad)
    g.add_node("advance", node_advance)
    g.add_node("skip", node_skip)

    g.set_entry_point("fetch_posts")
    g.add_edge("fetch_posts", "ground_icon")
    g.add_conditional_edges("ground_icon", route_after_ground, {"launch": "launch", "skip": "skip"})
    g.add_conditional_edges("launch", route_after_launch, {"type_save": "type_save", "skip": "skip"})
    g.add_edge("type_save", "close")
    g.add_edge("close", "advance")
    g.add_conditional_edges("advance", route_loop, {"ground_icon": "ground_icon", END: END})
    g.add_conditional_edges("skip", route_loop, {"ground_icon": "ground_icon", END: END})

    return g.compile()


# ── Entry point ──────────────────────────────────────────────────────────────────

def main() -> None:
    DESKTOP_DIR.mkdir(parents=True, exist_ok=True)
    settings.evidence_dir.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)

    log.info("Starting desktop automation — %s", datetime.now().isoformat())

    graph = build_graph()
    initial_state: State = {
        "posts": [],
        "current_index": 0,
        "grounding_result": None,
        "errors": [],
        "completed": [],
    }

    final_state = graph.invoke(initial_state)

    log.info("=== Run complete ===")
    log.info("Completed posts: %s", final_state["completed"])
    if final_state["errors"]:
        log.warning("Errors encountered:\n%s", "\n".join(final_state["errors"]))

    # Save run summary
    summary_path = settings.logs_dir / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    summary_path.write_text(json.dumps({
        "completed": final_state["completed"],
        "errors": final_state["errors"],
    }, indent=2))
    log.info("Summary saved to %s", summary_path)


if __name__ == "__main__":
    main()
