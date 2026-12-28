# 阶段二还原、多文件壳组装与原生 PPTX 交付协议

返回 [`SKILL.md`](../SKILL.md)。本规范定义如何将 Track A 的矢量分片或 Track B 定稿的 `s1..sN.png` 组装为高保真离线网页幻灯片（`web/index.html`），并编译为文字与矢量图元可编辑的原生 `.pptx`（`dist/deck.pptx`）。

---

## 一、多画幅统一坐标系

| 画幅比例 | HTML 舞台像素 | Track B 直过门禁生图尺寸 | 原生 PPTX 页面尺寸 | 默认交付与比例注意 |
| --- | --- | --- | --- | --- |
| `16:9`（默认） | `1920×1080` | `1536x864` / `1920x1080` | `13.33×7.5 in` | 可编辑 HTML + 按需原生 `.pptx`（OpenAI 固定 `1536x1024` 属 `3:2`，进 `export-images` 需传 `--fit crop`） |
| `3:4`（小红书/竖卡） | `1080×1440` | `1104x1472` / `1080x1440` | `7.5×10 in` | 有 `Pillow` 用 `export-images` 导图片包（OpenAI 固定 `1024x1536` 属 `2:3`，须预留上下留白并传 `--fit crop`）；无 `Pillow` 或需改字直接走 `s09` HTML/PPTX |
| `9:16`（竖屏口播） | `1080×1920` | `864x1536` / `1080x1920` | `7.5×13.33 in` | 同上，Gemini 用 `864x1536`，OpenAI `1024x1536` 须预留左右留白并传 `--fit crop` |
| `1:1`（方形贴文） | `1440×1440` | `1024x1024` / `1440x1440` | `10×10 in` | 图片包（需 `Pillow`）或方形 HTML 舞台 |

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
   - **组装与静态门禁（区分裸分片、组装舞台与打印 PDF 三种视图）**：
   ```text
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --ratio 16:9 --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
   - **裸分片 vs 交付舞台 vs 打印 PDF**：浏览器直开裸 `s05.html` 仅展示兜底深底，必须经 `deck_shell.py` 注入真实主题与反极性配色后在 `web/index.html` 验收；`O` 键总览使用带后缀的引用保真克隆隔离 ID；`@media print` 导出的是关动效且裁切画布外溢内容的**每页终态**（非点击分步帧），不可依赖打印修复超版心文案。

---

## 四、三级渐进式原生 `.pptx` 编译与双端核验

内置 `scripts/html_to_pptx.py` 基于纯标准库直接序列化合规 OOXML（无需安装 `python-pptx`），默认执行结构与叠框/越界审计（`--no-audit` 可显式关闭），并输出 `predicted_mode` 与 `actual_mode`。交付 `.pptx` 前必须运行 `verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify` 核对 `tier_status`（逐层 `passed / skipped(reason) / failed`）与 `delivery_summary`。

1. **实时浏览器 DOM 量测路径**（优先级 1 `dom-playwright`；优先级 2 **`dom-cdp`** 免装第三方包直连本机 Chrome / Edge / 缓存 Chromium，默认导航前开启离线网络隔离）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```
   - **文本分组模式与二次编辑边界（`--text-grouping line|block`）**：默认 `line` 按 `Range.getClientRects()` 冻结逐行折行坐标以实现 1:1 视觉几何保真（适合定稿放映；大幅增删多行标题/加粗短语时相邻行盒不会联动重排，多行拆分标题也会按单锚契约跳过 `!!morph`）。若要求导出后整段改字重排，传 `--text-grouping block` 将语义块（`h1..h6`/`p`/`li`/`blockquote`/`pre`，不含嵌套 `data-morph-id` 或内嵌媒体）合并为单个保留内联 `<a:r>` 样式 run 与 `<a:br>` 换行的自动折行框；`s01` 双栏封面标题已绑定 `var(--ts-h1, 102px)`，遇超长中文标题（`> 18` 字）或窄竖版时可在 `theme.json` 的 `tokens` 下调 `"--ts-h1"` 或在分片覆写 `.ed-title` / 改用 `s09`/`s10` 布局；
   - **全矢量 SVG 与曲线路径编译**：内联 `<svg>` 中的 `<rect>`、`<circle>`、`<ellipse>`、`<line>`、`<polyline>`、`<polygon>`、`<text>` 及带圆弧/贝塞尔曲线的 `<path>`（`M/L/H/V/C/S/Q/T/A/Z`）编译为原生 PowerPoint 矢量形状（含旋转/斜切等价路径转换、局部 `color` 与半透明混色保真）；
   - **HTML + SVG 原子图元统一单锚点 `!!morph` 契约**：`data-morph-id="<id>"` 可挂在单个可编辑 HTML 文本框、单个 `<img>` 或单个 SVG 原子图元；挂在容器、多行拆分文本或同页重名元素上时保留内容并在 `diagnostics` 报告原因；
   - **可选分步展开导出（`--expand-click-steps`）**：将 `data-anim-trigger="click"` 与 `data-focus-step="1..N"` 克隆展开为渐进帧（自动同步改写每帧 HTML/SVG/ARIA/`url(#...)` 与作用域 CSS `#id` 选择器），并在包元数据记录分步标记；`verify_deck.py` 自动识别并按展开帧核对文案、表格、内嵌图片内容及出现次数（背景图单独核对）、备注和无转场跟进帧。`--slides` 按源 HTML 页号过滤并自动映射至展开帧。核对图片时保留源素材；WebP 等需转码的素材使用编译器的同一转换路径生成期望内容。对可重建源稿位置的 HTML 导出，按内容身份逐一匹配图片左上角位置（同图重复出现时不依赖对象顺序），横纵各允许画布对应边长 `1%` 的偏差；不检查尺寸、裁切或层叠顺序，manifest 和未知编译模式只核对媒体身份与数量。静态 PPTX 从源稿重算转场与锚点。实时 DOM 产物用原导出引擎和包中记录的 `line` / `block` 分组离线重放源稿（含展开帧），再核对 `pptx_media_parity` 和 `pptx_transition_parity`，不从成品反推预期。引擎不可用、旧包缺少分组记录、静态门禁失败或传入 `--skip-render` 时，依赖 DOM 的部分注明跳过原因；确定性的转场规则仍会检查；
   - **HTML 舞台无头截图（`browser_screenshots`）**：静态 `lint_deck` 通过且 `Pillow` 与浏览器就绪时，`verify_deck.py` 在离线隔离上下文截取 HTML 舞台 `html-sNN.png` 并拼接 `html-overview.png`（注：该层验证的是 HTML 舞台渲染，不等同于 PowerPoint/WPS 实机放映）。

2. **纯静态无浏览器编译路径**（优先级 3 `static-ooxml`：传入 `--no-browser`、`--from-manifest`，或处于无浏览器的纯命令行服务器）：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --no-browser --out dist/deck.pptx --audit --json
   ```
   - 仅靠 Python 3.10+ 标准库完成标题、独立标签、左右分栏、比例表格、曲线 SVG 矢量图、反极性章节与 `!!morph` 的 OOXML 编译及 `audit_ooxml_slide_overlaps` 叠框审计；
   - 若未显式传 `--no-browser` 而因缺少浏览器被动回退，编译器与 `verify_deck.py` 会输出 `degraded-to-static-ooxml` 告警，交付时须如实说明未做浏览器实时断行量测与截图渲染。
