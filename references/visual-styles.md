# 双光谱渐变风格与发布会级技术版式（16:9）

`visual_style` 是 `deck_shell.py` 写文件时可选的主题字段，不会改变既有默认主题。9 套预设均配备双色相光谱（`--accent` + `--accent-2`，双底面 WCAG `≥ 4.5:1`）与四类差异化构图母题（`aurora` 流光丝带、`spatial` 透视工程底网、`pulse` 遥测脉冲弧、`silk` 3D 织丝光缎），可先用八页技术叙事样稿（`s01..s08`）检视明暗与角色路由，再确定整稿画风。

| `visual_style` | 风格 | 极性 | 母题 (`motif`) | 推荐场合 |
| --- | --- | --- | --- | --- |
| `ice-fog` | 冰蓝雾面 | `light` | `spatial` | 讲义、研究、常规技术汇报 |
| `mint-glass` | 薄荷玻璃 | `light` | `pulse` | 安全、工作区、工具链 |
| `deep-aurora` | 深空极光 | `dark` | `aurora` | 发布会或章节转场 |
| `titanium` | 石墨钛金 | `dark` | `spatial` | 正式简报、产品亮相 |
| `amber` | 琥珀信标 | `dark` | `pulse` | 路线图、里程碑、复盘 |
| `cobalt` | 钴蓝电场 | `dark` | `spatial` | 基础设施、工程架构 |
| `orchid` | 雾紫光谱 | `light` | `aurora` | AI 研究、教学、趋势报告 |
| `rose` | 玫瑰铜箔 | `light` | `aurora` | 案例拆解、合作提案 |
| `aurora-silk` | 黑曜石 3D 丝绸 | `dark` | `silk` | 高管战略、客户 Keynote、旗舰发布（按需搭配 `ambient: "webgl-silk"`） |

## 从三联选样看板与八页样稿试起

先生成 9 套渐变预设在 `cover / diagram / reading` 三角色下的同屏三联选样板（含明暗极性筛选、灰度检视、全屏放大与一键复制 `theme.json`）：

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

八页起始分片（`assets/visual-styles/layouts/`）均可直接复制并用真实业务事实替换：

1. `s01-signal-cover.html`（`cover`）：双色光缝眉题（`.vs-seam`）、双光谱高光标题（`.vs-text-shine`）、三段式 KPI 锚点（`.vs-metric`）与 `data-signature="pulse-packet"` 沿线光弹主图（可按需设 `<!-- slide: {"chrome": "minimal"} -->` 切换无框满幅英雄封面）。
2. `s02-icon-flow.html`（`diagram`）：96 图标库双层 `data-icon-variant="duotone"` + `data-icon-frame="halo|tile|reticle"` 等高三步链路与 `.vs-panel` 顶缘折射面板；开启 `motion: "refined"` 或 `--expand-click-steps` 时按 `01` 进页即亮 → `data-anim-trigger="click"` 逐击生长 `→ 02`、`→ 03`。
3. `s03-evidence-thesis.html`（`reading`）：核心论断配三列光缝证据（`.vs-seam`）与等基线三段 KPI 锁排（`.vs-metric`），胶囊（`.vs-metric-pill`）与光缝均编译为原生 PPTX 底层矢量形状。
4. `s04-spatial-stack.html`（`diagram`）：透视工程地平底网 + 3 层均衡玻璃 2.5D 等距悬浮面（含对称层内模块块）+ 右侧折线图上直标，配合 `data-signature="spatial-explode"` 进页分层展开与 `data-focus-step="1..3"` 逐层动态点亮（点哪层、亮哪层；仅在题材明确需要讲横切治理/可观测总线时才额外叠加垂直切面）。
5. `s05-light-seam-compare.html`（`reading`）：垂直光缝（`.vs-vseam`）切分的 Before vs. After 演进对照页，配合 `data-signature="seam-sweep"` 点击触发高光竖缝横扫揭晓右侧受光面板。
6. `s06-pulse-telemetry.html`（`diagram`）：纯 SVG 环形进度仪表盘（Radial Gauge）+ 3 跳检索管线 + `data-signature="pulse-packet"` 沿线光弹 + `data-step-callout="1..3"` 因果短批注（与 `--expand-click-steps` 逐帧联动且零早泄）。
7. `s07-data-direct-callout.html`（`reading`）：左栏曲线拐点折线直标（零独立图例盒）+ 右栏结构化延迟瀑布拆解图（Waterfall），全程受 `_svg_guards.py` 斜线穿字检测保护。
8. `s08-terminal-qr-closing.html`（`reading`）：左侧带聚焦高亮行（`data-code-focus="true"`）的 CLI 终端门禁回执 + 右侧构建期纯标准库展开的 `<svg data-qr="...">` 单复合路径离线矢量二维码（导出 `.pptx` 仅占 2 个原生形状）。

## 前景光学原语、PPTX 容器保真与舞台生产力

- **双光谱渐变高光字（`.vs-text-shine`）与 PPTX 容器矢量保真**：浏览器以 `--accent` → `--accent-2` 渲染双色高光字；`html_to_pptx.py` 在 `dom-playwright` / `dom-cdp` / `static-ooxml` 三路径下不仅导出高对比实色文字，还将 `.vs-panel`（圆角半透明底板 + 顶缘高光条）、`.vs-seam`（双色光缝线 + 信标圆点）与 `.vs-metric-pill`（全圆角胶囊）编译为严格位于文字下层的原生 DrawingML 矢量形状。
- **导演级 Signature Moments 与 `.is-final` 终态契约**：`seam-sweep`、`spatial-explode`、`pulse-packet` 仅在 `motion: "refined" | "cinematic"` 交互放映态运行；在 `?slide=N`（`capture-mode`）、`prefers-reduced-motion: reduce`、`@media print` 及动画结束态均确定性落入 `.is-final`。
- **舞台校对（`E` 键）与进度光带**：演示页按 `E` 键可对当前页标题、段落、列表与指标切换页内 `contenteditable` 校对（自动暂停翻页快捷键并支持一键下载干净的已校对 HTML）；底部默认展示 `2px` 双色相章节进度光带（可在 `theme.json` 设 `"progress_bar": false` 关闭）。
- **双层 Duotone 图标与光学线宽**：`<svg data-icon="..." data-icon-variant="duotone" data-icon-frame="halo|tile|reticle" class="vs-symbol"></svg>` 在构建期展开为闭合浅色块层 + 轮廓描边层（`vs-symbol` 自动匹配 `1.42` 光学线宽），导出 `.pptx` 时零位图化。
- **受控信号脉冲（`[data-signal-pulse]`）**：仅在 `motion: "refined"` 的交互放映态激活 `stroke-dashoffset` 柔和流光；在 `motion: "none"`、`?slide=N` 截图捕获模式（`capture-mode`）、`prefers-reduced-motion: reduce`、`@media print` 以及导出的 `.pptx` 中恒为静态实线。
- **背景路由与零覆盖发布**：`visual_role` 默认首页 `cover`、其余 `reading`，图示页显式设 `diagram`；单页设 `bg`、`bg_image` 或 `variant` 时优先尊重单页设置（`"bg_image": ""` 可关闭该页底板）。组装时仅复制用到的无字底板至 `web/media/otto-styles/`，遇异内容同名文件立即报错拒写。
- **正交可选的按页 3D WebGL 丝绸光场（`"ambient": "webgl-silk"`，默认 `"none"`）**：
  - 仅在用户明确需要暗场发布会流光体验时在 `theme.json` 中显式设置 `"ambient": "webgl-silk"`（未开启时零代码注入，浅场主题误设会自动安全降级为 `"none"` 并告警）。**光场严格按页生效**：浅色页（如显式白底黑字章节页）、`variant: "inverse"` 页、显式自定义 `bg` / `bg_image` 页以及单页 `ambient: "none"` 均默认保留原背景；`@media print` 直接恢复每页原背景或静态底板，绝不把全稿刷成主题暗底。
  - **三角色克制分级与诚实双端边界**：`cover` 保留 3D 丝绸主光束作为记忆点，`diagram` 压低丝绸并用柔光提示连接路径，`reading` / `dense` 密集文字页默认静止且仅留边缘微光（不叠加常驻旋转光边或光标追光）。导出 `.pptx` 默认复用 3 张离线 3D 丝绸静态底板，或用 `html_to_pptx.py --bake-ambient-bg` 逐页烘焙专属丝绸底图并写入逐页来源摘要（`baked / static_plate / user_bg / solid`）；`verify_deck.py` 逐页对账导出记录并在有 WebGL 时从源稿实时复测，若使用 `--skip-render` 未从源稿复测则如实报 `skipped (baked_bg_export_record_only)` 而非谎报 `passed`。
- **双窗演讲者副屏与显式灯箱（不抢占单击翻页）**：组装后的 `web/index.html` 支持按 `P` 打开基于原生 `BroadcastChannel` 的双窗演讲者控制台（当前页、下一页预览、备注、计时器、`B` 键观众端黑屏）；整页原生矢量架构图默认不绑定灯箱，单击页面一律用于步进与翻页；仅当作者为高密小图/截图显式标注 `data-lightbox="true"` 时，可通过 `Z` 键或 `Alt/Ctrl+点击` 呼出全屏灯箱检视（`Esc` / `Z` 关闭，且与 `?slide=N` 捕获模式互不干扰）。

参考 [AWS re:Invent 风格社区复刻的设计规范](https://github.com/lanceli93/aws-html-slides/blob/main/aws-html-slides/design-system.md) 的单页焦点、2.5D 空间分层、光缝与丝绸光场母题，以及 [Frontend Slides](https://github.com/zarazhangrui/frontend-slides) 的看样选风格方法；本套静态底板、矢量版式与可选手写 WebGL1 丝绸模块均 100% 离线独立实现，不引入任何外部字体、图标 CDN 或 Three.js 依赖。
