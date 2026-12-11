# 幻灯片 10 大高频失败模式与质量门禁铁律

返回 [`SKILL.md`](../SKILL.md)。每次组装 HTML 或导出 `.pptx` 后，按以下失败模式字典与优先级逐项闭环，严禁带病交付。

---

## 一、10 大失败模式诊断与修复优先级（P0 → P2）

| 优先级 | 失败模式代号 | 典型症状 | 拦截工具 | 标准修复动作 |
| --- | --- | --- | --- | --- |
| **P0** | `baked-text-embed` | 把阶段一带字生图草稿 `assets/reference/sN.png` 直接作为 `<img>` 或 `bg_image` 塞进网页，导致文字无法修改或重影 | `deck_shell.py` / `lint_deck.py` / `verify_deck.py` | 换用无字净板 `assets/plates/` + 透底前景切片 `assets/cutouts/`，标题与正文全部重写为真实 HTML 文本 |
| **P0** | `contrast-collapse` | 深色底放暗灰小字、亮黄品牌色直接做白底标题，或手写红绿状态字对比度不足 | `verify_contrast.py` / `lint_deck.py` | 选用 `16×8` 皮肤、用 `--brand-color` 走 OKLCH 保色相明度校准至 `≥ 4.5:1`，状态色统一用已校准的 `var(--status-ok/warn/danger/info)` |
| **P0** | `form-ui-leakage` | 把幻灯片写成后台网页：页内出现 `<input>`、`<select>`、`<textarea>`、顶部网页导航栏或假登录按钮 | `lint_deck.py` | 删除表单控件与网页顶栏；展示软件或 CLI 界面时改用 `s08-annotated-terminal.html` 或 `assets/icons-and-mockups.svg` 大字阶样机框 |
| **P1** | `floating-bleed-cutout` | 从参考图裁出的半身人像或被画布边缘截断的插画悬空摆在画面中间，露出僵硬直线刀口 | `media_tools.py crop` / `verify_deck.py` | 被截断边必须用 `top/bottom/left/right: 0` 贴死画布对应边缘，或收进显式相框，或用 `--fade-edge` + `--matte-bg` 柔化溶入纯色底 |
| **P1** | `diagram-micro-text` | 照搬文档级小字（`< 18px`）上投影屏，或单页塞入 20+ 节点、手写畸形小图标 | `lint_deck.py`（`micro-text` 告警） | 节点控制在 `≤ 9` 个，主标放大至 `28–36px`、说明 `20–24px`；图标统一用 `<svg data-icon="..." class="icon-md"></svg>` 构建期内联展开 |
| **P1** | `svg-geometry-collision` | 手写 `<svg>` 文本互相叠压、横穿 `<line>` 基准线、压穿 `<rect>` 描边框、越出 `viewBox` 或标签未闭合 | `lint_deck.py` / `verify_deck.py` | 修复 `svg-text-overlap`、`svg-text-line-overlap`、`svg-text-border-overlap` 与 `svg-text-out-of-viewbox`：拉大 `viewBox` 留白并将标签移至线条上下净空区 |
| **P1** | `pptx-shape-overlap` | 无浏览器静态估算或手工绝对定位导致导出 `.pptx` 中多行标题向下压住副标题，或同栏文本框/表格相交 | `html_to_pptx.py --audit` / `verify_deck.py` | 优先使用本机 Chrome/Edge（`dom-cdp`）或 `playwright`（`dom-playwright`）按浏览器真实断行导出；纯静态环境下缩减字号或拉开纵向间距 |
| **P1** | `card-wall-slop` | 连续多页都是“顶部居中标题 + 三列等宽圆角灰卡片 + 顶部彩条”，整套文稿毫无视觉节奏 | 结构走查 | 在 `s01..s11` 十一套骨架间主动切换：穿插 `"variant": "inverse"` 反极性章节页（`s05`）、非对称前后对照（`s06`）、横轨里程碑（`s07`）、瑞士细线表（`s03`）、大片留白论断页（`s10`）或 `2×2` 矢量象限页（`s11`） |
| **P2** | `expensive-svg-filter` | 使用 `<feTurbulence>`、`<feDisplacementMap>` 制造全屏噪点，导致翻页掉帧且导出 PDF/PPTX 异常 | `lint_deck.py` / `verify_deck.py` | 改用轻量 CSS 径向微渐变或静态无字肌理底板 `bg-plate.png` |
| **P2** | `headline-pipe-or-tracking` | 标题使用全角竖线 `｜` 分隔主副标；或对粗体英文/KPI 数字设过大负字距导致导出粘连 | `lint_deck.py` | 拆分为眉题 + 单行主标题（禁用 `｜`）；大号 KPI 数字搭配 `.nowrap-metric` / `tabular-nums` |

---

## 二、交付前必跑确定性门禁序列

1. **Tier 0 必跑门禁（任何环境零第三方依赖必跑，退出码须为 `0`）**：
   ```text
   <python> "<SKILL_DIR>/scripts/verify_contrast.py" --pair "<主墨色Hex>" "<底色Hex>" --json
   <python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --out web/index.html --json
   <python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
   ```
2. **原生 `.pptx` 编译与双端核验门禁（交付 `.pptx` 时必跑，支持 `dom-playwright` / 零依赖 `dom-cdp` / `--no-browser` 静态回退）**：
   ```text
   <python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --audit --json
   <python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
   ```
3. **证据诚实汇报底线**：交付时只报告本轮真实执行过的脚本命令、编译模式（`dom-playwright` / `dom-cdp` / `static-ooxml`）、退出码与 `verified_tiers`；若在无浏览器环境触发 `degraded-to-static-ooxml` 或本机未装 `soffice`，如实标注未做浏览器截图或 LibreOffice 光栅化对比，不把结构校验通过夸大为“PowerPoint 实机放映已核验”。
