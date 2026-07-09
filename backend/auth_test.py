import asyncio
import json
import os
import re
import subprocess
import tempfile
import time
import traceback
from pathlib import Path

from openai import AsyncOpenAI

import chainlit as cl


def format_file_size(size_bytes: int) -> str:
    """Format a file size in bytes into a human-readable string."""
    if size_bytes > 1024 * 1024:
        return f"{size_bytes / 1024 / 1024:.1f} MB"
    return f"{size_bytes / 1024:.1f} KB"


async def _stream_llm_response(
    client: AsyncOpenAI,
    model_name: str,
    messages: list,
    enable_thinking: bool,
    author: str = "TekMOS Analyzer",
) -> str:
    """Call LLM with streaming and show progressive text. Returns full response text.

    Shows a single message with a live timer ('🧠 Analyzing results… 5s') that
    increments every second while waiting for the first token. When the first
    token arrives, the timer is replaced seamlessly by the streaming output
    in the same message — no flash, no remove/re-add.
    """
    msg = cl.Message(content="🧠 Analyzing results… 0s", author=author)
    await msg.send()

    start = time.monotonic()
    timer_task = None

    async def _update_timer():
        """Update elapsed seconds on the message every 1s until cancelled."""
        try:
            while True:
                await asyncio.sleep(1)
                elapsed = int(time.monotonic() - start)
                msg.content = f"🧠 Analyzing results… {elapsed}s"
                await msg.update()
        except asyncio.CancelledError:
            pass

    timer_task = asyncio.create_task(_update_timer())

    full_content = ""
    try:
        stream = await client.chat.completions.create(
            model=model_name,
            messages=messages,
            stream=True,
            extra_body={"enable_thinking": enable_thinking},
        )

        first_token = True
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                if first_token:
                    timer_task.cancel()
                    timer_task = None
                    full_content = delta.content
                    msg.content = delta.content
                    await msg.update()
                    first_token = False
                else:
                    full_content += delta.content
                    await msg.stream_token(delta.content)
    finally:
        if timer_task is not None and not timer_task.done():
            timer_task.cancel()

    return full_content


# Load LLM Configuration from llm_settings.json
# Note: This is called fresh each time to pick up any settings changes
def load_llm_config():
    config_path = os.path.join(os.path.dirname(__file__), "llm_settings.json")
    with open(config_path) as f:
        config = json.load(f)

    # Get the first active provider
    active_provider = next(
        (p for p in config["providers"] if p.get("is_active")), config["providers"][0]
    )
    return active_provider


async def run_tekmos_analyzer(pdf_path: str, status: cl.Message) -> str:
    """Run tekmos_analyzer.py with live streaming progress updates.

    Streams stdout line-by-line and maps each milestone to an emoji status
    message updated in-place via ``status.update()``.
    Raises RuntimeError on failure.
    """
    script = Path(__file__).parent / "tekmos_analyzer.py"
    cmd = [
        "python3",
        str(script),
        str(pdf_path),
        "--max-pages",
        "6",
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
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
        elif "Cropping chart" in line:
            status.content = "✂️ Cropping chart data region…"
        elif "Classifying distortion" in line:
            status.content = "📊 Classifying distortion pixels…"
        elif "Distortion analysis complete" in line:
            status.content = "✅ Distortion analysis complete"
        elif "=== TekMOS Score Chart ===" in line:
            status.content = "📈 Reading TekMOS score chart…"
        elif "=== TekMOS Distortion Map Analysis ===" in line:
            status.content = "📊 Distortion map results ready"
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


def parse_tekmos_output(stdout: str, filename: str) -> dict:
    """Parse tekmos_analyzer.py stdout into a structured dict."""
    result = {
        "name": filename,
        "score_avg": None,
        "score_min": None,
        "score_max": None,
        "distortions": {},
        "raw": stdout,
    }

    # Score chart
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith("Average:"):
            result["score_avg"] = float(stripped.split(":")[1].strip())
        elif stripped.startswith("Minimum:"):
            result["score_min"] = float(stripped.split(":")[1].strip())
        elif stripped.startswith("Maximum:"):
            result["score_max"] = float(stripped.split(":")[1].strip())

    # Distortion map
    in_distortion = False
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped == "=== TekMOS Distortion Map Analysis ===":
            in_distortion = True
            continue
        if in_distortion and "pixels" in stripped and not stripped.startswith("Total"):
            m = re.match(
                r"(.+?)\s+RGB\([^)]+\)\s*:\s*(\d+)\s+pixels\s+\(\s*([\d.]+)%\)",
                stripped,
            )
            if m:
                cat = m.group(1).strip()
                result["distortions"][cat] = {
                    "pixels": int(m.group(2)),
                    "percent": float(m.group(3)),
                }

    return result


async def save_pdf_element(pdf_el) -> str:
    """Save a PDF element to a temp file and return the path."""
    suffix = ".pdf"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    tmp.close()
    try:
        if getattr(pdf_el, "content", None) is not None:
            Path(tmp.name).write_bytes(pdf_el.content)
        elif getattr(pdf_el, "path", None):
            Path(tmp.name).write_bytes(Path(pdf_el.path).read_bytes())
        else:
            raise RuntimeError("Uploaded PDF has no accessible content or path.")
    except Exception as e:
        os.unlink(tmp.name)
        raise RuntimeError(f"Failed to save uploaded PDF: {e}")
    return tmp.name


async def _handle_single_pdf(pdf_el):
    """Handle a single PDF upload with analysis."""
    tmp_path = await save_pdf_element(pdf_el)
    filename = getattr(pdf_el, "name", "uploaded.pdf")
    status = None

    # Upload confirmation — tells user the file arrived before processing starts
    file_size = os.path.getsize(tmp_path)
    await cl.Message(
        content=f"📎 **{filename}** ({format_file_size(file_size)}) — upload complete. Starting analysis...",
        author="TekMOS Analyzer",
    ).send()

    status = cl.Message(content="⏳ Starting analysis…", author="TekMOS Analyzer")
    await status.send()

    try:
        stdout = await run_tekmos_analyzer(tmp_path, status)

        llm_config = load_llm_config()
        client = AsyncOpenAI(
            base_url=llm_config["base_url"], api_key=llm_config["api_key"]
        )
        model_name = llm_config["model"]
        stream_enabled = llm_config.get("enable_streaming", False)

        messages = [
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
        ]

        if stream_enabled:
            llm_text = await _stream_llm_response(
                client, model_name, messages,
                llm_config.get("enable_thinking", False),
            )
            llm_text = llm_text or stdout
        else:
            llm_response = await client.chat.completions.create(
                model=model_name,
                messages=messages,
                stream=False,
                extra_body={"enable_thinking": llm_config.get("enable_thinking", False)},
            )
            llm_text = llm_response.choices[0].message.content or stdout
            await cl.Message(content=llm_text, author="TekMOS Analyzer").send()

        # Preserve conversation context for follow-up questions
        history = cl.user_session.get("history")
        history.append(
            {
                "role": "user",
                "content": f"Analyze this TekMOS report:\n{stdout}",
            }
        )
        history.append({"role": "assistant", "content": llm_text})
        cl.user_session.set("history", history)
    except Exception as e:
        if status:
            await status.remove()
        await cl.Message(
            content=f"❌ TekMOS analysis for **{filename}** failed: {e}",
            author="TekMOS Analyzer",
        ).send()
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


async def _handle_dual_pdf(pdf_els):
    """Handle two PDF uploads with comparison analysis."""
    names = [getattr(el, "name", f"uploaded_{i}.pdf") for i, el in enumerate(pdf_els)]
    tmp_paths = []
    status = None

    try:
        # Save both PDFs first (silent — no status yet)
        for el in pdf_els:
            tmp_paths.append(await save_pdf_element(el))

        # Upload confirmation — tells user both files arrived before processing starts
        sizes = ", ".join(
            f"**{n}** ({format_file_size(os.path.getsize(p))})"
            for n, p in zip(names, tmp_paths)
        )
        await cl.Message(
            content=f"📎 Received 2 files: {sizes} — uploads complete. Starting comparison...",
            author="TekMOS Analyzer",
        ).send()

        status = cl.Message(
            content="⏳ Starting file 1/2 analysis…",
            author="TekMOS Analyzer",
        )
        await status.send()

        # Process file 1 with live progress
        stdout1 = await run_tekmos_analyzer(tmp_paths[0], status)
        status.content = f"📄 Analyzing file 2/2: **{names[1]}**"
        await status.update()

        # Process file 2 with live progress
        stdout2 = await run_tekmos_analyzer(tmp_paths[1], status)

        # Parse both results
        data1 = parse_tekmos_output(stdout1, names[0])
        data2 = parse_tekmos_output(stdout2, names[1])

        # Build structured comparison text for the LLM
        def _format_file(data):
            text = (
                f"  File: {data['name']}\n"
                f"  Average score: {data['score_avg']}\n"
                f"  Minimum score: {data['score_min']}\n"
                f"  Maximum score: {data['score_max']}\n"
                f"  Distortions:\n"
            )
            for cat, info in data["distortions"].items():
                text += f"    - {cat}: {info['pixels']} px ({info['percent']}%)\n"
            return text

        formatted = (
            f"**File 1**\n{_format_file(data1)}\n**File 2**\n{_format_file(data2)}"
        )

        llm_config = load_llm_config()
        client = AsyncOpenAI(
            base_url=llm_config["base_url"], api_key=llm_config["api_key"]
        )
        model_name = llm_config["model"]
        stream_enabled = llm_config.get("enable_streaming", False)

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a video quality analyst specializing in "
                    "comparative TekMOS reports. Explain differences "
                    "between multiple video quality assessments in plain "
                    "language. Do not use functions or tool calls."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Compare the following TekMOS analysis results from "
                    "2 Aurora video reports:\n\n"
                    f"{formatted}\n\n"
                    "Please provide:\n"
                    "1. A score comparison summary (which file has "
                    "better/worse quality)\n"
                    "2. Key differences in distortion profiles\n"
                    "3. Which video has worse quality and why\n"
                    "4. Practical recommendations for the "
                    "worse-performing file(s)\n\n"
                    "Keep it concise and easy to understand."
                ),
            },
        ]

        if stream_enabled:
            llm_text = await _stream_llm_response(
                client, model_name, messages,
                llm_config.get("enable_thinking", False),
            )
            llm_text = llm_text or stdout1
        else:
            llm_response = await client.chat.completions.create(
                model=model_name,
                messages=messages,
                stream=False,
                extra_body={"enable_thinking": llm_config.get("enable_thinking", False)},
            )
            llm_text = llm_response.choices[0].message.content or stdout1
            await cl.Message(content=llm_text, author="TekMOS Analyzer").send()

        # Preserve conversation context for follow-up questions
        history = cl.user_session.get("history")
        history.append(
            {
                "role": "user",
                "content": f"Compare these 2 TekMOS reports:\n{formatted}",
            }
        )
        history.append({"role": "assistant", "content": llm_text})
        cl.user_session.set("history", history)
    except Exception as e:
        if status:
            await status.remove()
        await cl.Message(
            content=f"❌ TekMOS comparison analysis failed: {e}",
            author="TekMOS Analyzer",
        ).send()
    finally:
        for p in tmp_paths:
            try:
                os.unlink(p)
            except OSError:
                pass


# Temporary user store
users = {
    "admin": {"password": "admin", "role": "admin", "name": "Administrator"},
    "user": {"password": "user", "role": "user", "name": "Standard User"},
}


@cl.password_auth_callback
async def auth_callback(username: str, password: str):
    if username in users and users[username]["password"] == password:
        user_data = users[username]
        return cl.User(
            identifier=username,
            display_name=user_data["name"],
            metadata={"role": user_data["role"]},
        )
    return None


@cl.on_chat_start
async def start():
    # Only greet and initialize if this is a fresh session
    if cl.user_session.get("history") is None:
        user = cl.user_session.get("user")
        role = user.metadata.get("role", "unknown")

        # Initialize message history
        cl.user_session.set(
            "history",
            [
                {
                    "role": "system",
                    "content": "You are a helpful assistant. Provide direct textual answers. Do NOT attempt to use functions or tool calls.",
                }
            ],
        )

        await cl.Message(
            content=f"Welcome {user.display_name}! Your authenticated role is: **{role}**."
        ).send()


@cl.on_message
async def main(message: cl.Message):
    try:
        # ---- TekMOS PDF upload handling ----
        pdf_elements = [
            el
            for el in (message.elements or [])
            if getattr(el, "name", "").lower().endswith(".pdf")
        ]

        if pdf_elements:
            if len(pdf_elements) > 2:
                await cl.Message(
                    content=(
                        "⚠️ Please upload a maximum of **two** PDF files. "
                        f"You uploaded {len(pdf_elements)}."
                    ),
                    author="TekMOS Analyzer",
                ).send()
                return

            if len(pdf_elements) == 1:
                await _handle_single_pdf(pdf_elements[0])
            else:
                await _handle_dual_pdf(pdf_elements)
            return
        # ---- End TekMOS PDF upload handling ----

        # Get history from session
        history = cl.user_session.get("history")
        history.append({"role": "user", "content": message.content})

        # SLIDING WINDOW: Keep only the last 10 messages (plus system prompt)
        if len(history) > 11:
            history = [history[0]] + history[-10:]
            cl.user_session.set("history", history)

        # Start timer
        start_time = time.perf_counter()

        # Show a "Thinking" status
        status_msg = cl.Message(content="*Thinking...*", author="System")
        await status_msg.send()

        # ---- RELOAD LLM CONFIG DYNAMICALLY ON EACH MESSAGE ----
        llm_config = load_llm_config()

        # Recreate the OpenAI client with current settings
        client = AsyncOpenAI(
            base_url=llm_config["base_url"], api_key=llm_config["api_key"]
        )
        model_name = llm_config["model"]
        # ------------------------------------------------------

        # Call LLM with current config settings
        response = await client.chat.completions.create(
            model=model_name,
            messages=history,
            stream=False,
            extra_body={"enable_thinking": llm_config.get("enable_thinking", False)},
        )

        # DEBUG: Log the raw response structure
        print(f"DEBUG LLM Response: {response.model_dump_json()}")

        # End timer
        end_time = time.perf_counter()
        duration = end_time - start_time

        content = response.choices[0].message.content

        # Remove the status message
        await status_msg.remove()

        if content:
            # Add assistant response to history
            history.append({"role": "assistant", "content": content})
            cl.user_session.set("history", history)

            # Calculate metrics
            usage = response.usage
            completion_tokens = usage.completion_tokens if usage else 0
            tokens_per_sec = completion_tokens / duration if duration > 0 else 0

            # Create metrics text
            metrics_text = (
                f"⏱️ Total: {duration:.2f}s | "
                f"🚀 {tokens_per_sec:.1f} tok/s | "
                f"📝 {completion_tokens} tokens"
            )

            # Send message with metrics
            await cl.Message(
                content=content,
                elements=[
                    cl.Text(name="Metrics", content=metrics_text, display="inline")
                ],
            ).send()
        else:
            # Handle empty content (log raw response for debugging)
            debug_info = (
                f"\n\nRaw Response: ```json\n{response.model_dump_json(indent=2)}\n```"
            )
            await cl.Message(
                content=f"Error: Received empty response from LLM.{debug_info}"
            ).send()

    except Exception as e:
        error_msg = f"An error occurred: {e!s}\n\n```\n{traceback.format_exc()}\n```"
        await cl.Message(content=error_msg).send()
