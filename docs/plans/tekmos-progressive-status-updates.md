# Plan: Progressive UX Status Updates for TekMOS PDF Analysis

## Goal

Replace the single static "Analyzing PDF…" status with a live, in-place-updating message that reflects the real processing stages of `tekmos_analyzer.py`.

## Current Behavior

- User uploads a PDF
- One status message appears: **"⏳ Analyzing PDF… running TekMOS OCR (pages 1–6)"**
- The message is frozen for the entire 1–3 minute PaddleOCR run
- Final result appears once processing completes

## Root Cause

`run_tekmos_analyzer()` uses `subprocess.run(..., capture_output=True)`, which buffers all stdout and returns it only after the child process exits. No intermediate progress is visible to Chainlit.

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

## Proposed Solution

Refactor the analyzer invocation to **stream stdout line-by-line** using `asyncio.create_subprocess_exec()`, then map each milestone to a friendly status message updated in-place via `cl.Message.update()`.

## In-Place Status Updates

`cl.Message` provides an `async def update(self)` method. Updating the content of an already-sent message:

```python
status.content = "new text"
await status.update()
```

This avoids removing and re-sending messages.

## Proposed Progressive Flow

| Script stdout (milestone) | Chat status message |
|---|---|
| `[+] PDF has X page(s)` | 📄 Loaded PDF (X pages) |
| `[!] PDF exceeds --max-pages` | ⚠️ Large PDF — limiting to first 6 pages |
| `[+] Rasterizing pages X-X` | 🖼️ Converting pages to images… |
| `[+] Generated X page image(s)` | 📸 Images ready |
| `[+] Running PaddleOCR on ...` | 🔍 Running OCR (1–3 min, please wait)… |
| *(no output for 30 s)* | ⏳ Still processing OCR… |
| `[+] OCR complete` | ✅ OCR done, analyzing charts… |
| `[+] TekMOS chart page: ...` | 📊 TekMOS chart located |
| `[+] Legend colors: ...` | 🎨 Distortion palette loaded |
| `=== TekMOS Score Chart ===` | 📈 Reading TekMOS score chart… |
| `=== TekMOS Distortion Map Analysis ===` | 📊 Classifying distortion pixels… |
| default `[+] ...` | ⚙️ Processing… |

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

## Files Touched

- **`auth_test.py`** — refactor `run_tekmos_analyzer()` → `run_tekmos_analyzer_with_progress()`, update PDF upload handler
- **`tekmos_analyzer.py`** — no changes required

## Risks and Notes

1. **Stdout buffering in PaddleOCR** — If PaddleOCR buffers heavily, milestone lines may arrive in bursts rather than one-by-one. Worst case: status updates at start and end only. Still better than a single frozen message.
2. **`cl.Message.update()` API** — Confirmed in `chainlit/message.py`: it serializes the current object state. Setting `status.content` then calling `await status.update()` should refresh the message in-place.
3. **Stderr handling** — PaddleOCR warnings are captured and surfaced only on failure (unchanged behavior).

## Future Consideration

This plan is staged for future implementation. No code changes have been made.
