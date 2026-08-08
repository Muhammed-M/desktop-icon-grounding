# Desktop Icon Grounding — Final Implementation Plan

## 1. Purpose

This document is the source of truth for the project implementation and the next code review.

The project has two responsibilities:

1. **Generic desktop icon grounding:** accept a natural-language instruction, find the requested desktop icon, and return its screen coordinates.
2. **Notepad task automation:** use the grounding result to open Notepad and create text files from the embedded post data.

The grounding layer must remain generic. It must work with instructions such as:

```text
Notepad desktop icon
Recycle Bin
Google Chrome desktop shortcut
Visual Studio Code icon
```

The post-writing workflow is specifically a Notepad workflow. A generic icon query can be tested through `test_grounding.py`, but `main.py` must receive an instruction that describes the Notepad desktop shortcut because the actions after grounding expect a Notepad window.

The implementation should stay small, readable, deterministic, and easy to debug. LLM calls are used for visual grounding and bounded unexpected-popup recovery only. Normal keyboard, mouse, window, save, and close validation uses PyAutoGUI and Windows APIs.

The grounding design is based on the [ScreenSpot-Pro paper](https://arxiv.org/html/2504.07981), especially ReGround and ScreenSeekeR.

---

## 2. Final Project Flow

```text
Natural-language icon instruction
        ↓
Create Desktop/tjm-project
        ↓
Load POST_LIMIT posts from local embedded data
        ↓
For each post:
    Press Win+M twice
        ↓
    Capture a fresh desktop screenshot
        ↓
    ReGround → ScreenSeekeR → Grid Sweep
        ↓
    Return icon bounding box and centre coordinates
        ↓
    Double-click the icon
        ↓
    Windows API confirms a new Notepad window opened
        ↓
    Paste and verify the current post
        ↓
    Save As Desktop/tjm-project/post_<id>.txt
        ↓
    Confirm the output file was created
        ↓
    Close the exact Notepad window
        ↓
    Windows API confirms that window closed
        ↓
    Press Win+M twice
        ↓
    Continue to the next post
```

Win+M replaces Win+D. Win+M only minimizes windows, so repeated presses are safe and do not restore previously minimized windows.

---

## 3. Command-Line Interfaces

### 3.1 Standalone grounding test

```powershell
uv run python test_grounding.py "Recycle Bin desktop icon"
```

This command:

1. Accepts the complete command-line text as the grounding instruction.
2. Presses Win+M twice.
3. Captures a fresh desktop screenshot.
4. Runs the same three-stage grounding pipeline used by the main application.
5. Prints the detected box, centre coordinates, successful stage, and duration.
6. Saves an annotated screenshot in `evidence/`.
7. Right-clicks the detected coordinates.
8. Stops without loading posts or creating text files.

The right-click intentionally leaves the desktop context menu visible so the user can confirm which icon was selected.

### 3.2 Full Notepad workflow

```powershell
uv run python main.py "Notepad desktop icon shortcut"
```

The grounding instruction is normal text, but the full workflow expects it to identify Notepad. The downstream window validation checks for a Notepad window and the task actions use Notepad's editor and Save As dialog.

---

## 4. Module Responsibilities

### `main.py`

- Parse the natural-language Notepad icon instruction.
- Start the orchestrator.
- Contain no grounding or PyAutoGUI implementation details.

### `test_grounding.py`

- Parse any natural-language icon instruction.
- Call the shared desktop-grounding service.
- Print and annotate the result.
- Right-click the result and stop.
- Contain no Notepad or post logic.

### `src/config.py`

- Load the project-level `.env` using `python-dotenv`.
- Parse and validate all configuration values once.
- Provide clear errors for missing or invalid values.

### `src/data_source.py`

- Store posts directly as local Python data.
- Perform no HTTP request and no URL fetching.
- Return the first `POST_LIMIT` validated posts.

### `src/schemas.py`

- Define shared Pydantic models for posts, pixel boxes, planner candidates, and grounding results.
- Keep coordinate and result structures consistent across modules.

### `src/llm.py`

- Create the shared LangChain Gemini client.
- Provide the common multimodal image invocation helper.
- Keep every LLM call inside the LangChain framework.
- Log the role, model, image size, duration, and failure of each call.

### `src/grounding.py`

- Implement the pure screenshot-and-instruction grounding algorithms.
- Accept a PIL image and a natural-language instruction.
- Return a `GroundingResult` or `None`.
- Contain no Notepad, post, mouse, or keyboard behavior.

### `src/desktop_grounding.py`

- Provide one shared desktop grounding operation for both entry points.
- Press Win+M twice with a short delay.
- Capture the fresh screenshot.
- Call `locate_icon()` from `grounding.py`.
- Optionally save evidence with a caller-provided name.
- Prevent `main.py` and `test_grounding.py` from implementing different grounding flows.

### `src/actions.py`

- Wrap all PyAutoGUI mouse and keyboard operations.
- Implement Win+M, clicking, double-clicking, right-clicking, hotkeys, clipboard paste, and paste verification.
- Apply a small global action delay so operations do not overlap.

### `src/app_state.py`

- Wrap Windows window discovery and state checks.
- Find new windows created after an action.
- Focus a specific window handle.
- Close a specific window directly.
- Wait for a specific window handle to appear or disappear.
- Avoid broad title-only checks once the exact window handle is known.

### `src/orchestrator.py`

- Create the output directory before automation starts.
- Load the configured number of local posts.
- Run the post loop.
- Coordinate grounding, launching, editing, saving, closing, retries, cleanup, and summaries.
- Keep the flow sequential and explicit; no graph framework is required.

### `src/popup_recovery.py`

- Provide bounded, failure-only recovery for genuinely unexpected dialogs.
- Never run during a successful normal iteration.
- Use the shared LangChain and grounding components.
- Make at most one popup-recovery attempt for a failed action.

---

## 5. Grounding Pipeline

The public grounding interface is:

```python
locate_icon(image, instruction) -> GroundingResult | None
```

Every result contains:

- the absolute pixel bounding box;
- the absolute centre coordinates `(x, y)`;
- the stage that succeeded;
- a descriptive confidence value;
- optional depth information for ScreenSeekeR.

### 5.1 Stage 1 — ReGround

ReGround is the fast path and should solve most desktop icon cases.

1. Send the complete desktop screenshot and instruction to the grounder.
2. Request a rough target bounding box.
3. If no target is returned, fail Stage 1 and start ScreenSeekeR.
4. Calculate the centre of the rough box.
5. Build a fixed-size crop around that centre, clamped to the screenshot boundaries.
6. Send the smaller crop and the same instruction to the grounder again.
7. If the crop grounder returns no target, fail Stage 1 and start ScreenSeekeR.
8. Convert the crop-relative box back into full-screen coordinates.
9. Return the centre of the precise full-screen box.

The second call improves small-icon visibility by removing most unrelated screen content. It also serves as a second grounding decision, so a separate validator call is not used on the normal ReGround path.

Normal successful ReGround cost: **two LLM calls**.

### 5.2 Stage 2 — ScreenSeekeR

ScreenSeekeR runs only when ReGround fails. It is a bounded implementation of the paper's recursive visual search.

1. Start with the full screenshot and depth `0`.
2. Ask the Planner for ranked text-only UI references using `<element>`, `<area>`, and `<neighbor>` tags. The Planner never returns coordinates.
3. Pass every parsed reference description to the same `ground_region(image, description)` function used by ReGround.
4. Treat each returned box as the region represented by that description and as a grounding vote.
5. Dilate each grounded region slightly so its dynamic crop does not cut off the target.
6. Score candidates using the centrality of the grounding votes:
   - votes inside a candidate contribute to its score;
   - votes close to its centre contribute more;
   - votes outside it contribute zero.
7. Apply non-maximum suppression so strongly overlapping candidates do not cause duplicate searches.
8. Sort the remaining candidates from highest to lowest score.
9. Bound each Planner response to six unique references.
10. Crop directly from the grounded region box, not from a fixed crop size, and recurse into it.
11. Stop recursion and directly ground the instruction when:
    - the crop is small enough; or
    - the configured maximum depth is reached.
12. On the terminal crop, call the Grounder with the original icon instruction so the returned box represents the target itself.
13. Mark that box in red and ask the Planner's result checker for `is_target`, `target_elsewhere`, or `target_not_found`.
14. If the target is elsewhere and the Planner supplies a clearer instruction, re-ground once with that description.
15. Convert the final crop-relative box through every parent viewport back to full-screen coordinates.
16. Return immediately when a validated target is found; otherwise try the next bounded candidate.
17. If every candidate fails, start Grid Sweep.

Limits keep the fallback understandable and prevent runaway latency:

- maximum text references per Planner response: `6`;
- maximum recursive depth: `SCREEN_SEEKER_MAX_DEPTH` from `.env`, default `2`;
- NMS threshold: configured through `.env`;
- region dilation: configured through `.env`;
- crop dimensions: determined dynamically from the Grounder's region box.

### 5.3 Stage 3 — Grid Sweep

Grid Sweep is the final deterministic fallback and is project-specific rather than part of the paper.

1. Split the screenshot into four quadrants:
   - top-left;
   - top-right;
   - bottom-left;
   - bottom-right.
2. Send each quadrant and the original instruction to the grounder.
3. Stop on the first valid target box.
4. Convert its quadrant-relative coordinates back to full-screen coordinates.
5. Return its bounding box and centre.
6. Return `None` if all four quadrants fail.

### 5.4 Grounding failure behavior

- Invalid model output is caught and logged with the stage name.
- Invalid or out-of-order coordinates are rejected by the schema.
- A failed stage moves to the next stage.
- A complete failure returns `None`; it never produces guessed coordinates.
- The caller decides whether to retry with a fresh screenshot.

---

## 6. Notepad Post Workflow

### 6.1 Setup

Before any desktop action:

1. Create `Desktop/tjm-project` with `parents=True` and `exist_ok=True`.
2. Create evidence and log directories.
3. Read `POST_LIMIT` from configuration.
4. Load that number of posts from the embedded local data.
5. Reject a limit below `1` or above the number of available posts.

### 6.2 Start each post

1. Log the post number, total count, and post ID.
2. Press Win+M twice with a short delay between presses.
3. Allow the desktop to settle briefly.
4. Capture a fresh screenshot.
5. Run the complete grounding pipeline with the user's Notepad instruction.

Every post gets a fresh screenshot and fresh grounding result. Coordinates are not cached between posts because the icon may have moved.

### 6.3 Open Notepad and validate it

For each open attempt:

1. Record the current top-level window handles.
2. Double-click the grounded centre coordinates.
3. Poll Windows for a newly created window.
4. Confirm that the new window belongs to Notepad or has the expected Notepad title.
5. Store that exact window handle.

If Notepad does not open:

1. Close any incorrect new window created by the click.
2. Press Win+M twice.
3. Capture another fresh screenshot.
4. Run the complete grounding pipeline again.
5. Try the new coordinates.

`OPEN_RETRIES = 2` means two additional attempts after the initial attempt, for a maximum of three grounding/open attempts per post.

If all attempts fail, record the error, restore the desktop with Win+M, skip that post, and continue.

### 6.4 Paste and verify the post

1. Focus the exact Notepad window handle.
2. Confirm through the Windows API that it really became the foreground window.
3. Format the post as:

   ```text
   Title: {title}

   {body}
   ```

4. Press Ctrl+A to ensure the editor is empty or fully selected.
5. Copy the complete content to the clipboard.
6. Press Ctrl+V.
7. Wait briefly for Notepad to process the paste.
8. Press Ctrl+A and Ctrl+C.
9. Compare the copied editor text with the expected text after normalizing Windows line endings.
10. If verification fails, refocus Notepad and retry the replacement once.
11. If it fails again, record the error and move to cleanup.

### 6.5 Save the post

The destination is:

```text
Desktop/tjm-project/post_<id>.txt
```

Save sequence:

1. Remove only the exact destination file for the current post if it already exists. This prevents an overwrite dialog during repeat runs.
2. Press Ctrl+Shift+S.
3. Poll for the Save As window instead of relying on a long fixed sleep.
4. Focus the Save As window.
5. Select the filename field with Ctrl+A.
6. Paste the complete absolute destination path.
7. Press Enter.
8. Poll briefly until the destination exists and is non-empty.
9. Wait until the Save As dialog disappears.
10. Mark the save successful.

Paste verification already confirms the editor content, so the save step does not need a second expensive full-content polling loop.

### 6.6 Close Notepad

1. Send a direct close request to the exact stored Notepad window handle. Do not depend on Alt+F4 or current keyboard focus.
2. Poll until that exact handle disappears.
3. If it remains, send one more direct close request.
4. If it still remains, record a fatal cleanup error and stop the run.
5. Never start the next post while an old Notepad window remains open.

### 6.7 Return to the desktop

After successful closing or successful cleanup:

1. Press Win+M twice.
2. Wait briefly for window state to settle.
3. Mark the post complete or skipped.
4. Continue to the next post.

---

## 7. Configuration

The `.env` file remains the single configuration source.

Required and planned values:

```dotenv
# Gemini
GEMINI_API_KEY=your_api_key_here
PLANNER_MODEL=your_multimodal_model
GROUNDER_MODEL=your_multimodal_model

# Number of local posts to process
POST_LIMIT=1

# Grounding
CROP_SIZE=640
DILATION_PX=20
SCREEN_SEEKER_MAX_DEPTH=2
NMS_IOU_THRESHOLD=0.5

# Desktop actions
TYPE_METHOD=clipboard
ACTION_PAUSE=0.1
WINDOW_TIMEOUT=10

# Failure-only recovery
ENABLE_LLM_POPUP_RECOVERY=true

# Output
EVIDENCE_DIR=evidence
LOGS_DIR=logs
```

`POST_LIMIT` examples:

```dotenv
POST_LIMIT=1   # Quick end-to-end test
POST_LIMIT=3   # Short multi-post flow test
POST_LIMIT=10  # Required take-home task
POST_LIMIT=25  # Larger local-data run
```

The limit must not exceed the number of posts in `data_source.py`.

Constants that are part of the algorithm rather than user configuration should remain clear module constants:

```text
MINIMIZE_PRESSES = 2
OPEN_RETRIES = 2
MAX_SCREEN_SEEKER_REFERENCES = 6
POPUP_RECOVERY_ATTEMPTS = 1
```

---

## 8. Validation Strategy

### 8.1 Grounding result checking

ReGround does not use a validator, so its successful fast path remains two Grounder calls. ScreenSeekeR follows the paper and uses the Planner to check only its terminal direct-grounding result on a red-box annotated crop.

The result checker returns `is_target`, `target_elsewhere`, or `target_not_found`. A clearer instruction returned with `target_elsewhere` may be grounded once on the same crop. The Notepad workflow still provides an additional real-world check by requiring a new Notepad window handle after the click.

For `test_grounding.py`, the annotated image and final right-click provide direct manual confirmation for arbitrary icons whose application identity cannot be validated generically through Windows.

### 8.2 Deterministic task validation

The normal action flow uses these checks:

| Action | Validation |
|---|---|
| Prepare desktop | Win+M is pressed twice before capture |
| Ground icon | Valid schema, bounded box, and centre inside the screen |
| Open Notepad | A new expected Notepad window handle appears |
| Focus Notepad | Foreground handle equals the stored Notepad handle |
| Paste content | Clipboard round-trip matches expected normalized text |
| Open Save As | Save As window appears |
| Save file | Exact destination exists and is non-empty |
| Close Notepad | Stored Notepad window handle disappears |
| Start next post | Cleanup succeeded and Win+M was pressed twice |

---

## 9. Unexpected Popup Recovery

Popup LLM checks must not run after every action. That made successful runs slow and introduced unnecessary model calls.

Recovery is triggered only when:

- an expected window does not appear after deterministic retries;
- Save As remains blocked;
- a file is not created after the normal save retry; or
- Notepad cannot close because an unknown dialog is blocking it.

Bounded recovery flow:

1. Capture the current screen only after the deterministic action fails.
2. Ask the LangChain vision model whether a blocking dialog is visible.
3. Request a short natural-language description of the control that dismisses or advances the dialog.
4. Use the shared grounding pipeline to locate that control.
5. Click it once.
6. Retry the failed deterministic action once.
7. If recovery fails, record the error and clean up or abort.

Rules:

- Maximum one LLM popup-recovery attempt per failed action.
- Zero popup LLM calls on the successful normal path.
- No unbounded dialog loops.
- Known Save As and close behavior remains deterministic and does not use the popup LLM.

---

## 10. Timing and Performance Rules

- Normal ReGround should use only two LLM calls.
- ScreenSeekeR and Grid Sweep run only after earlier stages fail.
- Popup recovery runs only after deterministic action failure.
- Use Windows polling for window appearance and disappearance.
- Use file polling for save completion.
- Use small sleeps only where Windows or the clipboard needs time to settle.
- Do not add long unconditional sleeps.
- Every retry must have a fixed maximum.
- Every stage and action should log its duration.

---

## 11. Logging

Logs should make a completed run understandable without watching the GUI.

Recommended stage labels:

```text
[SETUP]   Configuration, directories, and post count
[POST]    Current post and total progress
[DESKTOP] Win+M and screenshot state
[GROUND]  ReGround, ScreenSeekeR, Grid Sweep, coordinates
[LLM]     Model role, duration, and failure
[APP]     Window opening, handle, focus, and close state
[EDIT]    Paste and verification state
[SAVE]    Save As path and file confirmation
[RECOVERY] Failure-only popup recovery
[RUN]     Final completed IDs, skipped IDs, errors, and duration
```

Each post should produce a clear trace similar to:

```text
[POST 2/10] Starting post 2
[DESKTOP] Win+M complete
[GROUND] Stage 1 ReGround started
[GROUND] Found icon at (142, 231)
[APP] Notepad opened; handle=123456
[EDIT] Paste verified
[SAVE] Created Desktop/tjm-project/post_2.txt
[APP] Notepad window closed
[DESKTOP] Win+M complete
[POST 2/10] Completed
```

The run summary JSON should contain:

```json
{
  "requested_posts": 10,
  "completed": [1, 2, 3],
  "skipped": [],
  "errors": [],
  "duration_seconds": 0
}
```

---

## 12. Error Handling

| Failure | Response |
|---|---|
| Invalid or missing instruction | Exit with usage message |
| Invalid `POST_LIMIT` | Exit before desktop automation |
| Output directory cannot be created | Exit before desktop automation |
| All grounding stages fail | Retry with a fresh screenshot within the open-attempt limit |
| Wrong application opens | Close the new wrong window, minimize, and re-ground |
| Notepad does not open | Fresh grounding retry, maximum two additional attempts |
| Paste verification fails | Refocus and retry paste once |
| Save As does not open | Deterministic retry, then bounded popup recovery |
| Output file is not created | Deterministic retry, then bounded popup recovery |
| Notepad does not close | Direct close retry, then recovery; abort if still open |
| Unexpected popup | One failure-only LLM recovery attempt |
| LLM/API error | Log stage failure and move to the next bounded fallback |

Per-post failures may be skipped only after cleanup succeeds. A cleanup failure is fatal because it makes later window validation unreliable.

---

## 13. Verification Plan

### 13.1 Grounding unit checks

- Normalized Gemini coordinates convert correctly to pixels.
- Crop-relative boxes remap correctly to full-screen coordinates.
- ReGround uses two grounder calls on success.
- ReGround failure moves to ScreenSeekeR.
- The Planner returns tagged text references without coordinates.
- The Grounder resolves region descriptions before dynamic cropping.
- ScreenSeekeR respects reference and depth limits.
- Terminal ScreenSeekeR results are checked by the Planner.
- Candidate scoring and NMS produce stable ordering.
- Grid Sweep remaps all four quadrants correctly.
- Complete failure returns `None`.

### 13.2 Standalone manual grounding checks

Run `test_grounding.py` with:

- Notepad;
- Recycle Bin;
- Chrome or another installed shortcut.

For the required evidence, move the target icon and capture successful runs in:

- top-left;
- centre;
- bottom-right.

Confirm that each run:

- begins from Win+M;
- prints coordinates;
- saves an annotated screenshot;
- right-clicks the requested icon.

### 13.3 Task action checks

Test deterministic action functions with mocks for:

- new-window detection;
- wrong-window cleanup;
- exact-handle focus;
- paste verification and retry;
- Save As detection;
- file creation polling;
- exact-handle close and retry;
- fatal cleanup failure.

### 13.4 End-to-end checks

Run in this order:

1. `POST_LIMIT=1` — confirm one complete file and clean Notepad close.
2. `POST_LIMIT=3` — confirm repeated fresh grounding and no state leakage.
3. `POST_LIMIT=10` — confirm the required complete task.

For every output file, verify:

- filename is `post_<id>.txt`;
- directory is `Desktop/tjm-project`;
- content format is correct;
- file is non-empty;
- no Notepad window remains after the run.

---

## 14. Project Review Checklist

During the next project review, compare every file against this checklist:

- [x] Win+D has been replaced by Win+M.
- [x] Win+M is safe to call twice and is shared by both entry points.
- [x] The grounding instruction comes from normal command-line text.
- [x] `grounding.py` has no Notepad-specific behavior.
- [x] `test_grounding.py` uses the exact same grounding service as `main.py`.
- [x] `test_grounding.py` right-clicks the final coordinate.
- [x] ReGround follows full image → crop → precise re-ground.
- [x] ScreenSeekeR planning is text-only and returns no coordinates.
- [x] The same Grounder resolves Planner descriptions into dynamic crop boxes.
- [x] ScreenSeekeR is bounded to six references and configurable depth.
- [x] ScreenSeekeR coordinate remapping is correct through recursion.
- [x] ScreenSeekeR terminal grounding uses Planner result checking.
- [x] Grid Sweep is the final fallback.
- [x] ReGround's normal fast path has no validator call.
- [x] Posts come only from local embedded data.
- [x] `POST_LIMIT` is loaded and validated from `.env`.
- [x] Output directory creation happens before automation.
- [x] Every post uses a fresh screenshot and grounding result.
- [x] Failed opening causes fresh re-grounding, not reuse of old coordinates.
- [x] Opening retries are bounded to two additional attempts.
- [x] New window handles are compared against the pre-click handles.
- [x] The exact Notepad handle is used for focus and close.
- [x] Paste is verified before Save As.
- [x] Save As uses the full intended output path.
- [x] The saved file is confirmed before close.
- [x] Alt+F4 is not required for normal closing.
- [x] Win+M runs after every successfully cleaned iteration.
- [x] The next post never starts while Notepad remains open.
- [x] Popup LLM recovery runs only after deterministic failure.
- [x] Popup recovery is limited to one attempt.
- [x] All LLM calls use LangChain.
- [x] Logs clearly identify every stage and outcome.
- [x] README and design documentation match the implemented behavior.

---

## 15. Implementation Order

1. Update configuration and `.env.example`, including `POST_LIMIT`.
2. Replace Win+D with the shared Win+M preparation action.
3. Review and correct the three grounding stages.
4. Add bounded ScreenSeekeR recursion.
5. Add the shared desktop-grounding service.
6. Update `test_grounding.py` and verify generic right-click testing.
7. Rebuild opening checks around new Windows window handles.
8. Add fresh re-grounding retries for failed Notepad opening.
9. Review paste, Save As, direct close, and cleanup behavior.
10. Add failure-only bounded popup recovery.
11. Add focused unit and mocked workflow tests.
12. Run manual tests with one, three, and ten posts.
13. Update README and design documentation.
14. Perform a final full-file review against the checklist above.

This order keeps the generic grounding system independent, makes the deterministic Notepad flow stable before adding recovery behavior, and ensures optional robustness does not slow the normal successful path.
