# Design Document: Vision-Based Desktop Automation with Dynamic Icon Grounding

**Author:** [Your Name]  
**Date:** August 2026  
**Project:** TJM Labs Take-Home — Part 1

---

## 1. Objective & Assumptions

**Objective:** Build a Python system that dynamically locates any desktop icon from a natural-language description, using only raw screenshots and a vision LLM — no hardcoded coordinates, no template matching, no OS-level UI hooks.

**Assumptions:**
- Windows 10/11 at 1920×1080 resolution
- A Notepad shortcut icon exists on the desktop before running
- Default Windows icon size and DPI settings
- Icons are visible (not behind fullscreen windows)
- Internet access available for Gemini API calls

---

## 2. The Core Problem: Why This is Hard

Desktop icons occupy an average of **0.07% of a 1920×1080 screen** — roughly a 36×36 pixel target on a 2.07 million pixel canvas. Standard vision models fed a raw full-resolution screenshot fail dramatically:

- GPT-4o achieves only **0.8% accuracy** on direct coordinate prediction from full screenshots (ScreenSpot-Pro, Li et al. 2025)
- Icons lose visual detail when a model down-samples a 1080p image to fit its context window
- Small, densely-packed icons look nearly identical to each other at reduced resolution

The solution is not a better model — it is a smarter **zoom strategy**.

---

## 3. System Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                     LangGraph Orchestrator                       │
│  fetch_posts → [for each post]:                                  │
│    screenshot → ground_icon → launch → type_save → close → next  │
└────────────────────┬─────────────────────────────────────────────┘
                     │
                     ▼
         ┌────────────────────────┐
         │   locate_icon(img, T)  │  ← grounding.py
         └────────────┬───────────┘
                      │
          ┌───────────▼──────────┐
          │  Stage 1: ReGround   │  Fast path — 1 round-trip crop
          └───────────┬──────────┘
                      │ fail
          ┌───────────▼──────────┐
          │ Stage 2: ScreenSeekR │  Recursive planner-guided search
          └───────────┬──────────┘
                      │ fail
          ┌───────────▼──────────┐
          │  Stage 3: Grid Sweep │  Brute-force quadrant scan
          └──────────────────────┘
```

---

## 4. Grounding Strategy

### Stage 1: ReGround (Fast Path)

1. Send the full 1920×1080 screenshot to Gemini → rough bounding box
2. Crop a **640×640 pixel** region centred on the rough box centre
3. Re-send the cropped image → precise bounding box on the zoom
4. Remap coordinates back to global screen space
5. Validate with a second Gemini call (red-box confirmation)

**Why this works:** The icon now occupies ~20× more of the image, so the model resolves fine details that were invisible at full resolution.

**Coordinate remapping:**
```
global_x = crop_left + (relative_x / crop_width)
global_y = crop_top  + (relative_y / crop_height)
```
_(All coordinates normalised to 0–1000 in Gemini's `box_2d` format)_

### Stage 2: ScreenSeekeR (Recursive Fallback)

Triggered when Stage 1's validation fails. Based directly on the ScreenSpot-Pro paper (Li et al., 2025):

1. **Planner call:** Ask Gemini to reason about where the target icon likely lives in spatial terms (e.g., "probably in the desktop icon grid, top-left quadrant, near the Recycle Bin")
2. **Candidate scoring:** Each planner candidate region is scored using the **centrality formula** from the paper:

   ```
   score = Σ exp( -((x' - 0.5)² + (y' - 0.5)²) / (2 × 0.3²) )
   ```

   where `x'` and `y'` are vote-centre coordinates normalised inside the candidate box.

3. **NMS:** Overlapping candidates above 50% IoU are pruned
4. **Recursive crop:** Top-scored patch is cropped and the process recurses (max depth = 3)
5. **Validator** confirms each leaf result before returning

### Stage 3: Grid Sweep (Last Resort)

Divides the screen into 4 quadrants and queries the Grounder on each. First validated match is returned.

---

## 5. Model Selection Rationale

| Role | Model | Reason |
|---|---|---|
| **Planner + Grounder** | `gemini-2.5-flash-lite` | Native `box_2d` output training, free-tier access, fast inference |
| **Validator** | `gemini-2.0-flash-lite` | Cheaper model sufficient for binary classification; splits token rate limits across 2 free-tier quotas |

**Why not local OS-Atlas-7B:**  
Hosting a 7B parameter model requires 8GB VRAM, CUDA setup, and a local inference server. For a 3-hour deliverable, the operational overhead is prohibitive. Gemini's API delivers equivalent grounding quality with a single `pip install`.

**Why not template matching (cv2.matchTemplate):**  
Template matching requires the exact icon image as a reference. The task requires finding icons we may have never seen before, from a natural-language description only. A vision LLM with `box_2d` grounding is the only approach that satisfies this constraint.

---

## 6. Robustness Strategy

| Failure Mode | Detection | Mitigation |
|---|---|---|
| Icon not found (Stage 1) | Validator returns `target_not_found` | Fallback to Stage 2 |
| Icon not found (Stage 2) | Recursion exhausts depth | Fallback to Stage 3 |
| Icon completely missing | Grid sweep fails | Skip iteration, log error, continue |
| Notepad fails to launch | `wait_for_window` times out | Retry double-click once, then skip |
| Unexpected popup | `popup_handler` detects state mismatch | Gemini describes dismiss button → grounding locates it → click |
| API rate limit | Exception on Gemini call | Exponential backoff (3 attempts) |
| Save dialog grounding fails | `locate_icon` returns None | Fall through to `Enter` keypress |
| Unicode/special chars in text | `pyautogui.write()` drops chars | Clipboard paste (`pyperclip + Ctrl+V`) handles all characters |

**Generic popup handling** is the key robustness insight: instead of hardcoding dialog button labels, we ask Gemini to describe what is blocking the screen and what to click to dismiss it. This works for any unexpected dialog without prior knowledge.

---

## 7. Trade-offs & Alternatives

| Approach | Pros | Cons |
|---|---|---|
| **This system (Gemini API)** | Simple setup, no GPU needed, generalises to any icon | API latency (~2–3s per call), rate limits, cost |
| **Local OS-Atlas-7B** | Faster inference once loaded, no API cost | 8GB VRAM required, complex setup |
| **Template matching** | Fast, deterministic, zero AI cost | Requires exact icon image, breaks with theme changes |
| **Windows UI Automation (pywinauto)** | Reliable, fast | Not visual — bypasses the grounding challenge entirely |
| **YOLO / custom CV model** | Fast, cheap at inference | Requires labelled training data per icon type |

---

## 8. Future Work

- **Multi-icon disambiguation:** If multiple matching icons are on screen, return all and let the user select
- **Icon size variance:** Test against small/medium/large Windows icon settings
- **Theme variance:** Light vs dark desktop backgrounds — Gemini handles this natively
- **Caching:** Cache grounding results per instruction+screenshot hash to skip redundant API calls
- **Confidence-gated retry:** If confidence < 0.7, automatically trigger a second independent grounding attempt
