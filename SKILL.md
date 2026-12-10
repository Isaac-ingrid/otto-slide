---
name: otto-slide
description: >-
  制作与翻新多页演示文稿及社交图文组卡（16:9/3:4/9:16/1:1）：支持矢量图谱与母图生图双轨合成、离线多页 HTML 舞台组装、旧 PPTX 拆解及可编辑原生 PPTX 导出。做汇报答辩、新品路演、教学课件、口播幻灯、小红书图文或重做旧 PPT 时使用；不用于单张独立技术图谱（交给 otto-diagram-studio）、多页 Web 应用（交给 otto-ui-craft）、纯提示词改写（交给 otto-prompt-ui）或正文润色（交给 otto-humanize）。
license: MIT
compatibility: >-
  宿主中立，兼容任意支持 SKILL.md 的智能体；Tier 0 核心层（环境探测、16x8 WCAG 对比度校验、存量 PPTX 拆解、三方向风格小样、多文件 HTML 舞台组装、静态反模板感体检与可选标准环境变量 HTTP 生图）仅依赖 Python 3.10+ 标准库，零第三方包。Tier 1 高保真媒体裁切、像素骨架量测与原生可编辑 PPTX 编译按需使用 Pillow、python-pptx、lxml 及可选 Playwright/浏览器与 LibreOffice。已在 Windows 实测单元测试，macOS 与 Linux 遵循标准库路径语义。
metadata:
  version: "0.2.0"
---

# otto-slide

`<SKILL_DIR>` 指当前 Skill 目录；`<python>` 指 Python 3.10+ 解释器（Windows 常用 `python` 或 `py -3`，macOS/Linux 常用 `python3`）。

以**双轨三模视觉引擎**构建兼具审美辨识度与文字 100% 可编辑性的多页幻灯片及图文卡片：先用零依赖脚本摸清本机能力并锁定场合、品牌与风格方向，再按题材走矢量图谱轨、艺术母图生图轨或混合轨完成组装与确定性门禁核验。

## 一、开局三道闸门与双轨三模选型

动笔写分片或出图前，必须依次过完三道轻量闸门：

1. **闸门 1 · 探测运行时与澄清场合（最多反问 1 轮 ≤ 3 题）**：
   - 先静默运行 `<python> "<SKILL_DIR>/scripts/doctor.py" --json` 确认本机处于 Tier 0（纯标准库离线 HTML / 浏览器打印 PDF）还是 Tier 1（`Pillow` / `python-pptx` 原生导出就绪），以及是否具备宿主原生生图工具或可选生图环境变量。
   - 若用户需求宽泛且缺失「**使用场合**（现场演讲发布会 / 课堂课件或汇报 / 脱手传阅报告 / `3:4` 竖版社交图文）、**预计页数与核心结论**、**必含品牌或旧稿素材**」中 ≥ 2 项，提出 **2–3 个短问题（首项标推荐）** 后停下等待确认；若用户明确说“直接做 / 你来定”，按最贴合题材的默认假设推进并在大纲首行注明。
2. **闸门 2 · 品牌与存量旧稿先行（拒绝空想编造）**：
   - 翻新既有 `.pptx` 时，先运行零依赖提取器拆出标题、段落、表格、演讲备注与去重原图：
     ```text
     <python> "<SKILL_DIR>/scripts/extract_pptx_lite.py" "<旧稿.pptx>" --out-dir assets/media/pptx-import --write-manifest --json
     ```
   - 涉及真实品牌、产品、开源项目或人物时，先核实真实资料、官方标志与品牌主色（严禁重画失真 Logo 或虚构未核实跑分指标；示例数据须显式标“示例数据”）。
3. **闸门 3 · 按题材选定视觉轨道并先看小样/大纲**：

| 视觉轨道 | 适用题材与环境 | 核心视觉主角 | 必读参考规范 |
| --- | --- | --- | --- |
| **Track A · 编辑网格与矢量图谱** | 架构评审、技术复盘、学术课件、咨询报告，或无生图环境 | 瑞士细线网格 + `16×8` WCAG 皮肤 + 52 类放大字阶单焦点 SVG 图谱 | [Track A 矢量图谱规范](references/track-a-editorial-svg.md) |
| **Track B · 艺术母图生图还原** | 品牌发布会、故事演讲、高表现力视觉海报、`3:4` 小红书组图 | 有名字的艺术流派 + 封面母图 `s1.png` 星型换镜头派生 + 四路素材还原 | [Track B 艺术生图规范](references/track-b-art-direction.md) |
| **Track C · 混合路演（实战推荐）** | 既有品牌调性又有硬核架构/数据的技术产品发布与融资路演 | 封面/章节转场页走 Track B 艺术净板；架构/对比/数据内页同色系走 Track A 矢量 SVG | 同时遵循 Track A 与 Track B |

## 二、标准执行主流程

### Step 1：视觉定调（“Show, don't tell” 三方向预览）与大纲拍板

- **Track A / Track C 选皮肤**：未指定现成风格时，运行零依赖预览器生成 3 张版式、字体与 `16×8` WCAG 配色截然不同的真实 HTML 封面看板（传入 `--brand-color` 时自动校准至对比度 `≥ 4.5:1`），也可从 [`assets/themes/curated-pairings.json`](assets/themes/curated-pairings.json) 挑选：
  ```text
  <python> "<SKILL_DIR>/scripts/preview_styles.py" --title "<标题>" --subtitle "<副标>" --kicker "<眉题>" --metric "<核心指标>" --metric-label "<说明>" --out preview/style-options.html --json
  ```
- **用内页选风格（16:9）**：若已有短大纲且证据适合 2–4 项非负数值比较，优先按 [`assets/previews/global-ev-sales.zh-CN.json`](assets/previews/global-ev-sales.zh-CN.json) 准备用户自己的 `story.json`，运行 `<python> "<SKILL_DIR>/scripts/preview_styles.py" --story story.json --out preview/story-options.html --json`。三种方向都用同一份「封面 → 证据 → 结论」，比较正文、数据重点和留白；不要为了凑条形图捏造数值。定下方向后，从同名 JSON 的 `options[].theme` 取主题，按 Step 2 重建正式分片；预览板本身不是导出输入。无可比数值或非 16:9 时，保留封面预览，必要时另给一张真实内页小样。
- **Track B 出母图**：按 [Track B 艺术生图规范](references/track-b-art-direction.md) 的三级路由（**宿主原生生图优先 → `scripts/gen_image_api.py` 可选环境变量接口 → 无生图通道时切换 Track A 或交付 6 段提示词包**）并附上 [`assets/design-baseline.txt`](assets/design-baseline.txt) 生成封面候选，选定母图 `s1.png` 后星型派生后续页（每批 ≤ 4 张，超 15 页分批确认）；若做 `3:4` 竖版且用户“只要图片”，运行 `scripts/media_tools.py export-images` 导出高清图片包即完成交付。

### Step 2：按页分片编写与四路素材路由（严禁单文件堆砌）

1. 读取 [阶段二还原与 PPTX 协议](references/restore-and-pptx.md)：
   - Track B 设计稿还原前，先逐张看清原图并运行 `<python> "<SKILL_DIR>/scripts/measure_slide_layout.py" --ref-dir assets/reference --out verify/layout-skeleton.json --json`，用 `scripts/media_tools.py` 处理无字净板、透明物件切片与精准裁切（**严禁将带字参考图 `<deck>/assets/reference/sN.png` 直嵌进 HTML**）。
   - Track A / C 内页定版式前，先判断这页主要给人听，还是给人查；两者兼顾时也先定主用法，见 [讲述型与查阅型](references/track-a-editorial-svg.md#三先选阅读方式再选版式骨架)。
   - Track A / C 架构、流程、数据与对比页参考 [`assets/layouts/s01-editorial-cover.html`](assets/layouts/s01-editorial-cover.html) 至 [`assets/layouts/s04-hero-metric-split.html`](assets/layouts/s04-hero-metric-split.html) 及 [`assets/icons-and-mockups.svg`](assets/icons-and-mockups.svg) 样机外框，相邻两页主动切换构图骨架，杜绝“三列圆角灰卡片墙”与任何网页表单控件（`<input>` / `<select>` / `<textarea>`）。
2. 写入 `web/theme.json`（跨页共享类放入 `global_css`；默认 `"motion": "none"` 静态，关键比较关系须留在静态画面里；确需 `data-morph-id` 对象延续或 `data-anim-trigger="click"` 讲者触发提示时设 `"refined"`，不靠翻页计时播完即退）与每页独立的 `web/slides/s01.html .. sNN.html`（演讲备注放入 `<aside class="notes">`）。

### Step 3：确定性壳组装与必跑质量门禁

1. 合并生成离线单文件 `web/index.html`（内置 `O` 键总览网格、`S` 键备注窗、弹簧过渡与零黑边 `@media print` PDF 分页），并运行静态门禁：
   ```text
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --ratio 16:9 --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
2. 若 `lint_deck.py` 返回非零退出码或告警，对照 [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md) 修复对应分片后重跑，禁止直接手改编译产物 `web/index.html`。
3. 当用户要求 `.pptx` 且 `doctor.py` 显示 Tier 1 就绪时，编译原生可编辑 `.pptx` 并执行双端核验（无浏览器环境自动启用 `--no-browser` / `--from-manifest` 回退）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```

## 三、交付边界与候选下一步

- **写安全与证据诚实**：覆盖既有演示文件前先获用户确认；绝不在任何产物或日志中暴露环境变量密钥；只汇报真实执行过的验证命令与层级。
- **阶段交付后可按需给出的下一步**（最多选 2–3 条，本轮停在确认点时不列）：
  1. **切换或微调单页版式/动效**：针对指定页改写 `web/slides/s0K.html` 或开启 `"motion": "refined"` + `data-morph-id` 一镜到底（秒级增量重编）。
  2. **导出原生可编辑 `.pptx` 或离线 PDF**：编译零文字栅格化的 `dist/deck.pptx` 或走浏览器 `@media print` 直出矢量 PDF。
  3. **派生 `3:4` 竖版社交图文摘要卡**：复用同一套配色与核心图表浓缩为 4–6 张竖版图文卡。

## 四、按需参考与脚本索引

- **参考规范**：[Track A 矢量图谱规范](references/track-a-editorial-svg.md) ｜ [Track B 艺术生图规范](references/track-b-art-direction.md) ｜ [阶段二还原与 PPTX 协议](references/restore-and-pptx.md) ｜ [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md)
- **Tier 0 纯标准库脚本**：`scripts/doctor.py`、`scripts/verify_contrast.py`、`scripts/extract_pptx_lite.py`、`scripts/preview_styles.py`、`scripts/gen_image_api.py`、`scripts/deck_shell.py`、`scripts/lint_deck.py`
- **Tier 1 增强脚本**：`scripts/media_tools.py`、`scripts/measure_slide_layout.py`、`scripts/html_to_pptx.py`、`scripts/verify_deck.py`
