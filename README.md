# Desktop Icon Grounding

A Windows desktop automation project that finds a requested icon from a natural-language instruction and returns its screen coordinates.

The grounding component is generic: it can search for desktop shortcuts, files, folders, and visible system controls. The complete take-home workflow uses the detected Notepad shortcut to create text files from local post data.

The grounding flow is based on ReGround and ScreenSeekeR from the [ScreenSpot-Pro paper](https://arxiv.org/abs/2504.07981).

## Grounding flow

The same grounding flow is shared by the standalone test and the full Notepad task:

```text
Natural-language target instruction
                 |
                 v
     Win+M twice + fresh screenshot
                 |
                 v
        Stage 1: ReGround
          /             \
      found             failed
        |                  |
        |                  v
        |       Stage 2: ScreenSeekeR
        |          /             \
        |      found             failed
        |        |                  |
        |        |                  v
        |        |        Stage 3: Grid Sweep
        |        |          /             \
        |        |      found          not found
        |        |        |                |
        +--------+--------+                v
                 |                  Return no result
                 v
      Full-screen box and centre point
                 |
        +--------+------------------+
        |                           |
 Standalone test             Full Notepad task
 annotate + click       open, write, save, close
```

### Stage 1: ReGround

The fast path uses the Grounder on the full screenshot, makes a fixed-size crop around the rough result, and grounds the target again for a precise full-screen point.

### Stage 2: ScreenSeekeR

The Planner describes likely `<element>`, `<area>`, and `<neighbor>` references using text only. The Grounder converts those descriptions into dynamic crops until it can ground and validate the final target. Search depth and references are bounded to control latency.

### Stage 3: Grid Sweep

The final fallback divides the screenshot into four quadrants and asks the Grounder to search each one. It returns the first valid full-screen match or no result.

## Configuration

| Variable | Purpose | Default |
|---|---|---:|
| `GEMINI_API_KEY` | Gemini API authentication | Required |
| `PLANNER_MODEL` | Text-only planning and ScreenSeekeR result checking | `gemini-3.5-flash-lite` |
| `GROUNDER_MODEL` | Description-to-bounding-box grounding | `gemini-3.5-flash-lite` |
| `POST_LIMIT` | Number of local posts to create | `10` |
| `CROP_SIZE` | Fixed ReGround crop size in pixels | `640` |
| `DILATION_PX` | Padding around ScreenSeekeR region crops | `20` |
| `SCREEN_SEEKER_MAX_DEPTH` | Maximum recursive ScreenSeekeR depth | `2` |
| `NMS_IOU_THRESHOLD` | Overlap threshold for candidate filtering | `0.5` |
| `TYPE_METHOD` | Text input method: `clipboard` or `keystrokes` | `clipboard` |
| `ACTION_PAUSE` | Pause between PyAutoGUI actions | `0.1` |
| `WINDOW_TIMEOUT` | Maximum window wait time in seconds | `10` |
| `ENABLE_LLM_POPUP_RECOVERY` | Enable one failure-only popup recovery attempt | `true` |
| `EVIDENCE_DIR` | Generated grounding screenshots | `evidence` |
| `LOGS_DIR` | JSON run summaries | `logs` |

The full task always writes files to:

```text
%USERPROFILE%\Desktop\tjm-project\post_<id>.txt
```

For a quick test, use `POST_LIMIT=1`. Use `POST_LIMIT=10` for the complete requested run.

## Usage

### Standalone grounding test

```powershell
uv run python test_grounding.py "Notepad desktop icon"
uv run python test_grounding.py "Wi-Fi icon in the Windows taskbar"
uv run python test_grounding.py "Excel file named Lightning_ai.xlsx"
```

The standalone test:

- minimizes all windows;
- captures a fresh screenshot;
- runs the same three grounding stages as the full workflow;
- prints the successful stage, box, coordinates, depth, and duration;
- saves the Planner response under `evidence/` if Stage 2 runs, without printing its content;
- saves an annotated image under `evidence/`;
- clicks the detected location and stops.

It does not load posts, open Notepad intentionally, or create text files.

### Full Notepad task

```powershell
uv run python main.py "Notepad desktop icon shortcut"
```

The instruction should identify the Notepad shortcut because all actions after grounding expect a Notepad window.

## Test recordings

Each recording below has a reserved place for the final description and CLI tracking output.

### 1. Notepad icon

**Description**

> _Add the test description here._

**CLI tracking output**

```text
Paste the CLI tracking output here.
```

<video src="./Test%20Videos/Notepad.mp4" controls width="900"></video>

[Open the Notepad recording](<Test Videos/Notepad.mp4>)

### 2. Wi-Fi icon

**Description**

> _Add the test description here._

**CLI tracking output**

```text
Paste the CLI tracking output here.
```

<video src="./Test%20Videos/WIFI%20Icon.mp4" controls width="900"></video>

[Open the Wi-Fi recording](<Test Videos/WIFI Icon.mp4>)

### 3. Snake with apple icon

**Description**

> _Add the test description here._

**CLI tracking output**

```text
Paste the CLI tracking output here.
```

<video src="./Test%20Videos/Snake%20with%20apple%20icon.mp4" controls width="900"></video>

[Open the Snake recording](<Test Videos/Snake with apple icon.mp4>)

### 4. Multiple Excel files

**Description**

> _Add the test description here._

**CLI tracking output**

```text
Paste the CLI tracking output here.
```

<video src="./Test%20Videos/Multiple%20Excel%20Files.mp4" controls width="900"></video>

[Open the Excel recording](<Test Videos/Multiple Excel Files.mp4>)

### 5. Full Notepad task

**Description**

> _Add the test description here._

**CLI tracking output**

```text
Paste the CLI tracking output here.
```

<video src="./Test%20Videos/Full%20Notepad%20Task.mp4" controls width="900"></video>

[Open the full-task recording](<Test Videos/Full Notepad Task.mp4>)

## Annotated grounding results

These screenshots show the final bounding box and target label produced by the grounding test.

<table>
  <tr>
    <td align="center"><strong>Notepad</strong><br><img src="./Annotated%20Screens/notepad.png" alt="Annotated Notepad detection" width="440"></td>
    <td align="center"><strong>Wi-Fi system-tray icon</strong><br><img src="./Annotated%20Screens/Wifi.png" alt="Annotated Wi-Fi detection" width="440"></td>
  </tr>
  <tr>
    <td align="center"><strong>Snake with apple icon</strong><br><img src="./Annotated%20Screens/Snake.png" alt="Annotated Snake icon detection" width="440"></td>
    <td align="center"><strong>Excel file among similar files</strong><br><img src="./Annotated%20Screens/Excel.png" alt="Annotated Excel file detection" width="440"></td>
  </tr>
</table>

## Tracking and generated output

Terminal messages use short stage labels:

| Label | Meaning |
|---|---|
| `[SETUP]` | Directories, configuration, and post count |
| `[POST]` | Current post and progress |
| `[DESKTOP]` | Win+M and screenshot capture |
| `[GROUND]` | ReGround, ScreenSeekeR, Grid Sweep, and coordinates |
| `[LLM]` | Model role and call duration |
| `[APP]` | Window opening, focus, and closing |
| `[EDIT]` | Paste and verification |
| `[SAVE]` | Save As path and file confirmation |
| `[RECOVERY]` | Failure-only unexpected-popup recovery |
| `[RUN]` | Final result and summary path |

Generated files:

- `evidence/*.png`: annotated grounding results for test and workflow attempts.
- `logs/run_<timestamp>.json`: completed IDs, skipped IDs, errors, and duration.
- `Desktop/tjm-project/post_<id>.txt`: final post files.

## Automated tests

```powershell
uv run python -m unittest discover -s tests -v
```

The tests mock LLM and desktop operations. They verify coordinate conversion, crop remapping, grounding-stage behavior, bounded Planner references, Win+M preparation, Notepad window handling, paste retry, Save As, direct close, and run summaries without controlling the real desktop.

## Project structure

```text
desktop-icon-grounding/
|-- Annotated Screens/         # Selected final annotated screenshots
|-- Test Videos/               # Manual test recordings
|-- src/
|   |-- actions.py             # PyAutoGUI and clipboard actions
|   |-- annotate.py            # Bounding-box evidence images
|   |-- app_state.py           # Exact Windows window-handle checks
|   |-- capture.py             # Screenshot capture
|   |-- config.py              # dotenv configuration
|   |-- data_source.py         # Embedded local posts
|   |-- desktop_grounding.py   # Shared desktop preparation and grounding
|   |-- grounding.py           # ReGround, ScreenSeekeR, and Grid Sweep
|   |-- llm.py                 # LangChain Gemini models and image calls
|   |-- orchestrator.py        # Sequential Notepad workflow
|   |-- popup_recovery.py      # Bounded failure-only recovery
|   `-- schemas.py             # Shared validated data models
|-- tests/                     # Mocked unit and workflow tests
|-- test_grounding.py          # Standalone generic grounding test
|-- main.py                    # Full Notepad task
|-- implementation_plan.md     # Agreed implementation plan
|-- design_doc.md              # Design notes
|-- .env.example               # Configuration template
`-- pyproject.toml             # Dependencies and Python version
```

## Safety

PyAutoGUI fail-safe mode is enabled. Move the mouse to the top-left corner of the screen to abort an active automation run.
