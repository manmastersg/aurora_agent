# Implementation Tasks: Integrate `tekmos_analyzer.py` into Aurora Chainlit

## 1. Overview

Integrate the standalone `tekmos_analyzer.py` script into the Aurora Chainlit backend (`/home/user/projects/acexpert/backend/auth_test.py`) so users can upload an Aurora-report PDF and receive a structured TekMOS analysis (score chart metrics + distortion-map breakdown) directly in the chat.

**Target repo:** `/home/user/projects/acexpert/`

## 2. Prerequisites & Constraints

| Item                  | Detail                                                                                                    |
| --------------------- | --------------------------------------------------------------------------------------------------------- |
| **PaddleOCR binary**  | `/home/user/PaddleOCR-CPU-v1.4.0/PaddleOCR-CPU-v1.4.0-Linux/paddleocr.bin` (CPU-only, invoked externally) |
| **Python deps**       | `pillow`, `numpy`, `pypdf` — install in backend venv if missing                                           |
| **pdftoppm**          | Required by `rasterize_pages()`; verify `poppler-utils` is installed                                      |
| **Script location**   | `/home/user/tekmos_analyzer.py` (standalone; copy into `backend/` during Phase 2)                         |
| **Long-running work** | OCR + pixel classification takes 1–3 min on CPU; must run asynchronously with progress updates            |
| **Concurrency**       | Serialize OCR runs per session to avoid overlapping subprocesses                                          |
| **Temp files**        | OCR output is large (PNG + JSON per page); clean up after each run                                        |

## 3. Architecture Decisions

- **Keep `tekmos_analyzer.py` standalone** for Phase 1. Call it via `subprocess.run()` rather than importing its functions, to avoid PYTHONPATH/venv conflicts and preserve the existing CLI interface.
- **Two-step flow**: Upload → Background processing (with progress) → Results message.
- **Progress UX**: Use `cl.Message` with periodic content updates to show status.
- **Error UX**: Catch `subprocess.CalledProcessError` and present a user-friendly message; include the last 20 lines of stderr.

## 4. Implementation Tasks

### Phase 1 — Minimal viable integration

- [ ] **Verify dependencies in backend venv**
  - Command: `cd /home/user/projects/acexpert/backend && uv run python -c "import numpy, PIL, pypdf; print('OK')"`
  - If missing: `cd /home/user/projects/acexpert/backend && uv add numpy pillow pypdf`

- [ ] **Copy script into backend**
  - Command: `cp /home/user/tekmos_analyzer.py /home/user/projects/acexpert/backend/tekmos_analyzer.py`

- [ ] **Add PDF upload handler to `auth_test.py`**
  - Detect PDF uploads via `message.elements` in the `@cl.on_message` handler.
  - Accept only `.pdf` files; reject other formats with a clear message.

- [ ] **Add async PDF processing flow**
  - Save uploaded file to a temp path.
  - Run `tekmos_analyzer.py --max-pages 6` via `asyncio.get_event_loop().run_in_executor()` or a background thread.
  - Capture `stdout` and `stderr`.

- [ ] **Implement progress updates**
  - Send an initial "Analyzing PDF…" message, then update it in-place (remove + resend) with status steps:
    1. OCR running…
    2. Classifying distortion map…
    3. Formatting results…

- [ ] **Parse & format results**
  - Parse stdout for the `=== TekMOS Score Chart ===` and `=== TekMOS Distortion Map Analysis ===` sections.
  - Format as a Chainlit message with:
    - Score metrics (Average, Minimum, Maximum)
    - Distortion breakdown table
    - A short plain-language summary block

- [ ] **Add file cleanup**
  - Delete temp PDF and status messages after processing completes or fails.

- [ ] **Test with Balls.mov PDF**
  - Upload the known test PDF and verify output matches the direct CLI run.

### Phase 2 — Polish & robustness

- [ ] **Move script into a services package**
  - Move `backend/tekmos_analyzer.py` → `backend/services/tekmos_analyzer/`
  - Update imports/calls accordingly.

- [ ] **Add config option**
  - Add `tekmos_max_pages` to `.chainlit/config.toml` or an env var instead of hardcoding `--max-pages 6`.

- [ ] **Handle multi-page fallback**
  - If TekMOS page isn't found in the first N pages, warn the user and suggest specifying `--start-page` and `--end-page`.

- [ ] **Add output caching (optional)**
  - Cache result by PDF hash so re-uploading the same file skips OCR.

- [ ] **Add unit test**
  - Mock `subprocess.run()` to feed canned OCR JSON/stdout and assert the formatted Chainlit message content.

- [ ] **Frontend polish (backend-only)**
  - No custom frontend components. Use Chainlit primitives only: `cl.Message`, `cl.Text`, `cl.Action`.
  - Optionally add a sidebar `cl.Action` button (`value="tekmos"`) to prompt users to upload a PDF.

## 5. UI / UX Flow

```
User: Uploads Aurora PDF
  ↓
Bot (status): ⏳ Analyzing PDF… running TekMOS OCR (pages 1–6)
  ↓
Bot (result):
  ### TekMOS Score
  - Average: 3.804
  - Minimum: 2.794
  - Maximum: 4.933

  ### Distortion Map
  | Category | Pixels | % |
  | Blurriness | 32367 | 57.5% |
  | Unscored frames | 14270 | 25.4% |
  | Tiling artifacts | 9337 | 16.6% |
  | Noise | 290 | 0.5% |

  **Summary:** Mostly blurry. 57.5% of frames show blurriness. 25.4% were unscored.
```

## 6. Open Questions (Resolved)

1. **Should the OCR output (cropped chart PNG + sidecar JSON) be attached to the chat as downloadable files?**
   - **No.** Do not attach intermediate OCR artifacts. Only the final formatted analysis text is sent to the user.

2. **Should multi-page PDFs auto-detect the TekMOS page range, or always default to 1–6?**
   - **Always default to pages 1–6.** No auto-detection of the TekMOS page range beyond the hard `--max-pages 6` cap.

3. **Is there a frontend team owning the upload widget, or should the backend implement it via Chainlit primitives only?**
   - **No frontend team.** The backend must implement the upload flow entirely via Chainlit primitives (file-element detection in `@cl.on_message`), with no custom frontend components.
