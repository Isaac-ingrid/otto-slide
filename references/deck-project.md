# 共享项目 1.0

`deck.json` 是可修改的语义原稿。以下示例可直接保存并交给 `scripts/deck_project.py`。Agent 可自行分配持久 ID，首次编译会填入摘要和选型默认值。

```json
{
  "schema_version": "1.0",
  "project_id": "support-report",
  "title": "服务月报",
  "intent": {
    "audience": "服务团队", "duration_min": 5, "target_pages": 2,
    "delivery_mode": "editable", "copy_policy": "strict"
  },
  "theme": {"key": "consult", "motion": "轻量", "transition": "标准", "brand": {}},
  "assets": {
    "images": {},
    "datasets": {"satisfaction": {"rows": [
      ["月份","满意度"], ["8月","92.6%"], ["9月","93.8%"], ["10月","94.5%"], ["11月","94.2%"]
    ]}}
  },
  "pages": [
    {"id": "cover", "role":"cover", "headline":"服务月报", "items":["客户服务中心"]},
    {"id": "trend", "role":"evidence", "headline":"满意度走势", "layout":"trend",
     "dataset_ref":"satisfaction", "chart":{"kind":"trend","require_native":false},
     "alternate":false, "layout_override":null, "locked":false,
     "notes":"说明回访样本范围。", "source_refs":["月报第 3 表"]}
  ]
}
```

## 约定

- `delivery_mode` 可选 `presentation` 或 `editable`，`copy_policy` 可选 `strict`、`condense`、`editorial`。受众、时长、目标页数和文案策略指导创作。已编排页面保留作者顺序。启用大表摘要时，主讲页保留原 ID，明细附录集中在最后。
- `role` 表达叙事目的。高频 `layout` 包括 cover、focus、rows、columns、prose、photo、table、trend、comparison、bridge、fragment。正文用 `items` 数组或 `body`，页内注解用 `note`，演讲备注用 `notes`。自定义页提供 `html_fragment`，使用 1920×1080 画布、内联样式与静态 SVG。禁止脚本、外链和嵌入文档。
- `theme.key` 使用主题键。可携带经校验的 `theme.template` 模板对象及 `theme.brand` 品牌设置。标志通过 `theme.logo_ref` 关联 PNG。图片资产为 `{"path":"media/store.png"}`，路径相对项目目录。页面用 `image_ref` 或 `image_refs`。移交项目请连同 media 目录打包。
- 页面 ID 独立于 `content_digest`。局部补丁可写 `{"alternate":true}`、`{"headline":"新标题"}`、`{"layout_override":"rows"}` 或 `{"locked":true}`。锁定后先解锁。引用数据变化会影响所有引用页的摘要。Markdown 重新导入时用 `--existing` 匹配旧稿，同名页重排后应核对 ID。若锁定页内容、数据、配图或版式变化，或该页被删除，导入会列出 `locked_conflicts` 并保留原文件。正文换图影响锁定封面时也会停止保存。
- `preview` 产出 HTML 和 `resolved-layout.json`，位置来自声明的像素坐标和显式断行。原项目旁的 `<文件名>.preview.json` 供下一次导出自动对比。可用 `export --baseline 预览目录/resolved-layout.json` 显式选择快照。浏览器实测会报告超过 2px 的差异、重折行和内容改动。主图缺失、所需原生图表不可用或文字核验失败会阻止发布。双图对照允许缺图时转为文字对照，并发出提示。
- 离线比较用 `--compare`，各主题的 HTML 和导出文件在独立子目录。选好主题后设置 `theme.key` 并单独导出。快速预览不会启动浏览器或编译 PPTX。


## 导入、导出和复核

`deck_project.py from-markdown` 默认按 `strict` 保留全文。需要提炼时加 `--copy-policy condense`。快捷入口 `quick_start.py` 默认提炼，保留全文请加 `--full-text`。二者都可加 `--json` 查看生效策略。

`export --json` 的 `outputs` 列出交付路径，`content_conservation.pages` 按页列出各字段的去向。未呈现的字段会阻断交付。原文提炼时保留备注，备注可能包含内部材料。导出默认要求浏览器，`--no-browser` 会跳过实测并在 `verification_layers` 披露。导出已包含原生工作簿编译与对账，请勿再对成品运行 HTML 转 PPTX 命令。

`diff` 的 `pages` 显示直接修改，`derived_affected_pages` 按页列出借图、共享数据和全稿设置的影响，`deck_changes` 显示主题、页脚标题和总页数等变化。自动摘要标题随记录数刷新，手写标题中的旧计数请按 `edit_sync_checklist` 复核。

### 旧稿导入

运行 `python scripts/deck_project.py from-pptx old.pptx --out project/deck.json --json`。默认严格保留文字和备注，去重 PNG/JPEG 保存到 `media/pptx-import/`。没有 Pillow 时仅检查文件头和尺寸。按 `source_import.conservation_manifest` 核对每页保留、转换、未恢复和待复核项目。原页号由 `source_refs` 追溯，多内容区可能拆成连续页。表格页补充正文可能进入注解或备注，分享前请确认需要公开的内容已移至正文。图表缓存转为数据表，仅恢复分类与数值缓存，未恢复原 Excel 工作簿与公式。动画、母版、宏、SmartArt 和外链媒体需另行处理。请保留原稿。

## 从信息关系选择内页

每页都要提供稳定的 `id` 和可独立阅读的 `headline`。下表给出其余字段的写法。页面或主题设置 `protected_terms` 字符串数组可以保护项目术语的换行。

| layout | 内容和选择 |
| --- | --- |
| trend | `dataset_ref` 指向 3–12 个时间点，第一列是时间，其余 1–3 列为同口径数值。用 `null`、空单元格或 `—` 表示缺失。折线在缺失处断开。 |
| comparison | 第一列是分类，接一至两列可比数值。第四列可放同比变化或差值，单列徽章标注并写入工作簿，不参与柱高计算。 |
| diverging | 分类加一列增幅或偏差，负值向左。也接受 `delta`。 |
| thesis_evidence | 用原文支持的结论作标题。`evidence` 可用 `{"kind":"metric","label":"复测耗时","value":"31 ms"}`。用 `dataset_ref` 展示精简表，另提供 `chart` 则展示图表。照片证据用 `image_ref`。侧栏 `explanation`、`action` 以及底部 `source`、`scope`、`conditions` 按需填写。 |
| before_after | `before`、`after` 分别接受文本或 `{"title":"现状","metric":"42 ms","items":["串行访问"]}`。可用 `delta` 给出已核实的变化。 |
| photo_compare | 两个 `image_refs` 和两条 `captions` 一一对应。两图等高、保持比例，缺图时保留文字。 |
| tradeoff | `dimensions` 是维度名数组。`options` 包含 2–3 个对象，例如 `{"name":"本地","dimensions":["低","弱"],"pros":["部署简单"],"cons":["容量受限"],"recommended":true}`。 |
| process | `steps` 放 2–6 步，可用 `orientation` 指定 `horizontal` 或 `vertical`，超过四步使用纵向。 |
| timeline | `milestones` 放 2–6 个节点，如 `{"date":"Q1","title":"试点","owner":"张宁","deadline":"3月15日"}`。 |
| causality | `chain` 放 3–4 个已有因果关系的节点，例如 `["原因：热点过期","机制：并发回源","影响：队列堆积"]`。普通列表不会自动补写原因。 |

趋势图可设 `"chart":{"kind":"trend","highlight":{"series":"P95","kind":"low"},"target":{"label":"目标","value":40}}`。默认标注首系列最近的有效值。`highlight` 也可直接取 `peak`、`low`、`latest`、`change_point`（相邻有效点绝对变化最大处）、分类标签或从零开始的索引。参考线也可用 `baseline`。百分数建议显式填写 `"92.6%"`，参考线沿用同一显示单位。需要原生工作簿时设置 `chart.require_native`。

## 大表与汇报时长

默认情况下，超过 12 条记录且至少占 4 页的表，或明细分页加封面超过 `intent.target_pages` 或 `intent.duration_min` 预算的多页表，会生成记录数和字段数概览。预算按每分钟一页估算，仅影响主讲摘要选择。用 `intent.table_strategy` 的 `summary_appendix` 显式启用，或用 `detail` 关闭摘要。对 Markdown 可在导入前通过已有项目传入意图。小型可制图表优先制图，显式摘要优先于自动制图。

主讲概览与 `role: "appendix"` 明细共享一个数据集。每个 `table_slice` 记录分片序号与每页容量。横向拆表时首列重复以便定位记录。导出会重组分片并逐格核对，漏页、重复或乱序会报错。数据行列变化需要重新分页时，请从源稿重新导入。

## 逐页修改与校对

保留一份旧项目快照和配套图片。以下命令在技能目录运行，改稿和校对会原子保存到目标项目。

```text
python scripts/deck_project.py action deck.json --page p-0004 --action tighten --json
python scripts/deck_project.py action deck.json --page p-0004 --action replace-image --image 新图.png --ref photo1
python scripts/deck_project.py apply-proofread deck.json --patch proofread-patch.json --json
python scripts/deck_project.py diff old.json deck.json --json
python scripts/deck_project.py export deck.json --out-dir delivery --size-preset light --json
```

| 动作 | 适用范围 |
| --- | --- |
| tighten / split | 普通文字页保留前半段，其余转入备注或续页。可用 `--at 2` 选择分界。 |
| enrich / merge | 增强短页正文层级，或合并下一张未锁定的短文字页。 |
| replace-image | 保留正文，单独绑定新图片。双图用 `--ref` 指定旧图片引用。 |
| chart-to-table / table-to-chart | 完整数据集原样复用。口径明确时可用 `--kind trend` 指定类型。 |
| emphasize-metric | 用 `--metric "12 天"` 指定原文数字或图表值。 |
| lock / unlock / lock-others | 锁定、解锁当前页，或仅保留当前页可编辑。 |

舞台按 **?** 查看帮助或打开文字阅读模式。按 **E** 编辑可追溯的文字，下载校对补丁。每条 `changes` 记录稳定的 `page_id`、`field`、`before` 和 `after`。只接受匹配当前原文的字段，锁定页、数据绑定或冲突会拒绝整份补丁。独立校对 HTML 不会自动写回。请用上面的 apply-proofread 命令应用补丁，再重新预览。旧稿先核对逐页资产清单，备注存于清单，原文件另行保留。

## 编辑与对外分享

`html_to_pptx.py --text-grouping auto` 将正文导出为段落，精密数字和 Morph 锚点独立定位。可显式指定 `line` 或 `block` 重放旧稿。可编辑模式让 Office 自动选择图表轴范围。更改工作簿后，按 `resolved-layout.json` 的 `edit_sync_checklist` 与审稿记录复核标题、极值和差值徽章，静态文字不会随工作簿联动。

`intent.size_preset` 可用 `standard`、`light` 或 `creative`。标准模式沿用主题行为，轻量模式将内置循环光轨换为静态底图，创意模式保留主题动图。超过 10 MB 会提示。对外分享前请检查 HTML 和 PPTX 中的备注与素材，另存一份完整项目供后续编辑。

### 分享包与工程包

```text
python scripts/deck_project.py export deck.json --out-dir delivery --pack --json
python scripts/deck_project.py pack deck.json --from-dir delivery --out-dir packages --json
```

`share.zip` 只含移除演讲备注和校对信息的 HTML、实际引用的媒体以及清理备注、批注和核心属性后的 PPTX。检查 `privacy_audit.ok`，并人工复核可见文字、原图及图表工作簿中的数据。比较模式下每个主题分别生成分享包。

`project.zip` 留在内部，包含可续编项目、媒体、备注及现有导出记录。解压后可用 `deck_project.py validate deck.json --json` 检查，再修改和导出。项目与导出内容不一致时请先重新导出。

## 本地可视化工作台（Studio）

运行 `python scripts/studio.py` 可在本地浏览器打开离线工作台，支持拖入 DOCX、XLSX、PDF、PPTX、Markdown 与图片直接生成并编辑同一个 `deck.json` 项目，并共用 `_delivery_pack.py` 生成脱敏 `share.zip` 与可续编 `project.zip`（全程本机处理，不上传外部服务）。
