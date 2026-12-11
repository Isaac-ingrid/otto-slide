# 渐变风格与技术演示版式（16:9）

`visual_style` 是 `deck_shell.py` 写文件时可选的主题字段，不会改变既有默认主题。先用同一套五页技术叙事样稿（封面、图标流、论断证据、2.5D 空间分层、光缝对比）检视明暗与角色路由，再确定整稿画风。

| `visual_style` | 风格 | 极性 | 推荐场合 |
| --- | --- | --- | --- |
| `ice-fog` | 冰蓝雾面 | `light` | 讲义、研究、常规技术汇报 |
| `mint-glass` | 薄荷玻璃 | `light` | 安全、工作区、工具链 |
| `deep-aurora` | 深空极光 | `dark` | 发布会或章节转场 |
| `titanium` | 石墨钛金 | `dark` | 正式简报、产品亮相 |
| `amber` | 琥珀信标 | `dark` | 路线图、里程碑、复盘 |
| `cobalt` | 钴蓝电场 | `dark` | 基础设施、工程架构 |
| `orchid` | 雾紫光谱 | `light` | AI 研究、教学、趋势报告 |
| `rose` | 玫瑰铜箔 | `light` | 案例拆解、合作提案 |

## 从三联选样看板与五页样稿试起

先生成 8 套渐变预设在 `cover / diagram / reading` 三角色下的同屏三联选样板（含明暗极性筛选、灰度检视、全屏放大与一键复制 `theme.json`）：

```text
<python> "<SKILL_DIR>/scripts/preview_styles.py" --visual-styles --title "从云端到本机" --out preview/visual-styles.html --json
```

选定 `visual_style` 后，在稿件目录创建 `theme.json`（如需柔和信号流光脉冲，可显式加 `"motion": "refined"`；默认 `"none"` 全程静止）：

```json
{"visual_style":"cobalt","motion":"refined","lang":"zh-CN","title":"从云端到本机"}
```

```text
<python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir "<SKILL_DIR>/assets/visual-styles/layouts" --theme theme.json --out web/index.html --json
<python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
<python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --text-grouping block --json
<python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
```

五页起始分片（`assets/visual-styles/layouts/`）均可直接复制并用真实业务事实替换：

1. `s01-signal-cover.html`（`cover`）：光缝眉题（`.vs-seam`）、两拍渐变高光标题（`.vs-text-shine`）、三段式 KPI 锚点（`.vs-metric`）与双层零滤镜光晕信号主图。
2. `s02-icon-flow.html`（`diagram`）：96 图标库双层 `data-icon-variant="duotone"` + `data-icon-frame="halo|tile|reticle"` 等高三步链路与 `.vs-panel` 顶缘折射面板；开启 `motion: "refined"` 或 `--expand-click-steps` 时按 `01` 进页即亮 → `data-anim-trigger="click"` 逐击生长 `→ 02`、`→ 03`（线性流程避免只用 `data-focus-step` 导致“先全亮剧透、点击反而退暗”）。
3. `s03-evidence-thesis.html`（`reading`）：核心论断配三列光缝证据（`.vs-seam`）与等基线三段 KPI 锁排（`.vs-metric`），行内数值+单位用 `.nowrap-metric` 防断行。
4. `s04-spatial-stack.html`（`diagram`）：纯 SVG `<polygon>` 绘制的 2.5D 等距三层悬浮架构平面 + 右侧 `<polyline>` 折线图上直标（消灭独立图例盒；导出 `.pptx` 后每层多边形与文字独立可编辑，且受 `_svg_guards.py` 斜线/边线穿字检测保护）。默认按请求流向自上而下统一标为 `L1/01 → L2/02 → L3/03`（空间仍保持云端在上、闸门居中、本机在下，与 `s02` 编号同向），并在三个平面 `<g data-focus-step="1|2|3">` 与导流管 `<g data-focus-step="1 2|2 3">` 上示范“全貌先览 + 逐层聚光”。
5. `s05-light-seam-compare.html`（`reading`）：垂直光缝（`.vs-vseam`）切分的 Before vs. After 架构/效率演进对照页。

## 前景光学原语与双端保真规则

- **双端安全的渐变高光字（`.vs-text-shine`）**：浏览器以线性渐变裁切渲染金属/极光高光；`html_to_pptx.py`（`dom-playwright` / `dom-cdp` / `static-ooxml`）读取 `color: var(--accent)` 实色导出高对比可编辑文字，`@media print` 自动回退实色。
- **双层 Duotone 图标与光学线宽**：`<svg data-icon="..." data-icon-variant="duotone" data-icon-frame="halo|tile|reticle" class="vs-symbol"></svg>` 在构建期展开为闭合浅色块层 + 轮廓描边层（`vs-symbol` 自动匹配 `1.42` 光学线宽），导出 `.pptx` 时零位图化。
- **受控信号脉冲（`[data-signal-pulse]`）**：仅在 `motion: "refined"` 的交互放映态激活 `stroke-dashoffset` 柔和流光；在 `motion: "none"`、`?slide=N` 截图捕获模式（`capture-mode`）、`prefers-reduced-motion: reduce`、`@media print` 以及导出的 `.pptx` 中恒为静态实线。
- **背景路由与零覆盖发布**：`visual_role` 默认首页 `cover`、其余 `reading`，图示页显式设 `diagram`；单页设 `bg`、`bg_image` 或 `variant` 时优先尊重单页设置（`"bg_image": ""` 可关闭该页底板）。组装时仅复制用到的无字底板至 `web/media/otto-styles/`，遇异内容同名文件立即报错拒写。
- **双窗演讲者副屏与架构大图灯箱**：组装后的 `web/index.html` 支持按 `P` 打开基于原生 `BroadcastChannel` 的双窗演讲者控制台（当前页、下一页预览、备注、计时器、`B` 键观众端黑屏），并为带 `data-lightbox` 的复杂架构 SVG/插图（如 `s04-spatial-stack.html`）提供点击全屏放大检视（`Esc` 关闭，且与 `?slide=N` 捕获模式互不干扰）。

参考 [AWS re:Invent 风格社区复刻的设计规范](https://github.com/lanceli93/aws-html-slides/blob/main/aws-html-slides/design-system.md) 的单页焦点、2.5D 空间分层与光缝母题，以及 [Frontend Slides](https://github.com/zarazhangrui/frontend-slides) 的看样选风格方法；本套背景与矢量版式独立制作，不引入外部字体/图标 CDN 或 WebGL 着色器。
