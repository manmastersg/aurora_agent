# Plan: Multi-PDF TekMOS Comparison

## Goal

Allow users to upload multiple Aurora-report PDFs at once and receive a comparative analysis of their TekMOS results — not just individual reports.

## Current Behavior

- User uploads PDFs via the paperclip icon
- Handler takes **only the first PDF** (`pdf_elements[0]`)
- Subsequent PDFs are silently ignored
- Each upload triggers an independent analysis + LLM explanation
- No comparison, no aggregate view

**Relevant code:**

```python
pdf_elements = [
    el for el in (message.elements or [])
    if getattr(el, "name", "").lower().endswith(".pdf")
]
if pdf_elements:
    pdf_el = pdf_elements[0]   # <-- only the first
    ...
```

## Proposed Behavior

### Supported scenarios

1. **Single PDF** — existing flow unchanged (backward compatible)
2. **Two PDFs** — side-by-side comparison analysis

### Upload validation

Before any processing:

- If **no PDFs** are attached, fall through to normal chat
- If **exactly 1 PDF** is attached, use the existing single-file flow
- If **exactly 2 PDFs** are attached, run the comparison flow
- If **more than 2 PDFs** are attached, **reject the upload** with a message:
  > "Please upload a maximum of two PDF files. You uploaded X."

**Handler logic:**

```python
pdf_elements = [
    el for el in (message.elements or [])
    if getattr(el, "name", "").lower().endswith(".pdf")
]

if not pdf_elements:
    return  # fall through to normal chat

if len(pdf_elements) > 2:
    await cl.Message(
        content=f"⚠️ Please upload a maximum of two PDF files. You uploaded {len(pdf_elements)}.",
        author="TekMOS Analyzer",
    ).send()
    return

if len(pdf_elements) == 1:
    # existing single-PDF flow (unchanged)
    ...
else:
    # new multi-PDF comparison flow
    ...
```

### User experience

```
User: Uploads PDF A + PDF B
  ↓
Bot (status): 📄 Received 2 PDFs. Analyzing file 1/2...
  ↓
Bot (status): 📄 Analyzing file 2/2...
  ↓
Bot (result):
  ### TekMOS Comparison

  #### File 1: Balls.mov.pdf
  - Average score: 3.804
  - Top issue: Blurriness (57.5%)

  #### File 2: Sample.mp4.pdf
  - Average score: 4.250
  - Top issue: Tiling artifacts (22.1%)

  #### Key differences
  - Balls.mov has 2x more blurriness than Sample.mp4
  - Sample.mp4 shows significantly less unscored frames

  **Recommendation:** Balls.mov likely needs focus adjustment or a different codec settings check.
```

## Technical Approach

### Phase 1 — Accept and validate multiple PDFs

**File:** `auth_test.py`

Change the handler to collect all PDFs, validate the count (max 2), then route accordingly:

```python
pdf_elements = [
    el for el in (message.elements or [])
    if getattr(el, "name", "").lower().endswith(".pdf")
]

if not pdf_elements:
    return  # fall through to normal chat

if len(pdf_elements) > 2:
    await cl.Message(
        content=f"⚠️ Please upload a maximum of two PDF files. You uploaded {len(pdf_elements)}.",
        author="TekMOS Analyzer",
    ).send()
    return

if len(pdf_elements) == 1:
    # existing single-PDF flow (unchanged)
    ...
else:
    # new 2-PDF comparison flow
    ...
```

### Phase 2 — Process each PDF sequentially

- Save each uploaded PDF to a temp file (same as today)
- Run `tekmos_analyzer.py` on each, collecting stdout
- Use the existing `run_tekmos_analyzer()` (or the future progressive-status variant)
- Optional: run sequentially with per-file status updates, or in parallel with `asyncio.gather()`

**Status UX for multi-file:**

- One shared status message that updates: `"📄 Analyzing file 1/2: Balls.mov.pdf"` → `"📄 Analyzing file 2/2: Sample.mp4.pdf"`

### Phase 3 — Build comparison data structure

After all OCR runs complete, assemble a structured summary per file:

```python
comparison_data = {
    "files": [
        {
            "name": "Balls.mov.pdf",
            "score_avg": 3.804,
            "score_min": 2.794,
            "score_max": 4.933,
            "distortions": {
                "Blurriness": {"pixels": 32367, "percent": 57.5},
                "Unscored frames": {"pixels": 14270, "percent": 25.4},
                ...
            },
        },
        {
            "name": "Sample.mp4.pdf",
            "score_avg": 4.250,
            ...
        },
    ]
}
```

### Phase 4 — LLM comparison prompt

Send the structured data to the LLM with a comparison-focused system prompt:

```python
system_prompt = (
    "You are a video quality analyst specializing in comparative TekMOS reports. "
    "Explain differences between multiple video quality assessments in plain language. "
    "Do not use functions or tool calls."
)

user_prompt = f"""
Compare the following TekMOS analysis results from {len(reports)} Aurora video report(s):

{formatted_reports}

Please provide:
1. A score comparison table or summary
2. Key differences in distortion profiles
3. Which video has worse quality and why
4. Practical recommendations for the worse-performing file(s)

Keep it concise and easy to understand.
"""
```

### Phase 5 — Format the response

The LLM response is sent as a single `cl.Message`. Optionally, pre-pend a lightweight structured summary (tables) generated by the backend, then let the LLM add the narrative.

## Edge Cases

|                                  | Scenario                                                           | Behavior |
| -------------------------------- | ------------------------------------------------------------------ | -------- |
| 0 PDFs                           | Fall through to normal chat                                        |
| 1 PDF                            | Single-file flow (unchanged)                                       |
| 2 PDFs                           | Side-by-side comparison                                            |
| 3+ PDFs                          | Rejected with warning: "Please upload a maximum of two PDF files." |
| One PDF fails OCR                | Continue with others; mark failed file in output                   |
| All PDFs fail                    | Show error, list failures                                          |
| Same file uploaded twice         | Deduplicate by filename or content hash, warn user                 |
| Mixed file types (PDF + non-PDF) | Filter to PDFs only; optionally warn about ignored files           |

## Files Touched

- **`/home/user/projects/acexpert/backend/auth_test.py`**
  - Refactor PDF detection to collect all PDFs
  - Add `process_multiple_pdfs()` handler
  - Build comparison data structure
  - Route to single-file or multi-file flow based on count

- **`/home/user/projects/acexpert/backend/tekmos_analyzer.py`** — no changes required

## Future Consideration

This plan is staged for future implementation. No code changes have been made.
