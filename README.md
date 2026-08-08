# Desktop Icon Grounding

Windows desktop automation that finds an icon from a natural-language instruction. The grounding layer is generic; the full task uses it to open Notepad and save local posts.

Based on ReGround and ScreenSeekeR from the [ScreenSpot-Pro paper](https://arxiv.org/abs/2504.07981).

## Grounding flow

1. **ReGround:** rough full-screen ground → centred crop → precise re-ground.
2. **ScreenSeekeR:** text-only planning, region-description grounding, dynamic recursive crops, and final result checking.
3. **Grid Sweep:** final four-quadrant fallback.

The normal ReGround path uses two Grounder calls without validation. ScreenSeekeR uses the Planner to check only its terminal grounding result. In the Notepad task, Windows also confirms whether the expected application actually opened.

## Setup

Create a Notepad desktop shortcut, then:

```powershell
Copy-Item .env.example .env
# Add GEMINI_API_KEY to .env
uv sync
```

Important `.env` settings:

```dotenv
POST_LIMIT=1
ACTION_PAUSE=0.1
ENABLE_LLM_POPUP_RECOVERY=true
PLANNER_MODEL=gemini-3.5-flash-lite
GROUNDER_MODEL=gemini-3.5-flash-lite
SCREEN_SEEKER_MAX_DEPTH=2
```

Posts are loaded directly from `src/data_source.py`. There is no HTTP fetching.

## Standalone icon test

```powershell
uv run python test_grounding.py "Recycle Bin desktop icon"
uv run python test_grounding.py "Chrome browser shortcut"
```

The test presses Win+M twice, captures a fresh screenshot, runs the same grounding pipeline as the main application, saves annotated evidence, prints the result, and right-clicks the detected location. It creates no post files.

## Full Notepad task

```powershell
uv run python main.py "Notepad desktop icon shortcut"
```

For every configured post, the application:

1. Presses Win+M twice and takes a fresh screenshot.
2. Grounds the Notepad icon and double-clicks it.
3. Confirms a new Notepad window through its exact Windows handle.
4. Re-grounds from a fresh screenshot if opening fails, with two retries.
5. Pastes and verifies the post.
6. Saves `Desktop/tjm-project/post_<id>.txt`.
7. Closes the exact Notepad handle and confirms it disappeared.
8. Presses Win+M twice before continuing.

Normal actions use PyAutoGUI and Windows APIs. LLM popup recovery is called at most once and only after a deterministic action fails.

## Tests

```powershell
uv run python -m unittest discover -s tests -v
```

The automated tests mock desktop actions; they do not control the real mouse or keyboard.

## Project structure

```text
desktop-icon-grounding/
├── src/
│   ├── actions.py             # PyAutoGUI wrappers and Win+M
│   ├── annotate.py            # Evidence annotations
│   ├── app_state.py           # Exact Windows-handle checks
│   ├── capture.py             # Screenshot capture
│   ├── config.py              # dotenv configuration
│   ├── data_source.py         # Embedded local posts
│   ├── desktop_grounding.py   # Shared desktop grounding operation
│   ├── grounding.py           # Three-stage grounding pipeline
│   ├── llm.py                 # LangChain Gemini image calls
│   ├── orchestrator.py        # Sequential Notepad workflow
│   ├── popup_recovery.py      # Failure-only popup recovery
│   └── schemas.py             # Shared Pydantic models
├── tests/                     # Mocked unit/workflow tests
├── test_grounding.py          # Generic standalone test
├── main.py                    # Full task entry point
├── implementation_plan.md     # Agreed implementation specification
└── design_doc.md
```

Run summaries are saved in `logs/`; grounding evidence is saved in `evidence/`.
