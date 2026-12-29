# Advanced usage and troubleshooting

[Back to README](../README.md) · [简体中文](./usage.zh-CN.md)

Run the commands below from the root of the full repository with Python 3.10+. The lite edition includes all 19 themes with compressed images. Use the full version for high-resolution assets and looping light effects in creative PPTX themes.

## Try three slides

After a project-local Codex install, run `python .agents/skills/otto-slide/scripts/quick_start.py --demo` from the project root. It checks the installation and exports HTML and PPTX from the [bookstore data](../assets/annual/bookstore.md). Add `--install-charts` to allow pip to install python-pptx in the current Python environment if needed. No dependencies are downloaded by default.

For a second run, try a three-slide Linen deck about bookstore visits. Ask for a monthly line chart on slide 2 with January to March values of 180, 312 and 468. On slide 3, ask for a table of monthly counts and changes. Check that the changes are 132 and 156.

## Reproduce the annual report

```sh
python -m pip install python-pptx
python scripts/quick_start.py --fresh --content assets/annual/review.md --theme consult --out-dir report
```

Open `report/slides.pptx` or `report/index.html`. Keep `media/` beside the HTML when sharing it. Replace `--theme consult` with `--compare-business` for all six business designs or `--compare-visual` for nine visual designs. Open `report/compare.html` to compare them side by side.

## Structured projects & incremental edits (`deck.json`)

For stable-ID per-page edits, fast HTML previews, semantic charts (`trend / comparison / diverging`), evidence layouts (`thesis_evidence`), and wide-table summary/appendix conservation, use the [deck project schema](../references/deck-project.md):

```sh
python scripts/deck_project.py from-markdown assets/annual/review.md --out deck.json --json
python scripts/deck_project.py preview deck.json --compare --out-dir preview --json
python scripts/deck_project.py from-pptx legacy.pptx --out project/deck.json --json
python scripts/deck_project.py export deck.json --out-dir dist --size-preset standard --pack --json
python scripts/doctor.py --smoke --json
```

Supports `action` (`tighten / split / enrich / merge / replace-image / chart-to-table / table-to-chart / emphasize-metric / lock`), browser `E`-key proofread patch writeback (`apply-proofread`), project `diff`, and `--pack` (sanitized `share.zip` + full `project.zip`). Prefer a GUI? Run `python scripts/studio.py` to launch the local browser Studio workbench for Word/Excel/PDF/PPTX/image drag-and-drop.

## Use your own data

Follow the [sample outline](../assets/annual/review.md). Start each slide with a title and a takeaway, then add a table. Put units in the first column heading. Use one column per year to compare trends. For a waterfall, use a single column named “增量目标” and a total in the last row.

```sh
python scripts/quick_start.py --fresh --content assets/annual/brief.md --brand assets/annual/brand.json --compare --out-dir annual-demo
```

This generates three options from a [short brief](../assets/annual/brief.md) and a [brand file](../assets/annual/brand.json). Set the company name, footer, accent color, installed font and a PNG logo in the same directory.

## Save a personal template

Try “Use warm white, dark green and subtle motion. Show me three options and save my pick as a monthly report template.” You can attach a reference PPTX or screenshot.

```sh
python scripts/templates.py preview --theme keynote --accent "#075944" --background "#FAF7EF" --out-dir choices
python scripts/templates.py save Moss --base choices/1.json --cover linen --chart consult --table finance
python scripts/quick_start.py --template Moss --content assets/annual/review.md --out-dir my-report
```

Compare the options in `choices/compare.html` and save the JSON for your pick. If the directory exists, use the new path printed by the command. You can also [download the Pine template](../assets/annual/pine.otto.json?raw=true) or read the [template guide](../references/personal-templates.md).

## Troubleshooting

- **Installation times out.** Follow the [manual ZIP instructions](https://isaac-ingrid.github.io/otto-slide/), reopen your project and start a new chat.
- **Edit Data is missing.** Install `python-pptx` in the Python environment used by the skill and regenerate. Existing shapes won’t turn into native charts automatically.
- **Other slides still show the old figures.** A workbook updates its own chart. Edit the outline and regenerate for changes to other totals, commentary, titles and HTML.
- **Playback looks different.** Run `python scripts/doctor.py --json` to check the browser and dependencies. Chrome or Edge helps measure layouts. PPTX animation support varies by viewer.

## Preview, edit a slide and verify the export

Preview the [photo essay](../assets/previews/light-essay.zh-CN.json) and select the editorial design. After editing slide 4 in the source, use `--update-page` to rebuild it. The final three commands check the HTML, export the deck and verify the PPTX.

```sh
python scripts/preview_styles.py --story assets/previews/light-essay.zh-CN.json --out preview/light-essay.html --json
python scripts/deck_shell.py --from-story-preview preview/light-essay.json --story assets/previews/light-essay.zh-CN.json --select editorial --out web/index.html --json
python scripts/deck_shell.py --slides-dir web/slides --theme web/theme.json --story assets/previews/light-essay.zh-CN.json --update-page compare-04 --out web/index.html --json
python scripts/lint_deck.py web/index.html --offline --strict-svg
python scripts/html_to_pptx.py --html web/index.html --out dist/light-essay.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/light-essay.pptx --out-dir verify
```

## Scripts and references

Run any script with `--help` to see its options.

- Diagnostics　[`doctor.py`](../scripts/doctor.py) · [`verify_contrast.py`](../scripts/verify_contrast.py) · [`lint_deck.py`](../scripts/lint_deck.py) · [`verify_deck.py`](../scripts/verify_deck.py)
- Build and export　[`deck_project.py`](../scripts/deck_project.py) · [`studio.py`](../scripts/studio.py) · [`quick_start.py`](../scripts/quick_start.py) · [`preview_styles.py`](../scripts/preview_styles.py) · [`deck_shell.py`](../scripts/deck_shell.py) · [`html_to_pptx.py`](../scripts/html_to_pptx.py) · [`extract_pptx_lite.py`](../scripts/extract_pptx_lite.py)
- Templates and images　[`templates.py`](../scripts/templates.py) · [`media_tools.py`](../scripts/media_tools.py) · [`measure_slide_layout.py`](../scripts/measure_slide_layout.py) · [`gen_image_api.py`](../scripts/gen_image_api.py)

[Chinese typography](../references/story-cjk-and-layouts.md) · [Visual styles](../references/visual-styles.md) · [PPTX fidelity](../references/restore-and-pptx.md) · [Export checks](../references/failure-modes-and-gates.md)

Layout and export run locally. External image generation sends requests to the selected provider. Check your agent’s data handling practices before sharing sensitive material.
