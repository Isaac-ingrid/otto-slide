# 幻灯片 10 大高频失败模式与质量门禁铁律

返回 [`SKILL.md`](../SKILL.md)。每次组装 HTML 或导出 `.pptx` 后，按以下失败模式字典与优先级逐项闭环，严禁带病交付。

---

## 一、10 大失败模式诊断与修复优先级（P0 → P2）

| 优先级 | 失败模式代号 | 典型症状 | 拦截工具 | 标准修复动作 |
| --- | --- | --- | --- | --- |
| **P0** | `baked-text-embed` | 偷懒把阶段一带字生图草稿 `assets/reference/sN.png` 直接作为 `<img>` 或 `bg_image` 塞进网页，导致文字无法修改或出现重影双字 | `deck_shell.py` / `lint_deck.py` / `verify_deck.py` | 换用无字净板 `assets/plates/` + 透底前景切片 `assets/cutouts/`，标题与正文全部重写为真实 HTML 文本 |
| **P0** | `contrast-collapse` | 深色底放暗灰紫小字、亮黄品牌色直接做白底标题，或半透明卡片叠在花哨底图上导致后排看不清 | `verify_contrast.py` / `lint_deck.py` | 切换 `16×8` 已校准皮肤，或运行 `verify_contrast.py --pair` 将正文与焦点色拉升至 WCAG `≥ 4.5:1`（非文字图形框 `≥ 3.0:1`） |
| **P0** | `form-ui-leakage` | 把幻灯片写成了后台网页：页内出现 `<input>`、`<select>`、`<textarea>`、顶部网页导航栏或假登录按钮 | `lint_deck.py` | 彻底删除表单控件与网页顶栏；需展示软件界面时改用 `assets/icons-and-mockups.svg` 静态样机框包裹真实截图或核心视图 |
| **P1** | `floating-bleed-cutout` | 从参考图裁出的半身人像或被画布边缘截断的插画悬空摆在画面中间，露出僵硬的直线刀口 | `media_tools.py crop` / `verify_deck.py` | 被截断边必须用 `top/bottom/left/right: 0` 贴死画布对应边缘，或收进显式相框，或用 `--fade-edge` + `--matte-bg` 柔化溶入纯色底 |
| **P1** | `diagram-micro-text` | 直接照搬文档级 Mermaid/SVG，节点字号仅 `11–14px`，或单页塞入 20+ 节点导致连线压字 | 人工/浏览器走查 | 对照 [`references/track-a-editorial-svg.md`](track-a-editorial-svg.md) 将节点控制在 `≤ 9` 个，主标签放大至 `28–36px`、说明字 `20–24px`，只保留 1–2 处 `accent` |
| **P1** | `svg-text-overlap` | 手写 `<svg>` 基准线长说明、坐标轴单位或柱顶数值标签处于同一水平带互相叠压；或 `<svg>` 标签未闭合 | `lint_deck.py` / `verify_deck.py` | 将单位说明移至画布顶栏，基准线标签右对齐锚定在空白区（`text-anchor="end"`）并下移柱图绘图区留足净空 |
| **P1** | `pptx-shape-overlap` | 无浏览器静态估算或手工坐标导致导出 `.pptx` 中多行中英标题向下撑开压住副标题，或同栏文本框/表格包围盒相交 | `html_to_pptx.py --audit` / `verify_deck.py` | 优先启用 `playwright` 走 `dom-playwright` 按浏览器真实断行生成单行框（`wrap="none"`）；静态模式下缩减字号或拉开纵向间距 |
| **P1** | `card-wall-slop` | 连续多页都是“顶部居中标题 + 三列等宽圆角灰卡片 + 顶部 `3px` 彩条 + 通用小图标”，毫无视觉重心节奏 | 结构走查 | 按内容切换版式骨架：参数对比改用无框 `1px` 细线瑞士账本（`s03-swiss-ledger.html`），核心指标改用巨数独白分屏（`s04-hero-metric-split.html`） |
| **P2** | `expensive-svg-filter` | 使用 `<feTurbulence>`、`<feDisplacementMap>` 制造全屏噪点，导致翻页掉帧且导出 PDF/PPTX 异常 | `lint_deck.py` / `verify_deck.py` | 改用轻量 CSS 径向微渐变或静态无字肌理底板 `bg-plate.png` |
| **P2** | `headline-pipe-or-tracking` | 标题使用全角竖线 `｜` 分隔主副标；或对粗体英文/KPI 数字设置负 `letter-spacing` 导致导出 PPTX 字母粘连 | `lint_deck.py` | 拆分为眉题 + 单行主标题（禁用 `｜`）；粗体英文大标与大号 KPI 一律保持 `letter-spacing: 0` |

---

## 二、交付前必跑确定性门禁序列

1. **Tier 0 必跑门禁（任何环境 0 借口必跑，退出码须为 `0`）**：
   ```text
   <python> "<SKILL_DIR>/scripts/verify_contrast.py" --pair "<主墨色Hex>" "<底色Hex>" --json
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
2. **Tier 1 增强门禁（当交付 `.pptx` 或图片包且 `doctor.py` 探测对应依赖就绪时必跑）**：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```
3. **证据诚实汇报底线**：交付时只报告本轮真实执行过的脚本命令、退出码、实测对比度与已验证产物；若本机未装 `python-pptx`、`playwright` 或 `soffice`，如实标注对应层级未做像素级渲染对比，绝不将静态 HTML 校验通过表述为“PPTX 视觉已核验”。
