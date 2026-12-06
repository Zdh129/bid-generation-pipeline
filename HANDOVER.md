# V2 使用与交接

当前可运行入口、依赖和示例以 [README.md](README.md) 为准；版本差异以 [RELEASE_NOTES.md](RELEASE_NOTES.md) 为准。

交给同事时，发送 GitHub V2 Release 链接及完整 ZIP。不要仅复制某一个 build 脚本：各工具会共同引用来源核验、决策、模型、Schema 和标准文件。

同事首次运行应先创建 Python 3.12 虚拟环境、安装 requirements.lock.txt、安装 LibreOffice/Poppler/中文字体，然后运行环境检查和完整合成演示。演示不会使用真实项目数据。

自己的项目需要准备招标 PDF、参数附件、Word 模板、供应商资料、限价 CSV/XLS，以及按识别交接 Schema 校验的结果。填写独立配置后，先生成核查草稿，处理缺失、冲突、报价及证据选择，再执行正式构建。

生成阶段不读对照参数答案。提供独立对照时，在构建完成后单独 accept。验收未达门槛的非零退出码应连同报告检查，不能通过改分母、改原值或虚构附件来消除。

公开包不包含真实 config、work、output、原件、凭据和本机发布审计。未来发布修改 VERSION，推送 main 后由仓库工作流重新验证、生成带文件清单的 ZIP，并创建新 Release；已存在的 Release 不自动覆盖。
