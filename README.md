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

**Host-neutral Agent Skill for building and overhauling multi-slide presentations and social card decks (`16:9`, `3:4`, `9:16`, `1:1`).** `otto-slide` pairs Swiss-grid typography, `16×8` WCAG & OKLCH-calibrated palettes, 8 opt-in `16:9` gradient `visual_style` plates, 96 build-time monochrome/duotone vector icons, and 52 single-focal SVG diagram types (**Track A**) with art-directed master-image derivation and editable `.pptx` compilation (**Track B** and **Hybrid Track C**).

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

**Done when:** the test runner exits with code `0` and reports zero failures (`OK`, or `OK (skipped=...)` when optional Tier 1 packages such as `Pillow` or `playwright` are not installed).

### 2. Configuration

**No extra configuration or API keys are required** for Tier 0 (`doctor.py`, `verify_contrast.py`, `extract_pptx_lite.py`, `preview_styles.py`, `deck_shell.py`, `lint_deck.py`) or native OOXML `.pptx` compilation (`html_to_pptx.py` automatically uses local Chrome/Edge over zero-dependency loopback CDP when available, or falls back to static layout estimation). Optional environment variables (`GEMINI_API_KEY` or `OPENAI_API_KEY`) are read only if you invoke `scripts/gen_image_api.py generate` for Track B image generation when your host agent lacks a built-in image tool.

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

Assemble the shipped 11-slide starter deck (`assets/layouts/s01..s11.html`, including paired inverse-polarity chapter dividers, before/after deltas, milestone rails, annotated CLI receipts, `3:4`-ready editorial cards, high-whitespace thesis quotes, and `2×2` vector quadrant matrices) and run offline gates using pure Python stdlib:

```bash
python scripts/preview_styles.py \
  --title "Deterministic Agent Orchestration" \
  --subtitle "Optimistic-locked DAG state gates and dual-runtime verification" \
  --metric "4.8x" --metric-label "Faster Turnaround" \
  --brand-color "#FFE600" \
  --out preview/style-options.html

python scripts/verify_contrast.py --export-theme corporate:paired > web/theme.json
python scripts/deck_shell.py --slides-dir assets/layouts --theme web/theme.json --out web/index.html
python scripts/lint_deck.py web/index.html --offline --strict-svg
python scripts/html_to_pptx.py --html web/index.html --out dist/starter.pptx --audit
```

To judge interior pages alongside the cover, try the **3 × 3 story preview** or the **9 × 3 `visual_style` triptych board** (16:9 only):

```bash
python scripts/preview_styles.py --story assets/previews/global-ev-sales.zh-CN.json --out preview/story-options.html
python scripts/preview_styles.py --visual-styles --title "From Cloud Prompt to Local Workspace" --out preview/visual-styles.html
```

Open `preview/story-options.html` or `preview/visual-styles.html` offline. Each `--story` direction uses the same cover, evidence, and conclusion content; `--visual-styles` renders all 9 `16:9` gradient presets (`ice-fog`, `mint-glass`, `deep-aurora`, `titanium`, `amber`, `cobalt`, `orchid`, `rose`, and dark 3D silk `aurora-silk`) across `cover / diagram / reading` roles with one-click `theme.json` copy (hand-written offline 3D WebGL silk ribbons and calm frosted glass are strictly opt-in per eligible dark slide via `"ambient": "webgl-silk"`, injecting 0 bytes by default and preserving light/custom slide backgrounds across screen and print). To use your own story content, copy the [sample JSON](assets/previews/global-ev-sales.zh-CN.json) and replace the copy and 2–4 nonnegative observations (`highlight` is a zero-based index). Keep slide copy short. The sample uses [IEA Global EV Outlook 2025](https://www.iea.org/reports/global-ev-outlook-2025/executive-summary/) figures. Copy `options[].theme` from the sibling JSON after choosing a direction; preview boards are not deck or PPTX export inputs.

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
      Route engineering and data decks to Track A (11 anti-slop layouts <code>s01..s11</code> + 9 opt-in dual-spectrum <code>visual_style</code> presets with layouts <code>s01..s08</code> across Aurora/Spatial/Pulse/Silk plates, optional dark-stage <code>ambient: "webgl-silk"</code> 3D silk ribbons, 2.5D spatial stacks, radial gauges, direct-callout curves &amp; offline SVG QR closing slides, 52 SVG diagram types, and 96 monochrome/duotone <code>data-icon</code> symbols), brand keynotes to Track B, or combine both in Hybrid Track C.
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
| **Track A · Editorial & SVG** | Architecture reviews, postmortems, coursework, data memos, or zero-API environments | 11 Swiss/editorial layouts (`s01..s11`) + 8 opt-in `16:9` `visual_style` presets (`s01..s08`) + `16×8` WCAG/OKLCH skins + 96 `data-icon` symbols + 52 SVG diagram types | [`references/track-a-editorial-svg.md`](./references/track-a-editorial-svg.md) |
| **Track B · Art-Directed Master** | Product keynotes, narrative talks, story decks, `3:4` portrait social card bundles | Named art genres + brand-first card + master `s1.png` camera-angle derivation + 4-way restoration | [`references/track-b-art-direction.md`](./references/track-b-art-direction.md) |
| **Track C · Hybrid Roadshow** | Technical launches and pitch decks needing both brand atmosphere and exact diagrams | Art-directed full-bleed cover/chapter plates + matching-palette SVG architecture and chart slides | Both Track A & Track B guides |

## Scripts & Reference Guides

| Script / Guide | Tier | Role |
| --- | --- | --- |
| [`scripts/doctor.py`](./scripts/doctor.py) | Tier 0 (stdlib) | Probe Python packages, `pptx_mode` (`dom-playwright` / `dom-cdp` / `static-ooxml`), browser/LibreOffice binaries, and redacted image API status |
| [`scripts/verify_contrast.py`](./scripts/verify_contrast.py) | Tier 0 (stdlib) | Audit `16×8` WCAG 2.x + semantic status matrix, OKLCH `--brand-color`, `--variant inverse`, or `--export-theme` JSON |
| [`scripts/extract_pptx_lite.py`](./scripts/extract_pptx_lite.py) | Tier 0 (stdlib) | Unpack legacy `.pptx` titles, paragraphs, tables, speaker notes, and deduplicated media via `zipfile` + XML |
| [`scripts/preview_styles.py`](./scripts/preview_styles.py) | Tier 0 (stdlib) | Render 3 HTML cover options, `3 × 3` `--story` comparisons, or `8 × 3` `--visual-styles` triptych boards |
| [`scripts/gen_image_api.py`](./scripts/gen_image_api.py) | Tier 0 (stdlib) | Optional host-neutral image CLI (`GEMINI_API_KEY` or `OPENAI_API_KEY`) with `--ref` and `--dry-run` |
| [`scripts/deck_shell.py`](./scripts/deck_shell.py) | Tier 0 (stdlib) | Assemble `s01..sNN.html` + `theme.json` into offline `web/index.html` (`data-icon` mono/duotone, `<svg data-qr>` offline QR, `E` proofreading, `2px` progress bar, `P` dual-window presenter, `B` blackout, `data-lightbox`, `O` grid, `S` notes, print PDF) |
| [`scripts/lint_deck.py`](./scripts/lint_deck.py) | Tier 0 (stdlib) | Enforce offline safety, 4D SVG geometry collisions, `< 18px` micro-text warnings, semantic token contrast, copy density, and anti-slop rules |
| [`scripts/html_to_pptx.py`](./scripts/html_to_pptx.py) | Tier 0 / Tier 1 | 3-tier OOXML `.pptx` compiler (`dom-playwright` -> zero-dep `dom-cdp` -> `static-ooxml`) with curved SVG paths, HTML/SVG `!!morph`, `font_style` themes, and `--expand-click-steps` |
| [`scripts/verify_deck.py`](./scripts/verify_deck.py) | Tier 0 / Tier 1 | Verify HTML ↔ `.pptx` structure, shape overlaps, and editable slide copy parity; capture headless PNG screenshots via Playwright or zero-dep CDP |
| [`scripts/media_tools.py`](./scripts/media_tools.py) | Tier 1 (`Pillow`) | `brand-ref`, `prepare-ref`, `stitch`, `crop` (masks, edge fades, matte bg, bleed CSS), `sheet-slice`, `export-images` |
| [`scripts/measure_slide_layout.py`](./scripts/measure_slide_layout.py) | Tier 1 (`Pillow`) | Measure Stage-1 draft colors, texture energy (`backdrop_recommendation`), bounding boxes, and font heights |
| [`assets/icons/catalog.json`](./assets/icons/catalog.json) | Asset (MIT) | 96 monochrome & duotone `24×24` `currentColor` icons with optical stroke scaling (`python scripts/_icon_catalog.py --list`) |
| [`references/visual-styles.md`](./references/visual-styles.md) | Reference | 8 opt-in dual-spectrum `16:9` gradient presets, 8 optical/spatial/telemetry layouts (`s01..s08`), PPTX vector surface fidelity, and Signature Moments |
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
| **Windows** | Verified on Windows (Python 3.14 + Pillow 13 + local Chrome CDP + `uv` offline Playwright/Chromium) across all 77 unit tests |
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

Run the full 77-test suite (Tier 0 stdlib + OKLCH/11+8 layouts + 9 visual presets & opt-in WebGL silk/per-slide baked backgrounds + 96-icon mono/duotone curved SVG OOXML + PPTX surface vector fidelity + offline QR + SVG Morph/Signature Moments/spotlight/proofreading/presenter/step expansion):

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

If `otto-skill-creator` is present in the parent `otto-skills` directory, run the public specification and sibling trigger-conflict audit:

```bash
python ../otto-skill-creator/scripts/validate_skill.py . --public --strict --weak-model --universal --sibling-root ..
```

## License & Attribution

Released under the [MIT License](./LICENSE). See [`THIRD_PARTY_LICENSES.txt`](./THIRD_PARTY_LICENSES.txt) for upstream MIT attributions (`oil-slide`, `otto-diagram-studio`, `diagram-design`, `Tabler Icons`, `oil-ui`, and `daisyUI`).
