# 完整合成流水线演示

本演示用完全虚构的资料走统一入口，不需要任何真实项目文件、OCR、大模型 API 或 V8 对照。与 `intermediate.json → generate_docx.py` 的短示例相比，它会真正运行：

`prepare → judge（含冻结）→ model（显式冻结）→ build → status`

始终用 `--draft` 构建，文档标有核查稿和合成资料说明。配置完整只表示这个测试输入在软件流程中就绪，不表示真实主体具备投标资格、文件可正式递交或达到某个分数。

## 一条命令

先在 Python 3.12 虚拟环境安装发布包的 `requirements.txt`，然后在发布目录运行：

```bash
python examples/full_pipeline_demo.py --output demo-run
```

默认仅生成 DOCX。当前统一流水线仍需能找到 LibreOffice（安装后将 `soffice` 加入 PATH，或加 `--soffice /path/to/soffice`）；DOCX 模式不执行 PDF 导出。`demo-run` 必须不存在；脚本会保留已有目录，不提供覆盖选项。不要把输出指向原仓库的 `work`、`config`、`output` 或代码目录。

它会在 `demo-run/isolated_runner` 复制当前发布包的 `tools`、`schema`、`standards`，并仅在该副本中创建配置和工作文件。不会导入当前机器的 `BID_PROJECT_CONFIG` 等项目环境配置，也不会改变父进程环境。临时文件和缓存路径设在本次演示目录内。

## 合成资料

脚本生成一个设备、三条参数的资料包，包括：

- 含投标日期的合成主招标 PDF；
- 含设备和参数的附件3 PDF；
- 有明确品牌、型号和实际参数的合成参数确认函 PDF；
- 合成 Word 模板和七列限价 CSV；
- 由同一作者构造文本生成、绑定原件 SHA256 的合成识别交接 JSON；
- 虚构主体、业绩、商务条款和方案配置。

所有人名、主体、标识、金额和日期都是虚构字段。合成交接的 `auto_passed` 用来测试接口，不代表实际 OCR 或人工复核。

## 查看结果

- `demo-run/demo_report.json`：步骤退出码、结果摘要和产物哈希。
- `demo-run/logs/`：五个真实 CLI 步骤的完整日志。
- `demo-run/isolated_runner/work/`：准备结果、实际参数判定及冻结 `bid_model.json`。
- `demo-run/isolated_runner/output/book/bid_from_template.docx`：整本核查稿。
- 同目录的 `verdict_join_audit.json`：生成文档与冻结模型的逐行连接检查。

## 可选 PDF

安装 LibreOffice 和 Poppler，并将 `soffice` 加入 PATH 后：

```bash
python examples/full_pipeline_demo.py --output demo-pdf --pdf
```

也可以直接指定 LibreOffice 可执行文件：

```bash
python examples/full_pipeline_demo.py --output demo-pdf --pdf --soffice /path/to/soffice
```

`--pdf` 与 `--with-pdf` 是同一个开关。Poppler 不在 PATH 时可加 `--poppler-bin /path/to/poppler/bin`。脚本会先检查 `pdftotext` 和 `pdfinfo`，缺少时直接报告依赖。PDF 模式走构建器的实际导出和页码核验路径，耗时会长一些。

## 可选独立对照

演示包不附真实 V8，也不把生成稿复制成满分对照。如果你另有合法的独立 DOCX 对照，可以显式运行：

```bash
python examples/full_pipeline_demo.py --output demo-compare --pdf --accept-reference /path/to/reference.docx
```

只有最后的 `accept` 读取该对照。草稿不能通过正式99分验收，因此 `below_99` 是预期的比较结果，不是本演示声称完成了真实项目验收。比较未能执行的错误仍会报错并保留日志。
