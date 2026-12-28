---
name: otto-slide
description: >-
  制作与翻新多页幻灯片及图文组卡（16:9/3:4/9:16/1:1），支持从旧 PPTX、参考图或描述创建、选样和复用个人模板，支持双轨排版、离线 HTML 与可编辑 PPTX 导出。做汇报路演、课件、小红书组图或翻新旧 PPT 时使用；不用于单张图谱（otto-diagram-studio）、Web 应用（otto-ui-craft）、提示词（otto-prompt-ui）或润色（otto-humanize）。
license: MIT
metadata:
  version: "0.6.0"
  compatibility: >-
    宿主中立，兼容任意支持 SKILL.md 的智能体；Tier 0 核心层（环境探测、16x8 WCAG 与 OKLCH 感知配色校准、存量 PPTX 拆解、同题三方向故事看样与 9x8 同稿选样、中文避头尾断行与行框量测、含 96 图标单色/Duotone 内联展开与离线二维码的 HTML 双窗演讲舞台组装、单页稳定 ID 局部改稿、SVG 四维几何体检、原生可编辑 OOXML PPTX 编译及本机 Chrome/Edge 免包 CDP 量测）仅依赖 Python 3.10+ 标准库，零第三方包。Tier 1 高保真图像裁切、像素骨架量测与缩略总览拼接按需使用 Pillow，可选 Playwright 与 LibreOffice。已在 Windows 实测单元测试，macOS 与 Linux 遵循标准库路径语义。
---

# otto-slide

`<SKILL_DIR>` 指当前 Skill 目录；`<python>` 指 Python 3.10+ 解释器（Windows 常用 `python` 或 `py -3`，macOS/Linux 常用 `python3`）。

以**双轨三模视觉引擎**和**六步确定性主流程**交付讲得清楚、中文排得下、关键构图与预览一致且后续可编辑的演示文稿与图文卡片。

## 一、六步执行主流程

### 1. 需求：探测能力与判定工作方式

- **首次试做**。用户要试用内置书店示例时，在用户项目目录运行 `<python> "<SKILL_DIR>/scripts/quick_start.py" --demo`。脚本会检查安装、生成三页并核对数据，不必再询问主题、另写大纲或下载素材。只有用户同意安装依赖时才追加 `--install-charts`，它只在需要且缺包时调用当前解释器的 pip。没有安装授权也能出稿，缺少工作簿时说明限制。交付打印路径下的 HTML 和 PPTX。用户给出自己的材料时走常规流程。
- **核对要求**。保留用户原话中的页码、图表和表格要求，随 `--brief` 传入。先检查 `doctor.py --json` 的 `skill.ready` 和 `chart_workbooks`。生成后检查 `plan.json` 中的 `request_warnings`、`checks[].warnings`、`native_charts` 和 `verified_values`。书店样稿应有三页、一个含 8 个数据点的原生折线图和一张原生表格。出现缺页、缺图或缺工作簿时先检查大纲和依赖，能修正就重新生成，仍有差异时明确告知用户。

- **我的模板**。要设计、学习、保存、混搭、管理或套用个人模板时，按[个人模板指南](references/personal-templates.md)操作。新建默认用 `templates.py preview` 看三种方向，选定后用 `save` 或 `import` 入库。选样和快速出稿遇到同名目录会自动编号，交付及复用时以本次命令打印的路径为准。用户已指定方案可直接保存。复用时先查 `templates.py list`，按名称用 `quick_start.py --template`，沿用原始数据和用户配图。用户只是要做 PPT 时直接生成，无需先建模板。
- **创意风格**。用户点名幻彩光轨、先锋拼贴、落日物语或液态银铬时，直接用 `quick_start.py --theme 中文主题名 --content 大纲.md --out-dir draft`。用户想看变奏版四套同稿，使用 `--style 创意 --compare`，交付 `compare.html`、四套离线 HTML 和原生 PPTX。可按[创意主题说明](references/creative.md)复现八页图书馆样稿。需要在 PPT 内编辑图表数据时，使用装有 python-pptx 的解释器并核对 plan.json 的 native_charts 和 verified_values。

- 常规流程静默运行一次 `<python> "<SKILL_DIR>/scripts/doctor.py" --json`，同时确认 `predicted_pptx_mode`（`dom-playwright` / 免包本机浏览器 `dom-cdp` / 无浏览器 `static-ooxml`）、`tier1_media_ready`（`Pillow`）与生图通道状态。
- **默认替用户选一套**。先读材料，优先遵守用户指定的品牌、模板、动效与版式。其余按用途判断，工作汇报用咨询公司风，年终述职用瑞士极简，产品发布用苹果式极简，技术分享用石墨钛金，学术研究用冰雾，图文展示用日系无印。无需先列模板目录或要求用户填偏好表。只在用户要求看选项时展示最多三种方向。
- **普通中文文字和表格稿**。按第 2 步整理真实材料为 UTF-8 大纲，首行 `# 标题`，可选一行副标题，每个 `## 页标题` 下放逐行要点或一张管道表格。运行 `<python> "<SKILL_DIR>/scripts/quick_start.py" --brief "用户的场景与偏好" --content outline.md --out-dir draft`，读取 `plan.json` 并核验正文、换行与导出。用户要求同稿对比时加 `--compare`。单独对照六套商务主题时用 `--compare-business`。单独对照九套视觉主题时用 `--compare-visual`。封面采用无字背景，核心数字页保留编辑对象，用户原有主图优先。明确要看六套商务和九套视觉主题全套对照时改用 `--compare-all`，交付 `compare.html` 和各主题子目录。该模式按同一份分页稿分别量测，默认仍只推荐少量主题。需要编辑图表工作簿时使用装有 python-pptx 的解释器，核对各套的 native_charts 和 verified_values。偏好均可省略，支持 `--style`、`--density`、`--transition`、`--motion`，指定主题用 `--theme`。缺少事实时仅生成待补提纲，不能当作正式成稿交付。
- **分别控制翻页和页内动效**。用户说“不要转场”“翻页硬切”只加 `--transition 无`，保留页内动效。说“页内不要动”只加 `--motion 无`。说“只保留转场”时确保转场开启，原先关闭可用 `--transition 标准`。说“完全静态”“关闭所有动画”才同时设置 `--transition 无 --motion 无`。只修改用户提到的部分，明确的局部要求优先。转场可选无、轻量、标准、增强、淡入淡出或推入。页内动效可选无、轻量、标准或增强。核对 `plan.json` 的 `transition` 和 `motion`。HTML 与可编辑 PPTX 共用每页的转场类型、时长和内容节奏。
- **记住与复用**。用户说“以后都用”“记住这套”时，把要保存的风格、主题、密度、转场、页内动效转成明确参数，加 `--remember`。一次性要求仅覆盖本次。临时跳过偏好和项目品牌用 `--fresh`，用户明确要求清除记忆用 `--forget`。不要把示例品牌设成用户默认。只保存偏好及用户指定的品牌文件路径，正文仅进入交付目录。
- **企业品牌**。用户给出公司名、主色、字体、页脚、PNG 标志时，代为整理成品牌目录下的 `.otto-brand.json`，只录入已提供的字段，格式见 [品牌示例](assets/annual/brand.json)。与大纲同目录时自动应用，跨目录用 `--brand 文件路径`，只在明确长期复用时连同 `--remember` 使用。已有品牌文件先读取，保留用户指定的字段。
- **内容编排**。从真实材料提取结论、依据和下一步。首行可放一句判断，后接管道表格或多行“项目：数值 / 说明”。同单位数值会生成可编辑条形图形，异单位或文字说明采用分项排版。避免将一句结论拆成多个空页。比较时同一份原稿保留相同页序，核对数值、单位、表格列宽和正文断行。
- **原生图表与节奏**。双系列季度、渠道营收和单列增量拆分可参照 [年度报告大纲](assets/annual/review.md)。使用含 `python-pptx` 的环境，检查 `plan.json` 的 `native_charts` 数量与内嵌工作簿。缺少依赖时只保证图形与文字可编辑。年度回顾先讲结果再给依据，下一年度用目标页转场，最后落到预算与责任日期。中文断行保护数字与单位、业务词组和标点。核对渲染结果后再交付。
- 照片、复杂图表、定制模板与旧稿继续走下方专用流程，可用 `--plan-only` 先获得场景和主题建议。用户明确要无动效时同时关闭 HTML 和 PPTX 动效。
- 区分两种工作方式：
  - **直接完成**：用户明确要求“直接做”或已给模板时，内部完成选型、排版与核验并直接交付，无需停下等选色；可推断的细节在大纲首行记录假设。
  - **先看方案**：用户希望比较风格时，用同一份真实材料生成三套候选（每套展示封面、最难排的核心证据页和结论页，附一行适用理由与代价），停在选样环节等待用户拍板或提出单页混搭（如“选 B，封面用 A 的留白，保留公司蓝”）。
- 首次输入含糊时先读既有材料；仅对会改变结论或交付格式的缺口集中反问 1 轮（最多 3 题：受众及场合、核心判断及依据、交付格式及品牌硬约束）。

### 2. 事实：素材清点、大纲与原文保护

- **拆解存量旧稿**：翻新 `.pptx` 时先提取逐页标题、段落、表格、备注与去重原图：
  ```text
  <python> "<SKILL_DIR>/scripts/extract_pptx_lite.py" "<旧稿.pptx>" --out-dir assets/media/pptx-import --write-manifest --json
  ```
- **先写清逐页传达目标**：大纲记录受众、时长或阅读方式、目标行动、必留信息与来源；每页明确用途、标题、证据、观众记忆点与表达形式（详见 [叙事选型、中文排版与版式规范](references/story-cjk-and-layouts.md)）。
- **事实与文案保护**：默认锁定原文（`copy_policy: "strict"`），保护品牌名、专有词、限定词+数字+单位、年份区间与无空格英文标识；未经证实的数据、品牌标志或缺失实拍图须标明缺口或走纯文字排印回退，严禁虚构跑分、百分比、地区结论或失真 Logo。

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

1. 必跑离线静态与排版门禁（禁止手改组装后的 `web/index.html`；若有报错或警告，对照 [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md) 修分片重跑，严禁用省略号或隐藏溢出掩盖裁切）：
   ```text
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
2. 导出原生可编辑 `.pptx` 并执行文案、表格、媒体、过渡与叠框对账（无浏览器降级路径传 `--no-browser` 与 `--skip-render`，保留静态估算与 `static-ooxml` 路径并将缺失浏览器检查标为 `skipped`；分步揭示按需加 `--expand-click-steps`；暗场丝绸逐页烘底按需加 `--bake-ambient-bg`）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```

### 6. 交付：写安全、四层证据披露与候选下一步

- **写安全与失败回退**：覆盖既有用户交付物前先获确认；全程脱敏环境变量密钥；任一候选、过期预览、手改冲突或局部改稿阻断时保留旧产物并给出页 ID、原因与修复建议。
- **诚实披露四层验证结果**：按顺序向用户呈现成品入口与缩略总览、可编辑范围、关键假设与 `verification_layers`（**预览层 `preview`、HTML 舞台 `html_stage`、PPTX 结构 `pptx_structure`、Office 实机 `office_render`** 分别报告 `passed / degraded_static_only / skipped(reason) / failed`；无浏览器降级仅做静态容量检查并标 `degraded_static_only`/`static-ooxml` 与 `skipped`，明确 `browser_screenshots` 仅为 HTML 舞台截图，不外推未执行的 PowerPoint/WPS 实机放映）。
- **按需提供 2–3 条下一步**（停在选样确认点时不列）：按稳定页 ID 微调单页文案或切换版式；导出原生 `.pptx` 或浏览器打印矢量 PDF；复用同套 OKLCH 配色派生 `3:4` 竖版摘要卡。

## 二、参考规范与脚本索引

- **参考规范**：[叙事选型、中文排版与版式规范](references/story-cjk-and-layouts.md) ｜ [Track A 矢量图谱规范](references/track-a-editorial-svg.md) ｜ [渐变风格与 2.5D 技术版式](references/visual-styles.md) ｜ [Track B 艺术生图规范](references/track-b-art-direction.md) ｜ [阶段二还原与 PPTX 协议](references/restore-and-pptx.md) ｜ [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md)
- **Tier 0 纯标准库脚本**：`scripts/doctor.py`、`scripts/verify_contrast.py`、`scripts/extract_pptx_lite.py`、`scripts/preview_styles.py`、`scripts/gen_image_api.py`、`scripts/deck_shell.py`、`scripts/lint_deck.py`、`scripts/html_to_pptx.py`、`scripts/verify_deck.py`
- **Tier 1 媒体增强脚本（`Pillow`）**：`scripts/media_tools.py`、`scripts/measure_slide_layout.py`

## 轻量版

内置 19 套主题的压缩底图，支持用户提供的图片。高清底图、原尺寸摄影示例和 PPTX 循环光效 GIF 可从
[完整版](https://github.com/Isaac-ingrid/otto-slide) 获取。创意主题保留 HTML 动效、PPTX 静态底图和原生入场动画。
在 Skill 目录运行 `python scripts/quick_start.py --demo` 即可检查安装并生成三页书店样稿。需要图表工作簿时加上 `--install-charts`，允许在当前 Python 环境中按需安装 python-pptx。
