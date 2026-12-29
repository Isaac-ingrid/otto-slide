<p align="right">
  <a href="./README.md">English</a> | <strong>简体中文</strong> | <a href="./SKILL.md">SKILL.md</a> | <a href="./LICENSE">MIT License</a>
</p>

# otto-slide

把大纲、旧 PPTX 或 Word/Excel/PDF 材料交给智能体或本地工作台，就能拿到**可离线放映的 HTML** 和**文字、图表、表格均可继续编辑的 PPTX**。全栈 MIT 开源，全部处理均在本地完成。

[下载三页样稿](https://isaac-ingrid.github.io/otto-slide/demo.pptx) · [快速开始](#快速开始) · [制作自己的模板](#制作自己的模板) · [本地可视化工作台](#本地可视化工作台studio) · [对比 19 套样稿](#同一份年报19-种设计)

![同一份年报的 HTML 放映效果，左为日系无印，右为钴蓝](./docs/showcase/motion.gif)

## 快速开始

需要 Python 3.10+。在项目文件夹打开终端，用 Node.js 和 Git 安装。没有这两项也可以[下载 ZIP 手动安装](https://isaac-ingrid.github.io/otto-slide/)。

```sh
npx skills add https://github.com/Isaac-ingrid/otto-slide/tree/codex%2Flite
```

安装后，在同一个项目里新开对话，粘贴这段话：

> 请用 otto-slide 检查安装，生成内置的《街区书店经营回顾》三页样稿。如果缺少 python-pptx，可以安装到当前 Python 环境。给我离线 HTML 和可编辑的 PPTX，确认第 2 页的折线图能改数据，第 3 页的表格能改数字。

不想安装依赖时，删去第二句，图表仍能以可编辑形状和文字导出。也可以[换成自己的数据](./docs/usage.zh-CN.md)。

## 制作自己的模板

不必局限于内置主题——你可以用**一句话描述、公司品牌色与 Logo、旧 PPTX/POTX 或参考截图**生成三套候选，混搭各页版式并存成个人模板，以后每次汇报直接复用，还能匿名导出分享给团队。

直接对智能体说：

> 帮我设计一套自己的月报模板：暖白底、墨绿色、苹果式极简、动效克制。先给我看三种方案，等我选好后保存为「松墨年报」，以后汇报直接复用。

也可以附上参考 PPTX 或界面截图，或直接运行命令行：

```sh
# 1. 从描述、旧 PPTX 或参考图生成 3 套候选（支持 --brief / --brand / --reference）
python scripts/templates.py preview --brief "暖白底，墨绿色，苹果式极简，动效克制" --out-dir choices
python scripts/templates.py preview --reference company.pptx --out-dir from-slides

# 2. 打开 choices/compare.html 对比，按角色混搭并保存为个人模板
python scripts/templates.py save 松墨年报 --base choices/1.json --cover linen --chart consult --table finance

# 3. 以后出稿直接套用（支持匿名导出 team.otto.json 共享给团队）
python scripts/quick_start.py --template 松墨年报 --content assets/annual/review.md --out-dir my-report
python scripts/templates.py export 松墨年报 team.otto.json --anonymous
```

可以直接下载试用内置[松墨年报模板](./assets/annual/pine.otto.json?raw=true)，完整参数与品牌配置见[个人模板指南](./references/personal-templates.md)。

## 本地可视化工作台（Studio）

不想敲命令时，直接在本机浏览器打开开源工作台（全程离线处理，不上传材料）：

1. **启动工作台**：在仓库目录运行 `python scripts/studio.py`（自动打开本机浏览器页面；如需导入 Word/Excel/PDF 与原生图表，可先用 `python scripts/doctor.py --smoke --json` 检查可选依赖）。
2. **拖入材料或试用样稿**：把 **Word（`.docx`）、Excel（`.xlsx`）、PDF、旧 PPTX、Markdown、CSV 或图片** 拖进编辑区（或点「试用样稿」），右侧选择风格、密度与动效。
3. **逐页预览并微调**：点「快速预览」或「直接导出 PPTX」，在结果区逐页翻看、单页「换个版式」或展开「局部改稿与校对」。
4. **按用途下载交付**：对内留存「完整工程（含原稿与备注）」与 `deck.json`，对外发送已自动剥离演讲者备注的「对外分享」脱敏包或可编辑 PPTX。

![Studio 本地工作台：拖入 Word、Excel、PPTX、PDF 与图片，实时设置风格、密度与动效](./docs/showcase/studio-input.jpg)

![Studio 导出与逐页预览：支持多套设计对照、单页换版式、局部校对与脱敏分享包一键下载](./docs/showcase/studio-preview.jpg)

## 局部改稿、旧 PPTX 翻新与脱敏交付

通过共享项目协议 [`deck.json`](./references/deck-project.md)，同一份演示支持长期迭代而非每次推倒重来：

- **只改一页，其余页零变动**：每个页面拥有稳定 `page_id` 与锁页保护（`locked: true`），改第 4 页数字后用 `deck_project.py diff` 核对影响范围，未改页 PPTX 与选型保持不变；支持舞台按 `E` 键校对并回写补丁。
- **旧 PPTX 直接导入翻新**：保留原页序、表格、嵌入原图、演讲者备注与逐页资产恢复清单（图表缓存明确标注，不伪造原工作簿）。
- **客户外发零泄漏打包**：`--pack` 自动产出两份压缩包——`share.zip` 仅含脱敏 HTML、被引用图片与清除备注的 PPTX；`project.zip` 保留完整原稿、备注与审稿记录供次日续编。

```sh
python scripts/deck_project.py from-pptx legacy.pptx --out project/deck.json --json
python scripts/deck_project.py preview project/deck.json --compare --out-dir preview --json
python scripts/deck_project.py export project/deck.json --out-dir delivery --pack --json
```

## 试着改一个数字

打开[咨询版年报](./docs/showcase/consult.pptx?raw=true)第 3 页，选中折线图，点「编辑数据」。把 `C5` 从 `3600` 改成 `3900`，绿色折线的末点和数字就会一起更新（`v0.7.0` 起全部 19 套样稿均已启用智能段落分组、逻辑组合 `<p:grpSp>` 与自适应纵轴）。

![把第四季度预计营收从 3600 万元调至 3900 万元，绿色折线末点上移，标签随之更新](./docs/showcase/edit-data.gif)

第 5、11 页的表格可以插入行、修改数字、调整列宽。标题和解读需要单独修改。要同步更新 HTML，请改好大纲或 `deck.json` 后重新导出。

## 同一份年报，19 种设计

每套 12 页，都用同一份[年度总结与计划](./assets/annual/review.md)，数据为虚构示例。点击主题名下载 PPTX。

**商务** · [看内页](./docs/showcase/inside.jpg)

![咨询公司风、现代金融、苹果式极简、日系无印、瑞士极简和政企商务蓝的六套封面](./docs/showcase/business.jpg)

[咨询公司风](./docs/showcase/consult.pptx?raw=true) · [现代金融](./docs/showcase/finance.pptx?raw=true) · [苹果式极简](./docs/showcase/keynote.pptx?raw=true) · [日系无印](./docs/showcase/linen.pptx?raw=true) · [瑞士极简](./docs/showcase/swiss.pptx?raw=true) · [政企商务蓝](./docs/showcase/blue.pptx?raw=true)

<details>
<summary>视觉 · 展开看 9 套样稿</summary>

![九套封面的同稿对照，按下方下载链接从左到右、从上到下排列](./docs/showcase/visual.jpg)

[冰雾](./docs/showcase/ice-fog.pptx?raw=true) · [薄荷玻璃](./docs/showcase/mint-glass.pptx?raw=true) · [深空极光](./docs/showcase/deep-aurora.pptx?raw=true) · [石墨钛金](./docs/showcase/titanium.pptx?raw=true) · [琥珀](./docs/showcase/amber.pptx?raw=true) · [钴蓝](./docs/showcase/cobalt.pptx?raw=true) · [兰紫](./docs/showcase/orchid.pptx?raw=true) · [玫瑰铜](./docs/showcase/rose.pptx?raw=true) · [极光丝绸](./docs/showcase/aurora-silk.pptx?raw=true)

[看内页](./docs/showcase/inside-visual.jpg)

</details>

<details>
<summary>创意 · 展开看 4 套样稿</summary>

![幻彩光轨、先锋拼贴、落日物语和液态银铬的实际封面](./docs/showcase/creative.jpg)

[幻彩光轨](./docs/showcase/light-trails.pptx?raw=true) · [先锋拼贴](./docs/showcase/avant-collage.pptx?raw=true) · [落日物语](./docs/showcase/sunset-story.pptx?raw=true) · [液态银铬](./docs/showcase/liquid-chrome.pptx?raw=true)

</details>

---

[共享项目协议](./references/deck-project.md) · [制作个人模板](./references/personal-templates.md) · [进阶用法与排障](./docs/usage.zh-CN.md) · [三平台推广文案与配图](./docs/showcase/promo/) · [开源致谢](./THIRD_PARTY_LICENSES.txt)
