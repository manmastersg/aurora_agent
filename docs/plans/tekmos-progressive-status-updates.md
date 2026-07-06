# Plan: Progressive UX Status Updates for TekMOS PDF Analysis

## Goal

Give the user **real-time visibility** into every stage of the PDF upload → analysis pipeline:

1. 📎 **Upload confirmation** — show filename + size so user knows the file arrived
2. 🖼️ **Processing milestones** — live-updating status as pages are rasterized, OCR'd, and analyzed
3. ✅ **Completion summary** — total time, pages scanned, and what was found

Eliminate the "is it stuck or is it working?" uncertainty entirely.

## Current Behavior

- User uploads a PDF via the message box attachment
- One status message appears: **"⏳ Analyzing PDF… running TekMOS OCR (pages 1–6)"**
- No upload confirmation is shown — user doesn't know if the file arrived
- The message is frozen for the entire 1–3 minute PaddleOCR run
- Final result appears once processing completes

## Root Cause

1. **No upload phase message** — `save_pdf_element()` runs silently; the first visible message is the analysis status
2. **`run_tekmos_analyzer()` uses `subprocess.run(..., capture_output=True)`**, which buffers all stdout and returns it only after the child process exits. No intermediate progress is visible to Chainlit.

The script **already prints** meaningful milestone lines, but they are currently swallowed by the buffered subprocess call.

## Existing Milestones in `tekmos_analyzer.py` Stdout

```
[+] PDF has X page(s)
[!] PDF exceeds --max-pages (X). Defaulting to pages 1-X.
[+] Rasterizing pages X-X from ...
[+] Generated X page image(s)
[+] Running PaddleOCR on ...
[+] OCR complete
[+] TekMOS chart page: ...
[+] Legend colors: ...
=== TekMOS Score Chart ===
=== TekMOS Distortion Map Analysis ===
```

## Proposed Solution (Phase 1): Upload Confirmation

Before any processing begins, send a **confirmation message** showing the filename and file size so the user knows the upload succeeded. This runs between `save_pdf_element()` and `run_tekmos_analyzer()`.

**File helper:**

```python
def format_file_size(size_bytes: int) -> str:
    if size_bytes > 1024 * 1024:
        return f"{size_bytes / 1024 / 1024:.1f} MB"
    return f"{size_bytes / 1024:.1f} KB"
```

**In `_handle_single_pdf()`**, after saving the PDF and before the status message:

```python
file_size = os.path.getsize(tmp_path)
await cl.Message(
    content=f"📎 **{filename}** ({format_file_size(file_size)}) — upload complete. Starting analysis...",
    author="TekMOS Analyzer",
).send()
```

**In `_handle_dual_pdf()`**, after both files are saved:

```python
sizes = ", ".join(
    f"**{n}** ({format_file_size(os.path.getsize(p))})"
    for n, p in zip(names, tmp_paths)
)
await cl.Message(
    content=f"📎 Received 2 files: {sizes} — uploads complete. Starting comparison...",
    author="TekMOS Analyzer",
).send()
```

## Proposed Solution (Phase 2): Streaming Progress

Refactor the analyzer invocation to **stream stdout line-by-line** using `asyncio.create_subprocess_exec()`, then map each milestone to a friendly status message updated in-place via `cl.Message.update()`.

## In-Place Status Updates

`cl.Message` provides an `async def update(self)` method. Updating the content of an already-sent message:

```python
status.content = "new text"
await status.update()
```

This avoids removing and re-sending messages.

## Proposed Progressive Flow

| Script stdout (milestone)                | Chat status message                      |
| ---------------------------------------- | ---------------------------------------- |
| `[+] PDF has X page(s)`                  | 📄 Loaded PDF (X pages)                  |
| `[!] PDF exceeds --max-pages`            | ⚠️ Large PDF — limiting to first 6 pages |
| `[+] Rasterizing pages X-X`              | 🖼️ Converting pages to images…           |
| `[+] Generated X page image(s)`          | 📸 Images ready                          |
| `[+] Running PaddleOCR on ...`           | 🔍 Running OCR (1–3 min, please wait)…   |
| _(no output for 30 s)_                   | ⏳ Still processing OCR…                 |
| `[+] OCR complete`                       | ✅ OCR done, analyzing charts…           |
| `[+] TekMOS chart page: ...`             | 📊 TekMOS chart located                  |
| `=== TekMOS Score Chart ===`             | 📈 Reading TekMOS score chart…           |
| `[+] Legend colors: ...`                 | 🎨 Distortion palette loaded             |
| `[+] Cropping chart data region…`        | ✂️ Cropping chart data region…           |
| `[+] Classifying distortion pixels…`     | 📊 Classifying distortion pixels…        |
| `[+] Distortion analysis complete`       | ✅ Distortion analysis complete          |
| `=== TekMOS Distortion Map Analysis ===` | 📊 Distortion map results ready          |
| default `[+] ...`                        | ⚙️ Processing…                           |

## Implementation Sketch

### New helper: `run_tekmos_analyzer_with_progress()`

```python
async def run_tekmos_analyzer_with_progress(pdf_path: str, status: cl.Message) -> str:
    script = Path(__file__).parent / "tekmos_analyzer.py"
    cmd = ["python3", str(script), str(pdf_path), "--max-pages", "6"]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stdout_lines = []
    last_update = time.monotonic()

    async for raw_line in proc.stdout:
        line = raw_line.decode().rstrip()
        stdout_lines.append(line)

        if "PDF has " in line and "page(s)" in line:
            status.content = f"📄 {line}"
        elif "[!] PDF exceeds" in line:
            status.content = "⚠️ Large PDF — limiting to first 6 pages"
        elif "Rasterizing pages" in line:
            status.content = "🖼️ Converting pages to images…"
        elif "Generated " in line and "page image(s)" in line:
            status.content = "📸 Images ready"
        elif "Running PaddleOCR" in line:
            status.content = "🔍 Running OCR (1–3 min, please wait)…"
        elif "OCR complete" in line:
            status.content = "✅ OCR done, analyzing charts…"
        elif "TekMOS chart page" in line:
            status.content = "📊 TekMOS chart located"
        elif "Legend colors" in line:
            status.content = "🎨 Distortion palette loaded"
        elif "=== TekMOS Score Chart ===" in line:
            status.content = "📈 Reading TekMOS score chart…"
        elif "=== TekMOS Distortion Map Analysis ===" in line:
            status.content = "📊 Classifying distortion pixels…"
        elif line.startswith("[+]"):
            status.content = f"⚙️ {line[4:].strip()}"
        else:
            continue

        now = time.monotonic()
        if "Running PaddleOCR" in status.content and (now - last_update) > 30:
            status.content = "⏳ Still processing OCR…"
        last_update = now

        await status.update()

    await proc.wait()
    full_output = "\n".join(stdout_lines)

    if proc.returncode != 0:
        stderr = (await proc.stderr.read()).decode()
        raise RuntimeError(f"PaddleOCR failed:\n{stderr[-2000:]}")

    return full_output
```

### Handler changes

Replace the existing static status + `run_tekmos_analyzer()` block with:

```python
status = cl.Message(content="⏳ Starting analysis…", author="TekMOS Analyzer")
await status.send()

try:
    stdout = await run_tekmos_analyzer_with_progress(tmp.name, status)
    await status.remove()

    llm_config = load_llm_config()
    client = AsyncOpenAI(
        base_url=llm_config["base_url"], api_key=llm_config["api_key"]
    )
    model_name = llm_config["model"]

    llm_response = await client.chat.completions.create(
        model=model_name,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a video quality analyst. "
                    "Explain TekMOS results in plain, human-friendly language. "
                    "Do not use functions or tool calls."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Here are the TekMOS analysis results from an Aurora video report:\n\n"
                    f"{stdout}\n\n"
                    "Please analyze these results and explain:\n"
                    "1. What the TekMOS score tells us about the video quality.\n"
                    "2. What each distortion type means in plain language.\n"
                    "3. The overall severity and likely causes.\n"
                    "4. Any practical recommendations.\n\n"
                    "Keep it concise and easy to understand."
                ),
            },
        ],
        stream=False,
    )

    llm_text = llm_response.choices[0].message.content or stdout
    await cl.Message(content=llm_text, author="TekMOS Analyzer").send()
except Exception as e:
    await status.remove()
    await cl.Message(
        content=f"❌ TekMOS analysis failed: {e}",
        author="TekMOS Analyzer",
    ).send()
```

## Implementation Order

### Phase 1 — Upload Confirmation (priority)

| Step | File           | What                                                                        |
| ---- | -------------- | --------------------------------------------------------------------------- |
| 1    | `auth_test.py` | Add `format_file_size()` helper                                             |
| 2    | `auth_test.py` | Add upload-confirmation message in `_handle_single_pdf()`                   |
| 3    | `auth_test.py` | Add upload-confirmation message in `_handle_dual_pdf()`                     |
| 4    | —              | Commit: `feat(ux): show upload confirmation with file size before analysis` |

**Verification:** Upload a PDF → first message shows `📎 report.pdf (2.4 MB) — upload complete. Starting analysis...`, then the existing analysis flow continues as before.

### Phase 2 — Streaming Progress (next)

| Step | File           | What                                                                         |
| ---- | -------------- | ---------------------------------------------------------------------------- |
| 5    | `auth_test.py` | Replace `run_tekmos_analyzer()` with `run_tekmos_analyzer_with_progress()`   | ✅ |
| 6    | `auth_test.py` | Replace static status message with the progressive implementation            | ✅ |
| 7    | —              | Commit: `feat(ux): stream TekMOS analysis milestones as live status updates` | ✅ |

### Phase 3 — Completion Summary (optional, after both phases)

| Step | File           | What                                                                                         |
| ---- | -------------- | -------------------------------------------------------------------------------------------- |
| 8    | `auth_test.py` | After LLM response, send a summary message: `✅ Finished in 38s • 32 pages • scanned page 3` |

## Files Touched

- **`auth_test.py`** — all changes (both phases)
- **`tekmos_analyzer.py`** — no changes required

## Risks and Notes

1. **Stdout buffering in PaddleOCR** — If PaddleOCR buffers heavily, milestone lines may arrive in bursts rather than one-by-one. Worst case: status updates at start and end only. Still better than a single frozen message.
2. **`cl.Message.update()` API** — Confirmed in `chainlit/message.py`: it serializes the current object state. Setting `status.content` then calling `await status.update()` should refresh the message in-place.
3. **Upload confirmation is lightweight** — Phase 1 adds zero latency (<1 ms for `os.path.getsize`), so there's no downside to implementing it immediately.
4. **Stderr handling** — PaddleOCR warnings are captured and surfaced only on failure (unchanged behavior).
5. **File size is server-side** — Chainlit uploads complete before `on_message` fires, so `os.path.getsize(tmp_path)` reflects the full downloaded file. This is the definitive answer to "is the upload done?"

## Future Consideration

Once both phases are implemented, the UX flow becomes:

```
📎 report.pdf (2.4 MB) — upload complete        ← Phase 1
📄 Loaded PDF (32 pages)                         ← Phase 2
🖼️ Converting pages to images...                 ← Phase 2
🔍 Running OCR (1-3 min, please wait)...         ← Phase 2
✅ OCR done, analyzing charts...                 ← Phase 2
📊 TekMOS chart located on page 3                ← Phase 2
🧠 LLM analysis... (via existing flow)
📊 TekMOS Distortion Map Analysis                ← existing
✅ Finished in 38s • 32 pages • 1 analyzed       ← Phase 3
```
