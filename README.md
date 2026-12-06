# 标书生成流水线 V2

从招标文件、供应商资料和外部识别结果，完成输入准备、参数判定、来源核验、冻结投标模型及 Word/PDF 生成。V2 提供完整脚本、锁定依赖、合成资料演示和测试，方便同事下载后完整运行。

**[下载 V2 完整运行包](https://github.com/Zdh129/bid-generation-pipeline/releases/tag/v2.0.0)** · [V1/V2 详细升级说明](RELEASE_NOTES.md) · [完整演示操作说明](examples/FULL_PIPELINE_DEMO.md) · [架构与策略](docs/架构策略.md)

## V1 与 V2 是不同版本

| 项目 | V1 | V2 |
| --- | --- | --- |
| 代码基线 | 初始公开提交，内部 r10 | 后续 R23 已验证基线，加发布便携化修正 |
| 主流程 | 多轮历史修正与叠加层 | `prepare → judge → BidModel → readiness → build` |
| 判定与排版 | 较紧密耦合 | 先冻结模型，渲染阶段消费模型并核对指纹 |
| 来源核验 | 早期条款匹配及偏离展示 | 本地来源凭证、字段/复合属性重放、正向结论重新核验 |
| 参数表达 | 早期展示规则 | 保留真实原值、单位、精度、条件及★；可配置满足或优于统一写无偏离 |
| 完整演示 | 中间 JSON → DOCX 小示例 | 合成招标/模板/参数/识别包 → 完整主流水线 → DOCX/PDF |
| 本机依赖 | 包含开发机运行假设 | Python 3.12 锁定依赖、系统 LibreOffice 发现、环境检查 |
| 分发方式 | V1 历史 Release | 全部工具、测试、配置示例、文档及可校验 ZIP |

**评分口径不能混用：**V1 Release 的 99.09% 是 436/440 的逐行一致率，已排除 21 行。后续内部验证采用整本 3,201 个固定单元，R23 为 **87.955418/100**。两者不是同一种指标；V2 不宣称已经达到 95 分。公开演示全部使用合成资料，其运行成功不代表任意真实项目的得分。

## 下载安装

推荐 CPython **3.12**。锁定依赖含 NumPy 2.5.5，Python 3.11 不满足本发布配置。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock.txt
```

Windows PowerShell 用 `py -3.12 -m venv .venv` 创建环境，再运行 `.venv\Scripts\Activate.ps1`；后续命令中的 `python` 相同。

主流水线还需要 **LibreOffice**。完整 PDF 演示另需 Poppler 的 `pdftotext`、`pdfinfo` 和可用的中文字体。

| 系统 | 本地工具安装 |
| --- | --- |
| Ubuntu / Debian | `sudo apt-get install libreoffice-writer libreoffice-calc poppler-utils fonts-noto-cjk fonts-liberation` |
| macOS | 安装 LibreOffice；Homebrew 用户可执行 `brew install --cask libreoffice` 和 `brew install poppler`；使用系统中文字体 |
| Windows x64 | 安装 LibreOffice 与 Poppler，把对应命令目录加入 PATH，并保留可用中文字体 |

可用 `BID_SOFFICE` 指定 LibreOffice 可执行文件。程序依次检查显式配置、PATH、系统安装目录和可选的既有运行时，不要求安装 Codex。锁定依赖已在 macOS ARM64 环境安装验证，自动发布流程在 Ubuntu x64 验证；Windows 发现逻辑有测试，尚未完成 Windows 整本实机验证。PyMuPDF 2.1 的二进制平台支持仍以其发行包为准。

## 一条命令跑完整演示

从解压目录运行：

```bash
python tools/doctor.py --pdf
python examples/full_pipeline_demo.py --output demo-runs/first --with-pdf
```

演示会自行构造虚构的招标文件、Word 模板、供应商参数 PDF、限价 CSV 和识别交接 JSON，再依次真实执行：

1. `prepare`：准备输入并校验来源。
2. `judge`：判定参数，生成可追溯的本地结果。
3. `model`：冻结 BidModel 与输入指纹。
4. `build --draft`：生成 DOCX/PDF，并核对目录、附件页码和字段连接。
5. `status`：输出就绪状态和演示报告。

结果位于 `demo-runs/first/isolated_runner/output/book/`；操作日志与 `demo_report.json` 位于演示输出目录。**输出目录必须是新目录，脚本不会覆盖旧结果。**只生成 Word 时去掉 `--with-pdf`，主流水线仍需 LibreOffice；此时不要求 Poppler。

演示在独立 runner 中运行，不改仓库的真实项目配置；所有名称、编号、价格、资料和承诺都属合成测试，产物始终是演示草稿。不需要 API Key，也不会调用云 OCR 或大模型服务。

仅想试验中间格式到 Word，可使用保留的小示例：

```bash
python tools/validate_schema.py examples/intermediate.json
python tools/generate_docx.py examples/intermediate.json --docx demo-runs/small.docx
python tools/check_layout.py --docx demo-runs/small.docx -o demo-runs/small-check.json
```

## 接入自己的项目

复制 `config/paths.example.json`、`config/project.example.json` 为对应的不含 `.example` 的文件，填写自己的路径、模板、项目和商务信息。也可通过 `BID_PATHS_CONFIG`、`BID_PROJECT_CONFIG` 指定配置文件。然后运行：

```bash
python tools/run_generation.py prepare --recognition /path/to/recognition.json
python tools/run_generation.py judge
python tools/run_generation.py model
python tools/run_generation.py status
python tools/run_generation.py build --output output/review-001 --draft
```

识别包格式见 `schema/recognition-handoff.schema.json`。缺失资料、冲突参数、真实负偏离及未确认报价会保留；正式生成需处理阻塞项后去掉 `--draft`。`config` 示例故意不能直接当作真实项目通过校验；完整演示会自行创建明确的合成项目配置。

提供自己的阳性对照后，可单独运行 `accept --output output/review-001`。生成阶段不读取对照答案；独立验收的默认门槛为 99，未达到时返回非零退出码，不等同于程序崩溃。

## 测试和打包

```bash
python -m pytest -q tests
python tools/package_release.py --output dist
```

默认测试使用合成输入。依赖内部真实资料的回归采用显式 opt-in；设置 `BID_RUN_REAL_SOURCE_TESTS=1` 前，必须自行准备对应资料，缺失时不会自动伪造通过。打包脚本使用白名单，不包含真实 `config/*.json`、`work/`、`output/`、虚拟环境、缓存和原始标书资料。ZIP 内 `MANIFEST.json` 列出文件哈希，附件 `SHA256SUMS` 用于核对 ZIP。

## 包含什么

| 目录 | 内容 |
| --- | --- |
| `tools/` | 全部主流程及历史兼容脚本、来源/偏离核验、生成与检查、环境诊断和打包工具 |
| `tests/` | 可移植合成回归与显式 opt-in 的原件回归 |
| `schema/` | 中间格式、识别交接、冻结模型及评分 Schema |
| `standards/` | 57 项版式检查定义与设计参考 |
| `examples/` | 完整主流程合成演示、小示例及构造图片 |
| `config/` | 可公开的配置示例 |
| `docs/` | 架构策略、来源接入及历史设计说明 |

V2 当前是本地规则与证据核验流程。OpenAI / DeepSeek 的供应商适配器和真实 API 端到端验证不包含在本次发布中；未来模型输出应作为候选数据，经过相同的本地校验后再生成文档。
