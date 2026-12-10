# Track A：代码与 52 类 SVG 图谱优先规范（零生图成本）

返回 [`SKILL.md`](../SKILL.md)。Track A 适用于系统架构评审、技术复盘、学术课件、咨询数据报告以及无生图工具/离线环境，依靠 **瑞士编辑网格 + `16×8` WCAG 数学级配色 + 52 类单焦点静态 SVG 图谱** 直接产出高辨识度幻灯片。

---

## 一、“Show, don't tell” 三方向 HTML 封面小样

当用户未指定现成配色或版式参考时，不要用抽象形容词反问审美，直接运行零依赖脚本生成 3 张风格截然不同的真实 HTML 封面看板供挑选：

```text
<python> "<SKILL_DIR>/scripts/preview_styles.py" --title "<主标题>" --subtitle "<副标题>" --kicker "<眉题>" --metric "<核心数字>" --metric-label "<指标说明>" --out preview/style-options.html --json
```

若用户提供了品牌主色（如 `--brand-color "#FFE600"`），脚本会自动检验其相对各皮肤底色的 WCAG 对比度；不足 `4.5:1` 时自动沿明度轴二分拉升并输出校准后的 `style-options.json`（内含可直接写入 `web/theme.json` 的配置块）。

---

## 二、52 类 SVG 图谱选型与幻灯片大字阶放大系数

复用 `otto-diagram-studio` 的 52 类单焦点静态图谱体系，但**严禁直接照搬网页文档的小字号**。在 `1920×1080`（`16:9`）幻灯片画布上，所有 SVG 图谱必须按 **1.5×–1.8× 远距投影系数** 放大：

| 演示意图 | 推荐 SVG 图型 | `1920×1080` 幻灯片 SVG 排版底线 |
| --- | --- | --- |
| 服务边界、请求链路、改造前后对比 | `Architecture` / `Architecture delta` / `Deployment` / `Layers` | 节点主标 `28–36px`（粗体），副标 `20–24px`，单页节点数 **≤ 9** |
| 跨角色协议握手、状态守卫、审批流 | `Sequence` / `State` / `Flowchart` / `Swimlane` | 参与者/状态框高 ≥ `76px`，连线标签 `20–24px` 且配底色遮罩防压线 |
| 层次拆解、三维空间或硬件/模块分层 | `Exploded axonometric` / `Nested` / `Tree` / `Medallion` | 轴测层间距拉开 ≥ `64px`，引出线统一右齐或左齐标注 |
| 流量转化、预算增量拆解、相关性 | `Sankey` / `Waterfall` / `Bar` / `Line` / `Heatmap` / `Unit Grid` | 仅高亮 **1 根核心柱/流向**（`var(--accent)`），其余用中性色 `var(--border)` 或 `var(--cat-8)` |
| 路线排期、战略演化、分支合入 | `Timeline` / `Gantt` / `Wardley map` / `Git graph` / `Steps` | 时间轴节点间距均匀，阶段数控制在 **3–6 步** |

### 单焦点与无障碍 SVG 硬契约（由 `scripts/lint_deck.py` 强制检验）
1. **整图仅 1–2 处 `var(--accent)` 焦点**：其余节点用 `var(--surface)` 底色与 `var(--ink)` / `var(--border)` 描边，杜绝彩虹框噪音。
2. **合法 `viewBox` 与无障碍命名**：每张图谱 `<svg>` 必须带正宽高 `viewBox="0 0 W H"`、`role="img"`、`aria-labelledby="<title-id> <desc-id>"`，且首子元素为 `<title id="...">`（≤ 60 字符）紧随 `<desc id="...">`。纯装饰小图标加 `aria-hidden="true"`。
3. **跨页全局唯一 ID**：多页合并进 `web/index.html` 后，`<svg>` 内的 `<title>`、`<desc>`、`<marker>`、`<linearGradient>` 的 `id` 必须带页码前缀（如 `s02-arrow`、`s04-bar-t`），避免跨页 ID 冲突。
4. **可选网页端数据生长动画**：在折线 `<path>` 上标记 `data-draw="stroke"`、在柱状 `<rect>` 上标记 `data-draw="bar"`，当 `theme.motion` 为 `"refined"` 时自动执行平滑绘制，而在静态打印与 PPTX 导出时保持 100% 完整终态。

---

## 三、先选阅读方式，再选版式骨架

按**观众拿这页做什么**选主模式，而不是按题材或画风选。定版式前写一句：观众要先理解什么，或要查到什么？

- **讲述型（现场跟着听）**：从一句结论或关键变化切入，让标题、主证据和讲解顺序一致。次要细节可移到讲稿或附页；会改变判断的条件要留在结论或证据旁，不藏到脚注。
- **查阅型（脱离讲解独立查）**：让读者按稳定的键定位，例如时间、金额、对象或状态。把同类维度对齐，保留用来核对的数值、单位、比较基准、口径或出处；把共用规则写一次，并清楚指明它覆盖哪些项。横轨、细线表和直接标注的趋势图是可选骨架，不是模板。
- **兼顾讲述与查阅**：先定主模式，再给另一种读法保留入口，如图旁的精确值、就近的口径说明或附页。若两者争抢空间，拆出查阅页，而不是把正文缩成投影不可读的小字。

**出页验收**：先不听讲解扫一眼，能不能说出结论；再按实际尺寸找一次证据和限制条件。关键区别至少有一种不依赖颜色的线索（位置、字重、线型或直接标注）；不要用颜色或动画代替显式条件。静态版应能独立读懂。

**动效编排**：默认保持静态（`"motion": "none"`），不做整页逐项飞入。关键比较关系（如同比基准、升级门槛）必须留在静态画面里，不靠播完即退的瞬态提示承担解释职责；跨页同一对象发生位置或角色延续时可用单锚点 `data-morph-id`，页内若某处提示要等讲者说到那一句才出现，由讲者点击触发（`data-anim-trigger="click"`），不靠翻页自动计时。网页页内动效不会原样导出为 PPTX 动画序列，HTML 与 PPTX/WPS 须分开核验。

### 五类版式骨架与样机组件

在 `assets/layouts/` 起始分片基础上按内容逻辑切换相邻页骨架，**严禁连续两页套用同一副“三列灰白圆角卡片墙”**：

1. **非对称编辑封面 / 章节页**（`assets/layouts/s01-editorial-cover.html`）：顶部 `2px` 通栏主墨线 + 左大标题右超大锚点指标。
2. **单焦点 SVG 图谱主角页**（`assets/layouts/s02-svg-topology.html`）：上方一句话结论 Action Title（`48–58px`）+ 下方 `70%` 画布面积留给高可读矢量图谱。
3. **无框 `1px` 细线瑞士账本页**（`assets/layouts/s03-swiss-ledger.html`）：零封闭卡片边框，仅靠 `2px` 顶底墨线、`1px` 行分隔线与等宽表头对齐多维参数对比。
4. **巨数独白 + 证据图表分屏页**（`assets/layouts/s04-hero-metric-split.html`）：左侧 `160–220px` 等宽大数字（`tabular-nums`）锁定核心结论，右侧配等比柱图/折线证据。
5. **矢量样机展示页**（`assets/icons-and-mockups.svg`）：需要展示 Web 界面、CLI 终端输出、移动端卡片或桌面分栏工作台时，只选用 `assets/icons-and-mockups.svg` 中的 `Browser / Code / Phone / Window` 四类干净矢量外框包裹真实截图或代码片段；**严禁**在幻灯片内放置 `<input>`、`<select>`、`<textarea>`、假网页顶部导航栏或可点击后台表单控件。
