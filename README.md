<p align="right">
  <strong>English</strong> | <a href="./README.zh-CN.md">简体中文</a> | <a href="./SKILL.md">SKILL.md</a> | <a href="./LICENSE">MIT License</a>
</p>

# otto-slide

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/en/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/en/hero-light.svg">
    <img src="./assets/readme/en/hero-light.svg" width="100%" alt="otto-slide hero: left column summarizes dual-track presentation and social card generation across 16:9, 3:4, 9:16, and 1:1 canvases; right specimen contrasts Track A 52-type SVG diagrams with Track B master-image derivation and reports 16x8 WCAG contrast at 4.65:1 minimum, editable OOXML export, and Tier 0 + Tier 1 unit test verification">
  </picture>
</p>

**Host-neutral Agent Skill for building and overhauling multi-slide presentations and social card decks (`16:9`, `3:4`, `9:16`, `1:1`).** `otto-slide` pairs Swiss-grid typography, `16×8` WCAG-calibrated palettes, and 52 single-focal SVG diagram types (**Track A**) with art-directed master-image derivation and editable `.pptx` compilation (**Track B** and **Hybrid Track C**).

<p align="center">
  <a href="#quick-start--installation">Quick Start</a> |
  <a href="#why-otto-slide">Why otto-slide</a> |
  <a href="#workflow--dual-track-modes">Workflow &amp; Modes</a> |
  <a href="#scripts--reference-guides">Scripts &amp; Guides</a> |
  <a href="#compatibility-boundaries-privacy-and-security">Compatibility &amp; Privacy</a> |
  <a href="#verification">Verification</a>
</p>

## Quick Start & Installation

### 1. Run a read-only check first

Tier 0 requires **Python 3.10+ standard library only** (`python` or `py -3` on Windows, `python3` on macOS/Linux) with zero `pip` or `npm` packages. From the repository root:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

**Done when:** the test runner exits with code `0` and reports zero failures (`OK`, or `OK (skipped=...)` when optional Tier 1 dependencies such as `Pillow` or `playwright` are not installed).

### 2. Configuration

**No extra configuration or API keys are required** for Tier 0 (`doctor.py`, `verify_contrast.py`, `extract_pptx_lite.py`, `preview_styles.py`, `deck_shell.py`, `lint_deck.py`) or static OOXML `.pptx` compilation. Optional environment variables (`GEMINI_API_KEY` or `OPENAI_API_KEY`) are read only if you invoke `scripts/gen_image_api.py generate` for Track B image generation when your host agent lacks a built-in image tool.

### 3. Install into your coding agent

1. **Hand the repository URL to your agent (recommended):**

```text
Please install and use this skill: https://github.com/Isaac-ingrid/otto-slide
```

2. **Or install via the `skills` CLI:**

```bash
npx skills add https://github.com/Isaac-ingrid/otto-slide
```

3. **Or clone directly** into your agent's local skills folder:

```bash
git clone https://github.com/Isaac-ingrid/otto-slide.git
```

> [!NOTE]
> `npx` is only an optional installer convenience (requires Node.js); `otto-slide` itself runs on Python 3.10+ without Node.js.

### 4. Try the stdlib pipeline or prompt your agent

Assemble the shipped 4-slide starter deck and run offline accessibility, contrast, and anti-slop gates using pure Python stdlib:

```bash
python scripts/preview_styles.py \
  --title "Deterministic Agent Orchestration" \
  --subtitle "Optimistic-locked DAG state gates and dual-runtime verification" \
  --metric "4.8x" --metric-label "Faster Turnaround" \
  --out preview/style-options.html

python scripts/verify_contrast.py --export-theme corporate:paired > web/theme.json
python scripts/deck_shell.py --slides-dir assets/layouts --theme web/theme.json --out web/index.html
python scripts/lint_deck.py web/index.html --offline --strict-svg
```

To judge the interior pages as well as the cover, try the **3 × 3 story preview** (16:9 only):

```bash
python scripts/preview_styles.py --story assets/previews/global-ev-sales.zh-CN.json --out preview/story-options.html
```

Open `preview/story-options.html` offline. Each direction uses the same cover, evidence, and conclusion content; select a slide to enlarge it. To use your own content, copy the [sample JSON](assets/previews/global-ev-sales.zh-CN.json) and replace the copy and 2–4 nonnegative observations (`highlight` is a zero-based index). Keep slide copy short. The sample uses [IEA Global EV Outlook 2025](https://www.iea.org/reports/global-ev-outlook-2025/executive-summary/) figures. Copy `options[].theme` from the sibling JSON after choosing a direction; the preview itself is not a deck or PPTX export input. Omitting `--story` keeps the cover-only workflow.

Open `web/index.html` in any browser (`Arrow` keys or touch swipe to navigate, `O` for the ID-safe thumbnail overview grid, `S` for the speaker notes HUD, `Ctrl/Cmd+P` for zero-letterbox `16:9` PDF export). Or prompt your agent in plain language:

```text
Build a 6-slide 16:9 architecture review deck for our DAG dependency gate using otto-slide Track A (no image API), verify offline contrast and SVG accessibility, and export an editable .pptx.
```

```text
Create a 5-card 3:4 portrait social deck introducing Otto Prompt UI with brand-first colors and non-cliché art direction, and export the final 1080x1440 image bundle.
```

```text
Overhaul legacy-q3.pptx into a clean 16:9 briefing while keeping every original data table, speaker note, and embedded product photo intact.
```

## Why otto-slide

AI-generated slide decks tend to fail in two opposite ways: code-only generators produce repetitive three-column gray card walls with unreadable `12px` diagram labels and low-contrast pastel text, while image-only generators bake every headline into flat pixels that cannot be edited in PowerPoint or Keynote. `otto-slide` separates visual routing and backs both paths with deterministic local scripts:

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <strong>1. Topic-driven visual routing</strong><br>
      Route engineering and data decks to Track A (52 SVG diagram types scaled to <code>22–36px</code> projector type + <code>1px</code> Swiss ledger tables), brand keynotes to Track B (master <code>s1.png</code> camera-angle derivation), or combine both in Hybrid Track C.
    </td>
    <td width="50%" valign="top">
      <strong>2. Verified 16×8 WCAG color matrix</strong><br>
      8 dark skins and 8 light skins paired with 8 categorical palettes (<code>1,024</code> swatch pairs + <code>80</code> role checks, verified at <code>&ge; 4.65:1</code> via <code>verify_contrast.py</code>), with automatic lightness calibration for custom brand hexes.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>3. Per-slide fragments &amp; live stage</strong><br>
      Author compact <code>web/slides/s01..sNN.html</code> fragments; <code>deck_shell.py</code> scopes CSS to <code>.slide[data-slide="N"]</code>, strips <code>&lt;aside class="notes"&gt;</code> into the <code>S</code>-key HUD, and synthesizes CSS <code>linear()</code> spring transitions.
    </td>
    <td width="50%" valign="top">
      <strong>4. Zero-raster-text native .pptx</strong><br>
      <code>html_to_pptx.py</code> maps headings, body copy, tables, and geometric inline <code>&lt;svg&gt;</code> primitives (<code>rect</code>, <code>ellipse</code>, <code>line</code>, <code>polygon</code>, <code>text</code>) into editable OOXML shapes, <code>!!morph</code> pairs, and <code>notesSlide</code> parts.
    </td>
  </tr>
</table>

### Common Slide Pitfalls vs. `otto-slide` Gates

| Ad-hoc AI slide generation | `otto-slide` deterministic pipeline |
| --- | --- |
| Asks abstract style questions ("modern or minimal?") and still outputs purple-blue neon gradients. | `preview_styles.py` renders 3 concrete HTML cover boards (*Show, don't tell*) with ready-to-use `theme.json` tokens. |
| Embeds text-baked draft images directly into HTML or flattens entire slides into uneditable `.pptx` pictures. | `deck_shell.py` and `lint_deck.py` block `assets/reference/sN.png` embeds; text and vector charts compile to editable DrawingML shapes. |
| Leaks web app UI chrome (`<input>`, `<select>`, top navbars) or full-width `｜` pipe characters into slide titles. | `lint_deck.py` fails closed on interactive form tags, `｜` heading separators, `<feTurbulence>` filters, duplicate IDs, and WCAG drops. |
| Requires proprietary cloud accounts, credits, or heavy Node/Vite build chains just to preview or unpack `.pptx` files. | Tier 0 unpacks `.pptx` archives, checks contrast, and assembles offline `file://` HTML decks using Python 3.10+ stdlib alone. |

### Verified Local Gate Output

```text
$ python scripts/verify_contrast.py --matrix
OK contrast matrix: 1024 palette pairs + 80 role checks, min 4.65:1 (threshold 4.5:1, 0 failure(s))

$ python scripts/doctor.py
otto-slide doctor (Python 3.14.6 on win32)
  Tier 0 (stdlib HTML / WCAG / SVG / PPTX-extract): READY
  Tier 1 Media (Pillow):                            READY
  Tier 1 Native PPTX (html-print-pdf):              MISSING
  Browser binary:                                   detected
  LibreOffice (soffice):                            not found
  Optional Image API env:                           unconfigured
```

## Workflow & Dual-Track Modes

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/en/workflow-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/en/workflow-light.svg">
    <img src="./assets/readme/en/workflow-light.svg" width="100%" alt="otto-slide three-stage workflow: Step 1 probes runtime tiers, extracts legacy PPTX decks, and emits 3 WCAG cover previews; Step 2 scopes per-slide CSS into an offline HTML stage and runs anti-slop static gates; Step 3 compiles editable text, tables, SVG shapes, Morph transitions, and speaker notes into audited OOXML PPTX">
  </picture>
</p>

| Track | Best fit | Visual anchor | Primary reference |
| --- | --- | --- | --- |
| **Track A · Editorial & SVG** | Architecture reviews, postmortems, coursework, data memos, or zero-API environments | Borderless Swiss ledger rules + `16×8` WCAG skins + 52 single-focal SVG diagram types | [`references/track-a-editorial-svg.md`](./references/track-a-editorial-svg.md) |
| **Track B · Art-Directed Master** | Product keynotes, narrative talks, story decks, `3:4` portrait social card bundles | Named art genres + brand-first card + master `s1.png` camera-angle derivation + 4-way restoration | [`references/track-b-art-direction.md`](./references/track-b-art-direction.md) |
| **Track C · Hybrid Roadshow** | Technical launches and pitch decks needing both brand atmosphere and exact diagrams | Art-directed full-bleed cover/chapter plates + matching-palette SVG architecture and chart slides | Both Track A & Track B guides |

## Scripts & Reference Guides

| Script / Guide | Tier | Role |
| --- | --- | --- |
| [`scripts/doctor.py`](./scripts/doctor.py) | Tier 0 (stdlib) | Probe Python packages, local browser/LibreOffice binaries, and redacted image API status |
| [`scripts/verify_contrast.py`](./scripts/verify_contrast.py) | Tier 0 (stdlib) | Audit the `16×8` WCAG 2.x matrix, custom hex pairs, Client Profiles, or `--export-theme` JSON |
| [`scripts/extract_pptx_lite.py`](./scripts/extract_pptx_lite.py) | Tier 0 (stdlib) | Unpack legacy `.pptx` titles, paragraphs, tables, speaker notes, and deduplicated media via `zipfile` + XML |
| [`scripts/preview_styles.py`](./scripts/preview_styles.py) | Tier 0 (stdlib) | Render 3 distinct HTML cover options or `3 × 3` `--story` comparisons with auto-calibrated brand accents |
| [`scripts/gen_image_api.py`](./scripts/gen_image_api.py) | Tier 0 (stdlib) | Optional host-neutral image CLI (`GEMINI_API_KEY` or `OPENAI_API_KEY`) with `--ref` and `--dry-run` |
| [`scripts/deck_shell.py`](./scripts/deck_shell.py) | Tier 0 (stdlib) | Assemble `web/slides/s01..sNN.html` + `web/theme.json` into offline `web/index.html` (`O` grid, `S` notes, springs, print PDF) |
| [`scripts/lint_deck.py`](./scripts/lint_deck.py) | Tier 0 (stdlib) | Enforce offline safety, SVG `viewBox`/a11y & text-overlap checks, root token contrast, copy density, and anti-slop rules |
| [`scripts/html_to_pptx.py`](./scripts/html_to_pptx.py) | Tier 0 / Tier 1 | Compile HTML/SVG decks or `--from-manifest` JSON into editable OOXML `.pptx` with shape-overlap audit (optional Playwright DOM enrichment) |
| [`scripts/verify_deck.py`](./scripts/verify_deck.py) | Tier 0 / Tier 1 | Verify HTML ↔ `.pptx` structure and editable slide copy (including SVG text and table cells); optional headless screenshots |
| [`scripts/media_tools.py`](./scripts/media_tools.py) | Tier 1 (`Pillow`) | `brand-ref`, `prepare-ref`, `stitch`, `crop` (masks, edge fades, matte bg, bleed CSS), `sheet-slice`, `export-images` |
| [`scripts/measure_slide_layout.py`](./scripts/measure_slide_layout.py) | Tier 1 (`Pillow`) | Measure Stage-1 draft colors, texture energy (`backdrop_recommendation`), bounding boxes, and font heights |
| [`references/restore-and-pptx.md`](./references/restore-and-pptx.md) | Reference | Multi-ratio canvas math (`2px = 1pt`), 4-way asset routing, and dual-target Morph contract |
| [`references/failure-modes-and-gates.md`](./references/failure-modes-and-gates.md) | Reference | 10 presentation failure modes (`P0`–`P2`) and mandatory pre-delivery gate commands |

<details>
<summary>Expand: Optional Tier 1 setup &amp; common media / PPTX CLI commands</summary>

```bash
# Install optional Tier 1 media & headless DOM geometry dependencies
pip install pillow playwright
playwright install chromium

# Compile assembled HTML + inline SVG diagrams to editable .pptx and audit parity
python scripts/html_to_pptx.py --html web/index.html --out dist/deck.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify

# Measure Stage-1 Track B reference drafts and crop a right-bleeding photo onto a solid matte
python scripts/measure_slide_layout.py --ref-dir assets/reference --out verify/layout-skeleton.json
python scripts/media_tools.py crop --src assets/reference/s1.png --bbox 1160,120,760,860 \
  --coord-space 1920x1080 --fade-edge bottom:25 --matte-bg "#F4F6F9" --out assets/crops/hero.png

# Export approved 3:4 portrait social cards to 1080x1440 PNGs + dist/images.zip
python scripts/media_tools.py export-images --deck . --ratio 3:4
```

</details>

## Compatibility, Boundaries, Privacy, and Security

### Runtime & Platform Support

| Dimension | Status |
| --- | --- |
| **Host agents** | Host-neutral `SKILL.md`; works with any coding or chat agent supporting standard skill folders |
| **Tier 0 runtime** | Python 3.10+ standard library only; zero `pip` or `npm` packages required |
| **Tier 1 runtime** | `Pillow` unlocks raster measurement/cropping/image-pack export; `playwright` + Chromium optionally enriches live DOM boxes |
| **Windows** | Verified on Windows (Python 3.14 + Pillow 13 + Playwright/Chromium + local Chrome) across the full unit test suite and dual-theme README QA |
| **macOS / Linux** | Built on cross-platform `pathlib`, UTF-8 stdio, and standard browser/LibreOffice discovery paths (native machine verification pending) |

### Data Privacy & Write Boundaries

- **Local-only by default:** Contrast verification, legacy `.pptx` extraction, style previewing, HTML assembly, linting, and `.pptx` compilation execute locally with zero telemetry.
- **Explicit network & secret boundary:** Outbound network calls happen only when you explicitly run `scripts/gen_image_api.py generate` with `GEMINI_API_KEY` / `GOOGLE_API_KEY` or `OPENAI_API_KEY` / `OTTO_IMAGE_API_KEY` set in your environment. `doctor.py` and `--dry-run` redact all secret values.
- **Safe write scope:** Scripts write only to caller-specified output paths and require confirmation before overwriting existing user deliverables.

### When Not to Use `otto-slide` (Sibling Skill Handoffs)

- **Single standalone technical diagram or interactive 68-component catalog** → use **`otto-diagram-studio`**.
- **Multi-page web applications, interactive forms, or live app UI refactoring** → use **`otto-ui-craft`**.
- **Frontend UI prompt rewriting and bilingual UI terminology lookup** → use **`otto-prompt-ui`**.
- **Fact-preserving prose line-editing and de-hype copyediting** → use **`otto-humanize`**.

## Verification

Run the full unit test suite (Tier 0 stdlib + Tier 1 OOXML round-trip & Pillow media checks):

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

If `otto-skill-creator` is present in the parent `otto-skills` directory, run the public specification and sibling trigger-conflict audit:

```bash
python ../otto-skill-creator/scripts/validate_skill.py . --public --strict --weak-model --universal --sibling-root ..
```

## License & Attribution

Released under the [MIT License](./LICENSE). See [`THIRD_PARTY_LICENSES.txt`](./THIRD_PARTY_LICENSES.txt) for upstream MIT attributions (`oil-slide`, `otto-diagram-studio`, `diagram-design`, `oil-ui`, and `daisyUI`).
