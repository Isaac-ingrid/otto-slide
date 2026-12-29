# 进阶用法与排障

[返回首页](../README.zh-CN.md) · [English](./usage.md)

以下命令在完整版仓库的根目录运行，需要 Python 3.10+。轻量版保留了 19 套主题，图片经过压缩。需要高清素材或创意主题的 PPTX 循环光效时，请用完整版。

## 先试三页

安装到当前 Codex 项目后，在项目根目录运行 `python .agents/skills/otto-slide/scripts/quick_start.py --demo`。它会检查安装并使用[书店数据](../assets/annual/bookstore.md)导出 HTML 和 PPTX。需要图表工作簿时可加 `--install-charts`，同意在当前 Python 环境中按需安装 python-pptx。默认不联网安装。

换一份材料，可以直接对智能体说“用日系无印做三页。标题是书店一季度客流，第 2 页用折线图展示 1 至 3 月的 180、312、468 人次，第 3 页用表格列出各月客流和比上月多了多少人次。” 生成后检查第 2 页的「编辑数据」和第 3 页的 132、156 两个增量。

## 生成首页的年报

```sh
python -m pip install python-pptx
python scripts/quick_start.py --fresh --content assets/annual/review.md --theme consult --out-dir report
```

生成后打开 `report/slides.pptx` 或 `report/index.html`。把 HTML 发给别人时，记得把同目录的 `media/` 文件夹一起发过去。把 `--theme consult` 换成 `--compare-business` 可同步比较全部六套商务主题，换成 `--compare-visual` 可比较九套视觉主题，入口为 `report/compare.html`。

## 结构化项目与局部改稿（`deck.json`）

需要按稳定页 ID 持续改稿、快速预览、语义图表（`trend / comparison / diverging`）、判断证据页（`thesis_evidence`）或宽表摘要与附录时，使用 [共享项目协议](../references/deck-project.md)：

```sh
python scripts/deck_project.py from-markdown assets/annual/review.md --out deck.json --json
python scripts/deck_project.py preview deck.json --compare --out-dir preview --json
python scripts/deck_project.py from-pptx legacy.pptx --out project/deck.json --json
python scripts/deck_project.py export deck.json --out-dir dist --size-preset standard --pack --json
python scripts/doctor.py --smoke --json
```

支持 `action`（`tighten / split / enrich / merge / replace-image / chart-to-table / table-to-chart / emphasize-metric / lock`）、舞台 `E` 键校对回写（`apply-proofread`）、差异对比（`diff`）与 `--pack`（产出脱敏 `share.zip` 与完整 `project.zip`）。也可直接运行 `python scripts/studio.py` 启动本地可视化工作台，离线拖入 Word/Excel/PDF/PPTX/图片。

## 换成自己的数据

参考[年报大纲](../assets/annual/review.md)，每页先写标题和结论，再附数据表。单位放在首列表头，如「季度（万元）」。按年分列可以对比两年走势，做瀑布图时用一列「增量目标」并在末行写合计。

```sh
python scripts/quick_start.py --fresh --content assets/annual/brief.md --brand assets/annual/brand.json --compare --out-dir annual-demo
```

上面的命令用[短大纲](../assets/annual/brief.md)和[品牌配置](../assets/annual/brand.json)生成三套方案。可以在配置里填写公司名、页脚、强调色、已安装的字体和同目录下的 PNG 标志。

## 保存常用风格

可以说「用暖白底、墨绿色，动效轻一点。给我三种方案，选好后存成月报模板」。也可以附上参考 PPTX 或截图。

```sh
python scripts/templates.py preview --brief "暖白底，墨绿色，苹果式极简，动效克制" --out-dir choices
python scripts/templates.py save 松墨年报 --base choices/1.json --cover linen --chart consult --table finance
python scripts/quick_start.py --template 松墨年报 --content assets/annual/review.md --out-dir my-report
```

在 `choices/compare.html` 里选好样式，再用对应的 JSON 保存。若输出目录已存在，请用终端打印的新路径。也可以[下载松墨年报模板](../assets/annual/pine.otto.json?raw=true)，或查看[模板使用说明](../references/personal-templates.md)。

## 排障

- **安装命令超时**。按[手动安装说明](https://isaac-ingrid.github.io/otto-slide/)下载 ZIP。重新打开项目并新建对话。
- **找不到「编辑数据」**。在运行 Skill 的 Python 环境中安装 `python-pptx` 后重新生成。已经导出的形状不会自动变成原生图表。
- **改了数，其他页没变**。工作簿只更新对应图表。要一起更新标题、解读、其他页合计和 HTML，请先修改大纲再导出。
- **放映效果有差异**。先运行 `python scripts/doctor.py --json` 检查浏览器和依赖。建议安装 Chrome 或 Edge 供脚本测量版式。PPTX 动效还取决于播放软件。

## 预览、单页修改与导出检查

以下命令以[图文样稿](../assets/previews/light-essay.zh-CN.json)为例。先预览，再选定 editorial 方案。修改原稿中的第 4 页后，用 `--update-page` 更新该页，最后检查 HTML、导出并核对 PPTX。

```sh
python scripts/preview_styles.py --story assets/previews/light-essay.zh-CN.json --out preview/light-essay.html --json
python scripts/deck_shell.py --from-story-preview preview/light-essay.json --story assets/previews/light-essay.zh-CN.json --select editorial --out web/index.html --json
python scripts/deck_shell.py --slides-dir web/slides --theme web/theme.json --story assets/previews/light-essay.zh-CN.json --update-page compare-04 --out web/index.html --json
python scripts/lint_deck.py web/index.html --offline --strict-svg
python scripts/html_to_pptx.py --html web/index.html --out dist/light-essay.pptx --audit
python scripts/verify_deck.py --html web/index.html --pptx dist/light-essay.pptx --out-dir verify
```

## 脚本与参考

每个脚本都可以用 `python scripts/脚本名.py --help` 查看参数。

- 环境与检查　[`doctor.py`](../scripts/doctor.py) · [`verify_contrast.py`](../scripts/verify_contrast.py) · [`lint_deck.py`](../scripts/lint_deck.py) · [`verify_deck.py`](../scripts/verify_deck.py)
- 生成与导出　[`deck_project.py`](../scripts/deck_project.py) · [`studio.py`](../scripts/studio.py) · [`quick_start.py`](../scripts/quick_start.py) · [`preview_styles.py`](../scripts/preview_styles.py) · [`deck_shell.py`](../scripts/deck_shell.py) · [`html_to_pptx.py`](../scripts/html_to_pptx.py) · [`extract_pptx_lite.py`](../scripts/extract_pptx_lite.py)
- 模板与图片　[`templates.py`](../scripts/templates.py) · [`media_tools.py`](../scripts/media_tools.py) · [`measure_slide_layout.py`](../scripts/measure_slide_layout.py) · [`gen_image_api.py`](../scripts/gen_image_api.py)

[中文排版](../references/story-cjk-and-layouts.md) · [视觉风格](../references/visual-styles.md) · [PPTX 还原](../references/restore-and-pptx.md) · [常见问题](../references/failure-modes-and-gates.md)

排版和导出脚本在本地运行。调用外部生图服务会向相应服务发送请求。给智能体上传敏感材料前，请先确认它的数据处理方式。
