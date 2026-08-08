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
| `GROUNDER_MODEL` | Description-to-bounding-box grounding | `gemini-3.1-flash-lite` |
| `POST_LIMIT` | Number of local posts to create | `10` |
| `CROP_SIZE` | Fixed ReGround crop size in pixels | `640` |
| `DILATION_PX` | Padding around ScreenSeekeR region crops | `20` |
| `SCREEN_SEEKER_MAX_DEPTH` | Maximum recursive ScreenSeekeR depth | `2` |
| `NMS_IOU_THRESHOLD` | Overlap threshold for candidate filtering | `0.5` |
| `TYPE_METHOD` | Text input method: `clipboard` or `keystrokes` | `clipboard` |
| `ACTION_PAUSE` | Pause between PyAutoGUI actions | `0.3` |
| `WINDOW_TIMEOUT` | Maximum window wait time in seconds | `10` |
| `ENABLE_LLM_POPUP_RECOVERY` | Enable one failure-only popup recovery attempt | `true` |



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

> _Giving the agent a simple instruction , Notepad_

**CLI tracking output**

```text
19:23:50 | INFO    | [TEST] Grounding-only run | target=<Notepad>
19:23:50 | INFO    | [DESKTOP] Minimizing all windows with Win+M
19:23:51 | INFO    | [DESKTOP] Win+M complete (2 presses)
19:23:51 | INFO    | [DESKTOP] Screenshot captured: 1920x1080
19:23:51 | INFO    | [GROUND] Target: <Notepad>
19:23:51 | INFO    | [GROUND] Stage 1/3 ReGround started
19:23:51 | INFO    | [LLM] Stage 1 Grounder (rough) started | model=gemini-3.1-flash-lite | image=1920x1080
19:23:51 | INFO    | AFC is enabled with max remote calls: 10.
19:23:54 | INFO    | [LLM] Stage 1 Grounder (rough) finished in 2.6s
19:23:54 | INFO    | [GROUND] Stage 1 rough box={'x1': 134, 'y1': 146, 'x2': 201, 'y2': 231}
19:23:54 | INFO    | [LLM] Stage 1 Grounder (crop) started | model=gemini-3.1-flash-lite | image=640x640
19:23:54 | INFO    | AFC is enabled with max remote calls: 10.
19:23:55 | INFO    | [LLM] Stage 1 Grounder (crop) finished in 1.2s
19:23:55 | INFO    | [GROUND] Stage 1 precise box={'x1': 133, 'y1': 149, 'x2': 202, 'y2': 231}
19:23:55 | INFO    | [GROUND] Stage 1 succeeded at (167, 190) in 3.7s
19:23:55 | INFO    | [GROUND] Evidence saved: D:\Interview Tasks\TJM Labs\desktop-icon-grounding\evidence\test_20260808_192350.png
19:23:55 | INFO    | [TEST] Found at (167, 190) | stage=reground | depth=0 | box={'x1': 133, 'y1': 149, 'x2': 202, 'y2': 231} | duration=5.1s
19:23:55 | INFO    | [TEST] Clicking detected location
```

<video src="./Test%20Videos/Notepad.mp4" controls width="900"></video>

[Open the Notepad recording](<Test Videos/Notepad.mp4>)

### 2. Snake with apple icon

**Description**

> _We can ask the agent about an icon by describing it not telling its name directly_

**CLI tracking output**

```text
19:28:25 | INFO    | [TEST] Grounding-only run | target=snake with apple icon
19:28:25 | INFO    | [DESKTOP] Minimizing all windows with Win+M
19:28:26 | INFO    | [DESKTOP] Win+M complete (2 presses)
19:28:26 | INFO    | [DESKTOP] Screenshot captured: 1920x1080
19:28:26 | INFO    | [GROUND] Target: snake with apple icon
19:28:26 | INFO    | [GROUND] Stage 1/3 ReGround started
19:28:26 | INFO    | [LLM] Stage 1 Grounder (rough) started | model=gemini-3.1-flash-lite | image=1920x1080
19:28:27 | INFO    | AFC is enabled with max remote calls: 10.
19:28:29 | INFO    | [LLM] Stage 1 Grounder (rough) finished in 2.4s
19:28:29 | INFO    | [GROUND] Stage 1 rough box={'x1': 128, 'y1': 7, 'x2': 205, 'y2': 98}
19:28:29 | INFO    | [LLM] Stage 1 Grounder (crop) started | model=gemini-3.1-flash-lite | image=640x640
19:28:29 | INFO    | AFC is enabled with max remote calls: 10.
19:28:30 | INFO    | [LLM] Stage 1 Grounder (crop) finished in 0.9s
19:28:30 | INFO    | [GROUND] Stage 1 precise box={'x1': 136, 'y1': 7, 'x2': 193, 'y2': 67}
19:28:30 | INFO    | [GROUND] Stage 1 succeeded at (164, 37) in 3.3s
19:28:30 | INFO    | [GROUND] Evidence saved: D:\Interview Tasks\TJM Labs\desktop-icon-grounding\evidence\test_20260808_192825.png
19:28:30 | INFO    | [TEST] Found at (164, 37) | stage=reground | depth=0 | box={'x1': 136, 'y1': 7, 'x2': 193, 'y2': 67} | duration=4.7s
19:28:30 | INFO    | [TEST] Clicking detected location
```

<video src="./Test%20Videos/Snake%20with%20apple%20icon.mp4" controls width="900"></video>

[Open the Snake recording](<Test Videos/Snake with apple icon.mp4>)

### 3. Wi-Fi icon

**Description**

> _Not just asking the agent about a desktop icon , we can ask it about any icon in the screen of the pc_

**CLI tracking output**

```text
19:30:26 | INFO    | [TEST] Grounding-only run | target=wifi icon
19:30:26 | INFO    | [DESKTOP] Minimizing all windows with Win+M
19:30:27 | INFO    | [DESKTOP] Win+M complete (2 presses)
19:30:27 | INFO    | [DESKTOP] Screenshot captured: 1920x1080
19:30:27 | INFO    | [GROUND] Target: wifi icon
19:30:27 | INFO    | [GROUND] Stage 1/3 ReGround started
19:30:27 | INFO    | [LLM] Stage 1 Grounder (rough) started | model=gemini-3.1-flash-lite | image=1920x1080
19:30:27 | INFO    | AFC is enabled with max remote calls: 10.
19:30:29 | INFO    | [LLM] Stage 1 Grounder (rough) finished in 2.0s
19:30:29 | INFO    | [GROUND] Stage 1 rough box={'x1': 1624, 'y1': 1032, 'x2': 1655, 'y2': 1054}
19:30:29 | INFO    | [LLM] Stage 1 Grounder (crop) started | model=gemini-3.1-flash-lite | image=640x640
19:30:29 | INFO    | AFC is enabled with max remote calls: 10.
19:30:30 | INFO    | [LLM] Stage 1 Grounder (crop) finished in 1.3s
19:30:30 | INFO    | [GROUND] Stage 1 precise box={'x1': 1624, 'y1': 1030, 'x2': 1651, 'y2': 1054}
19:30:30 | INFO    | [GROUND] Stage 1 succeeded at (1637, 1042) in 3.3s
19:30:31 | INFO    | [GROUND] Evidence saved: D:\Interview Tasks\TJM Labs\desktop-icon-grounding\evidence\test_20260808_193026.png
19:30:31 | INFO    | [TEST] Found at (1637, 1042) | stage=reground | depth=0 | box={'x1': 1624, 'y1': 1030, 'x2': 1651, 'y2': 1054} | duration=4.6s
19:30:31 | INFO    | [TEST] Clicking detected location
```

<video src="./Test%20Videos/WIFI%20Icon.mp4" controls width="900"></video>

[Open the Wi-Fi recording](<Test Videos/WIFI Icon.mp4>)

### 4. Multiple Excel files

**Description**

> _Asking the agent about a file that has the same icon like others , makes it fallback to stage 2 and planning which icon is the correct one_

**CLI tracking output**

```text
The tracking of this Test will be found in the file Tracking Log\multiple-excel-files.md
```

<video src="./Test%20Videos/Multiple%20Excel%20Files.mp4" controls width="900"></video>

[Open the Excel recording](<Test Videos/Multiple Excel Files.mp4>)

### 5. Full Notepad task

**Description**

> _Add the test description here._

**CLI tracking output**

```text
The tracking of this Test will be found in the file Tracking Log\full-notepad-task.md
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
