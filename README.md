<p align="right">
  <strong>English</strong> | <a href="./README.zh-CN.md">简体中文</a> | <a href="./SKILL.md">SKILL.md</a> | <a href="./LICENSE">MIT License</a>
</p>

# otto-slide

Give a skills-compatible agent—or the built-in local browser Studio—an outline, legacy PPTX, or Word/Excel/PDF files. otto-slide turns them into an **offline HTML presentation** and an **editable PowerPoint deck**. Fully MIT open-source and 100% local.

[Download a three-slide sample](https://isaac-ingrid.github.io/otto-slide/demo.pptx) · [Quick start](#quick-start) · [Build your own template](#build-your-own-template) · [Local Studio UI](#local-studio-ui) · [Compare 19 designs](#one-report-19-designs)

![HTML playback of the same report in Linen on the left and Cobalt Field on the right](./docs/showcase/motion.gif)

## Quick start

You’ll need Python 3.10+. Install the lite edition with Node.js and Git, or follow the [manual ZIP instructions in Chinese](https://isaac-ingrid.github.io/otto-slide/).

```sh
npx skills add https://github.com/Isaac-ingrid/otto-slide/tree/codex%2Flite
```

Open a new chat in the same project and send this message:

> Use otto-slide to check the installation and generate the built-in three-slide Chinese bookstore demo, 《街区书店经营回顾》. You may install python-pptx in the current Python environment if missing. Export offline HTML and editable PPTX. Verify the chart workbook on slide 2 and the table on slide 3.

Omit the second sentence to skip dependency installation; charts will still export as editable shapes and text. [Use your own data](./docs/usage.md).

## Build your own template

You aren’t limited to the 19 built-in themes. Generate three candidate styles from a **short text brief, brand colors & logo, an existing PPTX/POTX, or a reference screenshot**, mix and match layouts per slide role, save it as a reusable personal template, and export an anonymized JSON for teammates.

Prompt your agent directly:

> Design a reusable monthly-report template for me: warm white background, dark green accent, Keynote minimal feel, subtle motion. Show me three options first, then save my pick so future decks reuse it automatically.

Or run the CLI directly:

```sh
# 1. Preview 3 candidates from a brief, legacy PPTX, or reference image (--brief / --brand / --reference)
python scripts/templates.py preview --theme keynote --accent "#075944" --background "#FAF7EF" --out-dir choices
python scripts/templates.py preview --reference company.pptx --out-dir from-slides

# 2. Compare in choices/compare.html, mix roles, and save your template
python scripts/templates.py save Moss --base choices/1.json --cover linen --chart consult --table finance

# 3. Reuse on future decks (or export anonymized JSON for teammates)
python scripts/quick_start.py --template Moss --content assets/annual/review.md --out-dir my-report
python scripts/templates.py export Moss team.otto.json --anonymous
```

Try the built-in [Pine sample template](./assets/annual/pine.otto.json?raw=true) or read the [personal template guide](./references/personal-templates.md).

## Local Studio UI

Prefer a visual interface? Launch the open-source local workbench in your browser (100% local, zero cloud uploads):

1. **Launch Studio**: Run `python scripts/studio.py` from the repository root (opens automatically in your browser; run `python scripts/doctor.py --smoke --json` to check optional Word/Excel/PDF and native-chart packages).
2. **Drop files or try the sample**: Drag **Word (`.docx`), Excel (`.xlsx`), PDF, legacy PPTX, Markdown, CSV, or images** into the editor—or click the sample button—and choose style, density, and motion on the right.
3. **Preview & tweak per slide**: Click preview or direct PPTX export, step through slides, switch any slide’s layout, or open inline proofreading and targeted edits.
4. **Download by audience**: Keep `deck.json` and `project.zip` for future edits, and send the sanitized `share.zip` (speaker notes & draft metadata stripped) or editable PPTX externally.

![Local Studio workbench: drag and drop Word, Excel, PPTX, PDF, and images with live style, density, and motion settings](./docs/showcase/studio-input.jpg)

![Studio export and slide-by-slide preview: multi-theme comparison, single-slide layout switching, inline proofreading, and one-click sanitized share packages](./docs/showcase/studio-preview.jpg)

## Incremental edits, PPTX overhaul & clean sharing

Built on the shared [`deck.json` project schema](./references/deck-project.md), decks stay editable across revision rounds instead of regenerating from scratch:

- **Revise one slide, keep the rest untouched**: Stable `page_id`s, locked-page guards (`locked: true`), field-level content conservation, `deck_project.py diff`, and browser `E`-key proofread patch writeback keep untouched slides byte-stable.
- **Overhaul legacy PPTX decks**: `from-pptx` converts old decks into `deck.json` while preserving slide order, tables, extracted images, speaker notes, and a per-slide `conservation_manifest` (honestly flagging chart caches and unrecovered elements).
- **Zero-leak client handoff**: `--pack` produces two archives—`share.zip` strips speaker notes, proofread history, and unused media; `project.zip` keeps the full editable project for future revisions.

```sh
python scripts/deck_project.py from-pptx legacy.pptx --out project/deck.json --json
python scripts/deck_project.py preview project/deck.json --compare --out-dir preview --json
python scripts/deck_project.py export project/deck.json --out-dir delivery --pack --json
```

## Try editing a chart

Open slide 3 of the [consulting report](./docs/showcase/consult.pptx?raw=true), select the line chart and choose **Edit Data**. Change `C5` from `3600` to `3900`. The last point on the green line moves up and its label updates (as of `v0.7.0`, all 19 showcase decks use smart `auto` text grouping, logical `<p:grpSp>` shape groups, and auto-scaling chart axes).

![The Q4 forecast changes from 3,600 to 3,900 and the last point moves up with its label](./docs/showcase/edit-data.gif)

On slides 5 and 11, you can edit cells, insert rows and resize columns. Update titles and commentary separately. To refresh the HTML, edit the outline or `deck.json` and re-export.

## One report, 19 designs

Each 12-slide deck uses the same [Chinese annual report](./assets/annual/review.md) with fictional data. Select a theme name to download its PPTX.

**Business** · [View interior slides](./docs/showcase/inside.jpg)

![Consulting, Modern Finance, Keynote, Linen, Swiss and Corporate Blue covers in reading order](./docs/showcase/business.jpg)

[Consulting](./docs/showcase/consult.pptx?raw=true) · [Modern Finance](./docs/showcase/finance.pptx?raw=true) · [Keynote](./docs/showcase/keynote.pptx?raw=true) · [Linen](./docs/showcase/linen.pptx?raw=true) · [Swiss](./docs/showcase/swiss.pptx?raw=true) · [Corporate Blue](./docs/showcase/blue.pptx?raw=true)

<details>
<summary>Visual · 9 decks</summary>

![Nine variations of the same annual report cover in the order shown below](./docs/showcase/visual.jpg)

[Ice Fog](./docs/showcase/ice-fog.pptx?raw=true) · [Mint Glass](./docs/showcase/mint-glass.pptx?raw=true) · [Deep Aurora](./docs/showcase/deep-aurora.pptx?raw=true) · [Titanium](./docs/showcase/titanium.pptx?raw=true) · [Amber Beacon](./docs/showcase/amber.pptx?raw=true) · [Cobalt Field](./docs/showcase/cobalt.pptx?raw=true) · [Orchid Spectrum](./docs/showcase/orchid.pptx?raw=true) · [Rose Copper](./docs/showcase/rose.pptx?raw=true) · [Aurora Silk](./docs/showcase/aurora-silk.pptx?raw=true)

[View interior slides](./docs/showcase/inside-visual.jpg)

</details>

<details>
<summary>Creative · 4 decks</summary>

![Light Trails, Avant Collage, Sunset Story and Liquid Chrome covers](./docs/showcase/creative.jpg)

[Light Trails](./docs/showcase/light-trails.pptx?raw=true) · [Avant Collage](./docs/showcase/avant-collage.pptx?raw=true) · [Sunset Story](./docs/showcase/sunset-story.pptx?raw=true) · [Liquid Chrome](./docs/showcase/liquid-chrome.pptx?raw=true)

</details>

---

[Deck project schema](./references/deck-project.md) · [Personal templates](./references/personal-templates.md) · [Advanced usage and troubleshooting](./docs/usage.md) · [Chinese posts and artwork](./docs/showcase/promo/) · [Attributions](./THIRD_PARTY_LICENSES.txt)
