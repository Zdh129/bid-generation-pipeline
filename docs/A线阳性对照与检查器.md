> 历史设计说明；本发布版的安装与运行以根目录 README.md 为准。

# 阳性对照与检查器改进

V8 是本项目已认可的满分阳性对照。本次新增的对照工具测量候选标书与它的差异，不重新评判或降低 V8 的标准。原仓库作为基线保留，以下代码位于候选目录。

## 阳性对照接口

```python
from v8_benchmark import extract_benchmark, compare_docx

benchmark = extract_benchmark(v8_docx_path)
report = compare_docx(benchmark, candidate_docx_path)
# 也可以将已保存的 benchmark JSON 路径作为第一个参数。
```

```bash
python tools/v8_benchmark.py extract -o work/v8_benchmark.json
python tools/v8_benchmark.py compare --benchmark work/v8_benchmark.json \
  --docx output/candidate.docx -o work/v8_comparison.json
```

`extract --docx` 可指定其他对照；省略时从 `config/paths.json` 的 `v8` 读取。提取成功退出 0。比较一致退出 0，有差异退出 1，文件损坏、缺失或格式不支持等评估异常退出 2，并把异常类型写入报告。

标准包含章节文字和层级、项目关键字段、量化承诺、正文指纹、表格尺寸及物理单元格指纹、图像引用及图像字节哈希、图题指纹、节尺寸和段落字体排版元数据。正文和表格全文不写入标准；本工具不向生成器提供正文或判定答案。

所有位置均为从 0 开始的 DOCX 段落、表、行和物理单元格位置，不是假定页码。合并单元格记录网格位置、横向跨度和纵向合并属性。相同图像的多次引用分别记录，并保留实际文档顺序。只折叠空白、统一兼容字符，不改数字或措辞。

`compare_docx` 返回 `summary.matches_reference`、各类别差异组数量以及 `differences`。单元格差异直接定位至 `table[i].row[j].cell[k]`；正文与连续段落差异给出参考和候选范围及哈希。报告默认最多列 200 个差异组，但总数和 `truncated` 会保留，避免截断被误读为全部差异。

字段同时提供两种比较。`summary.semantic_fields_match` 与 `field_comparison` 对真实字段值归一标点、去除签章尾注后按集合比较，支持中文、阿拉伯数字和括号编号以及字段名内的空格，保留小数点等数字含义。`strict_field_structure_match` 和 `field_occurrences` 则继续比较字段位置与出现次数，不能用语义值一致掩盖签章栏缺位。本次 v1 草稿的 7 个关键语义字段全部一致，但投标人与日期栏均为 4 处，V8 为 7 处，仍记录为结构差异。

这是生成后的回归评估接口。生成入口不得读取 V8 文档、整表答案或正文指纹反向取得答案；已确认的项目名称、交期、质保等项目参数由项目配置明确提供。DOCX 指纹一致不替代渲染页的几何与可读性验收，PDF 页码和逐页版式仍应单独检查。

## 检查统计

57 项结果现在具有互斥的 `status`：`passed`、`failed`、`not_applicable`、`skipped`、`error`。不适用、未实现和检查异常的 `passed` 值为 `null`。汇总满足：

```text
passed + failed + not_applicable + skipped + errors = total
```

异常另列 `error_ids`，不进入 `failed_ids` 或失败严重度统计。无法初始化输入另列 `run_errors`，不伪造 57 个版式不合格。`evaluated` 只计算实际通过和实际失败；`complete` 表示检查器是否完成其可用检查，不等同于全部适用或全部通过。CLI 遇检查异常、初始化异常或未实现项退出 2；实际阻断项失败退出 1；没有阻断失败且无执行问题退出 0。

`SafePage.search_for` 改为返回实际文字矩形，支持 PyMuPDF 使用方需要的 `x0/y0/x1/y1`。跨文字段或空白差异使用带字符索引的匹配，仍返回真实几何。非命中页使用已提取文本预过滤，命中矩形按文档缓存，避免长标书反复打开 PDF。标题定位异常不再静默忽略，而是进入检查异常。

## 图题与依赖

同一张图片的 `image.caption` 和相邻 `figure_caption` 若仅存在空白或全半角差异，只渲染一次。两张不同图片即使用相同图题，仍各自保留一份；不同图题及跨页图题不会按全局文字集合误删。跳过的块 ID 写入渲染元数据 `duplicate_captions_skipped`。

`requirements.txt` 补入 `scipy`，这是原有扫描图像分类代码的实际依赖。依赖缺失属于检查异常，不能被计作扫描件倾斜不合格。

所有经 `set_style_font` 设置的样式显式写入黑色 `w:color val=000000`，清除 Office 默认标题样式的主题色、色调和深浅残留，避免标题在导出后继续呈蓝色。该修复不覆盖正文中明确设置的复核标记颜色。

## 已执行验证

使用 bundled Python、既有只读依赖及候选目录 `.deps` 执行 `python -m unittest discover -s tests -p test_benchmark_and_checker.py -v`，25 项回归测试通过。测试覆盖阳性对照自比较、正文和表格不落全文、质保数字变动、单元格差异定位、图像遗漏和重复引用顺序、差异报告截断、CLI 三种退出状态、字段语义与位置分离、NA 与异常互斥、相邻图题去重保留不同图、PDF 命中矩形及空白回退、标题主题色清理，以及正式就绪门槛和准备事务的跨组件边界。

本机真实 V8 提取结果为 338 个非空顶层段落、34 个标题、6 张表、5913 个物理单元格、136 次图像引用、130 张唯一图像、135 个图题。用提取标准比较同一份 V8，差异组为 0。此处表格单元格数按 OOXML 物理单元格计算，不能与参数条数直接互换。

使用 bundled LibreOffice 和 `config/fonts.local.conf` 重新生成、渲染并逐页检查 4 页示例，标题为黑色，图 2-1 在 DOCX 与 PDF 中均只出现 1 次，页面无截字或重叠。标题 1–6 样式的颜色属性只保留 `val=000000`，PDF 文字颜色集合为黑色 `[0]`。在新示例 DOCX/PDF 和示例 JSON 上运行检查器得到 54 项通过、0 项版式失败、3 项不适用、0 项检查异常，退出 0。产物及核查记录位于 `output/example-a-verified`。
