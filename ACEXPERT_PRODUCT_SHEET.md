# Acexpert — AI-Powered PDF Chart Analysis Platform

> Upload technical PDF reports. Get instant, quantified, human-readable chart analysis — no manual inspection needed.

---

## The Challenge

Technical reports in PDF format are where critical data lives — but extracting that data is anything but straightforward.

| Problem                                                                     | Impact                                                             |
| --------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| Charts are embedded as images — no machine-readable data underneath         | Analysts must study screen after screen, manually recording values |
| Color-coded visual regions can't be copied, searched, or quantified         | Key patterns and proportions are described in prose, not measured  |
| Multi-page reports with mixed content (text + charts + tables)              | Finding the right page is a hunt — often across dozens of pages    |
| Manual comparisons between report versions are slow and subjective          | "Slightly worse" replaces "3.2× increase in category X"            |
| Existing extraction tools read words, but ignore the visual story in charts | You get text, not the data that matters                            |

The result: hours of manual review, inconsistent assessments, and decisions guided by gut feel rather than hard numbers.

---

## What Acexpert Does

Acexpert is a conversational AI platform purpose-built for **automated analysis of chart-heavy PDF reports**. Upload a file via chat, and Acexpert handles the rest — from page detection through pixel-level chart classification to a clear, quantified breakdown.

### End-to-End Pipeline

```
  Upload PDF → Page detection → Text & legend extraction → Chart location → Region cropping → Pixel classification → Quantified results + AI explanation
```

### Key Capabilities

**📄 Smart PDF Ingestion**
Automatically locates chart-bearing pages using intelligent text analysis — no need to specify page numbers. Works with both digitally created and scanned PDF reports.

**🔍 Dual-Layer Extraction**
Extracts two layers of information simultaneously: textual data (labels, scores, titles, legends) from the page surface, and the pixel-level visual composition from chart regions — because the numbers on a page only tell half the story.

**🎨 Pixel Precision Quantification**
Every color-coded region in a chart is classified against the chart's own reference palette. Each pixel is mapped to its nearest matching category, producing an exact proportional breakdown — not an estimate, not a subjective reading.

**📊 Structured Results**
Outputs include:

- **Key metrics** — numerical values extracted directly from chart text (averages, ranges, totals)
- **Category breakdown** — absolute pixel counts and percentage share for every color-coded region
- **Comparison mode** — upload two PDFs and receive a structured side-by-side difference analysis

**🤖 AI-Generated Explanation**
Raw quantitative results are interpreted by a language model that turns numbers into plain-English insights, severity assessments, and practical recommendations.

**💬 Conversational Interface**
A modern chat-based interface with real-time progress tracking, status updates at every processing stage, and threaded conversation for follow-up questions. No training required — point, upload, and read.

---

## How It Works

| Layer                      | Benefit                                                                 |
| -------------------------- | ----------------------------------------------------------------------- |
| **Chart detection engine** | Finds the right pages automatically — no manual page hunting            |
| **Text recognition**       | Reads labels, scores, and legends even from scanned or image-based PDFs |
| **Visual analysis**        | Decodes color-coded chart regions down to the pixel                     |
| **Quantification engine**  | Produces exact percentages — not subjective "looks like" estimates      |
| **AI interpretation**      | Converts numbers into actionable, plain-language conclusions            |
| **Conversational UI**      | Upload, ask follow-ups, compare reports — all in one thread             |

---

## Use Cases

- **Quality assurance** — quantify color-coded regions in test-report charts across multiple report versions; track changes numerically over time
- **Compliance reporting** — extract consistent, auditable metrics from supplier or lab PDFs with no manual transcription
- **R&D analysis** — compare pre- and post-change reports with structured, numerical diffs instead of side-by-side eyeballing
- **Operations monitoring** — turn regular PDF report outputs into trackable data without building custom extraction pipelines

---

## Why Acexpert

- **From visual to quantified** — no more "looks about the same"; get exact percentages for every color-coded region
- **Conversational UX** — upload via chat, read results in plain language, ask follow-up questions
- **Offline-capable processing** — core extraction runs entirely on local infrastructure; no cloud dependency for document analysis
- **Bring your own AI** — works with any AI model endpoint (cloud-hosted, self-hosted, or local)
- **Built for comparison** — side-by-side analysis of two PDFs with automated difference detection
- **Real-time progress** — status updates at every step of the pipeline; no silent waiting or guessing
- **Zero training required** — upload a PDF and get results immediately; no dashboards to configure, no models to train

---

_Acexpert turns static PDF charts into interactive, quantified intelligence — so you spend your time on decisions, not data extraction._

---

_For deployment, configuration, and contribution guides, see the project documentation._
