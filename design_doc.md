

## 1. Goal and scope

The system accepts a natural-language instruction, such as “Notepad desktop icon,” and locates the requested target on a Windows desktop. It returns a bounding box and centre point that can be used for mouse interaction. The target must be found from the current screenshot rather than from hardcoded coordinates, a stored icon image, or a fixed desktop layout.

The grounding component is intentionally generic. It should work for other visible icons, files, shortcuts, and controls even when their exact image or text is not known in advance. The take-home workflow uses this component to open Notepad repeatedly and save post content as text files.

The main design goals are:

- remain accurate when the target moves around the screen;
- handle small icons in a visually busy desktop;
- separate visual reasoning from task-specific automation;
- validate normal actions with Windows state instead of additional LLM calls;
- use bounded fallbacks so failures do not create unlimited latency;
- produce useful evidence and logs for debugging and interview review.

## 3. High-level design

The system is divided into a generic grounding layer and a Notepad-specific action layer.

```text
Natural-language instruction
            |
            v
Desktop preparation: Win+M twice
            |
            v
Fresh screenshot
            |
            v
Grounding pipeline
ReGround -> ScreenSeekeR -> Grid Sweep
            |
     box + centre point
            |
     +------+------------------+
     |                         |
Standalone test          Notepad controller
annotate and click       open, paste, save, close
                               |
                               v
                    Windows state validation
                               |
                               v
                     Evidence and run summary
```



## 4. Grounding strategy

Desktop icons occupy only a small part of a full-HD screenshot. A single model call on the full image may miss the target because the image is downscaled and contains many distractors. The grounding strategy therefore follows the ReGround and ScreenSeekeR ideas from the [ScreenSpot-Pro paper](https://arxiv.org/pdf/2504.07981), using progressively smaller visual regions when needed.

There are two visual roles:

- **Planner:** examines an image and describes likely locations using text. It may name an exact element, a broader area, or a nearby landmark. It never returns coordinates.
- **Grounder:** receives an image and a text description and returns a bounding box for whatever the description refers to. The same Grounder is used for icons and for broader regions.

Model boxes are converted into validated pixel coordinates. Empty, malformed, reversed, or out-of-bounds results are rejected rather than converted into guessed click points.

### 4.1 Stage 1: ReGround

ReGround is the normal fast path.

1. The Grounder searches the complete screenshot for the requested target.
2. A fixed-size crop is centred on the rough prediction.
3. The Grounder searches the crop for the same target again.
4. The precise crop-relative box is mapped back to the complete screenshot.

The second call gives the model a clearer view of a small icon without most desktop distractions. A successful attempt requires two LLM calls and returns immediately. If either call reports that the target is missing, the system moves to ScreenSeekeR.

### 4.2 Stage 2: ScreenSeekeR

ScreenSeekeR is the reasoning-based fallback.

The Planner first returns text references wrapped as an exact `<element>`, a broader `<area>`, or a nearby `<neighbor>`. References are ordered by usefulness and limited to a fixed maximum. The Grounder then resolves each description into a box. These boxes act as grounding votes: candidates are scored by how centrally the votes support them, and strong overlaps are removed.

The best remaining box is expanded with a small margin and becomes the next crop. Unlike ReGround, this crop is not a fixed size; it is determined by the region described by the Planner and located by the Grounder. Planner and Grounder calls alternate on progressively smaller crops until the image is small enough or the configured maximum depth is reached.

At the terminal crop, the Grounder searches for the original target itself. The predicted box is drawn in red and passed to the Planner’s result checker. The checker returns one of three outcomes:

- `is_target`: accept the box;
- `target_elsewhere`: use the clearer description to re-ground once;
- `target_not_found`: reject this search path.

All crop offsets are accumulated so the final result is mapped correctly to the original screenshot. Candidate count and recursion depth are bounded to control cost and latency.

### 4.3 Stage 3: Grid Sweep

Grid Sweep is a simple project-specific final fallback. It divides the screenshot into four quadrants and asks the Grounder to find the original target in each quadrant. The first valid result is remapped to full-screen coordinates. If all four quadrants fail, the pipeline returns no result rather than clicking an uncertain location.

## 5. Notepad automation flow

Before automation begins, the output and evidence directories are created and the configured number of local posts is validated.

For every post, the controller performs the following sequence:

1. Press `Win+M` twice and capture a fresh desktop screenshot.
2. Run the complete grounding pipeline for the Notepad shortcut.
3. Record the current top-level Windows handles.
4. Double-click the grounded centre point.
5. Confirm that a new Notepad window appeared and store its exact handle.
6. Focus that handle, paste the formatted post, and verify the editor content through a clipboard round trip.
7. Open Save As, enter the complete destination path, and confirm that the expected file exists and is not empty.
8. Close the exact Notepad handle directly and confirm that the handle disappeared.
9. Press `Win+M` twice before starting the next post.

If Notepad does not open, the controller closes any unexpected new window, prepares the desktop again, captures a new screenshot, and re-runs grounding. Coordinates are never reused between posts or retries because desktop state may have changed.

## 6. Validation and recovery

Normal task validation is deterministic and does not require an LLM:

| Operation | Validation |
|---|---|
| Grounding | Valid bounded box and centre point |
| Launch | A new window with the expected Notepad title appears |
| Focus | The foreground handle matches the stored handle |
| Paste | Copied editor content matches the expected text |
| Save | The exact destination exists and is non-empty |
| Close | The stored Notepad handle disappears |

Using exact window handles is safer than relying only on titles or keyboard focus. It prevents an old, hidden, or similarly named window from being mistaken for the application created by the current click. It also allows Notepad to be closed directly without depending on `Alt+F4` reaching the correct window.

Unexpected-popup recovery is failure-only. If a deterministic action and its normal retry fail, a vision model examines the current screen and describes the control that should dismiss or advance the blocking dialog. The shared Grounder locates that control and PyAutoGUI clicks it once. Recovery is limited to one attempt per failed action, so successful runs have no popup-check latency and failures cannot loop indefinitely.

A close failure is treated as fatal. Continuing while an old Notepad window remains open would make new-window detection unreliable for later posts.
