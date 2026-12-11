# 渐变风格与技术演示版式（16:9）

`visual_style` 是 `deck_shell.py` 写文件时可选的主题字段，不会改变既有默认主题。先用相同内容生成封面、图示页与文字页，检查三种页面后再确定整稿画风。

| `visual_style` | 风格 | 推荐场合 |
| --- | --- | --- |
| `ice-fog` | 冰蓝雾面 | 讲义、研究、常规技术汇报 |
| `mint-glass` | 薄荷玻璃 | 安全、工作区、工具链 |
| `deep-aurora` | 深空极光 | 发布会或章节转场 |
| `titanium` | 石墨钛金 | 正式简报、产品亮相 |
| `amber` | 琥珀信标 | 路线图、里程碑、复盘 |
| `cobalt` | 钴蓝电场 | 基础设施、工程架构 |
| `orchid` | 雾紫光谱 | AI 研究、教学、趋势报告 |
| `rose` | 玫瑰铜箔 | 案例拆解、合作提案 |

## 从三页样稿试起

在稿件目录创建 `theme.json`（建议先单独使用视觉预设，不混用其他主题配置）：

```json
{"visual_style":"cobalt","lang":"zh-CN","title":"从云端到本机"}
```

```text
<python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir "<SKILL_DIR>/assets/visual-styles/layouts" --theme theme.json --out web/index.html --json
<python> "<SKILL_DIR>/scripts/lint_deck.py" web/index.html --offline --strict-svg --json
<python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --text-grouping block --json
<python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --out-dir verify --json
```

可以复制三页分片，再用自己的文案、事实和图示替换。`visual_role` 可写在分片头部元数据或单页 JSON；默认首页 `cover`、其余 `reading`，可显式用 `diagram`。页面单独设置 `bg`、`bg_image` 或 `variant` 时，优先尊重单页要求；`"bg_image": ""` 可关闭该页的背景图。组装时只复制用到的无字渐变板到 `web/media/otto-styles/`；随 HTML 一起分发 `media`。如同路径有内容不同的已有文件，会报错而不是覆盖。

## 为什么这套不是简单换色

- **封面：** 一个主张配一个大图，不列多个同级卖点。标题分成两拍，只强调一句。
- **图示页：** 用已有 `data-icon` 云端、授权和终端轮廓定位三步，箭头表达顺序；图标不做成一排容器卡片。
- **结论页：** 先写观众该记住的话，再给三条可查证的依据。光退到边缘，内容不靠辉光来保持可读。

参考 [AWS re:Invent 风格社区复刻的设计规范](https://github.com/lanceli93/aws-html-slides/blob/main/aws-html-slides/design-system.md) 的单页焦点和同一母题跨页变化，以及 [Frontend Slides](https://github.com/zarazhangrui/frontend-slides) 的看样选风格方法；本套背景和布局独立制作，不使用其品牌素材、字体 CDN 或 WebGL 动效。建议以 1920×1080 审阅随附版式。渐变作为独立背景图进入 PPTX，正文与支持的 SVG 图元走原生编译；这不是可编辑渐变色标，也不等同于 Office 实机放映验收。
