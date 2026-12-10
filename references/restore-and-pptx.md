# 阶段二还原、多文件壳组装与原生 PPTX 交付协议

返回 [`SKILL.md`](../SKILL.md)。本规范定义如何将 Track A 的矢量分片或 Track B 定稿的 `s1..sN.png` 组装为高保真离线网页幻灯片（`web/index.html`），并编译为文字与矢量图元可编辑的原生 `.pptx`（`dist/deck.pptx`）。

---

## 一、多画幅统一坐标系

| 画幅比例 | HTML 舞台像素 | Track B 推荐生图尺寸 | 原生 PPTX 页面尺寸 | 默认交付建议 |
| --- | --- | --- | --- | --- |
| `16:9`（默认） | `1920×1080` | `1536x864` / `1536x1024` | `13.33×7.5 in` | 可编辑 HTML + 按需原生 `.pptx` |
| `3:4`（小红书/竖卡） | `1080×1440` | `1104x1472` / `1024x1536` | `7.5×10 in` | 默认 `export-images` 导图片包；需改字时进 HTML/PPTX（参考 `s09`） |
| `9:16`（竖屏口播） | `1080×1920` | `864x1536` / `1024x1536` | `7.5×13.33 in` | 图片包或竖屏 HTML 舞台 |
| `1:1`（方形贴文） | `1440×1440` | `1024x1024` | `10×10 in` | 图片包或方形 HTML 舞台 |

换算常数恒定为 **`2 HTML px = 1 PPTX pt`**（`1 px = 6,350 EMU`）。舞台按横屏/竖屏自动注入自适应字阶与边距变量（`--pad-x`、`--pad-y`、`--ts-kicker`、`--ts-body`、`--ts-h2`、`--ts-h1`、`--ts-hero-num`）。演讲展示型正文保持 `26–36px`（PPTX `13–18pt`），查阅型正文与表格保持 `18–24px`（PPTX `9–12pt`），`lint_deck.py` 会对 `< 18px` 的微字发出告警。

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
| **4. 原生代码与矢量图** | 所有标题、正文、KPI 数字、表格、64 类 `data-icon` 与 52 类 SVG 图谱 | 原生 HTML / CSS / 内联 `<svg>`，确保文字可改且矢量放大不糊 |

---

## 三、多文件分片与确定性舞台组装（`scripts/deck_shell.py`，Tier 0 零依赖）

严禁手写上百行缩放/翻页样板代码，也严禁直接改编译后的 `web/index.html`。始终维护 `web/theme.json` + 按页拆分的 `web/slides/s01.html .. sNN.html`：

1. **`web/theme.json`**：可指定 `"skin": "flexoki", "palette": "observable"`（可选配 `"brand_color": "#HEX"` 触发 OKLCH 保色相明度校准）自动注入 `16×8` WCAG 色板及 `--status-ok/warn/danger/info`、`--accent-tint`、`--surface-elevated` 令牌；设置 `"font_style"`（`sans` / `tech` / `serif` / `editorial` / `poster` / `kinetic` / `wenkai`，同时决定网页 `@font-face` 与导出 `.pptx` 的 `ppt/theme/theme1.xml` 主副/等宽字族）、`"motion"`（默认 `"none"` 静态；按需设 `"refined"` 或 `"cinematic"`）及跨页复用的 `"global_css"`。
2. **单页分片 `web/slides/s01.html`**：
   - 顶部元数据注释支持 `<!-- slide: {"slide_number": 5, "variant": "inverse", "transition": "morph", "include_header": false} -->`（`"variant": "inverse"` 自动切换同色系反极性章节配色）；
   - 页内 `<style>` 自动加上 `.slide[data-slide="N"]` 作用域前缀；`<svg data-icon="shield-check" class="icon-md"></svg>` 在组装期自动内联展开为单色矢量 `<path>`；演讲者备注写在 `<aside class="notes">...</aside>` 中。
3. **组装与静态门禁**：
   ```text
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --ratio 16:9 --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```

---

## 四、三级渐进式原生 `.pptx` 编译与双端核验

内置 `scripts/html_to_pptx.py` 基于纯标准库直接序列化合规 OOXML（无需安装 `python-pptx`），并按 `doctor.py` 的 `pptx_mode` 执行三级渐进式几何量测。无论走哪条路径，交付 `.pptx` 前都必须运行 `verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify` 逐页回读校验标题、正文、独立行内标签、SVG `<text>` 与表格单元格（`pptx_text_parity.missing == []`）。

1. **实时浏览器 DOM 量测路径**（优先级 1 `dom-playwright` 使用 `playwright` 包；优先级 2 **`dom-cdp`** 免装第三方包，用纯标准库 WebSocket 直连本机 Chrome / Edge / 缓存 Chromium）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```
   - **文本、字体与比例表格**：通过浏览器 `Range.getClientRects()` 精确捕获真实折行位置、字号、计算后颜色与累积 `opacity` 混色；按 `theme.font_style` 映射中西文与等宽字体（如 `editorial` -> `Georgia` + `Songti SC`，`tech` -> `Space Grotesk` + `JetBrains Mono`）；`<table>` 按实测单元格像素宽或 `<col>`/`<th>` 宽度规格生成比例 `<a:gridCol>` 与行高；
   - **全矢量 SVG 与曲线路径编译**：内联 `<svg>`（含 `data-icon` 展开图标与 `<g transform="...">` 仿射变换）中的 `<rect>`、`<circle>`、`<ellipse>`、`<line>`、`<polygon>`、`<text>` 及**任意带圆弧/三次/二次贝塞尔曲线的 `<path>`（`M/L/H/V/C/S/Q/T/A/Z`）** 均直接编译为原生 PowerPoint 矢量形状（`<a:prstGeom>` / `<a:custGeom>` / `<a:cubicBezTo>`）与可编辑文本框，并自动继承 `currentColor`；
   - **HTML + SVG 原子图元统一单锚点 `!!morph` 契约**：`data-morph-id="<id>"` 可挂在单个可编辑 HTML 文本元素、单个 `<img>`，或 `<svg>` 内的单个原子图元（`<rect>` / `<circle>` / `<ellipse>` / `<line>` / `<polygon>` / `<path>` / `<text>`；其中 SVG `<text>` 可跨页与 HTML 标题互通配对）。挂在 `<svg>` 根、`<g>` 组、多行拆分文本或同页重名元素上时，编译器保留全部内容、跳过 `!!<id>` 并在 `diagnostics` 明确报告原因；目标页 `transition="none"` 抑制 Morph，显式 `transition="morph"` 无有效配对时自动降级为 `<p:fade/>`；
   - **可选分步展开导出（`--expand-click-steps`）**：默认关闭以保持 HTML 与 PPTX 页数 1:1 对齐；当页面含 `data-anim-trigger="click"` 或 `data-focus-step="1..N"` 且用户希望在 PPT 翻页时保留分步揭示与聚光灯降暗节奏时，追加 `--expand-click-steps` 即可自动克隆展开为渐进幻灯片帧并保持前后页 `!!morph` 衔接；
   - **无头截图核验**：安装 `Pillow` 且本机有浏览器时，即使未装 `playwright` 包，`verify_deck.py` 也会自动走 `dom-cdp` 截取每页 `html-sNN.png` 并拼接 `html-overview.png`。

2. **纯静态无浏览器编译路径**（优先级 3 `static-ooxml`：传入 `--no-browser`、`--from-manifest`，或处于无浏览器的纯命令行服务器）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --no-browser --out dist/deck.pptx --audit --json
   ```
   - 仅靠 Python 3.10+ 标准库完成标题、独立标签、左右分栏、比例表格、曲线 SVG 矢量图、反极性章节与 `!!morph` 的 OOXML 编译及 `audit_ooxml_slide_overlaps` 叠框审计；
   - 若未显式传 `--no-browser` 而因缺少浏览器被动回退，编译器与 `verify_deck.py` 会输出 `degraded-to-static-ooxml` 告警，交付时须如实说明未做浏览器实时断行量测与截图渲染。
