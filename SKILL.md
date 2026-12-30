---
name: otto-slide
description: >-
  制作与翻新多页幻灯片及图文组卡（16:9/3:4/9:16/1:1），支持从旧 PPTX、参考图或描述创建、选样和复用个人模板，支持双轨排版、离线 HTML 与可编辑 PPTX 导出。做汇报路演、课件、小红书组图或翻新旧 PPT 时使用；不用于单张图谱（otto-diagram-studio）、Web 应用（otto-ui-craft）、提示词（otto-prompt-ui）或润色（otto-humanize）。
license: MIT
metadata:
  version: "0.7.0"
  compatibility: >-
    宿主中立，兼容任意支持 SKILL.md 的智能体；Tier 0 核心层（环境探测、16x8 WCAG 与 OKLCH 感知配色校准、存量 PPTX 拆解、同题三方向故事看样与 9x8 同稿选样、中文避头尾断行与行框量测、含 96 图标单色/Duotone 内联展开与离线二维码的 HTML 双窗演讲舞台组装、单页稳定 ID 局部改稿、SVG 四维几何体检、原生可编辑 OOXML PPTX 编译及本机 Chrome/Edge 免包 CDP 量测）仅依赖 Python 3.10+ 标准库，零第三方包。Tier 1 高保真图像裁切、像素骨架量测与缩略总览拼接按需使用 Pillow，可选 Playwright 与 LibreOffice。已在 Windows 实测单元测试，macOS 与 Linux 遵循标准库路径语义。
---

# otto-slide

`<SKILL_DIR>` 指当前 Skill 目录；`<python>` 指 Python 3.10+ 解释器（Windows 常用 `python` 或 `py -3`，macOS/Linux 常用 `python3`）。

## 一、六步执行主流程

### 1. 需求与四个用户意图

- **首次试做**：用户要试用内置书店示例时，在用户项目目录运行 `<python> "<SKILL_DIR>/scripts/quick_start.py" --demo`。脚本会检查安装、生成三页并核对数据；只有用户同意安装依赖时才追加 `--install-charts`。书店样稿应有三页、一个含 8 个数据点的原生折线图和一张原生表格。
- **常规流程**：先静默运行 `<python> "<SKILL_DIR>/scripts/doctor.py" --json`，按任务检查 `skill.ready`、`chart_workbooks` 与 `capabilities`（排障浏览器时加 `--smoke`）。用户无需了解脚本分支或挑选技术路线。下面的命令以技能目录为工作目录，实际使用时请给脚本加上 `<SKILL_DIR>` 前缀。

| 用户意图 | 默认下一步 | 交付 |
| --- | --- | --- |
| ① 直接做一份 | Agent 根据真实材料直接写 [deck.json](references/deck-project.md)，执行 `deck_project.py validate deck.json --json` 和 `deck_project.py export deck.json --out-dir draft --json`。现成中文大纲需要保留原文时可用 `quick_start.py --content outline.md --full-text --out-dir draft` | 直接完成，核验后交付 HTML、可编辑 PPTX 和可继续修改的项目 |
| ② 先看几个方案 | 用同一份项目执行 `deck_project.py preview deck.json --compare --out-dir options --json`，或给普通大纲加 `--preview-only --compare` | 先看方案，打开 `compare.html`，确认主题及单页选择后再导出。快速预览尚未经浏览器校准 |
| ③ 翻新已有演示 | 运行 `deck_project.py from-pptx old.pptx --out project/deck.json --json`，逐页核对保全清单，再预览和导出。原生图表仅恢复分类与数值缓存，未恢复原 Excel 工作簿与公式。参考图与整页图片按第 3 步的双轨流程处理 | 逐页复核内容与可编辑性，保留原件 |
| ④ 修改已有项目 | 优先读 `deck.json`，按稳定 ID 执行 `deck_project.py patch deck.json --page p-0004 --patch-file edit.json --json`，预览后导出。旧版 story 工程继续用第 4 步的 `--update-page` | 保持未改页的选型和锁定状态，报告重折行、数据和图片变化 |

**改稿和交付约定**

- 先检查 [共享项目字段与命令](references/deck-project.md)。趋势、同比与正负差异用 `trend / comparison / diverging`，判断与证据用 `thesis_evidence`，大表以摘要和明细附录保全原值。流程、时间轴、因果、前后或双图对照、方案取舍均能直接指定。
- 旧稿先核对 `conservation_manifest`。局部改稿用 `deck_project.py action deck.json --page p-0004 --action tighten`。舞台按 E 校对后用 `deck_project.py apply-proofread deck.json --patch proofread-patch.json`，再用 `deck_project.py diff old.json deck.json --json` 检查影响范围。绑定数字回源修改。
- 明确要求原生工作簿时，开始前检查 `editable_chart_workbooks` 并设置 `chart.require_native`。导出后按 `edit_sync_checklist` 与 `request_warnings` 核对解读。体积敏感时选 `--size-preset light`。

**共用能力**

- Agent 可直接组织叙事、数据引用、图片、备注和静态 HTML/SVG 分片。已有 Markdown 用 `deck_project.py from-markdown outline.md --out deck.json`，改稿追加 `--existing 旧稿.json`。支持先快速预览（`preview`）、再校准导出（`export`）。
- 默认替用户选一套，先遵守品牌、模板和风格要求。兼容 [个人模板指南](references/personal-templates.md)、[创意主题说明](references/creative.md)、[品牌示例](assets/annual/brand.json) 和 [年度报告大纲](assets/annual/review.md)。个人模板用 `--template`，创意主题用 `--style 创意` 或 `--theme`。普通大纲的本地 PNG/JPEG 配图独占一行，如 `![说明](assets/previews/bowls.png)`。
- `--motion` 控制页内动效，`--transition` 控制翻页，两者独立。只在明确要求时用 `--remember` 保存偏好或用 `--forget` 清除，临时忽略偏好用 `--fresh`。表格默认自动制图，`--no-auto-charts` 保留明细。要求编辑工作簿时设置 `chart.require_native=true`，核对 `native_charts` 与 `verified_values`。
- 同稿比较默认少量方案，按需使用 `--compare-business`、`--compare-visual` 或 `--compare-all`。输出重名会自动编号，以本次命令返回路径为准。首次输入含糊时先读材料，只有影响结论和交付的缺口才集中追问。缺事实时标明待补提纲。

### 2. 事实：素材清点、大纲与原文保护

- **拆解存量旧稿**：翻新 `.pptx` 时先提取逐页标题、段落、表格、备注与去重原图：
  ```text
  <python> "<SKILL_DIR>/scripts/extract_pptx_lite.py" "<旧稿.pptx>" --out-dir assets/media/pptx-import --write-manifest --json
  ```
- **先写清逐页传达目标**：大纲记录受众、时长或阅读方式、目标行动、必留信息与来源；每页明确用途、标题、证据、观众记忆点与表达形式（详见 [叙事选型、中文排版与版式规范](references/story-cjk-and-layouts.md)）。
- **事实与文案保护**：共享项目和 `deck_project.py from-markdown` 默认保留原文（`strict`）。可用 `--copy-policy condense` 授权提炼并保留原文备注，或用 `--copy-policy editorial` 标明人工编排，导入时保留原文。快捷入口 `quick_start.py` 为兼容既有命令默认使用 `condense`，加 `--full-text` 切换为 `strict`。两条路径都将生效策略写入 `deck.json` 和 `--json` 输出。保护品牌名、专有词、限定词+数字+单位、年份区间与无空格英文标识；未经证实的数据、品牌标志或缺失实拍图须标明缺口或走纯文字排印回退，严禁虚构跑分、百分比、地区结论或失真 Logo。

### 3. 选型：视觉轨道与三方向同题看样

- 核对 `doctor.py` 的 `deliverable_routes`：`media_tools.py export-images` 与 Track B 阶段二量测/裁切均需 `Pillow`；无 `Pillow` 或无生图通道时直接走 Track A 矢量 HTML/PDF/PPTX（竖版用 `s09`）。

| 视觉轨道 | 适用题材与能力边界 | 核心视觉主角 | 按需参考规范 |
| --- | --- | --- | --- |
| **Track A · 编辑网格与矢量图谱** | 管理层汇报、技术分享、学术答辩、产品/器物叙事，或无生图/无 `Pillow` 环境 | 15 套基础骨架 `s01..s15` + `16×8` WCAG/OKLCH 皮肤 + 9 套可选 `16:9` 渐变 `visual_style` + 96 内联图标 + 52 类 SVG 图谱 | [Track A 矢量规范](references/track-a-editorial-svg.md)、[叙事与中文排版规范](references/story-cjk-and-layouts.md) |
| **Track B · 艺术母图生图还原** | 品牌发布会、故事演讲、高表现力海报、`3:4` 小红书图片包（需生图通道 + `Pillow`） | 有名字的艺术流派 + 封面母图 `s1.png` 星型换镜头派生 + 四路净板还原 | [Track B 艺术生图规范](references/track-b-art-direction.md) |
| **Track C · 混合路演** | 兼具品牌视觉张力与硬核架构/数据的产品路演 | 封面/章节页走 Track B 艺术净板；架构与数据内页同色系走 Track A 矢量 SVG | 按需查 Track B 净板 + Track A 内页 |

- **同题三方向故事看样（仅支持 `16:9`：`comparison` 数值比较与 `process` 无数值流程为固定 3 页；`narrative` 摄影/器物叙事支持 `3–12` 页，可选全幅封面、单图左右锚点、双图并置对照 `image_refs` 与纯文过渡停顿 `interlude`；其他画幅 `3:4`/`9:16`/`1:1` 走 `deck_shell.py --ratio` 与封面小样）**：参考 [`assets/previews/global-ev-sales.zh-CN.json`](assets/previews/global-ev-sales.zh-CN.json)、[`assets/previews/dial.zh-CN.json`](assets/previews/dial.zh-CN.json) 或 6 页随笔 [`assets/previews/light-essay.zh-CN.json`](assets/previews/light-essay.zh-CN.json) 准备 `story.json`（支持本地相对/绝对路径 PNG/JPEG/GIF 或合法 base64 Data URI，单图 `<= 8 MiB`，严禁外链与修改用户原图，非实拍示意需明示；缺图走纯文字回退并给构图提示词；多页故事默认精选首/最复杂内页/尾并全页审计，可用 `--board-pages id1,id2,id3` 指定代表页）：
  ```text
  <python> "<SKILL_DIR>/scripts/preview_styles.py" --story story.json --out preview/story-options.html --json
  ```
- **封面快选或渐变舞台看样**：仅看封面用 `preview_styles.py --title ... --brand-color "#HEX" --ratio 16:9 --out preview/style-options.html --json`（支持 `16:9`/`3:4`/`9:16`/`1:1`）；需双色相光学/空间技术风时用 `preview_styles.py --visual-styles --out preview/visual-styles.html --json`（仅 `16:9`）并参阅 [渐变风格与 2.5D 技术版式](references/visual-styles.md)（暗场 `aurora-silk` + `"ambient": "webgl-silk"` 仅按用户点名开启）。

### 4. 生成：共用渲染落盘、选稿一致校验与单页改稿

- **从故事看样直出可编辑分片（自动校验 `story_digest`、图片内容摘要、页序与选图是否与预览一致；若预览已过期会列出具体差异并拒绝覆盖，需先刷新预览；旧版无摘要预览清单沿用兼容路径并标明未校验项）**：
  ```text
  <python> "<SKILL_DIR>/scripts/deck_shell.py" --from-story-preview preview/story-options.json --story story.json --select option-b --page-override cover-01=option-a --brand-color "#1D4ED8" --out web/index.html --json
  ```
- **按页手写或扩展多页分片**：读取 [阶段二还原与 PPTX 协议](references/restore-and-pptx.md)，在 [`assets/layouts/s01-editorial-cover.html`](assets/layouts/s01-editorial-cover.html) 至 [`assets/layouts/s15-minimal-thesis.html`](assets/layouts/s15-minimal-thesis.html)（含杂志双栏 `s12`、产品特写 `s13`、全幅摄影 `s14`、极简观点 `s15` 及 [`assets/layouts/specimens/catalog.json`](assets/layouts/specimens/catalog.json) 三态回退样例）间切换构图节奏，独立维护 `web/theme.json`（默认 `"motion": "none"`、`"ambient": "none"`）与 `web/slides/s01..sNN.html`（备注写入 `<aside class="notes">`），组装运行 `deck_shell.py --slides-dir web/slides --theme web/theme.json --out web/index.html --json`。
- **图文、产品与摄影**可从[中文样稿](assets/layouts/editions/)选用 clay、dial 或 coast，配合同名的 `assets/themes/edition-*.json`。分片通过 `base_layout` 复用 s01 至 s15 样式。用 `python scripts/preview_editions.py --out-dir preview/editions` 生成三栏对照与可编辑 PPTX。
- **按场合控制视觉强度**：简约汇报、杂志和器物图文可配 [Paper](assets/themes/paper.json)。用户希望炫酷开场时，可配 [Orbit](assets/themes/orbit.json) 和 [科技版式](assets/visual-styles/layouts/)，把连续动效留给重点页，密集数据页用 `"ambient": "none", "pointer_glow": false`。基础分片中的 `otto-sample:dial` 和 `otto-sample:coast` 是内置 AI 示意图，正式交付时换成对应的用户素材或改用无图样例。
- **稳定页 ID 局部改稿**：只改某页文案或单页图注（`pages[].image_captions`）时运行 `deck_shell.py --slides-dir web/slides --theme web/theme.json --story story.json --update-page compare-04 --out web/index.html --json`，未改页分片字节级保留；若改动共享场景影响其他页，会在 `affected_pages`/`stale_affected_pages` 明确列出并保持未更新页为 `stale` 而非标为最新；若目标分片已被用户手改，直接报冲突并保留原文件；主题或字族变更自动触发全稿复检，任一页失败均不覆盖上次成功交付。

### 5. 验收：静态门禁、中文可读性与原生 PPTX 对账

**共享项目**直接运行 `deck_project.py export deck.json --out-dir delivery --json`。该命令已内置内容保全、浏览器校准、原生图表工作簿编译与对账。检查 `native_charts`、`verified_values`、`warnings` 和四层验证结果。不要再单独运行 `html_to_pptx.py` 覆盖成品，否则会丢失项目专用的原生工作簿。显式加 `--no-browser` 仅做静态导出，仍核对 PPTX 结构与数据。

以下两步适用于单独组装的 HTML 分片。

1. 必跑离线静态与排版门禁（禁止手改组装后的 `web/index.html`；若有报错或警告，对照 [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md) 修分片重跑，严禁用省略号或隐藏溢出掩盖裁切）：
   ```text
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
2. 导出原生可编辑 `.pptx` 并执行文案、表格、媒体、过渡与叠框对账（无浏览器降级路径传 `--no-browser` 与 `--skip-render`，保留静态估算与 `static-ooxml` 路径并将缺失浏览器检查标为 `skipped`；分步揭示按需加 `--expand-click-steps`；暗场丝绸逐页烘底按需加 `--bake-ambient-bg`）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --text-grouping auto --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```

### 6. 交付：写安全、四层证据披露与候选下一步

- **离线分享**：在单主题 `deck_project.py export` 后加 `--pack`，或用 `deck_project.py pack deck.json --from-dir delivery --json`。核对 `privacy_audit.ok`，只对外发送 `share.zip`。含原文、备注、未引用素材的 `project.zip` 留作内部续编。分享前人工复核可见内容、图片和图表工作簿中的数据。
- **写安全与失败回退**：覆盖既有用户交付物前先获确认；全程脱敏环境变量密钥；任一候选、过期预览、手改冲突或局部改稿阻断时保留旧产物并给出页 ID、原因与修复建议。
- **诚实披露四层验证结果**：按顺序向用户呈现成品入口与缩略总览、可编辑范围、关键假设与 `verification_layers`（**预览层 `preview`、HTML 舞台 `html_stage`、PPTX 结构 `pptx_structure`、Office 实机 `office_render`** 分别报告 `passed / degraded_static_only / skipped(reason) / failed`；无浏览器降级仅做静态容量检查并标 `degraded_static_only`/`static-ooxml` 与 `skipped`，明确 `browser_screenshots` 仅为 HTML 舞台截图，不外推未执行的 PowerPoint/WPS 实机放映）。
- **按需提供 2–3 条下一步**（停在选样确认点时不列）：按稳定页 ID 微调单页文案或切换版式；导出原生 `.pptx` 或浏览器打印矢量 PDF；复用同套 OKLCH 配色派生 `3:4` 竖版摘要卡。

## 二、参考规范与脚本索引

- **参考规范**：[共享项目协议](references/deck-project.md) ｜ [个人模板指南](references/personal-templates.md) ｜ [创意主题说明](references/creative.md) ｜ [叙事选型、中文排版与版式规范](references/story-cjk-and-layouts.md) ｜ [Track A 矢量图谱规范](references/track-a-editorial-svg.md) ｜ [渐变风格与 2.5D 技术版式](references/visual-styles.md) ｜ [Track B 艺术生图规范](references/track-b-art-direction.md) ｜ [阶段二还原与 PPTX 协议](references/restore-and-pptx.md) ｜ [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md)
- **Tier 0 纯标准库脚本**：`scripts/doctor.py`、`scripts/deck_project.py`、`scripts/quick_start.py`、`scripts/studio.py`（本地浏览器可视化工作台）、`scripts/templates.py`、`scripts/verify_contrast.py`、`scripts/extract_pptx_lite.py`、`scripts/preview_styles.py`、`scripts/gen_image_api.py`、`scripts/deck_shell.py`、`scripts/lint_deck.py`、`scripts/html_to_pptx.py`、`scripts/verify_deck.py`
- **Tier 1 媒体增强脚本（`Pillow` / 可选图表工作簿组件）**：`scripts/media_tools.py`、`scripts/measure_slide_layout.py`（原生可编辑图表工作簿按 `doctor.py` `capabilities` 按需启用 `python-pptx` 与 `xlsxwriter`）

## 轻量版

内置 19 套主题的压缩底图，支持用户提供的图片。高清底图、原尺寸摄影示例和 PPTX 循环光效 GIF 可从
[完整版](https://github.com/Isaac-ingrid/otto-slide) 获取。创意主题保留 HTML 动效、PPTX 静态底图和原生入场动画。
在 Skill 目录运行 `python scripts/quick_start.py --demo` 即可检查安装并生成三页书店样稿。需要图表工作簿时加上 `--install-charts`，允许在当前 Python 环境中按需安装 python-pptx。
