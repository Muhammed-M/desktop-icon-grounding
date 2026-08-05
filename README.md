# Desktop Icon Grounding

Vision-based desktop automation using dynamic icon grounding.  
Locates any on-screen element from a natural-language description — no hardcoded coordinates.

Based on the **ScreenSpot-Pro** paper (Li et al., 2025): [arxiv.org/abs/2504.07981](https://arxiv.org/abs/2504.07981)

---

## How It Works

The system uses Gemini in three roles to implement the paper's two-stage grounding strategy:

| Stage | Method | Description |
|---|---|---|
| 1 | **ReGround** | Fast: rough ground → crop → precise ground → validate |
| 2 | **ScreenSeekeR** | Recursive: planner-guided candidate scoring + NMS |
| 3 | **Grid Sweep** | Last resort: brute-force quadrant scan |

---

## Setup

**1. Copy and configure `.env`:**
```bash
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY
```

**2. Install dependencies (requires [uv](https://docs.astral.sh/uv/)):**
```bash
uv sync
```

---

## Usage

### Test icon detection (standalone)
```bash
# Detect any icon from a natural language prompt
uv run python test_grounding.py "Notepad desktop icon"
uv run python test_grounding.py "Recycle Bin"
uv run python test_grounding.py "Chrome browser shortcut"
```

Prints detected coordinates and saves an annotated screenshot to `evidence/`.

### Run the full automation
```bash
# Fetches 10 posts, launches Notepad, types each post, saves to Desktop/tjm-project/
uv run python main.py
```

---

## Project Structure

```
desktop-icon-grounding/
├── src/
│   ├── config.py          # Settings loaded from .env
│   ├── llm.py             # Shared LangChain Gemini models and image calls
│   ├── schemas.py         # All Pydantic data models (single source of truth)
│   ├── capture.py         # Screenshot capture
│   ├── grounding.py       # Core grounding pipeline (3 stages, 3 Gemini roles)
│   ├── actions.py         # Mouse/keyboard wrappers
│   ├── app_state.py       # Window polling
│   ├── popup_handler.py   # Generic dialog resolver
│   ├── data_source.py     # JSONPlaceholder API client
│   ├── annotate.py        # Evidence screenshot annotation
│   └── orchestrator.py    # LangGraph automation loop
├── test_grounding.py      # Standalone icon detection test
├── design_doc.md          # Part 1: Design document
├── pyproject.toml
└── .env.example
```

---

## Configuration

All settings live in `.env` (see `.env.example`):

| Key | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | — | Required |
| `PLANNER_MODEL` | `gemini-3.5-flash-lite` | Grounder + Planner |
| `VALIDATOR_MODEL` | `gemini-3.1-flash-lite` | Validator |
| `CROP_SIZE` | `640` | Crop size for ReGround (px) |
| `DILATION_PX` | `20` | Box padding before cropping |
| `MAX_DEPTH` | `3` | ScreenSeekeR recursion limit |
| `TYPE_METHOD` | `clipboard` | Text injection method |

---

## Evidence

Annotated screenshots are saved to `evidence/` after each run.  
Required deliverables: icon detected in top-left, center, and bottom-right positions.
