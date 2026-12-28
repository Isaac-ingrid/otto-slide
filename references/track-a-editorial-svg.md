# Track A：代码与 52 类 SVG 图谱优先规范（零生图成本）

返回 [`SKILL.md`](../SKILL.md)。Track A 适用于系统架构评审、技术复盘、学术课件、咨询数据报告以及无生图工具/离线环境，依靠 **瑞士编辑网格 + `16×8` WCAG 感知校准配色 + 64 图标内联宏 + 52 类单焦点静态 SVG 图谱** 直接产出高辨识度幻灯片。

---

## 一、“Show, don't tell” 三方向小样、OKLCH 校准与反极性章节

当用户未指定现成配色或版式参考时，不要用抽象形容词反问审美，直接运行零依赖脚本生成 3 张风格截然不同的真实 HTML 封面看板供挑选：

```text
<python> "<SKILL_DIR>/scripts/preview_styles.py" --title "<主标题>" --subtitle "<副标题>" --kicker "<眉题>" --metric "<核心数字>" --metric-label "<指标说明>" --out preview/style-options.html --json
```

1. **OKLCH 感知保色相校准**：传入 `--brand-color "#FFE600"`（或在 `verify_contrast.py --export-theme corporate:paired --brand-color "#HEX"` / `web/theme.json` 中设置 `"brand_color"`）时，脚本在纯标准库 OKLCH 空间锁定原始品牌色相角 $H$，沿感知明度轴 $L$ 二分求解满足 WCAG `≥ 4.5:1` 的最小位移并做色域裁剪保留色度，避免传统 sRGB 混白/混黑导致的粉化与暗泥色。
2. **语义状态色与实色柔光底纹令牌**：每个导出主题自动附带经 `--bg` 与 `--surface` 双底面对比度校验（`≥ 4.5:1`，共 128 项语义检查）的色觉友好状态令牌 `--status-ok`（偏青绿）、`--status-warn`、`--status-danger`、`--status-info`，以及预混合确定性实色 `--accent-tint`、`--surface-elevated`、`--status-*-tint`（保证 HTML 与导出 `.pptx` 色彩一致）。
3. **同色系章节反极性配对（Paired Chapter Polarity）**：16 套皮肤内置双向明暗配对（如 `corporate <-> dim`、`flexoki <-> gruvbox-dk`、`latte <-> mocha`、`nord <-> tokyo`）。长文稿的章节过渡页只需在分片头部声明 `<!-- slide: {"variant": "inverse", "include_header": false} -->`，`deck_shell.py` 与 `html_to_pptx.py` 即自动为该页注入成套反极性底色与令牌。

---

## 二、52 类 SVG 图谱、几何门禁与 64 图标构建期展开

复用 `otto-diagram-studio` 的 52 类单焦点静态图谱体系，但**严禁直接照搬网页文档的小字号**。在 `1920×1080`（`16:9`）幻灯片画布上，所有 SVG 图谱必须按 **1.5×–1.8× 远距投影系数** 放大（舞台自动为标题注入 `text-wrap: balance`、正文 `text-wrap: pretty`，并在 `<html lang="zh-CN">` 下自动放宽中文光学行高 `--lh-display: 1.22` / `--lh-heading: 1.26` / `--lh-body: 1.62` 与中西文混排间距 `.cjk-lat`；数值与单位可用 `.nowrap-metric` 防止拆行）：

| 演示意图 | 推荐 SVG 图型 | `1920×1080` 幻灯片 SVG 排版底线 |
| --- | --- | --- |
| 服务边界、请求链路、改造前后对比 | `Architecture` / `Architecture delta` / `Deployment` / `Layers` | 节点主标 `28–36px`（粗体），副标 `20–24px`，单页节点数 **≤ 9** |
| 跨角色协议握手、状态守卫、审批流 | `Sequence` / `State` / `Flowchart` / `Swimlane` | 参与者/状态框高 ≥ `76px`，连线标签 `20–24px` 且避开线条轨迹 |
| 层次拆解、三维空间或硬件/模块分层 | `Exploded axonometric` / `Nested` / `Tree` / `Medallion` | 轴测层间距拉开 ≥ `64px`，引出线统一右齐或左齐标注 |
| 流量转化、预算增量拆解、相关性 | `Sankey` / `Waterfall` / `Bar` / `Line` / `Heatmap` / `Unit Grid` | 仅高亮 **1 根核心柱/流向**（`var(--accent)`），其余用中性色 `var(--border)` 或 `var(--cat-8)` |
| 路线排期、战略演化、分支合入 | `Timeline` / `Gantt` / `Wardley map` / `Git graph` / `Steps` | 时间轴节点间距均匀，阶段数控制在 **3–6 步** |

### 单焦点、几何防撞与内联图标硬契约（由 `scripts/lint_deck.py` 强制检验）

1. **整图仅 1–2 处 `var(--accent)` 焦点**：其余节点用 `var(--surface)` 底色与 `var(--ink)` / `var(--border)` 描边，状态差异搭配 `--status-ok` / `--status-danger` 及线型或文字标签。
2. **投影字号底线（`≥ 18px`）与四维 SVG 几何防撞**：`lint_deck.py` 对正文与 SVG 内 `< 18px` 的蚂蚁字发出 `micro-text` 告警（确属版权/法务角标可加 `data-allow-micro="true"` 豁免），并硬拦截四类 SVG 碰撞：`svg-text-overlap`（文本重叠）、`svg-text-line-overlap`（文本横穿 `<line>`）、`svg-text-border-overlap`（文本压穿描边 `<rect>` 框线）与 `svg-text-out-of-viewbox`（文本越出 `viewBox`）。
3. **合法 `viewBox`、无障碍命名与跨页唯一 ID**：每张图谱 `<svg>` 必须带正宽高 `viewBox="0 0 W H"`、`role="img"`、`aria-labelledby="<title-id> <desc-id>"`，且首子元素为 `<title id="...">`（≤ 60 字符）紧随 `<desc id="...">`；多页合并后所有 `id` 必须带页码前缀（如 `s02-svg-t`）。
4. **64 图标零外链构建期宏（`data-icon`）**：内置 [`assets/icons/catalog.json`](../assets/icons/catalog.json)（可通过 `<python> "<SKILL_DIR>/scripts/_icon_catalog.py" --list` 查看五大类 64 个单色 `24×24` 图标及别名）。分片中直接写 `<svg data-icon="agent" class="icon-md" style="color: var(--accent);"></svg>`（支持 `.icon-sm` `24px` / `.icon-md` `32px` / `.icon-lg` `48px` / `.icon-xl` `64px`），`deck_shell.py` 组装时确定性展开为 `aria-hidden="true"` 内联 `<path>`，且含圆弧/贝塞尔曲线的图标在导出 `.pptx` 时直接编译为可改色原生 DrawingML 矢量形状。

---

## 三、先选阅读方式，再选版式骨架与动效

按**观众拿这页做什么**选主模式，而不是按题材或画风选。定版式前写一句：观众要先理解什么，或要查到什么？

- **讲述型（现场跟着听）**：从一句结论或关键变化切入，让标题、主证据和讲解顺序一致。次要细节可移到讲稿或附页；会改变判断的条件要留在结论或证据旁，不藏到脚注。
- **查阅型（脱离讲解独立查）**：让读者按稳定的键定位，例如时间、金额、对象或状态。把同类维度对齐，保留用来核对的数值、单位、比较基准、口径或出处；把共用规则写一次，并清楚指明它覆盖哪些项。
- **兼顾讲述与查阅**：先定主模式，再给另一种读法保留入口，如图旁的精确值、就近的口径说明或附页。若两者争抢空间，拆出查阅页，而不是把正文缩成投影不可读的小字。

**出页验收**：先不听讲解扫一眼，能不能说出结论；再按实际尺寸找一次证据和限制条件。关键区别至少有一种不依赖颜色的线索（位置、字重、线型或直接标注）；静态版应能独立读懂。

**动效编排**：默认保持静态（`"motion": "none"`），不做整页逐项飞入；关键比较关系必须留在静态画面里。开启 `"motion": "refined"` 时按需选用四类受控动效：
- **跨页单锚点平滑形变（`data-morph-id`）**：不仅支持单框 HTML 标题/标签与 `<img>`，还支持在 `<svg>` 内部原子图元（`<rect>` / `<circle>` / `<ellipse>` / `<line>` / `<polygon>` / `<path>` / `<text>`）上标记 `data-morph-id="gate-box"`，在网页端（自动换算 `viewBox` 与 `fill-box`）与原生 `.pptx`（`!!gate-box`）双端实现架构节点跨页放大展开或 SVG 标签升格为下页标题。
- **语义聚光灯降暗（`data-focus-step="1..N"`）**：适用于**复杂空间拓扑 / 多层全景架构图**（支持挂在 HTML 块或 SVG `<g>`，跨层连线可写 `data-focus-step="1 2"`），全图初始完整可见以建立空间参照，讲者每按一步当前焦点组高亮（`.is-focused`），同页其余标记组平滑压暗至 `0.24`（在 `?slide=` 截图态、总览网格与 `@media print` 下自动保持全亮）。分层图编号与阅读/请求流向保持同向（如自上而下 `L1/01 → L2/02 → L3/03`），避免与前页流程序号倒挂。
- **讲者点击揭示（`data-anim-trigger="click"`）** 与 **数据绘制（`data-draw="stroke|bar"`）** / **静态安全数字缓动（`data-count-up="520"`）**：**线性因果流程（如 `01 → 02 → 03`）优先用 `data-anim-trigger="click"` 渐进生长**（进页直接呈现 `01`，点击再逐段长出箭头与 `02`/`03`，避免先剧透全貌再倒退压暗）；`data-count-up` 的 DOM 文本字面量始终存放真实终值（如 `1,280 req/s`），翻页结算、复制粘贴、截图与 `.pptx` 导出均读取精确终值。若需在 PowerPoint 翻页笔下保留点击与聚光灯分步节奏，编译 `.pptx` 时可加 `--expand-click-steps`。

### 十一套反模板感版式骨架与投影级样机组件

在 `assets/layouts/` 起始分片基础上按叙事逻辑切换相邻页骨架，**严禁连续两页套用“三列灰白圆角卡片墙”**：

1. **非对称编辑封面页**（[`s01-editorial-cover.html`](../assets/layouts/s01-editorial-cover.html)）：顶部 `1.5px` 通栏主墨线 + 瑞士十字基准线微肌理 + 左大标题右超大不折行锚点指标。
2. **单焦点 SVG 图谱主角页**（[`s02-svg-topology.html`](../assets/layouts/s02-svg-topology.html)）：上方一句话 Action Title + 下方左对齐三层结构化节点、`12px` 端口呼吸连线与单焦点柔光外环。
3. **无框 `1px` 细线瑞士账本页**（[`s03-swiss-ledger.html`](../assets/layouts/s03-swiss-ledger.html)）：零封闭卡片边框，靠 `2px` 顶底墨线、`1px` 行线与百分比/比例列宽对齐多维对比。
4. **巨数独白 + 证据图表分屏页**（[`s04-hero-metric-split.html`](../assets/layouts/s04-hero-metric-split.html)）：左侧超大等宽数字锁定核心结论，右侧配顶部单侧圆角无缝贴合基线的无描边实色切面柱图与直连降幅桥。
5. **反极性章节转场页**（[`s05-chapter-divider.html`](../assets/layouts/s05-chapter-divider.html)）：声明 `"variant": "inverse"` 翻转明暗极性，超大章节序号 + 核心命题 + 底栏三段议程进度轨。
6. **非对称前后演进对照页**（[`s06-before-after-delta.html`](../assets/layouts/s06-before-after-delta.html)）：左窄栏（`--status-danger` 顶线）收束旧痛点，右宽栏（`--surface` + `--status-ok` 顶线）突出新方案不变量。
7. **穿透主轴里程碑横轨页**（[`s07-milestone-rail.html`](../assets/layouts/s07-milestone-rail.html)）：连续水平主轴 + 上下交错引出杆，清晰区分已完成（`--status-ok`）、当前焦点（`--accent`）与后续阶段。
8. **CLI 终端回执 + 编号批注页**（[`s08-annotated-terminal.html`](../assets/layouts/s08-annotated-terminal.html)）：左侧 `--paper-2` 等宽终端命令回执，右侧配左竖线编号架构保证解读。
9. **`3:4` 与 `16:9` 通用编辑摘要卡**（[`s09-portrait-editorial-card.html`](../assets/layouts/s09-portrait-editorial-card.html)）：自适应 `--pad-x` / `--pad-y` 的杂志感眉题 + 单侧圆角贴轴对比条形图 + `--accent-tint` 底栏结论收口。
10. **大片留白核心论断 / 金句收尾页**（[`s10-thesis-quote.html`](../assets/layouts/s10-thesis-quote.html)）：超六成负空间留白 + 左侧强调色竖线大字阶核心命题 + 底栏双端归属与验证注记，为高密度信息页之间提供视觉换气锚点。
11. **单焦点 `2×2` 矢量象限矩阵页**（[`s11-quadrant-matrix.html`](../assets/layouts/s11-quadrant-matrix.html)）：纯矢量正交十字坐标轴 + 右上单焦点目标象限双环高亮，在不触发四宫格卡片墙与静态 PPTX 叠框的前提下清晰表达二维技术/战略定位。
12. **投影级主题响应样机框**（[`assets/icons-and-mockups.svg`](../assets/icons-and-mockups.svg)）：展示 Web 界面、CLI 终端、移动卡片或双栏工作台时，复用 `Browser / Code / Phone / Window` 四类 `20–26px` 大字阶语义色矢量外框；**严禁**放置 `<input>`、`<select>`、`<textarea>` 或假网页导航栏。
