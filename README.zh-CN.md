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

**面向编码与通用智能体的宿主中立演示文稿及社交图文组卡 Skill（支持 `16:9`、`3:4`、`9:16`、`1:1`）。** `otto-slide` 将瑞士细线网格、`16×8` WCAG 对比度校准色板、52 类单焦点静态 SVG 图谱（**Track A**）与艺术流派母图派生、四路净板还原及文字零栅格化的原生 `.pptx` 编译（**Track B** 与 **混合 Track C**）整合在同一套本地确定性脚本中。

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

**Done when:** 测试退出码为 `0` 且无失败用例（输出 `OK` 或 `OK (skipped=...)`；缺少 `Pillow`、`playwright` 等可选依赖时允许对应测试跳过）。

### 2. 配置要求

Tier 0 全部功能（环境探测、`16×8` 对比度校验、旧 `.pptx` 拆解、三方向封面小样、多页 HTML 舞台组装、反模板感静态体检）与纯静态 OOXML `.pptx` 编译**无需额外配置，也不用填任何 API Key**。仅当宿主 Agent 没有内置生图工具、且你主动调用 `scripts/gen_image_api.py generate` 走 Track B 生图时，脚本才会读取通用环境变量 `GEMINI_API_KEY` 或 `OPENAI_API_KEY`。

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

用纯 Python 标准库生成 3 套封面风格预览、组装内置的 4 页起始模板并执行离线门禁检查：

```bash
python scripts/preview_styles.py \
  --title "Otto 多智能体编排架构" \
  --subtitle "乐观锁 DAG 状态闸门与双运行时验证" \
  --metric "4.8x" --metric-label "交付周期缩短" \
  --out preview/style-options.html

python scripts/verify_contrast.py --export-theme corporate:paired > web/theme.json
python scripts/deck_shell.py --slides-dir assets/layouts --theme web/theme.json --out web/index.html
python scripts/lint_deck.py web/index.html --offline --strict-svg
```

如果不想只凭封面选风格，可以生成 **3 × 3 叙事预览**（仅 16:9）：

```bash
python scripts/preview_styles.py --story assets/previews/global-ev-sales.zh-CN.json --out preview/story-options.html
```

离线打开 `preview/story-options.html`。三种方向使用完全相同的封面、证据和结论，点任一页可放大。要换成自己的内容，复制[示例 JSON](assets/previews/global-ev-sales.zh-CN.json)，填简短文案和 2–4 项非负数值；`highlight` 是从 0 开始的重点项索引。示例数据来自 [IEA《Global EV Outlook 2025》](https://www.iea.org/reports/global-ev-outlook-2025/executive-summary/)。选定后从同名 JSON 取 `options[].theme`；预览板不是正式演示或 PPTX 导出的输入。不传 `--story` 时仍生成封面预览。

直接在浏览器打开 `web/index.html`：支持方向键与触屏滑动翻页，按 **`O`** 打开去重 ID 实时缩略图总览，按 **`S`** 开关演讲者备注浮层，按 `Ctrl/Cmd + P` 直接导出零黑边 `16:9` 矢量 PDF。也可以直接向 Agent 提需求：

```text
下周给研发团队讲 ADR-0025 项目依赖闸门架构，做 6 页 16:9 技术汇报（当前没配生图 API，走 Track A 矢量图谱），交付离线网页版和文字可编辑的 .pptx。
```

```text
帮我做一组 5 页的小红书 3:4 竖版功能介绍图文卡，主题是开源工具 Otto Prompt UI，提取真实定位与配色，别用紫蓝发光球模板，最后只要 1080x1440 图片包。
```

```text
把这份旧版 legacy-q3.pptx 翻新成清爽高对比的 16:9 汇报稿并导出可编辑 PPTX，原来的数据表格、演讲备注和嵌入的产品实拍图都要完整保留。
```

## 有什么用

用 AI 做幻灯片常遇到两类极端问题：纯代码生成容易排成千篇一律的“三列灰白圆角卡片墙”，架构图字号只有 `12px`，投影时后排难以辨认；纯生图方案又把标题和数字固定在位图像素里，导入 PowerPoint 或 Keynote 后无法直接改字。`otto-slide` 按题材分流视觉路线，并用本地脚本校验交付质量：

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <strong>1. 双轨三模按题分流</strong><br>
      架构评审与数据汇报走 Track A（52 类单焦点 SVG 图谱放大至 <code>22–36px</code> 投影字阶 + <code>1px</code> 无框瑞士细线账本）；发布会与小红书竖卡走 Track B（封面母图 <code>s1.png</code> 星型换镜头派生）；技术路演可走混合 Track C。
    </td>
    <td width="50%" valign="top">
      <strong>2. 16×8 WCAG 对比度实测底座</strong><br>
      内置 8 暗 + 8 亮皮肤与 8 套多序列数据色板（共 <code>1,024</code> 组色票 + <code>80</code> 项语义角色检查，<code>verify_contrast.py</code> 实测最低 <code>4.65:1</code>），传入低对比度品牌色时自动沿明度轴校准。
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>3. 按页分片组装与演讲辅助</strong><br>
      维护轻量 <code>web/slides/s01..sNN.html</code> 分片，由 <code>deck_shell.py</code> 自动隔离每页 CSS 作用域、剥离 <code>&lt;aside class="notes"&gt;</code> 进备注抽屉，并合成 CSS <code>linear()</code> 二阶阻尼弹簧曲线。
    </td>
    <td width="50%" valign="top">
      <strong>4. 零文字栅格化的原生 .pptx 编译</strong><br>
      <code>html_to_pptx.py</code> 将标题、正文、瑞士表格与规则内联 <code>&lt;svg&gt;</code> 几何图元（矩形、圆、线段、多边形、文本）直接映射为原生 OOXML 形状、<code>!!morph</code> 平滑切换配对与 <code>notesSlide</code> 备注页。
    </td>
  </tr>
</table>

### 常见幻灯片痛点与 `otto-slide` 门禁对照

| 直接让通用 AI 生成幻灯片 | 使用 `otto-slide` 双轨工作流与脚本门禁 |
| --- | --- |
| 靠抽象形容词问审美（“要现代风还是极简风？”），结果还是产出紫粉霓虹渐变。 | `preview_styles.py` 直接生成 3 张版式、字体与配色各异的真实 HTML 封面看板，并输出对应 `theme.json`。 |
| 直接把带字生图草稿嵌入网页，或把整页截图贴进 `.pptx` 导致无法改字。 | `deck_shell.py` 与 `lint_deck.py` 硬拦截 `assets/reference/sN.png` 直嵌；文字与几何图表编译为可编辑原生形状。 |
| 把幻灯片写成后台管理网页（混入表单输入框、下拉菜单或网页导航栏），标题带全角竖线 `｜`。 | `lint_deck.py` 自动拦截表单标签、标题 `｜` 分隔符、高开销 `feTurbulence` 滤镜、重复 ID 与对比度跌落。 |
| 绑定私有云账号积分或重型 Node/Vite 构建链，离线环境无法直接拆解旧 `.pptx`。 | Tier 0 仅靠 Python 3.10+ 标准库即可拆解旧 `.pptx`、校验配色并组装双击 `file://` 可用的单文件离线演示稿。 |

### 本地门禁实测输出

```text
$ python scripts/verify_contrast.py --matrix
OK contrast matrix: 1024 palette pairs + 80 role checks, min 4.65:1 (threshold 4.5:1, 0 failure(s))

$ python scripts/doctor.py
otto-slide doctor (Python 3.14.6 on win32)
  Tier 0 (stdlib HTML / WCAG / SVG / PPTX-extract): READY
  Tier 1 Media (Pillow):                            READY
  Tier 1 Native PPTX (html-print-pdf):              MISSING
  Browser binary:                                   detected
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
| **Track A · 编辑网格与矢量图谱** | 架构评审、故障复盘、学术课件、咨询数据报告，或无生图接口环境 | 无框 `1px` 细线瑞士账本 + `16×8` WCAG 皮肤 + 52 类放大字阶单焦点 SVG 图谱 | [`references/track-a-editorial-svg.md`](./references/track-a-editorial-svg.md) |
| **Track B · 艺术母图生图还原** | 新品发布会、主题演讲、故事绘本分享、`3:4` 小红书竖版图文组卡 | 有名字的艺术流派 + 品牌参考卡 + 封面母图 `s1.png` 星型换镜头派生 + 四路净板还原 | [`references/track-b-art-direction.md`](./references/track-b-art-direction.md) |
| **Track C · 混合路演（常用）** | 既要品牌海报张力、又有硬核架构与跑分数据的技术产品发布 | 封面与章节转场页走 Track B 艺术净板；架构、对比与图表内页同色系走 Track A 矢量 SVG | 同时参考 Track A 与 Track B |

## 确定性脚本与参考规范

| 脚本 / 参考文件 | 层级 | 职责说明 |
| --- | --- | --- |
| [`scripts/doctor.py`](./scripts/doctor.py) | Tier 0（标准库） | 探测 Python 依赖、本机浏览器 / LibreOffice 路径及生图环境变量配置状态（密钥零回显） |
| [`scripts/verify_contrast.py`](./scripts/verify_contrast.py) | Tier 0（标准库） | 校验 `16×8` 全矩阵对比度、自定义 Hex 组合、Client Profile 或 `--export-theme` 导出主题 JSON |
| [`scripts/extract_pptx_lite.py`](./scripts/extract_pptx_lite.py) | Tier 0（标准库） | 基于 `zipfile` + XML 零依赖拆解存量 `.pptx` 标题、正文、表格、演讲备注与 SHA-256 去重媒体图 |
| [`scripts/preview_styles.py`](./scripts/preview_styles.py) | Tier 0（标准库） | 生成 3 套 HTML 封面对比看板或 `--story` `3 × 3` 叙事预览，低对比品牌色自动拉升至 `≥ 4.5:1` |
| [`scripts/gen_image_api.py`](./scripts/gen_image_api.py) | Tier 0（标准库） | 宿主中立可选生图 CLI（支持 `GEMINI_API_KEY` / `OPENAI_API_KEY`、`--ref` 参考图与 `--dry-run`） |
| [`scripts/deck_shell.py`](./scripts/deck_shell.py) | Tier 0（标准库） | 将 `web/slides/s01..sNN.html` 与 `web/theme.json` 合并为单文件离线 `web/index.html`（含 `O` 全览、`S` 备注、弹簧与 PDF 打印） |
| [`scripts/lint_deck.py`](./scripts/lint_deck.py) | Tier 0（标准库） | 校验离线无外链安全、SVG `viewBox`/无障碍命名与文本碰撞、根变量对比度、单页字数预算与反模板感禁令 |
| [`scripts/html_to_pptx.py`](./scripts/html_to_pptx.py) | Tier 0 / Tier 1 | 将 HTML/SVG 演示稿或 `--from-manifest` 编译为带叠框审计的原生可编辑 OOXML `.pptx`（可选联动 Playwright 补充实时 DOM 坐标） |
| [`scripts/verify_deck.py`](./scripts/verify_deck.py) | Tier 0 / Tier 1 | 逐页核对 HTML ↔ `.pptx` 结构与可编辑文字（含 SVG 标签和表格单元格），支持按需无头浏览器截图 |
| [`scripts/media_tools.py`](./scripts/media_tools.py) | Tier 1（`Pillow`） | 聚合 `brand-ref`、`prepare-ref`、`stitch`、`crop`（遮罩/边缘渐隐/纯色底合成/出血检测）、`sheet-slice` 与 `export-images` |
| [`scripts/measure_slide_layout.py`](./scripts/measure_slide_layout.py) | Tier 1（`Pillow`） | 吸取设计稿主色、判断底图纹理能量（`backdrop_recommendation`）、提取左右内容包围盒与标题估算字高 |
| [`references/restore-and-pptx.md`](./references/restore-and-pptx.md) | 参考规范 | 多画幅像素换算（`2px = 1pt`）、四路素材路由协议与 HTML / PPTX 双端一镜到底约定 |
| [`references/failure-modes-and-gates.md`](./references/failure-modes-and-gates.md) | 参考规范 | 10 类高频幻灯片失败模式（`P0`–`P2`）与交付前必跑门禁序列 |

<details>
<summary>展开查看：可选 Tier 1 媒体与原生 PPTX 编译常用 CLI 命令</summary>

```bash
# 安装可选的 Tier 1 图像处理与无头浏览器 DOM 坐标增强依赖
pip install pillow playwright
playwright install chromium

# 将组装好的 HTML + 内联 SVG 图谱编译为原生可编辑 .pptx 并执行双端对账
python scripts/html_to_pptx.py --html web/index.html --out dist/deck.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/deck.pptx --out-dir verify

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
| **Tier 0 运行时** | Python 3.10+ 纯标准库，零 `pip` / 零 `npm` 依赖即可完成 HTML 演示稿、旧稿拆解与静态 OOXML `.pptx` 构建 |
| **Tier 1 运行时** | 安装 `Pillow` 解锁设计稿吸色测量、羽化裁切与图片包导出；安装 `playwright` + Chromium 可选增强实时 DOM 几何测量 |
| **Windows** | 已在 Windows（Python 3.14 + Pillow 13 + Playwright/Chromium + 本地 Chrome）实机通过全量单元测试与双主题 README 浏览器渲染 QA |
| **macOS / Linux** | 基于跨平台 `pathlib`、UTF-8 标准流与通用浏览器 / LibreOffice 路径探测实现（待原生机器实测验证） |

### 数据隐私与写盘边界

- **默认纯本地离线执行**：对比度校验、存量 `.pptx` 提取、风格预览、HTML 组装、反模板感体检与 `.pptx` 编译全部在本地运行，零遥测上传。
- **网络与密钥隔离**：仅在你显式运行 `scripts/gen_image_api.py generate` 且配置了 `GEMINI_API_KEY` 或 `OPENAI_API_KEY` 等环境变量时才会发起出站生图请求；`doctor.py` 与 `--dry-run` 全程脱敏，不向日志或交付物写入任何密钥字符。
- **写操作保护**：仅在当前演示工作区指定输出路径写入，覆盖既有交付文件前须先经用户确认。

### 相邻 Skill 分工（何时不该用它）

- **绘制单张独立 SVG 架构/流程图或使用 68 组件交互工作台** → 交给 **`otto-diagram-studio`**。
- **开发或重构多页 Web 应用界面、可交互表单并用 DevTools 实机验收** → 交给 **`otto-ui-craft`**。
- **将模糊界面口语改写为前端提示词或查询 UI/交互术语** → 交给 **`otto-prompt-ui`**。
- **对博客、周报、专利或说明正文做事实守恒的“去 AI 味”润色** → 交给 **`otto-humanize`**。

## 测试与校验

在仓库根目录运行全量回归测试（含 Tier 0 标准库测试 + Tier 1 原生 `.pptx` 往返提取与 Pillow 媒体测试）：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

若父级 `otto-skills` 目录挂载了 `otto-skill-creator`，可执行公开规范与邻近 Skill 触发冲突扫描：

```bash
python ../otto-skill-creator/scripts/validate_skill.py . --public --strict --weak-model --universal --sibling-root ..
```

## 开源许可与致谢

本项目基于 [MIT License](./LICENSE) 开源；上游 MIT 组件归属声明见 [`THIRD_PARTY_LICENSES.txt`](./THIRD_PARTY_LICENSES.txt)（致谢 `oil-slide`、`otto-diagram-studio`、`diagram-design`、`oil-ui` 与 `daisyUI`）。
