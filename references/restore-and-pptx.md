# 阶段二还原、多文件壳组装与原生 PPTX 交付协议

返回 [`SKILL.md`](../SKILL.md)。本规范定义如何将 Track A 的矢量分片或 Track B 定稿的 `s1..sN.png` 组装为高保真离线网页幻灯片（`web/index.html`），并按需编译为文字 100% 可编辑的原生 `.pptx`（`dist/deck.pptx`）。

---

## 一、多画幅统一坐标系

| 画幅比例 | HTML 舞台像素 | Track B 推荐生图尺寸 | 原生 PPTX 页面尺寸 | 默认交付建议 |
| --- | --- | --- | --- | --- |
| `16:9`（默认） | `1920×1080` | `1536x864` / `1536x1024` | `13.33×7.5 in` | 可编辑 HTML + 按需原生 `.pptx` |
| `3:4`（小红书/竖卡） | `1080×1440` | `1104x1472` / `1024x1536` | `7.5×10 in` | 默认 `export-images` 导图片包；需改字时进 HTML/PPTX |
| `9:16`（竖屏口播） | `1080×1920` | `864x1536` / `1024x1536` | `7.5×13.33 in` | 图片包或竖屏 HTML 舞台 |
| `1:1`（方形贴文） | `1440×1440` | `1024x1024` | `10×10 in` | 图片包或方形 HTML 舞台 |

换算常数恒定为 **`2 HTML px = 1 PPTX pt`**（`1 px = 6,350 EMU`）。`1920×1080` 画布下演讲展示型正文保持 `26–36px`（对应 PPTX `13–18pt`），传阅数据报告型正文与表格保持 `18–24px`（PPTX `9–12pt`），严禁出现网页式 `12–14px` 蚂蚁字。

---

## 二、Track B 设计稿像素量测与四路素材路由

从 Track B 设计稿进入可编辑还原前，**必须逐张查看单页原图**（严禁看 `2×2` 缩略图盲写），并先运行像素骨架量测脚本（需 Tier 1 `Pillow`）：

```text
<python> "<SKILL_DIR>/scripts/measure_slide_layout.py" --ref-dir assets/reference --out verify/layout-skeleton.json --json
```

根据 `layout-skeleton.json` 中的 `backdrop_recommendation`、`headline_est_font_px` 与包围盒坐标，按四路路由准备干净素材（**严禁将带字设计稿 `assets/reference/sN.png` 直接塞进 HTML**，`deck_shell.py` 与 `lint_deck.py` 会直接拦截）：

| 路径 | 适用视觉元素 | 标准处理方式 |
| --- | --- | --- |
| **1. 满版无字净板** (`assets/plates/`) | 连续光影、纸纹肌理、满版场景底图 (`clean_backdrop_plate`) | 优先复用封面无字底图 `bg-plate.png`；单页特殊底图单独生成去字净板并通过 `bg_image` 注入 |
| **2. 透明前景重绘切片** (`assets/cutouts/`) | 角色吉祥物、手绘插画物件、立体图标 | 用 `scripts/media_tools.py sheet-prompt` 生成物件网格提示词，图生图出白/透底网格后用 `sheet-slice` 切出干净透明 PNG/WebP |
| **3. 精准原样裁切** (`assets/crops/`) | 真实产品截图、人物实拍、地图（严禁裁多行可读文字卡） | 用 `scripts/media_tools.py crop` 裁切；纯色底优先 `--remove-bg none` 配 `--fade-edge` + `--matte-bg "#HEX"`；被画布边缘截断的出血素材必须用 `top/bottom/left/right: 0` 贴死画布边缘 |
| **4. 原生代码与矢量图** | 所有标题、正文、KPI 数字、表格、52 类 SVG 架构/统计图 | 原生 HTML / CSS / 内联 `<svg>`，确保 100% 文字可改且放大不糊 |

---

## 三、多文件分片与确定性舞台组装（`scripts/deck_shell.py`，Tier 0 零依赖）

严禁手写上百行缩放/翻页样板代码，也严禁直接改编译后的 `web/index.html`。始终维护 `web/theme.json` + 按页拆分的 `web/slides/s01.html .. sNN.html`：

1. **`web/theme.json`**：可直接指定 `"skin": "flexoki", "palette": "observable"` 自动注入 `16×8` WCAG 校验色板，设置 `"font_style"`（`sans` / `tech` / `serif` / `editorial` / `poster` / `kinetic` / `wenkai`）、`"motion"`（默认 `"none"` 静态；用户要求动效时设 `"refined"` 或 `"cinematic"`）及跨页复用的 `"global_css"`。
2. **单页分片 `web/slides/s01.html`**：顶部写 `<!-- slide: {"slide_number": 1, "transition": "morph"} -->`，页内 `<style>` 会被自动加上 `.slide[data-slide="1"]` 作用域前缀；演讲者备注写在 `<aside class="notes">...</aside>` 中，组装时自动剥离至 `data-notes`。
3. **组装与静态门禁**：
   ```text
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --ratio 16:9 --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
   生成的 `web/index.html` 原生支持双击 `file://` 离线打开、方向键/触屏滑动翻页、**`O` 键全览缩略图网格**、**`S` 键演讲者备注浮层**、`?slide=1..N` 无控件截图态以及浏览器 `Ctrl/Cmd+P` 零黑边矢量 PDF 打印。

---

## 四、原生可编辑 `.pptx` 编译与双端核验（Tier 1）

交付 `.pptx` 前，先看 `doctor.py` 的 `pptx_mode`。无论走哪条编译路径，交付前都运行 `verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify`：它会逐页回读可编辑文字与表格单元格，核对标题、正文、独立标签及 SVG `<text>`；缺失报告写在 `pptx_text_parity.missing`，命令退出码为 1。`--skip-render` 只跳过截图，不跳过文字验收。编译器自己的结构审计通过，不代表文字保真。

文字验收基于静态 HTML，忽略空白及换行差异，不计自动生成的舞台页眉、讲稿备注、SVG 无障碍描述和显式隐藏的内容（`hidden`、`aria-hidden="true"` 或内联 `display:none` / `visibility:hidden`）。它不解析样式表可见性、脚本生成文字、伪元素或图片中的文字，也不证明阅读顺序、布局和字体一致。核验失败时，不把 PPTX 草稿当成品交付；修正后重验，或先交付已验证的 HTML/PDF。

按运行时选择：

1. **标准 DOM 几何 + 原生 SVG 图元编译**（`pptx_mode == "dom-playwright"`，已安装 `python-pptx` + `Pillow` + `lxml` + `playwright` 及浏览器）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```
   * 普通 HTML 可见文字用 Chromium 的 DOM Range 量测，独立标签与内联文字都可导出为原生文本框；保留测得的位置、换行、基本字号和颜色。长段落或混合样式可能拆成多个可编辑文本框。此路径不会把所有 CSS 边框、背景、排版、网页链接和字体原样移植到 PowerPoint，需另做版面复核；
   * 规则内联 `<svg>`（仅含 `<rect>`、`<circle>`、`<ellipse>`、`<line>`、`<polyline>`、`<polygon>`、`<text>` 的纯几何架构/柱状图）优先映射为原生 PowerPoint 矢量形状与可编辑文本框；带复杂贝塞尔曲线、渐变或遮罩的 `<svg>` 自动以 `2x DPR` 高清透明图兜底；
   * `data-morph-id="<id>"` 文本锚点必须挂在能明确对应**单个可编辑文本框**的元素上（如单行标题 `<h1>`/`<h2>` 或独立名称 `<strong data-morph-id="steward">Steward</strong>`），图片锚点直接挂在单个 `<img data-morph-id="...">`（或 manifest `image` 元素）上，HTML 与 PPTX 共用同一属性，不新增网页或 PPTX 专用属性。若文本容器含多个候选、元素文字拆成多个文本框或同页 ID 重复，导出器保留全部文字、不生成 `!!<id>`（不静默赋给第一个子文本），并在 `diagnostics` 中输出带页码与 ID 的诊断；
   * 转场按目标页 `transition` 判断：`none` 不得因共享 ID 写入 Morph；`auto` 或 `morph` 仅在找到有效相邻配对（文本配文本、图片配图片）时写入 `!!<id>` 与 `<p159:morph option="byObject"/>`；显式 `morph` 找不到有效配对时自动降级为 `<p:fade/>` 淡入、报告原因，且不计入 `morph_transitions`。网页端页内 CSS/WAAPI 动画与点击步进不会导出为 PPTX `<p:timing>` 序列（导出页收敛为静态终态），关键比较关系须留在静态画面里，且 HTML 与 PowerPoint/WPS 需分开核验。
2. **无无头浏览器回退路径**（`pptx_mode == "manifest-fallback"`，有 `python-pptx` + `Pillow` 但无法启动无头 Chromium）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --from-manifest deck-manifest.json --out dist/deck.pptx --audit --json
   ```
   或直接通过 `html_to_pptx.py --html web/index.html --no-browser --out dist/deck.pptx` 调用内置纯静态分片解析回退器生成可编辑 `.pptx`（若未显式传 `--no-browser` 而被动降级，编译器与 `verify_deck.py` 均会发出 `degraded-to-static-ooxml` 告警，并对导出 `slideN.xml` 执行启发式 `pptx-shape-overlap` 文本框/表格碰撞审计），同时在交付报告中如实说明未执行浏览器像素截图对比。
3. **纯 Tier 0 零第三方包环境**（`pptx_mode == "html-print-pdf"`）：直接交付通过 `lint_deck.py` 校验的离线单文件 `web/index.html`（支持浏览器一键另存零黑边 `16:9` PDF），并给出单行可选依赖安装命令 `pip install python-pptx pillow lxml playwright`。
