<p align="right">
  <strong>English</strong> | <a href="./README.zh-CN.md">简体中文</a> | <a href="./SKILL.md">SKILL.md</a> | <a href="./LICENSE">MIT License</a>
</p>

# otto-slide

Give a skills-compatible agent an outline or a data table. otto-slide turns it into an **offline HTML presentation** and an **editable PowerPoint deck**.

[Download a three-slide sample](https://isaac-ingrid.github.io/otto-slide/demo.pptx) · [Quick start](#quick-start) · [Compare 19 designs](#one-report-19-designs)

![HTML playback of the same report in Linen on the left and Cobalt Field on the right](./docs/showcase/motion.gif)

## Quick start

You’ll need Python 3.10+. Install the lite edition with Node.js and Git, or follow the [manual ZIP instructions in Chinese](https://isaac-ingrid.github.io/otto-slide/).

```sh
npx skills add https://github.com/Isaac-ingrid/otto-slide/tree/codex%2Flite
```

Try this in a new chat.

> Use otto-slide to make a three-slide report in Chinese. Title it “书店一季度客流”. On slide two, plot January to March bookstore visits as a line chart with 180, 312 and 468 visitors respectively. On slide three, show monthly visits and the change from the previous month in a table. Use the Linen theme and export both HTML and editable PPTX.

For charts with embedded workbooks, ask your agent to install `python-pptx` first. Without it, charts use editable shapes and text.

## Try editing a chart

Open slide 3 of the [consulting report](./docs/showcase/consult.pptx?raw=true), select the line chart and choose **Edit Data**. Change `C5` from `3600` to `3900`. The last point on the green line moves up and its label updates.

![The Q4 forecast changes from 3,600 to 3,900 and the last point moves up with its label](./docs/showcase/edit-data.gif)

On slides 5 and 11, you can edit cells, insert rows and resize columns. Update titles and commentary separately. To refresh the HTML, edit the outline and regenerate.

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

[Personal templates](./references/personal-templates.md) · [Advanced usage and troubleshooting](./docs/usage.md) · [Chinese posts and artwork](./docs/showcase/promo/) · [Attributions](./THIRD_PARTY_LICENSES.txt)
