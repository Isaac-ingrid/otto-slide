<p align="right">
  <strong>English</strong> | <a href="./README.zh-CN.md">简体中文</a> | <a href="./SKILL.md">SKILL.md</a> | <a href="./LICENSE">MIT License</a>
</p>

# otto-slide

[Quick start in Chinese](https://isaac-ingrid.github.io/otto-slide/) · [Lightweight ZIP · 1.46 MiB](https://isaac-ingrid.github.io/otto-slide/otto-slide.zip) · [Editable three-slide demo](https://isaac-ingrid.github.io/otto-slide/demo.pptx) · [Chinese social media kit](./docs/showcase/promo/)

The lightweight download includes all 19 themes and uses compressed images. Download the full repository if you need high-resolution images or looping GIFs in the creative PPTX themes.

Send your outline to your agent. **You can present the HTML offline and edit the text, charts and tables in PowerPoint.**

We used the same [Chinese annual report](./assets/annual/review.md) for all **19 sample decks**. Each has 12 slides and uses fictional retail data.

[Download an editable PPTX](./docs/showcase/consult.pptx?raw=true) · [Visual themes](#nine-visual-themes) · [Creative themes](#four-creative-themes) · [Try your own material](#make-your-own) · [Save a personal template](#personal-templates)

![Linen and Cobalt Field HTML playback from the cover to a key figure, a quarterly chart and a process](./docs/showcase/motion.gif)

Compare where the figures appear and when they come into view in **Linen** (left) and **Cobalt Field** (right). The animation above shows HTML playback. The screenshots below show the exported PPTX files in WPS.

## Six business themes

![Consulting, Modern Finance, Keynote, Linen, Swiss and Corporate Blue covers in reading order](./docs/showcase/business.jpg)

| Left | Center | Right |
|---|---|---|
| [Consulting](./docs/showcase/consult.pptx?raw=true) `consult` | [Modern Finance](./docs/showcase/finance.pptx?raw=true) `finance` | [Keynote](./docs/showcase/keynote.pptx?raw=true) `keynote` |
| [Linen](./docs/showcase/linen.pptx?raw=true) `linen` | [Swiss](./docs/showcase/swiss.pptx?raw=true) `swiss` | [Corporate Blue](./docs/showcase/blue.pptx?raw=true) `blue` |

## Try changing one number

On slide **3** of the [consulting deck](./docs/showcase/consult.pptx?raw=true), select the line chart and choose **Edit Data**. Change cell `C5` from `3600` to `3900`. The last point on the green line moves up and its label changes. The animation shows the worksheet values on the left and the chart in WPS on the right.

![The Q4 forecast changes from 3,600 to 3,900 and the last point moves up with its label](./docs/showcase/edit-data.gif)

- **Text** — Titles and commentary are separate text boxes. Review them and any totals after a chart edit. To update the HTML as well, edit the outline and regenerate.
- **Tables** — Edit cells, insert rows or resize columns on slides **5** and **11**.
- **Charts** — The line, clustered column and waterfall charts on slides **3, 4 and 9** each include a workbook. The waterfall uses stacked columns. Cover artwork is an AI-generated, replaceable background image.

<details>
<summary>View four business slides with a KPI table, a waterfall, a growth figure and a process</summary>

![The consulting deck places commentary beside the table, finance highlights the total, Keynote centers the metric and Linen pairs process steps with margin notes](./docs/showcase/inside.jpg)

</details>

## Nine visual themes

![Nine variations of the same annual report cover in the order shown below](./docs/showcase/visual.jpg)

Download a complete PPTX below. Use the adjacent identifier with `--theme` to generate that design.

| Left | Center | Right |
|---|---|---|
| [Ice Fog](./docs/showcase/ice-fog.pptx?raw=true) `ice-fog` | [Mint Glass](./docs/showcase/mint-glass.pptx?raw=true) `mint-glass` | [Deep Aurora](./docs/showcase/deep-aurora.pptx?raw=true) `deep-aurora` |
| [Titanium](./docs/showcase/titanium.pptx?raw=true) `titanium` | [Amber Beacon](./docs/showcase/amber.pptx?raw=true) `amber` | [Cobalt Field](./docs/showcase/cobalt.pptx?raw=true) `cobalt` |
| [Orchid Spectrum](./docs/showcase/orchid.pptx?raw=true) `orchid` | [Rose Copper](./docs/showcase/rose.pptx?raw=true) `rose` | [Aurora Silk](./docs/showcase/aurora-silk.pptx?raw=true) `aurora-silk` |

<details>
<summary>View nine interior slides in the same order</summary>

![Examples include a trend chart, process, growth figure, channel comparison, targets, waterfall, KPI table, analysis and timeline](./docs/showcase/inside-visual.jpg)

</details>

## Four creative themes

![Light Trails, Avant Collage, Sunset Story and Liquid Chrome covers](./docs/showcase/creative.jpg)

[Light Trails](./docs/showcase/light-trails.pptx?raw=true) · [Avant Collage](./docs/showcase/avant-collage.pptx?raw=true) · [Sunset Story](./docs/showcase/sunset-story.pptx?raw=true) · [Liquid Chrome](./docs/showcase/liquid-chrome.pptx?raw=true)

Open the decks in Slide Show mode to see the light trails, paper layers, changing sunlight and metallic highlights. HTML starts entrances during the slide change. PPTX uses short transitions followed by native animations. Playback varies by application.

## Make your own

```sh
npx skills add https://github.com/Isaac-ingrid/otto-slide/tree/codex%2Flite
```

[Install otto-slide](#quick-start--installation) in a compatible agent, attach your quarterly figures and KPI table, and try this prompt.

> Use otto-slide to create a three-slide report with a cover, a quarterly line chart and a KPI table. Keep the original figures and units. Turn off slide transitions but keep the animations on each slide. Save an offline HTML version and an editable PPTX. Check that the chart has an embedded workbook and that I can edit each table cell.

To try the same Chinese outline with the default branding, run these commands from the repository root with Python 3.10+. Chrome or Edge helps measure text. Install `python-pptx` in the same environment for native charts.

```sh
python -m pip install python-pptx
python scripts/quick_start.py --fresh --content assets/annual/review.md --theme consult --out-dir report
```

Open `report/slides.pptx` or `report/index.html`. Keep `media/` beside the HTML when sharing it. Replace `--theme consult` with `--compare-business` for all six business designs or `--compare-visual` for nine visual designs. Open `report/compare.html` to compare them side by side.

<p align="center">
  <a href="#quick-start--installation">Quick Start</a> |
  <a href="#why-otto-slide">Why otto-slide</a> |
  <a href="#workflow--dual-track-modes">Workflow &amp; Modes</a> |
  <a href="#scripts--reference-guides">Scripts &amp; Guides</a> |
  <a href="#compatibility-boundaries-privacy-and-security">Compatibility &amp; Privacy</a> |
  <a href="#verification">Verification</a>
</p>

[Xiaohongshu](./docs/showcase/promo/xiaohongshu.md) · [WeChat Moments](./docs/showcase/promo/moments.md) · [Technical post](./docs/showcase/promo/tech.md) · [Download the Chinese media kit](./docs/showcase/promo/social-kit.zip?raw=true)

## Personal templates

Ask your agent to build a reusable design from a description, a built-in style, a PPTX or a screenshot. Compare three directions on the same four slides, then combine layouts and keep the result under a name.

```sh
python scripts/templates.py preview --theme keynote --accent "#075944" --background "#FAF7EF" --out-dir choices
python scripts/templates.py save Moss --base choices/1.json --cover linen --chart consult --table finance
python scripts/quick_start.py --template Moss --content assets/annual/review.md --out-dir my-report
```

Existing output directories are preserved. If the command prints `choices-002/compare.html`, open that preview and use `choices-002/1.json`, `2.json` or `3.json` from the same run. Passing `--brand` replaces the company name, footer and logo together. Omitted identity fields are cleared.

[Download a sample template](./assets/annual/pine.otto.json?raw=true). Open `choices/compare.html` to compare the designs. To reuse a combination downloaded from the page, pass its JSON file to `scripts/templates.py import`. Reference files provide visual cues. The template stores rules and any explicitly supplied branding. See the [personal template guide in Chinese](references/personal-templates.md).

## Start from a Chinese brief

Use `--style 创意 --compare` for four synchronized [creative decks](references/creative.md). Select a single design with `--theme light-trails`, `avant-collage`, `sunset-story`, or `liquid-chrome`.

```sh
python scripts/quick_start.py --brief "年终述职，轻量动效" --content assets/annual/brief.md --out-dir draft
```

Use `--transition 无` to cut directly between slides while keeping text and chart animations. For a fade between static pages, use `--transition 淡入淡出 --motion 无`. Pass both options as `无` for a static deck. Personal templates save both settings.

The [fictional retail example](assets/annual/brief.md) produces offline HTML, editable PPTX and a JSON plan. Chinese keywords select one design. Add `--compare` for three synchronized previews or `--plan-only` to inspect routing. Use UTF-8 outlines with a single # title, ## slide headings and one point per line or a pipe table per section. A scene alone generates placeholders. Use the full workflow below for custom imagery and complex charts.

Use `--remember` to persist explicit preferences after export, `--fresh` to ignore local defaults once, or `--forget` to reset. A [brand file](assets/annual/brand.json) passed with `--brand` takes priority over `.otto-brand.json` next to the outline and the saved brand path. Optional fields include name, footer, font, accent (#RRGGBB) and logo (local PNG). Short statements can share slides. Comparable values become editable bars, and native tables adapt column widths to content.

## First Look, Copy-Ready Prompts & Deliverable Scope

`otto-slide` supports **direct-finish delivery** (one-pass offline HTML stage + native editable `.pptx`) and **preview-first selection** (compare 3 distinct visual directions on identical real content, mix per-page overrides, materialize the full deck, and edit single pages by stable ID):

- **Copy-ready prompt (direct-finish executive briefing):**
  ```text
  Use otto-slide to turn the attached notes into an 8-slide executive briefing for a 10-minute live review. Lead with the decision recommendation, then show evidence and risks. Calibrate our brand blue, keep every data source intact, and deliver both offline HTML and an editable PPTX directly.
  ```
- **Copy-ready prompt (compare 3 directions before building the full deck):**
  ```text
  Build a product introduction from the attached materials with otto-slide. Show me three directions first—each displaying the cover, the most complex product page, and the conclusion—while preserving exact product names and original photos. Wait for my pick before generating the full deck.
  ```
- **Openable samples & deliverables:**
  - Quantitative research story: [`assets/previews/global-ev-sales.zh-CN.json`](./assets/previews/global-ev-sales.zh-CN.json) (`Editorial` ruled table vs. `Swiss Research` zero-baseline horizontal bars vs. `Stage` vertical columns, backed by CJK Kinsoku line-fit and multi-viewport box checks).
  - Product/editorial narrative stories: [`assets/previews/dial.zh-CN.json`](./assets/previews/dial.zh-CN.json) (3-slide specimen) and [`assets/previews/light-essay.zh-CN.json`](./assets/previews/light-essay.zh-CN.json) (6-slide visual essay combining full-bleed cover, pure-text pause, single-photo right-anchored framing, and side-by-side dual-image comparison using local AI-generated schematic JPGs; omits images gracefully via typographic fallback).
  - 15 anti-slop base layouts & 3-state specimens: [`assets/layouts/s01-editorial-cover.html`](./assets/layouts/s01-editorial-cover.html) through [`assets/layouts/s15-minimal-thesis.html`](./assets/layouts/s15-minimal-thesis.html) (including magazine spread `s12`, product spotlight `s13`, full-bleed photo `s14`, minimal thesis `s15`, and [`assets/layouts/specimens/catalog.json`](./assets/layouts/specimens/catalog.json)).
  - Deliverables: offline single-file `web/index.html` (dual-window presenter console, inline proofreading, zero-letterbox print PDF), editable native `dist/deck.pptx`, or `3:4` portrait image packs (`Pillow`).

## Quick Start & Installation

The test suite below requires the full development checkout.

### 1. Probe runtime capabilities & run a read-only check

Tier 0 requires **Python 3.10+ standard library only** (`python` or `py -3` on Windows, `python3` on macOS/Linux) with zero `pip` or `npm` packages. From the repository root:

```bash
python scripts/doctor.py --json
python -m unittest discover -s tests -p "test_*.py" -v
```

**Done when:** `doctor.py` prints the local `predicted_pptx_mode` (`dom-cdp` / `dom-playwright` / `static-ooxml`) and the test runner exits with code `0` and zero failures (`OK`, or `OK (skipped=...)`).

### 2. Configuration

**No extra configuration or API keys are required** for Tier 0 (`doctor.py`, `verify_contrast.py`, `extract_pptx_lite.py`, `preview_styles.py`, `deck_shell.py`, `lint_deck.py`) or native OOXML `.pptx` compilation (`html_to_pptx.py` automatically uses local Chrome/Edge over zero-dependency loopback CDP when available, or falls back to static layout estimation). Optional environment variables (`GEMINI_API_KEY` or `OPENAI_API_KEY`) are read only if you invoke `scripts/gen_image_api.py generate` for Track B image generation when your host agent lacks a built-in image tool.

### 3. Install into your coding agent

**Lightweight installation**  Run this command from your project folder with Node.js and Git installed. Choose your agent and installation scope when prompted.

```bash
npx skills add https://github.com/Isaac-ingrid/otto-slide/tree/codex%2Flite
```

**Manual installation**  [Download the ZIP](https://isaac-ingrid.github.io/otto-slide/otto-slide.zip) or use the [backup link](https://raw.githubusercontent.com/Isaac-ingrid/otto-slide/codex/quick-start/docs/otto-slide.zip). For Codex, extract the whole otto-slide folder into your project's `.agents/skills/`. Check that `.agents/skills/otto-slide/SKILL.md` exists, then start a new conversation.

**Full installation**  Clone the repository into your agent's skills directory.

```bash
git clone https://github.com/Isaac-ingrid/otto-slide.git
```

> [!NOTE]
> `npx` is only an optional installer convenience (requires Node.js); `otto-slide` itself runs on Python 3.10+ without Node.js.

### 4. Compare 3 story directions, materialize, edit a single slide, or assemble the 15-layout starter

1. **3 × 3 same-story preview → consistency-verified materialization → single-page incremental edit → native `.pptx`** (`--story` runs on `16:9`: fixed 3 slides for `comparison` & `process`, variable `3–12` slides for `narrative` with `--board-pages id1,id2,id3` override and full-deck overview audit; general `deck_shell.py` & cover previews support `16:9`, `3:4`, `9:16`, and `1:1`):

```bash
# Render 3x3 same-story comparison board + base64-free contract JSON (input/image SHA-256 digests, layout geometry, CJK line-fit)
python scripts/preview_styles.py --story assets/previews/light-essay.zh-CN.json --out preview/light-essay.html --json

# Materialize Editorial (verifies preview matches current story/image bytes; rejects stale previews with exact diffs)
python scripts/deck_shell.py --from-story-preview preview/light-essay.json \
  --story assets/previews/light-essay.zh-CN.json --select editorial --out web/index.html --json

# Update Page 04 only (unaffected fragments keep identical SHA-256; shared-scene changes report stale pages; manual edits block overwrites)
python scripts/deck_shell.py --slides-dir web/slides --theme web/theme.json \
  --story assets/previews/light-essay.zh-CN.json --update-page compare-04 --out web/index.html --json

# Run offline static lint, native editable PPTX compilation, and 4-layer parity verification (preview / html_stage / pptx_structure / office_render)
python scripts/lint_deck.py web/index.html --offline --strict-svg
python scripts/html_to_pptx.py --html web/index.html --out dist/light-essay.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/light-essay.pptx --out-dir verify
```

> [!NOTE]
> **Asset rules & no-browser fallback:** Story mode accepts local PNG/JPEG/GIF files (relative or absolute paths, `<= 8 MiB` offline budget) or valid base64 Data URIs (no remote HTTP/HTTPS URLs; never mutates original user images; non-photographic schematics are labeled AI-generated). Without a local browser, `preview_styles.py --story --no-browser` and `deck_shell.py --no-browser` run conservative static capacity checks (headlines, captions, body copy, footers) and report `degraded_static_only` with `dom_fit: "skipped"` in `verification_layers`; `html_to_pptx.py --no-browser` compiles via `static-ooxml`; and `verify_deck.py --skip-render` reports both `tier_status` and `verification_layers` with `browser_screenshots` and `office_render` marked `skipped`.

2. **Narrative/visual-style boards or the 15-slide anti-slop starter deck** (`assets/layouts/s01..s15.html`):

```bash
python scripts/preview_styles.py --story assets/previews/dial.zh-CN.json --out preview/dial-options.html
python scripts/preview_styles.py --visual-styles --title "From Cloud Prompt to Local Workspace" --out preview/visual-styles.html

python scripts/verify_contrast.py --export-theme corporate:paired > web/theme.json
python scripts/deck_shell.py --slides-dir assets/layouts --theme web/theme.json --out web/starter.html
python scripts/lint_deck.py web/starter.html --offline --strict-svg
python scripts/html_to_pptx.py --html web/starter.html --out dist/starter.pptx --audit
```

Enlarge a story slide and use ← / → to browse the deck or A / B / C to compare the same slide. Previewing a style leaves your choices unchanged. Set **Deck style**, then use **Slide style** for individual exceptions or **Match deck** to clear one. Use **Copy selection flags** and replace `--select editorial` in the example above with the copied flags. If clipboard access fails, copy the selected text manually. Refreshing or closing the page clears your choices.

Open `preview/light-essay.html`, `preview/dial-options.html`, or `preview/visual-styles.html` offline. Story previews and assembled slides share the same canonical `1920×1080` page renderer; `--visual-styles` renders all 9 `16:9` gradient presets (`ice-fog`, `mint-glass`, `deep-aurora`, `titanium`, `amber`, `cobalt`, `orchid`, `rose`, and opt-in dark 3D silk `aurora-silk`) across `cover / diagram / reading` roles with one-click `theme.json` copy. The EV sample uses approximate [IEA Global EV Outlook 2025](https://www.iea.org/reports/global-ev-outlook-2025/executive-summary/) figures.

### Choose a layout family

The three [Chinese sample decks](assets/layouts/editions/) cover all 15 layouts in eight pages each of ceramics, product design and coastal photography. Each fragment selects a style with `base_layout` (s01 to s15), followed by `assets/layouts/editions.css` and local overrides. Photos are AI illustrations. With Chrome or Edge installed, build the gallery and open `preview/editions/index.html` to compare pages, play decks and download editable PPTX files.

```bash
python scripts/preview_editions.py --out-dir preview/editions
```

Compare synchronized playback, advance automatically or switch to a static overview. Press R to replay. Themes can set `edition_motion` to `clay`, `dial` or `coast`. The player respects reduced motion. The preview script adds native PPTX transitions, box reveals, wheel and wipe builds, and picture scaling. Pictures start slightly oversized in edit view and settle into place in the slide show. Wheel and wipe effects approximate SVG tracing.

Run `python scripts/preview_study.py --out-dir preview/study` to build the nine matching themes. Open `preview/study/index.html` for each editable deck. The automatic sequence in `slides.pptx` keeps labels, units and values together. In `sync.pptx` all entrances start together with a 520 ms fade.

**Six annual reviews** share the fictional retail example in `assets/annual/report.json`. With `python-pptx>=1.0.2` and Chrome or Edge installed, run `python scripts/annual_samples.py --out-dir preview/annual` and open `preview/annual/index.html`. Each 14-slide presentation includes three native charts backed by embedded workbooks and three tables. For a side-by-side review choose a new output directory, append `--before preview/annual` and open the new `compare.html`. The bridge on slide 11 uses stacked columns. Update offsets and totals alongside the increments. Review written conclusions and line breaks when changing data.

**Paper** pairs warm white, red accents and static typography across 15 report, editorial and product examples. **Orbit** opens with rotating curves, ambient light and a pointer glow. Slides 5–8 switch off the moving backdrop and pointer glow for reading. Both sets use 16:9.

```bash
python scripts/deck_shell.py --slides-dir assets/layouts --theme assets/themes/paper.json --out preview/paper/index.html
python scripts/deck_shell.py --slides-dir assets/visual-styles/layouts --theme assets/themes/orbit.json --out preview/orbit/index.html
```

Copy the fragments and theme you need. The assembler embeds the bundled AI illustrations of the dial and coast. Replace sample text, figures and images before delivery. Share the entire Orbit output folder to include its static backgrounds in `media/`.

Open `web/index.html` in any browser (`Arrow` keys, single-click, or touch swipe to navigate, `E` for inline proofreading with clean HTML export, `P` for the `BroadcastChannel` dual-window presenter console with live timer and next-slide preview, `B` for audience blackout, `Z` or `Alt/Ctrl+Click` to zoom opt-in `[data-lightbox]` figures without hijacking page clicks, `O` for the ID-safe thumbnail overview grid, `S` for the speaker notes HUD, `Ctrl/Cmd+P` for zero-letterbox `16:9` PDF export). Or prompt your agent in plain language:

```text
Build a 6-slide 16:9 architecture review deck for our DAG dependency gate using otto-slide Track A (no image API) with an inverse chapter divider and inline data-icon badges, verify offline contrast and SVG geometry, and export an editable .pptx.
```

```text
Create a 5-card 3:4 portrait social deck introducing Otto Prompt UI with brand-first OKLCH colors and non-cliché art direction, and export the final 1080x1440 image bundle.
```

```text
Overhaul legacy-q3.pptx into a clean 16:9 briefing while keeping every original data table, speaker note, and embedded product photo intact.
```

## Why otto-slide

AI-generated slide decks often fail in two opposite ways: code-only generators tend to produce repetitive three-column gray card walls with unreadable `12px` diagram labels and washed-out pastel text, while image-only generators bake headlines into flat pixels that cannot be edited in PowerPoint or Keynote. `otto-slide` separates visual routing and backs both paths with deterministic local scripts:

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <strong>1. Topic-driven visual routing &amp; optical craft</strong><br>
      Route engineering and data decks to Track A (15 anti-slop &amp; editorial/photo layouts <code>s01..s15</code> + 9 opt-in dual-spectrum <code>visual_style</code> presets with layouts <code>s01..s08</code> across Aurora/Spatial/Pulse/Silk plates, optional dark-stage <code>ambient: "webgl-silk"</code> 3D silk ribbons, 2.5D spatial stacks, radial gauges, direct-callout curves &amp; offline SVG QR closing slides, 52 SVG diagram types, and 96 monochrome/duotone <code>data-icon</code> symbols), brand keynotes to Track B, or combine both in Hybrid Track C.
    </td>
    <td width="50%" valign="top">
      <strong>2. 16×8 WCAG matrix &amp; OKLCH hue lock</strong><br>
      8 dark and 8 light skins paired with 8 categorical palettes (<code>1,024</code> swatch pairs + <code>80</code> role checks + <code>128</code> semantic <code>--status-ok/warn/danger/info</code> checks at <code>&ge; 4.65:1</code>), dual-spectrum <code>--accent-2</code> contrast gates, hue-preserving OKLCH brand calibration, and paired <code>variant: "inverse"</code> chapter dividers.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>3. Controlled motion, Signature Moments &amp; spotlight focus</strong><br>
      Static-first stage (<code>motion: "none"</code> by default); opt into <code>"refined"</code> for <code>seam-sweep</code>, <code>spatial-explode</code>, and <code>pulse-packet</code> Signature Moments (with deterministic <code>.is-final</code> capture/print freeze), cross-slide HTML &amp; SVG <code>data-morph-id</code> transitions, <code>data-focus-step</code> + <code>data-step-callout</code> causal callouts, and <code>data-count-up</code> KPI easing.
    </td>
    <td width="50%" valign="top">
      <strong>4. 3-tier native editable .pptx compiler &amp; surface fidelity</strong><br>
      <code>html_to_pptx.py</code> resolves live geometry via <code>dom-playwright</code>, zero-package local Chrome <code>dom-cdp</code>, or <code>static-ooxml</code>—compiling bottom-layer <code>.vs-panel</code> glass cards, specular top rims, <code>.vs-seam</code> light seams &amp; <code>.vs-metric-pill</code> capsules alongside editable text, tables, curved SVG <code>&lt;path&gt;</code>s, <code>!!morph</code> pairs, and <code>--expand-click-steps</code> builds.
    </td>
  </tr>
</table>

### Common Slide Pitfalls vs. `otto-slide` Gates

| Typical ad-hoc AI slide generation | `otto-slide` deterministic pipeline |
| --- | --- |
| Mixes brand hexes linearly with white/black, washing brand reds into pink or yellows into muddy brown. | `_color_oklch.py` locks perceptual hue angle in OKLCH and binary-searches lightness to meet WCAG `4.5:1`. |
| Outputs `11–14px` diagram micro-text or lets SVG labels strike through dashed baselines and box borders. | `lint_deck.py` warns on `< 18px` micro-text and blocks 4D SVG collisions (text-text, text-line, text-border, out-of-viewBox). |
| Embeds text-baked draft images directly into HTML or flattens curved icons and diagrams into raster PNGs. | Blocks `assets/reference/sN.png` embeds; compiles text, tables, and curved Bézier/arc SVG `<path>`s into native DrawingML shapes. |
| Leaks web app UI chrome (`<input>`, `<select>`, top navbars) or full-width `｜` pipe characters into slide titles. | Fails closed on interactive form tags, `｜` heading separators, `<feTurbulence>` filters, duplicate IDs, and contrast drops. |

### Verified Local Gate Output

```text
$ python scripts/verify_contrast.py --matrix
OK contrast matrix: 1024 palette pairs + 80 role checks, min 4.65:1 (threshold 4.5:1, 0 failure(s))

$ python scripts/doctor.py
otto-slide doctor (Python 3.14.6 on win32)
  Tier 0 (stdlib HTML / WCAG / SVG / PPTX-extract): READY
  Tier 1 Media (Pillow):                            READY
  Tier 1 Native PPTX (dom-cdp):      READY
  Browser binary:                                   C:\Program Files\Google\Chrome\Application\chrome.exe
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
| **Track A · Editorial & SVG** | Architecture reviews, executive memos, coursework, product narratives, or zero-API environments | 15 Swiss/editorial/photo layouts (`s01..s15`) + 9 opt-in `16:9` `visual_style` presets (`s01..s08`) + `16×8` WCAG/OKLCH skins + 96 `data-icon` symbols + 52 SVG diagram types | [`references/track-a-editorial-svg.md`](./references/track-a-editorial-svg.md), [`references/story-cjk-and-layouts.md`](./references/story-cjk-and-layouts.md) |
| **Track B · Art-Directed Master** | Product keynotes, narrative talks, story decks, `3:4` portrait social card bundles | Named art genres + brand-first card + master `s1.png` camera-angle derivation + 4-way restoration | [`references/track-b-art-direction.md`](./references/track-b-art-direction.md) |
| **Track C · Hybrid Roadshow** | Technical launches and pitch decks needing both brand atmosphere and exact diagrams | Art-directed full-bleed cover/chapter plates + matching-palette SVG architecture and chart slides | Both Track A & Track B guides |

## Scripts & Reference Guides

| Script / Guide | Tier | Role |
| --- | --- | --- |
| [`scripts/doctor.py`](./scripts/doctor.py) | Tier 0 (stdlib) | Probe Python packages, `pptx_mode` (`dom-playwright` / `dom-cdp` / `static-ooxml`), browser/LibreOffice binaries, and redacted image API status |
| [`scripts/verify_contrast.py`](./scripts/verify_contrast.py) | Tier 0 (stdlib) | Audit `16×8` WCAG 2.x + semantic status matrix, OKLCH `--brand-color`, `--variant inverse`, or `--export-theme` JSON |
| [`scripts/extract_pptx_lite.py`](./scripts/extract_pptx_lite.py) | Tier 0 (stdlib) | Unpack legacy `.pptx` titles, paragraphs, tables, speaker notes, and deduplicated media via `zipfile` + XML |
| [`scripts/preview_styles.py`](./scripts/preview_styles.py) | Tier 0 (stdlib) | Render 3 HTML cover options, `3 × 3` `--story` comparisons, or `9 × 8` `--visual-styles` eight-page boards |
| [`scripts/gen_image_api.py`](./scripts/gen_image_api.py) | Tier 0 (stdlib) | Optional host-neutral image CLI (`GEMINI_API_KEY` or `OPENAI_API_KEY`) with `--ref` and `--dry-run` |
| [`scripts/deck_shell.py`](./scripts/deck_shell.py) | Tier 0 (stdlib) | Assemble `s01..sNN.html` + `theme.json` into offline `web/index.html` (`data-icon` mono/duotone, `<svg data-qr>` offline QR, `E` proofreading, `2px` progress bar, `P` dual-window presenter, `B` blackout, `data-lightbox`, `O` grid, `S` notes, print PDF) |
| [`scripts/lint_deck.py`](./scripts/lint_deck.py) | Tier 0 (stdlib) | Enforce offline safety, 4D SVG geometry collisions, `< 18px` micro-text warnings, semantic token contrast, copy density, and anti-slop rules |
| [`scripts/html_to_pptx.py`](./scripts/html_to_pptx.py) | Tier 0 / Tier 1 | 3-tier OOXML `.pptx` compiler (`dom-playwright` -> zero-dep `dom-cdp` -> `static-ooxml`) with curved SVG paths, HTML/SVG `!!morph`, `font_style` themes, and `--expand-click-steps` |
| [`scripts/verify_deck.py`](./scripts/verify_deck.py) | Tier 0 / Tier 1 | Verify HTML ↔ `.pptx` structure, shape overlaps, and editable slide copy parity; capture headless PNG screenshots via Playwright or zero-dep CDP |
| [`scripts/media_tools.py`](./scripts/media_tools.py) | Tier 1 (`Pillow`) | `brand-ref`, `prepare-ref`, `stitch`, `crop` (masks, edge fades, matte bg, bleed CSS), `sheet-slice`, `export-images` |
| [`scripts/measure_slide_layout.py`](./scripts/measure_slide_layout.py) | Tier 1 (`Pillow`) | Measure Stage-1 draft colors, texture energy (`backdrop_recommendation`), bounding boxes, and font heights |
| [`assets/icons/catalog.json`](./assets/icons/catalog.json) | Asset (MIT) | 96 monochrome & duotone `24×24` `currentColor` icons with optical stroke scaling (`python scripts/_icon_catalog.py --list`) |
| [`references/story-cjk-and-layouts.md`](./references/story-cjk-and-layouts.md) | Reference | Scenario narrative mapping, story contract (`comparison` / `process` / `narrative`), CJK 4-step fit ladder, and `s01..s15` layout fallbacks |
| [`references/visual-styles.md`](./references/visual-styles.md) | Reference | 9 opt-in dual-spectrum `16:9` gradient presets, 8 optical/spatial/telemetry layouts (`s01..s08`), PPTX vector surface fidelity, and Signature Moments |
| [`references/restore-and-pptx.md`](./references/restore-and-pptx.md) | Reference | Multi-ratio canvas math (`2px = 1pt`), 4-way asset routing, 3-tier OOXML compilation, and HTML/SVG Morph contract |
| [`references/failure-modes-and-gates.md`](./references/failure-modes-and-gates.md) | Reference | 10 presentation failure modes (`P0`–`P2`) and mandatory pre-delivery gate commands |

<details>
<summary>Expand: Optional Tier 1 setup &amp; common media / PPTX CLI commands</summary>

```bash
# Inspect all 96 built-in data-icon names by category or render a duotone + halo SVG snippet (zero dependencies)
python scripts/_icon_catalog.py --list
python scripts/_icon_catalog.py --render oauth-key --variant duotone --frame halo

# Compile HTML + curved SVG diagrams to editable .pptx (uses local Chrome CDP automatically if Playwright is absent)
python scripts/html_to_pptx.py --html web/index.html --out dist/deck.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify

# Optional: expand click-reveal and data-focus-step spotlight steps into progressive PPTX frames, or bake per-slide frozen WebGL silk backgrounds
python scripts/html_to_pptx.py --html web/index.html --expand-click-steps --out dist/deck-progressive.pptx --audit
python scripts/html_to_pptx.py --html web/index.html --bake-ambient-bg --text-grouping block --out dist/deck-silk.pptx --audit

# Optional Tier 1 packages for raster draft measurement, cropping, and overview contact sheets
pip install pillow playwright
playwright install chromium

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
| **Tier 0 runtime** | Python 3.10+ standard library only; zero `pip` or `npm` packages required (includes `dom-cdp` live DOM measurement when local Chrome/Edge/Chromium is present) |
| **Tier 1 runtime** | `Pillow` unlocks raster measurement, cropping, contact-sheet stitching, and image-pack export; `playwright` optionally provides managed Chromium |
| **Windows** | Verified on Windows (Python 3.14 + Pillow 13 + local Chrome CDP) across the full unit test suite (including narrative photo framing, 6-page photo essay, stale-preview & partial-update guards) |
| **macOS / Linux** | Built on cross-platform `pathlib`, UTF-8 stdio, and standard browser/LibreOffice discovery paths (native machine verification pending) |

### Data Privacy & Write Boundaries

- **Local-only by default:** Contrast verification, legacy `.pptx` extraction, style previewing, HTML assembly, linting, loopback `127.0.0.1` CDP DOM measurement, and `.pptx` compilation execute locally with zero telemetry.
- **Explicit network & secret boundary:** Outbound network calls happen only when you explicitly run `scripts/gen_image_api.py generate` with `GEMINI_API_KEY` / `GOOGLE_API_KEY` or `OPENAI_API_KEY` / `OTTO_IMAGE_API_KEY` set in your environment. `doctor.py` and `--dry-run` redact all secret values.
- **Safe write scope:** Scripts write only to caller-specified output paths and require confirmation before overwriting existing user deliverables.

### When Not to Use `otto-slide` (Sibling Skill Handoffs)

- **Single standalone technical diagram or interactive 68-component catalog** → use **`otto-diagram-studio`**.
- **Multi-page web applications, interactive forms, or live app UI refactoring** → use **`otto-ui-craft`**.
- **Frontend UI prompt rewriting and bilingual UI terminology lookup** → use **`otto-prompt-ui`**.
- **Fact-preserving prose line-editing and de-hype copyediting** → use **`otto-humanize`**.

## Verification

Run the regression suite (Tier 0 stdlib + CJK Kinsoku/4-step line-fit &amp; shared story preview-to-PPTX/single-page update + `comparison`/`process`/`narrative` kinds + narrative photo attribution/framing &amp; 6-page dual-image essay + stale-preview/shared-scene/conflict guards &amp; 4-layer verification + OKLCH/15+8 layouts + 9 visual presets &amp; opt-in WebGL silk/per-slide baked backgrounds + 96-icon mono/duotone curved SVG OOXML + PPTX surface vector fidelity + offline QR + SVG Morph/Signature Moments/spotlight/proofreading/presenter/step expansion):

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

If `otto-skill-creator` is present in the parent `otto-skills` directory, run the public specification and sibling trigger-conflict audit:

```bash
python ../otto-skill-creator/scripts/validate_skill.py . --public --strict --weak-model --universal --sibling-root ..
```

## License & Attribution

Released under the [MIT License](./LICENSE). See [`THIRD_PARTY_LICENSES.txt`](./THIRD_PARTY_LICENSES.txt) for upstream MIT attributions (`oil-slide`, `otto-diagram-studio`, `diagram-design`, `Tabler Icons`, `oil-ui`, and `daisyUI`).
