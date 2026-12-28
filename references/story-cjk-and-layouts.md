# 场景叙事选型、中文排版门禁与版式扩展规范

返回 [`SKILL.md`](../SKILL.md)。本文件汇总场景默认叙事映射、逐页大纲约束、同题三方向故事输入合同、中文确定性断行阶梯，以及 `s01..s15` 基础版式容量与无图回退规则。

---

## 一、场景默认表达与六种设计方向

### 1. 用户场景与默认叙事顺序

用户明确指定的母版、版式或品牌规范始终优先于以下默认推荐：

| 用户场景 | 推荐叙事顺序 | 默认方向 | 最难页与交付重点 |
| --- | --- | --- | --- |
| **管理层汇报** | 建议 → 证据 → 风险 → 待决事项 | `Swiss Research` | 对比表或共同零基线横条，完整保留来源与单位 |
| **技术分享** | 问题 → 机制 → 演示 → 局限 | `Engineering` | 架构或状态闸门路径图，投影远距可辨认节点顺序 |
| **学术答辩** | 问题 → 方法 → 结果 → 局限 | `Swiss Research` | 方法或结果证据页，保留引用与限定词（如“近”“超”） |
| **品牌介绍** | 场景 → 产品 → 细节 → 记忆点 | `Editorial` | 实物照片与对齐图注，缺实拍图时退回纯文字排印 |
| **产品发布** | 场景 → 产品 → 体验 → 行动 | `Editorial` / `Product Minimal`* | 产品主体特写（`s13`），缺真实素材时改用文字构图 |
| **课堂教学** | 提问 → 图解 → 示例 → 练习 | `Editorial` 或 `Engineering` | 分步机制图解，静态终态保持完整可读 |
| **社交图文** | 封面承诺 → 逐页解释 → 总结 | `s09` 竖版编辑卡 / `Track B` | `3:4` 手机缩略图首屏字阶与边缘安全裁切 |

> 注：首发完整开放并打通同题预览到正式导出的三个方向为 **`Editorial`**（中文衬线标题、黑体正文、非对称双栏与细线表）、**`Swiss Research`**（无衬线、稳定左轴、直接标注的横条与对比矩阵）与 **`Engineering`**（黑体标题、等宽编号、贯穿式架构流水线；传统数值比较故事兼容 `Stage` 暗场纵向柱图）。`Product Minimal`、`Cinematic`、`Creative Poster` 三个扩展方向尚未在同题自动预览器中全量开放时，可直接使用已验证的对应基础版式（`s13`、`s14`、`s09`/`s15`）并在交付摘要中注明实际版式选择。

### 2. 逐页大纲五要素与事实红线

动笔生成前，大纲需写明受众、时长或阅读方式、目标行动、必留信息与来源；每一页至少包含：
1. **页面用途**（封面定调 / 核心证据 / 机制拆解 / 过渡停顿 / 结论行动）。
2. **页面标题**（证据不足时允许使用问题标题；含因果或比较判断时必须有给定素材支撑）。
3. **核心证据与来源引用**（脱手阅读所需的限定词、单位和来源保留在正文，口头展开放入 `<aside class="notes">`）。
4. **观众应记住的一句话**。
5. **匹配的版式或图表形式**（不为凑齐三种方向而虚构数值或流程步骤）。

---

## 二、同题故事合同（`story.json`）与选稿改稿闭环

### 1. 输入字段约束（向后兼容旧版数值故事）

旧版 `story.json` 无需迁移（未声明 `kind` 时默认按 `comparison` 校验）。可选扩展字段如下：

| 字段 | 适用类型与确定性约束 |
| --- | --- |
| `schema_version`、`kind` | 默认 `"0.6.0"`；`kind` 支持 `"comparison"`（数值对比）、`"process"`（无数值流程）、`"narrative"`（品牌/器物图文叙事） |
| `observations` + `highlight` | `comparison` 必填：2–4 项非负有限数值（至少一项 `> 0`），保留原始 `display` 字符串（如 `"近 1,400"`、`"超 1,700"`） |
| `steps` | `process` 必填：3–5 个有序步骤，每步含稳定 `id`、`label`、`detail`（可选 `code`）；只表达机制顺序，不自动推导百分比或性能倍率 |
| `scenes` | `narrative` 必填：`1–24` 个叙事场景，含稳定 `id`、`heading`、`body`，可选本地 PNG/JPEG/GIF 路径（相对或绝对路径，`<= 8 MiB`）或合法 base64 Data URI、`alt`、`caption` 与 `callout`（绑定 `image_ref` 的归一化坐标）；缺图走纯文字排印回退并附构图建议，坏图/截断扫描体/像素不足/外链直接阻断；多图故事须显式选图 |
| `copy_policy`、`protected_terms` | `copy_policy` 默认 `"strict"`（逐字锁定原文）；显式设为 `"editable"` 时允许将超长复合中文标题拆为年份眉题 + 核心主标 + 副标并记录 `rewrite_diff`。`protected_terms` 列出不可拆断的品牌词或术语 |
| `sources`、`pages`、`board_pages` | 可选显式声明来源字典与逐页 `id`、`role`、`headline`、`takeaway`、`source_refs`、`notes`。`comparison`/`process` 为固定 3 页；`narrative` 支持 `3–12` 页（默认 3 页），内页支持 `role: "evidence" | "interlude"`、`scene_refs`、`image_ref`（单图）或 `image_refs`（有序双图对照，与 `image_ref` 互斥）、`image_captions`（单页图注覆盖）与 `photo`（`mode` / `anchor` / `allow_full_bleed` / `allow_crop` / `text_zone` / `subject_safe_zone`）。多页故事可用 `board_pages`（或 `--board-pages`）指定看板 3 页，缺省按首页、最复杂内页（`双图 > 单图 > 纯文`，同级取最早页）、末页选取并全页审计 |

### 2. 选样、选稿一致校验与单页增量修改命令

```text
# 1. 生成三方向 3x3 看板（多页故事附整稿总览与全页越界检查）及不含原图 base64 的同名清单 JSON
#    清单记录 story_digest、image_digests、page_fingerprints、逐页 layout_id / layout_geom / title_lines / fit_status 与四层 verification_layers
<python> "<SKILL_DIR>/scripts/preview_styles.py" --story assets/previews/light-essay.zh-CN.json --out preview/light-essay.html --json

# 2. 选定方向落盘为正式分片与舞台（校验预览与当前 story/图片字节一致；过期预览报具体差异并阻断，旧版无摘要清单走兼容路径并标明未校验项）
<python> "<SKILL_DIR>/scripts/deck_shell.py" --from-story-preview preview/light-essay.json --story assets/previews/light-essay.zh-CN.json --select editorial --out web/index.html --json

# 3. 仅修改第 04 页图注或文案：按稳定页 ID 局部重排，其余页分片 SHA-256 字节级保留
#    若修改共享场景影响多页，会在 affected_pages / stale_affected_pages 列出并保持未更新页为 stale；手改分片冲突直接阻断并保留原文件
<python> "<SKILL_DIR>/scripts/deck_shell.py" --slides-dir web/slides --theme web/theme.json --story assets/previews/light-essay.zh-CN.json --update-page compare-04 --out web/index.html --json

# 4. 无浏览器降级路径（preview_styles / deck_shell 做静态文字与图注容量检查并标 degraded_static_only；html_to_pptx 走 static-ooxml；verify_deck --skip-render 在 tier_status 与 verification_layers 中标明 skipped）
<python> "<SKILL_DIR>/scripts/preview_styles.py" --story story.json --no-browser --out preview/story.html --json
<python> "<SKILL_DIR>/scripts/deck_shell.py" --from-story-preview preview/story.json --story story.json --select editorial --no-browser --out web/index.html --json
<python> "<SKILL_DIR>/scripts/html_to_pptx.py" --html web/index.html --out dist/deck.pptx --no-browser --audit --json
<python> "<SKILL_DIR>/scripts/verify_deck.py" --html web/index.html --pptx dist/deck.pptx --skip-render --json
```

---

## 三、中文排版确定性阶梯与三级诊断

`scripts/_cjk_fit.py` 按固定顺序处理中英混排标题与正文，相同输入与字体下结果完全可复现：

1. **词段保护与避头尾分词**：锁定 `protected_terms`、书名号 `《…》`、年份/季度区间（如 `2022—2024 年`）、限定词+数字+单位（如 `超 1,700 万辆`、`42.5 ms`）及连续英文/代码标识；严格遵守中文行首禁则（`，。、；：？！）》”` 等不置行首）与行尾禁则（`（《【“` 等不置行尾）。
2. **四级确定性适配阶梯**：依次尝试 `semantic_wrap`（均衡语义断行）→ `expand_title_zone`（扩大标题容器安全区）→ `long_title_layout`（切换宽幅上下叠排封面）→ `font_scale_ladder`（按预设字号阶梯下探，坚守 `≥ 18px` 投影底线）。
3. **双路径真实几何量测**：有本机 Chrome/Edge 时通过免包 CDP 在字体就绪后实测 `1440×900`、`1280×650`、放大弹窗及 `1920×1080` 正式舞台行框；传 `--no-browser` 或无浏览器时使用静态估算，并在 `measurement.mode` 中如实标为 `"estimated"` 及记录 `skipped_checks`。

| 诊断级别 | 触发条件 | 系统确定性行为 |
| --- | --- | --- |
| **阻断（Blocking）** | 必显文字被裁切、元素包围盒重叠、锁定原文字符漂移、超长锁定标题在最小字阶仍溢出 | 对应候选 `selectable: false`；全部候选失败或局部改稿阻断时返回退出码 `2`，保留旧产物并输出修复建议 |
| **警告（Warning）** | 长句末行仅剩 1–2 个汉字（孤字行）、缺图触发纯文字回退、单页字数超密度预算 | 自动尝试重平衡断行，仍存在时在 `diagnostics` 附页 ID 供人工复核（短口号可豁免） |
| **设计复核（Review）** | 隐藏颜色后三套候选构图无区分、连续多页同构卡片墙、密集表格后缺少观点停顿页 | 对照缩略总览切换版式骨架、主体比例或插入极简观点/章节停顿页 |

---

## 四、15 套基础版式索引与缺素材回退（`s01..s15`）

除 `s01..s11` 既有编辑封面、SVG 拓扑、瑞士细线表、英雄指标分栏、反极性章节、前后演进、里程碑横轨、终端批注、`3:4` 竖卡、引语页与 `2×2` 象限矩阵外，首批新增 4 套图像与叙事版式（完整短文/长文/无素材三态样例见 [`assets/layouts/specimens/catalog.json`](../assets/layouts/specimens/catalog.json)）：

| 版式文件 | 适用画幅 | 正文容量上限 | 可编辑部分与主体安全区 | 无图/超长回退版式 |
| --- | --- | --- | --- | --- |
| [`s12-magazine-spread.html`](../assets/layouts/s12-magazine-spread.html)（杂志双栏） | `16:9` | 标题 `≤ 28` 字，双栏正文 `≤ 240` 字 + 图注 | 眉题、衬线主标、左栏导语、右栏两段观察与底部来源全文本可编辑 | 纯文字版式，超长时拆页或转 `s03-swiss-ledger.html` |
| [`s13-product-spotlight.html`](../assets/layouts/s13-product-spotlight.html)（产品特写） | `16:9` | 标题 `≤ 22` 字，说明 `≤ 110` 字 + 2 项实测特性 | 左侧错位短标题与规格可编辑；右侧 `760×500` 完整展示框保护实物全貌不硬裁 | 缺实物图时严禁虚构产品图，回退至 `s12-magazine-spread.html` |
| [`s14-full-bleed-photo.html`](../assets/layouts/s14-full-bleed-photo.html)（全幅摄影） | `16:9` | 短句标题 `≤ 20` 字，副标 `≤ 60` 字 | 全幅照片写入底层 `<p:bg>`，左下安静暗区排高对比可编辑短句与署名 | 照片无安静留白区时转 `s13`；无照片时回退至 `s05` 或 `s15` |
| [`s15-minimal-thesis.html`](../assets/layouts/s15-minimal-thesis.html)（极简观点） | `16:9`、`3:4` | 核心判断 `≤ 36` 字，解释 `≤ 80` 字 | 单一视觉入口大字判断 + 一句简短解释 + 底部出处，适合密集证据页后的呼吸停顿 | 多维对比内容改用 `s06-before-after-delta.html` |
