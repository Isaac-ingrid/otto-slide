<p align="right">
  <a href="./README.md">English</a> | <strong>简体中文</strong> | <a href="./SKILL.md">SKILL.md</a> | <a href="./LICENSE">MIT License</a>
</p>

# otto-slide

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/zh-CN/hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/zh-CN/hero-light.svg">
    <img src="./assets/readme/zh-CN/hero-light.svg" width="100%" alt="otto-slide 中文主视觉：左侧展示 16:9、3:4、9:16 与 1:1 多画幅双轨幻灯片与图文组卡定位，右侧样张对照 Track A 52 类放大 SVG 图谱与 Track B 母图换镜头派生，并列出 16x8 矩阵最低 4.65:1 对比度、原生 OOXML 编译与 Tier 0 + Tier 1 单测门禁读数">
  </picture>
</p>

**面向编码与通用智能体的宿主中立演示文稿及社交图文组卡 Skill（支持 `16:9`、`3:4`、`9:16`、`1:1`）。** `otto-slide` 将瑞士细线网格、`16×8` WCAG 与 OKLCH 感知校准色板、8 套可选 `16:9` 渐变 `visual_style` 底板、96 个构建期单色/双层 Duotone 矢量图标、52 类单焦点静态 SVG 图谱（**Track A**）与艺术流派母图派生、四路净板还原及原生可编辑 `.pptx` 编译（**Track B** 与 **混合 Track C**）整合在同一套本地确定性脚本中。

<p align="center">
  <a href="#快速开始与安装">快速开始与安装</a> |
  <a href="#有什么用">有什么用</a> |
  <a href="#工作流与双轨三模">工作流与模式</a> |
  <a href="#确定性脚本与参考规范">脚本与参考规范</a> |
  <a href="#兼容性适用边界与数据隐私">兼容性与隐私</a> |
  <a href="#测试与校验">测试与校验</a>
</p>

## 快速开始与安装

### 1. 先跑一条只读命令验证环境

Tier 0 核心层仅依赖 **Python 3.10+ 标准库**（Windows 常用 `python` 或 `py -3`，macOS / Linux 常用 `python3`），无需安装任何 `pip` 或 `npm` 第三方包。在仓库根目录执行：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

**Done when:** 测试退出码为 `0` 且无失败用例（输出 `OK` 或 `OK (skipped=...)`；缺少 `Pillow`、`playwright` 等可选包时允许对应测试跳过）。

### 2. 配置要求

Tier 0 全部功能（环境探测、`16×8` 与 OKLCH 对比度校准、旧 `.pptx` 拆解、三方向封面小样与 `8×3` 渐变三联看样、含 96 图标单色/Duotone 展开与反极性章节的 HTML 双窗舞台组装、四维 SVG 几何静态体检）以及原生 OOXML `.pptx` 编译（`html_to_pptx.py` 在本机有 Chrome/Edge 时自动通过标准库 `127.0.0.1` CDP 量测真实折行，无浏览器时回退静态解析）**无需额外配置，也不用填任何 API Key**。仅当宿主 Agent 没有内置生图工具、且你主动调用 `scripts/gen_image_api.py generate` 走 Track B 生图时，脚本才会读取环境变量 `GEMINI_API_KEY` 或 `OPENAI_API_KEY`。

### 3. 安装到你的编程智能体

1. **把仓库地址发给 Agent 安装（推荐）**：若本地使用 `otto-skills` 聚合目录，可直接在宿主技能配置中挂载 `otto-skills/otto-slide`；也可将 GitHub 地址发给支持安装 Skill 的智能体：

```text
请帮我安装并使用这个 Skill：https://github.com/Isaac-ingrid/otto-slide
```

2. **使用命令行安装**：

```bash
npx skills add https://github.com/Isaac-ingrid/otto-slide
```

3. **手动克隆**到智能体本地技能目录：

```bash
git clone https://github.com/Isaac-ingrid/otto-slide.git
```

> [!NOTE]
> `npx` 仅作可选安装入口（运行该安装命令需要 Node.js）；`otto-slide` 自身运行只需 Python 3.10+，不依赖 Node.js。

### 4. 本地试跑或自然语言直接调用

用纯 Python 标准库生成带 OKLCH 品牌色校准的 3 套封面预览、组装内置的 **11 页反模板感起始模板**（`assets/layouts/s01..s11.html`，含反极性章节页、前后演进对照、里程碑横轨、CLI 批注页、`3:4` 兼容摘要卡、大片留白核心论断页与 `2×2` 矢量象限矩阵页），并运行离线门禁与原生 `.pptx` 编译：

```bash
python scripts/preview_styles.py \
  --title "Otto 多智能体编排架构" \
  --subtitle "乐观锁 DAG 状态闸门与双运行时验证" \
  --metric "4.8x" --metric-label "交付周期缩短" \
  --brand-color "#FFE600" \
  --out preview/style-options.html

python scripts/verify_contrast.py --export-theme corporate:paired > web/theme.json
python scripts/deck_shell.py --slides-dir assets/layouts --theme web/theme.json --out web/index.html
python scripts/lint_deck.py web/index.html --offline --strict-svg
python scripts/html_to_pptx.py --html web/index.html --out dist/starter.pptx --audit
```

想连内页一起比对风格，可运行 **3 × 3 叙事预览** 或 **9 × 3 `visual_style` 渐变三联看板**（均仅支持 16:9）：

```bash
python scripts/preview_styles.py --story assets/previews/global-ev-sales.zh-CN.json --out preview/story-options.html
python scripts/preview_styles.py --visual-styles --title "从云端提问到本机闭环" --out preview/visual-styles.html
```

浏览器离线打开 `preview/story-options.html` 或 `preview/visual-styles.html`：`--story` 用三个方向展示同一套「封面 → 证据 → 结论」；`--visual-styles` 同屏呈现 9 套 `16:9` 渐变风格（`ice-fog`、`mint-glass`、`deep-aurora`、`titanium`、`amber`、`cobalt`、`orchid`、`rose` 与暗场 3D 丝绸 `aurora-silk`）在 `cover / diagram / reading` 三角色下的真实微缩预览并支持一键复制 `theme.json`（仅在显式配置 `"ambient": "webgl-silk"` 时按符合条件的暗场页启用离线手写 3D WebGL 丝绸与克制雾面玻璃，默认零注入，且浅色页与自定义背景页在屏幕和打印下均完整保留原背景）。换成自己的叙事题材时，复制[示例 JSON](assets/previews/global-ev-sales.zh-CN.json)，替换短文案与 2–4 项非负观测值（`highlight` 为从 `0` 开始的高亮索引，示例采用 [IEA Global EV Outlook 2025](https://www.iea.org/reports/global-ev-outlook-2025/executive-summary/) 数据）。选定方向后从同名 JSON 的 `options[].theme` 提取主题配置；预览板本身不直接作为导出输入。

用浏览器打开 `web/index.html`（方向键、单击页面或触屏滑动翻页，按 `E` 开启页内改字校对并一键导出干净 HTML，按 `P` 打开基于原生 `BroadcastChannel` 的双窗演讲者副屏查看当前页、下一页、备注与计时器，按 `B` 切换观众屏黑屏，按 `Z` 或 `Alt/Ctrl+点击` 显式放大带 `data-lightbox` 的高密小图而不干扰单击翻页，按 `O` 展开无 ID 冲突的缩略图总览网格，按 `S` 呼出演讲者备注浮层，按 `Ctrl/Cmd+P` 导出零黑边 `16:9` 矢量 PDF）；也可以直接用自然语言指示智能体：

```text
用 otto-slide Track A（不调生图接口）为我们的 DAG 依赖闸门做一套 6 页 16:9 架构评审幻灯片，穿插反极性章节页与 data-icon 内联图标，跑通离线对比度与 SVG 几何门禁，并导出可编辑 .pptx。
```

```text
用 otto-slide 做一套 5 张 3:4 小红书竖版图文，介绍 Otto Prompt UI 的界面升维工作流，先按真实品牌主色做 OKLCH 校准与非俗套画风小样，最后导出 1080x1440 图片包。
```

```text
把这份旧版 legacy-q3.pptx 翻新成清爽高对比的 16:9 汇报稿并导出可编辑 PPTX，原来的数据表格、演讲备注和嵌入的产品实拍图都要完整保留。
```

## 有什么用

用 AI 做幻灯片常遇到两类极端问题：纯代码生成容易排成千篇一律的“三列灰白圆角卡片墙”，架构图字号只有 `12px` 且低对比度粉化，投影时后排难以辨认；纯生图方案又把标题和矢量图标压死在位图像素里，导入 PowerPoint 或 Keynote 后无法直接改字改色。`otto-slide` 按题材分流视觉路线，并用本地确定性脚本守住交付质量：

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <strong>1. 双轨三模与前景光学/空间骨架</strong><br>
      架构评审与数据汇报走 Track A（<code>s01..s11</code> 十一套通用骨架 + 9 套双光谱渐变预设下的 <code>s01..s08</code> 光学、2.5D 空间分层、环形遥测、拐点/瀑布直标与离线 SVG 二维码收尾骨架、可选暗场 3D WebGL 丝绸光场 <code>ambient: "webgl-silk"</code>、52 类放大字阶 SVG 图谱与 96 个单色/Duotone <code>data-icon</code> 矢量图标）；发布会与小红书竖卡走 Track B；技术路演可走混合 Track C。
    </td>
    <td width="50%" valign="top">
      <strong>2. 16×8 WCAG 矩阵与 OKLCH 保色相校准</strong><br>
      内置 8 暗 + 8 亮皮肤与 8 套数据色板（<code>1,024</code> 组色票 + <code>80</code> 项角色检查 + <code>128</code> 项色觉友好的 <code>--status-ok/warn/danger/info</code> 语义检查均 <code>&ge; 4.65:1</code>），双光谱 <code>--accent-2</code> 对比度硬门禁，品牌色沿 OKLCH 明度轴保色相校准，支持单页 <code>variant: "inverse"</code> 反极性章节翻转。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>3. 导演级 Signature 动效与语义聚光灯交互</strong><br>
      默认静态优先（<code>motion: "none"</code>）；开启 <code>"refined"</code> 后支持 <code>seam-sweep</code>、<code>spatial-explode</code>、<code>pulse-packet</code> 三类导演级动效（截图/打印确定性落入 <code>.is-final</code>）、跨页 HTML/SVG <code>data-morph-id</code> 形变、<code>data-focus-step</code> + <code>data-step-callout</code> 因果短批注及 <code>data-count-up</code> 数字缓动。
    </td>
    <td width="50%" valign="top">
      <strong>4. 三级渐进式全矢量原生 .pptx 编译与容器保真</strong><br>
      <code>html_to_pptx.py</code> 按 <code>dom-playwright</code> → 免第三方包直连本机 Chrome 的 <code>dom-cdp</code> → <code>static-ooxml</code> 渐进解析，将底层 <code>.vs-panel</code> 圆角玻璃面板、顶缘高光条、<code>.vs-seam</code> 光缝与 <code>.vs-metric-pill</code> 胶囊连同文本、比例表格、曲线 SVG <code>&lt;path&gt;</code>、<code>!!morph</code> 及可选 <code>--expand-click-steps</code> 分步帧完整编译进原生 OOXML。
    </td>
  </tr>
</table>

### 常见幻灯片痛点与 `otto-slide` 门禁对照

| 直接让通用 AI 生成幻灯片 | 使用 `otto-slide` 双轨工作流与脚本门禁 |
| --- | --- |
| 将低对比品牌色与纯白/纯黑做线性 sRGB 混合，导致深色底品牌红粉化、浅色底品牌黄变暗泥色。 | `_color_oklch.py` 在 OKLCH 空间锁定感知色相角 $H$，二分求解满足 WCAG `4.5:1` 的最小明度位移。 |
| 照搬 `11–14px` 文档级小字上投影屏，或手写 SVG 标签横穿虚线基准线、压穿矩形描边框。 | `lint_deck.py` 对 `< 18px` 蚂蚁字发出告警，并硬拦截文本重叠、压线、压框、越出 `viewBox` 四类 SVG 几何碰撞。 |
| 直接把带字生图草稿塞进网页，或把带圆弧/曲线的矢量图标与图表拍扁成不可编辑位图。 | 硬拦截 `assets/reference/sN.png` 直嵌；文字、比例表格与任意圆弧/贝塞尔 `<path>` 均编译为原生 DrawingML 可编辑形状。 |
| 混入后台表单控件（`<input>`、`<select>`、假导航栏）或标题全角竖线 `｜`。 | 自动阻断交互表单标签、标题 `｜` 分隔符、高开销 `feTurbulence` 滤镜、重复 ID 与语义令牌对比度跌落。 |

### 本地门禁实测输出

```text
$ python scripts/verify_contrast.py --matrix
OK contrast matrix: 1024 palette pairs + 80 role checks, min 4.65:1 (threshold 4.5:1, 0 failure(s))

$ python scripts/doctor.py
otto-slide doctor (Python 3.14.6 on win32)
  Tier 0 (stdlib HTML / WCAG / SVG / PPTX-extract): READY
  Tier 1 Media (Pillow):                            READY
  Tier 1 Native PPTX (dom-cdp):      READY
  Browser binary:                                   C:\Program Files\Google\Chrome\Application\chrome.exe
  LibreOffice (soffice):                            not found
  Optional Image API env:                           unconfigured
```

## 工作流与双轨三模

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/zh-CN/workflow-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="./assets/readme/zh-CN/workflow-light.svg">
    <img src="./assets/readme/zh-CN/workflow-light.svg" width="100%" alt="otto-slide 三步工作流：第一步探测本机环境、拆解存量 PPTX 并生成三方向 WCAG 封面小样；第二步按页隔离 CSS 组装离线 HTML 舞台并运行反模板感静态门禁；第三步将文本、表格与 SVG 图元编译为带 Morph 和备注的原生可编辑 PPTX 并执行双端对账">
  </picture>
</p>

| 视觉轨道 | 适用题材与环境 | 核心视觉载体 | 对应参考规范 |
| --- | --- | --- | --- |
| **Track A · 编辑网格与矢量图谱** | 架构评审、故障复盘、学术课件、咨询数据报告，或无生图接口环境 | 11 套反模板骨架（`s01..s11`）+ 8 套 `16:9` 双光谱预设（`s01..s08`）+ `16×8` WCAG/OKLCH 皮肤 + 96 类 `data-icon` 图标 + 52 类 SVG 图谱 | [`references/track-a-editorial-svg.md`](./references/track-a-editorial-svg.md) |
| **Track B · 艺术母图生图还原** | 新品发布会、主题演讲、故事绘本分享、`3:4` 小红书竖版图文组卡 | 有名字的艺术流派 + 品牌参考卡 + 封面母图 `s1.png` 星型换镜头派生 + 四路净板还原 | [`references/track-b-art-direction.md`](./references/track-b-art-direction.md) |
| **Track C · 混合路演（常用）** | 既要品牌海报张力、又有硬核架构与跑分数据的技术产品发布 | 封面与章节转场页走 Track B 艺术净板；架构、对比与图表内页同色系走 Track A 矢量 SVG | 同时参考 Track A 与 Track B |

## 确定性脚本与参考规范

| 脚本 / 参考文件 | 层级 | 职责说明 |
| --- | --- | --- |
| [`scripts/doctor.py`](./scripts/doctor.py) | Tier 0（标准库） | 探测 Python 依赖、`pptx_mode`（`dom-playwright` / `dom-cdp` / `static-ooxml`）、浏览器 / LibreOffice 路径及脱敏生图配置 |
| [`scripts/verify_contrast.py`](./scripts/verify_contrast.py) | Tier 0（标准库） | 校验 `16×8` 全矩阵与语义状态色对比度、OKLCH `--brand-color`、`--variant inverse` 或导出主题 JSON |
| [`scripts/extract_pptx_lite.py`](./scripts/extract_pptx_lite.py) | Tier 0（标准库） | 基于 `zipfile` + XML 零依赖拆解存量 `.pptx` 标题、正文、表格、演讲备注与 SHA-256 去重媒体图 |
| [`scripts/preview_styles.py`](./scripts/preview_styles.py) | Tier 0（标准库） | 生成 3 套 HTML 封面对比看板、`--story` `3 × 3` 叙事预览或 `--visual-styles` `8 × 3` 渐变三联看板 |
| [`scripts/gen_image_api.py`](./scripts/gen_image_api.py) | Tier 0（标准库） | 宿主中立可选生图 CLI（支持 `GEMINI_API_KEY` / `OPENAI_API_KEY`、`--ref` 参考图与 `--dry-run`） |
| [`scripts/deck_shell.py`](./scripts/deck_shell.py) | Tier 0（标准库） | 合并 `s01..sNN.html` 与 `theme.json` 为离线 `web/index.html`（单色/Duotone 图标与 `<svg data-qr>` 离线二维码展开、`E` 页内校对、`2px` 进度光带、`P` 双窗副屏、`B` 黑屏、`data-lightbox`、`O` 全览、`S` 备注与 PDF 打印） |
| [`scripts/lint_deck.py`](./scripts/lint_deck.py) | Tier 0（标准库） | 校验离线安全、SVG 四维几何防撞、`< 18px` 微字告警、根令牌与状态色对比度、字数预算与反模板感禁令 |
| [`scripts/html_to_pptx.py`](./scripts/html_to_pptx.py) | Tier 0 / Tier 1 | 三级渐进式原生 OOXML `.pptx` 编译器（含曲线 `<path>` 转贝塞尔、HTML/SVG `!!morph`、`font_style` 映射、比例列宽与 `--expand-click-steps`） |
| [`scripts/verify_deck.py`](./scripts/verify_deck.py) | Tier 0 / Tier 1 | 逐页核对 HTML ↔ `.pptx` 结构、叠框审计与可编辑文字保真；支持经 Playwright 或免包 CDP 截取无头 PNG 截图 |
| [`scripts/media_tools.py`](./scripts/media_tools.py) | Tier 1（`Pillow`） | 聚合 `brand-ref`、`prepare-ref`、`stitch`、`crop`（遮罩/边缘渐隐/纯色底合成/出血检测）、`sheet-slice` 与 `export-images` |
| [`scripts/measure_slide_layout.py`](./scripts/measure_slide_layout.py) | Tier 1（`Pillow`） | 吸取设计稿主色、判断底图纹理能量（`backdrop_recommendation`）、提取左右内容包围盒与标题估算字高 |
| [`assets/icons/catalog.json`](./assets/icons/catalog.json) | 内置资产（MIT） | 五大类 96 个单色/Duotone `24×24` `currentColor` 演示图标，支持自适应光学线宽（`python scripts/_icon_catalog.py --list`） |
| [`references/visual-styles.md`](./references/visual-styles.md) | 参考规范 | 8 套双光谱 `16:9` 渐变底板、8 页光学/空间/遥测/离线二维码样稿（`s01..s08`）、PPTX 容器保真与 Signature 动效 |
| [`references/restore-and-pptx.md`](./references/restore-and-pptx.md) | 参考规范 | 多画幅像素换算（`2px = 1pt`）、四路素材路由、三级 OOXML 编译与 HTML/SVG 双端 Morph 契约 |
| [`references/failure-modes-and-gates.md`](./references/failure-modes-and-gates.md) | 参考规范 | 10 类高频幻灯片失败模式（`P0`–`P2`）与交付前必跑门禁序列 |

<details>
<summary>展开查看：常用图标查询、原生 PPTX 编译与可选 Tier 1 媒体 CLI 命令</summary>

```bash
# 查看内置五大类 96 个 data-icon 图标名或渲染双层 Duotone + Halo 图标片段（零依赖）
python scripts/_icon_catalog.py --list
python scripts/_icon_catalog.py --render oauth-key --variant duotone --frame halo

# 将 HTML + 曲线 SVG 图谱编译为原生可编辑 .pptx 并执行双端对账（无 playwright 包时自动直连本机 Chrome CDP）
python scripts/html_to_pptx.py --html web/index.html --out dist/deck.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify

# 可选：将点击揭示与 data-focus-step 聚光灯步骤展开为渐进式多帧 PPTX 页面；开启 ambient="webgl-silk" 时可加 --bake-ambient-bg 逐页烘焙专属 WebGL 静态丝绸底图
python scripts/html_to_pptx.py --html web/index.html --expand-click-steps --out dist/deck-progressive.pptx --audit
python scripts/html_to_pptx.py --html web/index.html --bake-ambient-bg --text-grouping block --out dist/deck-silk.pptx --audit

# 可选安装 Tier 1 图像处理与托管浏览器依赖（用于设计稿吸色测量、裁切与总览拼接）
pip install pillow playwright
playwright install chromium

# 测量 Track B 设计稿像素骨架，并将右侧出血插画底部柔化合成到纯色画布底
python scripts/measure_slide_layout.py --ref-dir assets/reference --out verify/layout-skeleton.json
python scripts/media_tools.py crop --src assets/reference/s1.png --bbox 1160,120,760,860 \
  --coord-space 1920x1080 --fade-edge bottom:25 --matte-bg "#F4F6F9" --out assets/crops/hero.png

# 将定稿的 3:4 小红书竖版设计稿按 1080x1440 标准画幅导出为编号 PNG 与 dist/images.zip
python scripts/media_tools.py export-images --deck . --ratio 3:4
```

</details>

## 兼容性、适用边界与数据隐私

### 运行环境与平台状态

| 维度 | 当前状态 |
| --- | --- |
| **宿主兼容** | 宿主中立 `SKILL.md`，兼容任意支持标准技能目录的编码与对话智能体 |
| **Tier 0 运行时** | Python 3.10+ 纯标准库，零 `pip` / 零 `npm` 依赖（本机装有 Chrome/Edge/Chromium 时可直接启用 `dom-cdp` 实时 DOM 量测） |
| **Tier 1 运行时** | 安装 `Pillow` 解锁设计稿吸色测量、羽化裁切、缩略总览拼接与图片包导出；安装 `playwright` 可选提供托管 Chromium |
| **Windows** | 已在 Windows（Python 3.14 + Pillow 13 + 本机 Chrome CDP + `uv` 离线 Playwright/Chromium）实机通过全部 77 项单元测试 |
| **macOS / Linux** | 基于跨平台 `pathlib`、UTF-8 标准流与通用浏览器 / LibreOffice 路径探测实现（待原生机器实测验证） |

### 数据隐私与写盘边界

- **默认纯本地离线执行**：对比度校验、存量 `.pptx` 提取、风格预览、HTML 组装、反模板感体检、本地 `127.0.0.1` 回环 CDP 测量与 `.pptx` 编译全部在本地运行，零遥测上传。
- **网络与密钥隔离**：仅在你显式运行 `scripts/gen_image_api.py generate` 且配置了 `GEMINI_API_KEY` 或 `OPENAI_API_KEY` 等环境变量时才会发起出站生图请求；`doctor.py` 与 `--dry-run` 全程脱敏，不向日志或交付物写入任何密钥字符。
- **写操作保护**：仅在当前演示工作区指定输出路径写入，覆盖既有交付文件前须先经用户确认。

### 相邻 Skill 分工（何时不该用它）

- **绘制单张独立 SVG 架构/流程图或使用 68 组件交互工作台** → 交给 **`otto-diagram-studio`**。
- **开发或重构多页 Web 应用界面、可交互表单并用 DevTools 实机验收** → 交给 **`otto-ui-craft`**。
- **将模糊界面口语改写为前端提示词或查询 UI/交互术语** → 交给 **`otto-prompt-ui`**。
- **对博客、周报、专利或说明正文做事实守恒的“去 AI 味”润色** → 交给 **`otto-humanize`**。

## 测试与校验

在仓库根目录运行全部 77 项回归测试（含 Tier 0 标准库、OKLCH 配色与 11+8 套版式、9 套视觉预设与按需 WebGL 丝绸/逐页烘底、96 图标单色/Duotone 曲线 SVG 编译、PPTX 容器表面矢量保真、离线矢量二维码，以及 SVG Morph/Signature 动效/聚光灯/页内校对/双窗副屏/分步展开测试）：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

若父级 `otto-skills` 目录挂载了 `otto-skill-creator`，可执行公开规范与邻近 Skill 触发冲突扫描：

```bash
python ../otto-skill-creator/scripts/validate_skill.py . --public --strict --weak-model --universal --sibling-root ..
```

## 开源许可与致谢

本项目基于 [MIT License](./LICENSE) 开源；上游 MIT 组件归属声明见 [`THIRD_PARTY_LICENSES.txt`](./THIRD_PARTY_LICENSES.txt)（致谢 `oil-slide`、`otto-diagram-studio`、`diagram-design`、`Tabler Icons`、`oil-ui` 与 `daisyUI`）。
