---
name: otto-slide
description: >-
  制作与翻新多页演示文稿及社交图文组卡（16:9/3:4/9:16/1:1）：支持矢量图谱与母图生图双轨合成、离线多页 HTML 舞台组装、旧 PPTX 拆解及可编辑原生 PPTX 导出。做汇报答辩、新品路演、教学课件、口播幻灯、小红书图文或重做旧 PPT 时使用；不用于单张独立技术图谱（交给 otto-diagram-studio）、多页 Web 应用（交给 otto-ui-craft）、纯提示词改写（交给 otto-prompt-ui）或正文润色（交给 otto-humanize）。
license: MIT
compatibility: >-
  宿主中立，兼容任意支持 SKILL.md 的智能体；Tier 0 核心层（环境探测、16x8 WCAG 与 OKLCH 感知配色校准、存量 PPTX 拆解、三方向风格小样与 9x3 渐变三联看样、含 96 图标单色/Duotone 内联展开、离线二维码、可选暗场 3D WebGL 丝绸光场与反极性章节的 HTML 双窗演讲舞台组装、SVG 四维几何与微字静态体检、原生可编辑 OOXML PPTX 编译及本机 Chrome/Edge 免包 CDP 量测）仅依赖 Python 3.10+ 标准库，零第三方包。Tier 1 高保真图像裁切、像素骨架量测与缩略总览拼接按需使用 Pillow，可选 Playwright 与 LibreOffice。已在 Windows 实测单元测试，macOS 与 Linux 遵循标准库路径语义。
metadata:
  version: "0.5.0"
---

# otto-slide

`<SKILL_DIR>` 指当前 Skill 目录；`<python>` 指 Python 3.10+ 解释器（Windows 常用 `python` 或 `py -3`，macOS/Linux 常用 `python3`）。

以**双轨三模视觉引擎**构建兼具审美辨识度与文字/矢量可编辑性的多页幻灯片及图文卡片：先用零依赖脚本摸清本机能力并锁定场合、品牌与风格方向，再按题材走矢量图谱轨、艺术母图生图轨或混合轨完成组装与确定性门禁核验。

## 一、开局三道闸门与双轨三模选型

动笔写分片或出图前，依次过完三道轻量闸门：

1. **闸门 1 · 探测运行时与澄清场合（最多反问 1 轮 ≤ 3 题）**：
   - 先静默运行 `<python> "<SKILL_DIR>/scripts/doctor.py" --json` 确认 `pptx_mode`（`dom-playwright` / 免包直连本机浏览器的 `dom-cdp` / 无浏览器 `static-ooxml`）、`tier1_media_ready`（`Pillow`）以及生图通道状态。
   - 若用户需求宽泛且缺失「**使用场合**（现场演讲发布会 / 课堂课件或汇报 / 脱手传阅报告 / `3:4` 竖版社交图文）、**预计页数与核心结论**、**必含品牌或旧稿素材**」中 ≥ 2 项，提出 **2–3 个短问题（首项标推荐）** 后停下等待确认；若用户明确说“直接做 / 你来定”，按最贴合题材的默认假设推进并在大纲首行注明。
2. **闸门 2 · 品牌与存量旧稿先行（拒绝空想编造）**：
   - 翻新既有 `.pptx` 时，先运行零依赖提取器拆出标题、段落、表格、演讲备注与去重原图：
     ```text
     <python> "<SKILL_DIR>/scripts/extract_pptx_lite.py" "<旧稿.pptx>" --out-dir assets/media/pptx-import --write-manifest --json
     ```
   - 涉及真实品牌、产品、开源项目或人物时，先核实真实资料、官方标志与品牌主色（严禁重画失真 Logo 或虚构跑分数据；示例数据须显式标“示例数据”）。
3. **闸门 3 · 按「所需交付物 × 本机能力」选定视觉轨道（出母图前先核对 `Pillow` 与参考分支）**：
   - 先核对 `doctor.py` 的 `deliverable_routes`：`media_tools.py export-images`（仅打包既有等比图片，不会将 HTML 渲染为图片）及 Track B 阶段二量测/裁切（`measure_slide_layout.py`、`media_tools.py crop/sheet-slice`）**均必需 `Pillow`**。若能生图但无 `Pillow`，在生母图前即切换至 **Track A 零依赖 HTML/PDF（竖版用 `s09`）或原生 `.pptx`**，避免出图后卡在打包/还原阶段。
   - 参考文件按实际选中的分支按需加载：纯 Track A 只读 `track-a-editorial-svg.md`；纯 Track B 图片包只读 `track-b-art-direction.md`；需要 HTML/PPTX 组装或还原时再读 `restore-and-pptx.md`（混合轨 Track C 封面净板按需查 Track B 净板段，内页查 Track A）。

| 视觉轨道 | 适用题材与能力边界 | 核心视觉主角 | 按需参考规范 |
| --- | --- | --- | --- |
| **Track A · 编辑网格与矢量图谱** | 架构评审、技术复盘、学术课件、咨询报告，或无生图 / 无 `Pillow` 环境（含 `s09` `3:4` 竖卡 HTML/PDF/PPTX） | 瑞士细线网格 + `16×8` WCAG/OKLCH 皮肤（或 9 套 `16:9` 渐变 `visual_style`，含按需选开的 `aurora-silk`）+ 96 内联图标（单色/Duotone）+ 52 类放大 SVG 图谱 | [Track A 矢量图谱规范](references/track-a-editorial-svg.md) |
| **Track B · 艺术母图生图还原** | 品牌发布会、故事演讲、高表现力海报、`3:4` 小红书组图（**图片包导出与可编辑还原均需生图通道 + `Pillow`**） | 有名字的艺术流派 + 封面母图 `s1.png` 星型换镜头派生 + 四路素材还原 | [Track B 艺术生图规范](references/track-b-art-direction.md) |
| **Track C · 混合路演（实战常用）** | 既有品牌调性又有硬核架构/数据的产品发布与路演（无 `Pillow` 时封面改用纯 CSS/SVG 反极性舞台） | 封面/章节转场页走 Track B 艺术净板；架构/对比/数据内页同色系走 Track A 矢量 SVG | 按需查 Track B 净板 + Track A 内页 |

## 二、标准执行主流程

### Step 1：视觉定调（“Show, don't tell” 三方向预览）与大纲拍板

- **Track A / Track C 选皮肤**：未指定现成风格时，运行零依赖预览器生成 3 张版式、字族与 `16×8` WCAG 配色各异的 HTML 封面看板（传入 `--brand-color` 时自动沿 OKLCH 明度轴保色相校准至 `≥ 4.5:1`，并派生 `--status-ok/warn/danger/info` 语义状态色），也可从 [`assets/themes/curated-pairings.json`](assets/themes/curated-pairings.json) 挑选：
  ```text
  <python> "<SKILL_DIR>/scripts/preview_styles.py" --title "<标题>" --subtitle "<副标>" --kicker "<眉题>" --metric "<核心指标>" --metric-label "<说明>" --out preview/style-options.html --json
  ```
- **渐变舞台与技术版式（16:9）**：运行 `<python> "<SKILL_DIR>/scripts/preview_styles.py" --visual-styles --out preview/visual-styles.html --json` 生成 9 套双色相（`--accent` + `--accent-2`）`visual_style` 在 `cover / diagram / reading` 三角色下的三联同屏看样板，结合[九种双光谱预设与八页技术样稿](references/visual-styles.md)（含 2.5D 空间爆炸分层 `s04`、光缝扫过对比 `s05`、环形遥测与因果批注 `s06`、曲线拐点/瀑布直标 `s07`、终端+离线二维码收口 `s08` 及仅按用户点名启用的暗场 3D 丝绸 `"aurora-silk"` + `"ambient": "webgl-silk"`）选定 `theme.visual_style`。**严禁默认强绑 `"ambient": "webgl-silk"` 或把其他风格强改丝绸风**。
- **用内页选风格（16:9）**：若已有短大纲且证据适合 2–4 项非负数值比较，可参考 [`assets/previews/global-ev-sales.zh-CN.json`](assets/previews/global-ev-sales.zh-CN.json) 准备真实 `story.json`（不捏造数值），运行 `<python> "<SKILL_DIR>/scripts/preview_styles.py" --story story.json --out preview/story-options.html --json`。选定方向后从同名 JSON 的 `options[].theme` 取主题进入 Step 2（预览板本身不是导出输入）。
- **Track B 出母图**：按 [Track B 艺术生图规范](references/track-b-art-direction.md) 三级路由（宿主原生生图优先 → `scripts/gen_image_api.py` 环境变量接口 → 无通道时切 Track A 或输出 6 段提示词包）并附上 [`assets/design-baseline.txt`](assets/design-baseline.txt) 生成封面候选，定稿母图 `s1.png` 后星型派生后续页（每批 ≤ 4 张，超 15 页分批确认）；`3:4` 竖版仅需图片时，Gemini/原生精确 `3:4`（`1104x1472`）直接运行 `scripts/media_tools.py export-images --deck . --ratio 3:4`，OpenAI 固定 `1024x1536`（`2:3`）预留边缘留白并加 `--fit crop` 居中裁切打包。

### Step 2：按页分片编写与四路素材路由（严禁单文件堆砌）

1. 读取 [阶段二还原与 PPTX 协议](references/restore-and-pptx.md)：
   - Track B 还原前逐张核对原图并运行 `<python> "<SKILL_DIR>/scripts/measure_slide_layout.py" --ref-dir assets/reference --out verify/layout-skeleton.json --json`，用 `scripts/media_tools.py` 处理净板、透明切片与裁切（**严禁将带字草稿 `<deck>/assets/reference/sN.png` 直嵌进 HTML**）。
   - Track A / C 先定每页阅读主模式（讲述型 vs 查阅型），在 [`assets/layouts/s01-editorial-cover.html`](assets/layouts/s01-editorial-cover.html) 至 [`assets/layouts/s11-quadrant-matrix.html`](assets/layouts/s11-quadrant-matrix.html) 十一套骨架（或 `visual_style` 下的 [`assets/visual-styles/layouts/s01-signal-cover.html`](assets/visual-styles/layouts/s01-signal-cover.html) 至 [`assets/visual-styles/layouts/s08-terminal-qr-closing.html`](assets/visual-styles/layouts/s08-terminal-qr-closing.html) 八套光学/空间/遥测/离线二维码骨架，封面或大字金句页可加 `"chrome": "minimal"` 隐藏顶底栏）及 [`assets/icons-and-mockups.svg`](assets/icons-and-mockups.svg) 大字阶样机框间切换节奏；图标写 `<svg data-icon="agent" class="icon-md"></svg>` 或大画幅 `<svg data-icon="oauth-key" data-icon-variant="duotone" data-icon-frame="halo" class="vs-symbol"></svg>`（96 图标库自动按尺寸分级线宽并内联展开），离线二维码写 `<svg data-qr="https://..." class="vs-qr-box"></svg>`（纯标准库单复合路径展开），仅高密小图/截图按需加 `data-lightbox="true"`（通过 `Z` 键或 `Alt/Ctrl+点击` 放大，单击页面只做步进翻页，整页矢量大图不默认加灯箱），杜绝“三列圆角灰卡片墙”、`< 18px` 蚂蚁字与任何网页表单控件（`<input>` / `<select>` / `<textarea>`）。
2. 写入 `web/theme.json`（设置 `font_style` 同步网页与 PPTX 字族；默认 `"motion": "none"`、`"ambient": "none"` 静态零膨胀，仅在用户明确要求动态/流光舞台时才设 `"motion": "refined"` 及暗场专属 `"ambient": "webgl-silk"`；支持跨页 HTML/SVG 原子图元 `data-morph-id`、讲者聚光灯 `data-focus-step="1..N"` 与同步因果批注 `data-step-callout="1..N"`、`data-signature="seam-sweep|spatial-explode|pulse-packet"` 导演级动效、`data-signal-pulse` 柔和信号流光、`data-anim-trigger="click"` 或终值安全的 `data-count-up`；可设 `"progress_bar": false` 关闭底部 `2px` 进度光带）及每页独立的 `web/slides/s01.html .. sNN.html`（备注放入 `<aside class="notes">`）。

### Step 3：确定性壳组装与必跑质量门禁

1. 组装离线单文件 `web/index.html`（内置 `O` 键总览、`S` 键备注、`E` 键页内改字校对与 HTML 导出、`P` 键 `BroadcastChannel` 双窗演讲者副屏、`B` 键黑屏、`2px` 进度光带、`Z` / `Alt+点击` 显式灯箱、弹簧过渡与零黑边 `@media print` PDF）并运行静态门禁：
   ```text
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --ratio 16:9 --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
2. 若 `lint_deck.py` 报错或告警，对照 [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md) 修改分片后重跑，禁止直接手改 `web/index.html`。
3. 需要 `.pptx` 时，运行三级渐进编译器与结构/文案/HTML 舞台截图核验（需在 PPT 中保留点击与聚光灯分步时加 `--expand-click-steps`，`verify_deck.py` 会按展开帧核对必显/禁显文案、表格、图片内容与次数、备注；开启 `"ambient": "webgl-silk"` 且希望每页 PPTX 单独烘焙该页专属 WebGL 静态丝绸构图底图时可加 `--bake-ambient-bg`（仅浏览器 DOM 路径生效，默认轻量复用 3 张离线 3D 丝绸底板）；Morph 和图片对账复用导出时的源稿量测路径；无法重放 DOM 时报告 `skipped`（详见交付协议）；`--slides` 按源 HTML 页号过滤；无浏览器服务器加 `--no-browser`；默认开启 `--audit` 且门禁通过才覆盖目标文件，需将语义段落合并为带内联样式 run 的可重排文本框时加 `--text-grouping block`）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```

## 三、交付边界与候选下一步

- **写安全与分层证据诚实**：覆盖既有交付文件前先获用户确认；绝不在产物或日志中暴露环境变量密钥；`doctor.py` 仅做静态可执行文件/包发现（`predicted_pptx_mode`），汇报时必须依据 `html_to_pptx.py` 与 `verify_deck.py` 的 `actual_pptx_mode`、`tier_status`（逐层 `passed / skipped(reason) / failed`）与 `delivery_summary` 如实说明——明确 `browser_screenshots` 截取的是 HTML 舞台而非 PowerPoint/WPS 实机放映，不凭单个 `OK` 外推未执行的实机层级。
- **阶段交付后可按需给出的下一步**（最多选 2–3 条，停在确认点时不列）：
  1. **切换单页骨架、反极性章节或受控动效**：改写指定 `web/slides/s0K.html`，或开启 `"motion": "refined"` + HTML/SVG `data-morph-id` / `data-focus-step` 聚光灯。
  2. **导出原生可编辑 `.pptx`（含可选 `--expand-click-steps`）或离线矢量 PDF**。
  3. **派生 `3:4` 竖版社交图文摘要卡**：复用同套 OKLCH 配色与 `s09` 骨架浓缩为 4–6 张竖卡。

## 四、按需参考与脚本索引

- **参考规范**：[Track A 矢量图谱规范](references/track-a-editorial-svg.md) ｜ [渐变风格与 2.5D 技术版式](references/visual-styles.md) ｜ [Track B 艺术生图规范](references/track-b-art-direction.md) ｜ [阶段二还原与 PPTX 协议](references/restore-and-pptx.md) ｜ [10 大失败模式与门禁铁律](references/failure-modes-and-gates.md)
- **Tier 0 纯标准库脚本**：`scripts/doctor.py`、`scripts/verify_contrast.py`、`scripts/extract_pptx_lite.py`、`scripts/preview_styles.py`、`scripts/gen_image_api.py`、`scripts/deck_shell.py`、`scripts/lint_deck.py`、`scripts/html_to_pptx.py`、`scripts/verify_deck.py`
- **Tier 1 媒体增强脚本（`Pillow`）**：`scripts/media_tools.py`、`scripts/measure_slide_layout.py`
