#!/usr/bin/env python3
"""
tekmos_analyzer.py
Self-contained script to extract TekMOS distortion-map percentages from a PDF report.

Usage:
    python3 tekmos_analyzer.py /path/to/report.pdf
    python3 tekmos_analyzer.py /path/to/report.pdf --start-page 3 --end-page 3

Requirements:
    - PaddleOCR-Standalone CPU binary at:
      /home/user/PaddleOCR-CPU-v1.4.0/PaddleOCR-CPU-v1.4.0-Linux/paddleocr.bin
    - Python packages: PIL (Pillow), numpy, pypdf
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError:
    sys.exit("Missing dependencies. Install with: pip install pillow numpy")

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:
    PdfReader = PdfWriter = None


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
PADDLEOCR_BIN = (
    "/home/user/PaddleOCR-CPU-v1.4.0/PaddleOCR-CPU-v1.4.0-Linux/paddleocr.bin"
)

# Legend colors (RGB) — confirmed from original full-page OCR image.
# Used as primary reference; sampling is fallback only.
HARD_CODED_LEGEND = {
    "Blurriness": np.array([255, 213, 64], dtype=np.int16),
    "Tiling artifacts": np.array([53, 42, 134], dtype=np.int16),
    "Noise": np.array([0, 170, 170], dtype=np.int16),
    "Unscored frames": np.array([224, 224, 224], dtype=np.int16),
}


def sample_legend_colors(img_path: str) -> dict[str, np.ndarray]:
    """
    Sample legend color swatches from the right-hand legend area of the page.
    Falls back to HARD_CODED_LEGEND if fewer than 3 categories are detected.
    """
    img = Image.open(img_path)
    arr = np.array(img)
    h, w = arr.shape[:2]

    # Legend region (right side of lower half)
    x1 = int(w * 0.65)
    y1 = int(h * 0.62)
    y2 = int(h * 0.78)
    legend_crop = arr[y1:y2, x1:w]

    labels = ["Noise", "Tiling artifacts", "Blurriness", "Unscored frames"]
    n = len(labels)
    band_h = max(1, legend_crop.shape[0] // n)

    colors = {}
    for i, label in enumerate(labels):
        y_start = i * band_h
        y_end = min((i + 1) * band_h, legend_crop.shape[0])
        band = legend_crop[y_start:y_end, :, :]

        pixels = band.reshape(-1, band.shape[2])
        if pixels.shape[1] == 4:
            pixels = pixels[:, :3]

        mask = (np.mean(pixels, axis=1) > 30) & (np.mean(pixels, axis=1) < 240)
        fg = pixels[mask]
        if len(fg) == 0:
            continue

        median = np.median(fg, axis=0).astype(np.int16)
        colors[label] = median

    # Fallback to hard-coded colors if sampling is unreliable
    if len(colors) < 3:
        print("[!] Legend sampling returned <3 colors; using hard-coded fallback.")
        return dict(HARD_CODED_LEGEND)
    return colors


# OCR text cues to locate the TekMOS distortion map page
TEKMOS_CUES = [
    "TekMOS Score",
    "Distortion Map",
    "Blurriness",
    "Tiling artifacts",
    "Noise",
    "Unscored frames",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def rasterize_pages(pdf_path: str, start_page: int, end_page: int) -> str:
    """
    Convert pages [start_page, end_page] (1-indexed) to PNG using pdftoppm.
    Returns path to the output directory.
    """
    out_dir = tempfile.mkdtemp(prefix="tekmos_pages_")
    cmd = [
        "pdftoppm",
        "-f",
        str(start_page),
        "-l",
        str(end_page),
        "-png",
        "-r",
        "200",
        pdf_path,
        os.path.join(out_dir, "page"),
    ]
    print(f"[+] Rasterizing pages {start_page}-{end_page} from {pdf_path}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"pdftoppm failed: {result.stderr}")
    imgs = sorted(Path(out_dir).glob("*.png"))
    print(f"[+] Generated {len(imgs)} page image(s)")
    return out_dir


def get_pdf_page_count(pdf_path: str) -> int:
    """
    Return total page count of a PDF using pypdf.
    Exits with a clear message if pypdf is unavailable.
    """
    if PdfReader is None:
        sys.exit("pypdf is required for page counting. Install with: pip install pypdf")
    reader = PdfReader(pdf_path)
    return len(reader.pages)


def find_tekmos_page_by_text(pdf_path: str) -> int | None:
    """
    Search each page's embedded text for TekMOS cues and return the
    1-indexed page number, or None if no page matches.
    This avoids running PaddleOCR on every page of text-based PDFs.
    """
    if PdfReader is None:
        print("[!] pypdf not available; skipping text-based page search.")
        return None

    reader = PdfReader(pdf_path)
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        text_lower = text.lower()
        score = sum(1 for cue in TEKMOS_CUES if cue.lower() in text_lower)
        if score >= 2:
            print(f"[+] Text search: page {i} matches TekMOS cues (score={score})")
            return i

    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if "tekmos score" in text.lower():
            print(f"[+] Text search: page {i} matches 'TekMOS Score'")
            return i

    print("[!] Text search: no page matched TekMOS cues.")
    return None


def extract_page_range(pdf_path: str, start_page: int, end_page: int) -> str:
    if PdfReader is None:
        sys.exit(
            "pypdf is required for page-range extraction. Install with: pip install pypdf"
        )

    reader = PdfReader(pdf_path)
    total = len(reader.pages)
    if start_page < 1 or end_page > total or start_page > end_page:
        sys.exit(f"Invalid page range: {start_page}-{end_page} (PDF has {total} pages)")

    writer = PdfWriter()
    for idx in range(start_page - 1, end_page):
        writer.add_page(reader.pages[idx])

    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    with open(tmp.name, "wb") as f:
        writer.write(f)
    tmp.close()
    print(f"[+] Extracted pages {start_page}-{end_page} to {tmp.name}")
    return tmp.name


def run_paddleocr(input_path: str, output_dir: str) -> None:
    """
    Invoke paddleocr.bin on a PDF or an image directory.
    Saves per-page images + JSON to output_dir.
    """
    cmd = [
        PADDLEOCR_BIN,
        "ocr",
        "-i",
        input_path,
        "--save_path",
        output_dir,
        "--device",
        "cpu",
    ]
    print(f"[+] Running PaddleOCR on {input_path}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 and "SIGTERM" not in result.stderr:
        print("[!] PaddleOCR stderr (last 20 lines):")
        for line in result.stderr.splitlines()[-20:]:
            print("   ", line)
    else:
        print("[+] OCR complete")


def find_tekmos_page(output_dir: str) -> tuple[str | None, str | None]:
    """
    Return (image_path, json_path) for the page whose OCR text matches
    TekMOS distortion-map cues most strongly.
    """
    best_score = 0
    best_pair = (None, None)

    for json_path in sorted(Path(output_dir).glob("*_res.json")):
        try:
            data = json.loads(json_path.read_text())
        except Exception:
            continue

        texts = [t.lower() for t in data.get("rec_texts", [])]
        score = sum(any(cue.lower() in t for t in texts) for cue in TEKMOS_CUES)

        if score > best_score:
            best_score = score
            stem = json_path.name.replace("_res.json", "")
            img_path = json_path.parent / f"{stem}_ocr_res_img.png"
            best_pair = (str(img_path), str(json_path))

    if best_score == 0:
        return None, None
    return best_pair


def get_legend_colors() -> dict[str, np.ndarray]:
    """
    Return the fixed legend color map.

    Confirmed from the original full-page OCR image on the first successful
    full-PDF run, so the analysis is stable regardless of page extraction or
    re-rendering.
    """
    return dict(HARD_CODED_LEGEND)


def extract_tekmos_metrics(json_path: str) -> dict[str, str] | None:
    """
    Scan OCR text for the TekMOS score line and extract Average, Minimum, Maximum.
    Returns dict of metric_name -> value string, or None if not found.
    """
    path = Path(json_path)
    if not path.exists():
        return None

    try:
        data = json.loads(path.read_text())
    except Exception:
        return None

    texts = data.get("rec_texts", [])
    for text in texts:
        if "TekMOS" in text and "Average" in text and "Minimum" in text:
            # Example: "Stream 0 (PID 0x0001) TekMOS: Average 3.804, Minimum 2.794, Maximum 4.933"
            metrics = {}
            for key in ("Average", "Minimum", "Maximum"):
                marker = f"{key} "
                idx = text.find(marker)
                if idx != -1:
                    start = idx + len(marker)
                    # Read until comma or end
                    end = text.find(",", start)
                    if end == -1:
                        end = len(text)
                    metrics[key] = text[start:end].strip()
            if metrics:
                return metrics

    return None


def find_chart_bounds(
    img_path: str, legend: dict[str, np.ndarray], x_offset: int = 0, y_offset: int = 0
) -> tuple[int, int, int, int]:
    """
    Detect the chart data region from OCR text positions.

    Uses the legend label bounding boxes and the nearby y-axis tick labels
    to compute tight crop bounds that exclude the legend strip on the right
    and non-chart text outside the vertical score range.
    """
    json_path = (
        Path(img_path)
        .with_suffix(".json")
        .with_name(Path(img_path).stem.replace("_ocr_res_img", "_res") + ".json")
    )
    # PaddleOCR names: <stem>_ocr_res_img.png -> <stem>_res.json
    # The stem may include the full filename. Try direct mapping first.
    json_path = Path(str(img_path).replace("_ocr_res_img.png", "_res.json"))

    if not json_path.exists():
        return 0, 0, 0, 0

    try:
        data = json.loads(json_path.read_text())
    except Exception:
        return 0, 0, 0, 0

    texts = data.get("rec_texts", [])
    boxes = data.get("rec_boxes", [])

    legend_labels = {
        "Distortion Map",
        "Noise",
        "Tiling artifacts",
        "Blurriness",
        "Unscored frames",
    }
    legend_boxes = [b for t, b in zip(texts, boxes) if t in legend_labels]
    if not legend_boxes:
        return 0, 0, 0, 0

    lx1 = min(b[0] for b in legend_boxes)
    _lx2 = max(b[2] for b in legend_boxes)
    ly1 = min(b[1] for b in legend_boxes)
    ly2 = max(b[3] for b in legend_boxes)

    # Y-axis ticks: single digits 0-5 at small x, but only those vertically
    # aligned with the TekMOS legend (other charts above may have ticks too).
    yaxis_tick_boxes = [
        b
        for t, b in zip(texts, boxes)
        if t.isdigit()
        and int(t) in range(6)
        and b[0] < 100
        and not (b[3] < ly1 - 150 or b[1] > ly2 + 150)
    ]

    if yaxis_tick_boxes:
        yax_x2 = max(b[2] for b in yaxis_tick_boxes)
        yax_y1 = min(b[1] for b in yaxis_tick_boxes)
        _yax_y2 = max(b[3] for b in yaxis_tick_boxes)
    else:
        yax_x2 = int(lx1 * 0.1)
        yax_y1 = ly1
        _yax_y2 = ly2

    x1 = max(0, yax_x2 - 10 + x_offset)
    y1 = max(0, min(ly1, yax_y1) - 5 + y_offset)
    x2 = max(0, lx1 - 20)
    y2 = ly2 + 10 + y_offset

    return (x1, y1, x2, y2)


def crop_chart_area(
    img_path: str, legend: dict[str, np.ndarray], x_offset: int = 0, y_offset: int = 0
) -> np.ndarray:
    """Crop to the TekMOS chart data region, excluding the legend."""
    img = Image.open(img_path)
    arr = np.array(img)
    x1, y1, x2, y2 = find_chart_bounds(img_path, legend, x_offset, y_offset)
    if x2 <= x1 or y2 <= y1:
        h, w = arr.shape[:2]
        x1, y1, x2, y2 = 0, int(h * 0.60), int(w * 0.62), int(h * 0.78)
    return arr[y1:y2, x1:x2]


def classify_pixels(crop: np.ndarray, legend: dict[str, np.ndarray]) -> Counter:
    """Classify chart pixels to nearest legend color.

    Background (near-white, near-black, mid-gray) is excluded unless the
    pixel is very close to a legend color (e.g. light-gray Unscored frames).

    Uses fully vectorized numpy operations for speed.
    """
    pixels = crop.reshape(-1, crop.shape[2])
    if pixels.shape[1] == 4:
        pixels = pixels[:, :3]

    names = list(legend.keys())
    colors = np.array([legend[n] for n in names], dtype=np.float32)  # (K, 3)

    # Vectorized distance to nearest legend color for every pixel
    diff = pixels[:, np.newaxis, :].astype(np.float32) - colors  # (N, K, 3)
    dists = np.linalg.norm(diff, axis=2)  # (N, K)
    min_dist = dists.min(axis=1)
    best_idx = dists.argmin(axis=1)

    means = np.mean(pixels, axis=1)
    stds = np.std(pixels, axis=1)

    # Background mask: near-white / near-black / mid-gray axis lines,
    # BUT only if the pixel is not very close to a known legend color.
    bg_mask = (
        (means > 200) | (means < 25) | ((stds < 12) & (means > 80) & (means < 180))
    )
    bg_mask &= min_dist > 20.0

    # Vectorized classification: only valid (non-bg, close enough) pixels
    min_dist_threshold = 60
    valid = (~bg_mask) & (min_dist < min_dist_threshold)
    valid_labels = best_idx[valid]
    labels, counts_arr = np.unique(valid_labels, return_counts=True)
    return Counter({names[int(l)]: int(c) for l, c in zip(labels, counts_arr)})


def print_results(counts: Counter, legend: dict[str, np.ndarray]) -> None:
    total = sum(counts.values())
    print("\n=== TekMOS Distortion Map Analysis ===")
    if total == 0:
        print("No chart pixels detected.")
        return

    max_len = max(len(cls) for cls in counts)
    for cls, cnt in counts.most_common():
        color = legend.get(cls, np.array([0, 0, 0]))
        color_str = f"RGB({color[0]},{color[1]},{color[2]})"
        print(
            f"  {cls:<{max_len}}  {color_str:<20}: {cnt:>7} pixels  ({cnt / total * 100:5.1f}%)"
        )
    print(f"  {'Total':<{max_len}}  {'':<20}: {total:>7} pixels  ({100.0:5.1f}%)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract TekMOS distortion percentages from a PDF report."
    )
    parser.add_argument("pdf", help="Path to the PDF report")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Where to save OCR output (default: temp dir)",
    )
    parser.add_argument(
        "--start-page",
        type=int,
        default=None,
        help="First page to OCR (1-indexed). If set, --end-page is required.",
    )
    parser.add_argument(
        "--end-page",
        type=int,
        default=None,
        help="Last page to OCR (1-indexed, inclusive). Requires --start-page.",
    )
    parser.add_argument(
        "--debug-chart",
        default=None,
        help="Path to save the cropped chart image for manual verification.",
    )
    parser.add_argument(
        "--x-offset",
        type=int,
        default=0,
        help="Extra left-shift for the chart crop (negative = further left).",
    )
    parser.add_argument(
        "--y-offset",
        type=int,
        default=0,
        help="Extra down-shift for the chart crop (positive = further down).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=6,
        help="Maximum pages to OCR when no explicit --start-page/--end-page is set (default: 6).",
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        sys.exit(f"File not found: {pdf_path}")

    if (args.start_page is None) != (args.end_page is None):
        sys.exit("Both --start-page and --end-page must be provided together.")

    total_pages = get_pdf_page_count(str(pdf_path))
    print(f"[+] PDF has {total_pages} page(s)")

    # If no explicit page range, try text-based pre-check to avoid OCR on every page
    if args.start_page is None:
        tekmos_page = find_tekmos_page_by_text(str(pdf_path))
        if tekmos_page is not None:
            args.start_page = tekmos_page
            args.end_page = tekmos_page
            print(
                f"[+] Optimized: only processing page {tekmos_page} (found by text search)"
            )
        elif total_pages > args.max_pages:
            args.start_page = 1
            args.end_page = args.max_pages
            print(
                f"[!] Text search failed and PDF exceeds --max-pages ({args.max_pages}). "
                f"Defaulting to pages {args.start_page}-{args.end_page}."
            )
    if args.end_page is None:
        args.end_page = args.start_page

    work_input = str(pdf_path)
    if args.start_page is not None and args.end_page is not None:
        work_input = rasterize_pages(str(pdf_path), args.start_page, args.end_page)

    out_dir = args.output_dir or tempfile.mkdtemp(prefix="tekmos_ocr_")
    os.makedirs(out_dir, exist_ok=True)

    # 1. OCR
    run_paddleocr(work_input, out_dir)

    # 2. Identify TekMOS page
    img_path, json_path = find_tekmos_page(out_dir)
    if not img_path or not Path(img_path).exists():
        sys.exit("Could not locate a TekMOS chart page in OCR output.")

    print(f"[+] TekMOS chart page: {img_path}")

    # 3. Print TekMOS score metrics from OCR text
    metrics = extract_tekmos_metrics(json_path) if json_path else None
    if metrics:
        print("\n=== TekMOS Score Chart ===")
        for key in ("Average", "Minimum", "Maximum"):
            print(f"  {key}: {metrics[key]}")
    else:
        print("\n[!] TekMOS score metrics not found in OCR text.")

    # 4. Use fixed legend colors
    legend = get_legend_colors()
    print(f"[+] Legend colors: {list(legend.keys())}")

    # 5. Crop chart data region
    print("[+] Cropping chart data region…")
    crop = crop_chart_area(img_path, legend, args.x_offset, args.y_offset)
    if args.debug_chart:
        debug_path = Path(args.debug_chart)
        debug_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(crop).save(str(debug_path))
        print(f"[+] Saved cropped chart to: {debug_path}")

    # 6. Classify pixels
    print("[+] Classifying distortion pixels…")
    counts = classify_pixels(crop, legend)

    # 7. Report
    print("[+] Distortion analysis complete")
    print_results(counts, legend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
