# Design Document: Vision-Based Desktop Automation

## 1. Objective

The system finds a Windows desktop icon from a natural-language instruction without hardcoded coordinates or reference templates. The take-home workflow uses this generic grounder to launch Notepad and create post files, while `test_grounding.py` can test any desktop icon independently.

Assumptions:

- Windows 10/11 at 1920×1080;
- a Notepad shortcut exists on the desktop;
- the Gemini API is available;
- the user starts the full task with a Notepad icon instruction;
- posts are embedded locally and require no network fetch.

## 2. Architecture

```text
CLI instruction
      ↓
desktop_grounding: Win+M → screenshot → locate_icon
      ↓
grounding: ReGround → ScreenSeekeR → Grid Sweep
      ↓
orchestrator: open → verify → paste → save → close → repeat
```

Grounding is isolated from Notepad logic. Both `main.py` and `test_grounding.py` use the same desktop-grounding service, which prevents the standalone test from drifting away from the production flow.

The planner and grounder use separate LangChain model instances configured by `PLANNER_MODEL` and `GROUNDER_MODEL`. They may use the same model name, but can be tuned independently.

## 3. Grounding strategy

Desktop icons are small relative to a full HD screenshot. The design follows the ScreenSpot-Pro finding that reducing the visual search area improves grounding accuracy.

### ReGround

ReGround is the normal fast path:

1. Ground the instruction on the full screenshot.
2. Centre a configurable crop around the rough prediction.
3. Ground the same instruction inside the crop.
4. Remap the precise crop box to full-screen pixels.

This path uses two LLM calls. The second, zoomed call resolves details lost when the full screen is downsampled.

### ScreenSeekeR

If ReGround fails, the Planner returns text-only `<element>`, `<area>`, and `<neighbor>` references. It never returns coordinates. The same Grounder used by ReGround resolves each reference into a box, and that model-sized box—plus small padding—becomes the next dynamic crop. Grounding votes score candidate regions by centrality, and NMS removes strong overlap.

The Planner and Grounder alternate recursively on progressively smaller images. Search stops at the `SCREEN_SEEKER_MAX_DEPTH` configured in `.env` (default `2`) or when a crop is at most 1280 pixels on its longest side. The Grounder then targets the original icon instruction, and the Planner checks the red-box result as `is_target`, `target_elsewhere`, or `target_not_found`.

Every nested result is remapped through its parent viewport to the original screenshot. Strict candidate and depth limits bound API latency.

### Grid Sweep

The final project-specific fallback divides the screenshot into four quadrants and grounds each sequentially. The first match is remapped to full-screen pixels. If every quadrant fails, grounding returns `None` rather than guessing.

## 4. Desktop and action flow

Win+M is pressed twice before every screenshot and after every cleaned iteration. Unlike Win+D, repeated Win+M presses do not restore minimized windows.

For each post:

1. Capture a fresh desktop screenshot and ground Notepad.
2. Record existing top-level window handles.
3. Double-click the grounded centre.
4. Confirm that a new Notepad window handle appeared.
5. If opening fails, close unexpected new windows, minimize again, capture again, and re-run all grounding stages. Two retries are allowed.
6. Focus the exact Notepad handle and verify the foreground handle.
7. Paste through the clipboard and verify by copying the editor content back.
8. Open Save As, paste the full output path, and confirm a non-empty file exists.
9. Close the exact Notepad handle directly and confirm it disappeared.
10. Minimize all windows and continue.

The exact handle avoids false positives from old, hidden, or similarly titled windows. A cleanup failure aborts the run because continuing with an old Notepad window would make later checks unreliable.

## 5. Validation and recovery

ReGround intentionally has no validator call: it already makes two grounding decisions and remains the fast path. The paper's Planner result check runs only for ScreenSeekeR's terminal direct grounding. The full task also checks whether the expected Notepad window actually opens.

Normal validation is deterministic:

| Step | Check |
|---|---|
| Grounding | Schema-valid bounded coordinates |
| Launch | New Notepad window handle |
| Focus | Foreground handle equals Notepad handle |
| Paste | Clipboard round-trip matches expected content |
| Save | Exact output exists and is non-empty |
| Close | Exact Notepad handle disappears |

Unexpected-popup recovery is failure-only. After deterministic retries fail, one vision call checks for a blocking dialog, the shared grounder locates the described control, and PyAutoGUI clicks it once. This adds no model latency to a successful iteration and cannot loop indefinitely.

## 6. Performance

- Successful ReGround: two LLM calls.
- ScreenSeekeR and Grid Sweep: fallback only.
- Popup recovery: failure only.
- Window and save readiness: short polling rather than fixed long sleeps.
- PyAutoGUI action pause: configurable, normally 0.1 seconds.
- Every retry count is fixed.

## 7. Failure handling

| Failure | Response |
|---|---|
| Invalid query or post limit | Exit before desktop control |
| Grounding failure | Fresh screenshot retry within open limit |
| Wrong application opens | Close new window and re-ground |
| Paste mismatch | Refocus and retry once |
| Save failure | One popup recovery attempt, then cleanup |
| Close failure | Direct retry, one recovery, then abort |
| API failure | Log and continue through bounded grounding fallbacks |

## 8. Verification

Automated tests cover coordinate conversion, ReGround call count, text-only planning, Planner/Grounder routing, ScreenSeekeR validation and recursive remapping, quadrant remapping, local post limits, fresh re-grounding after launch failure, paste retry, exact Save As path, and exact-handle close.

Manual acceptance proceeds with `POST_LIMIT=1`, then 3, then 10. Required grounding evidence is captured with the target icon in the top-left, centre, and bottom-right areas.

The complete implementation checklist lives in `implementation_plan.md`.
