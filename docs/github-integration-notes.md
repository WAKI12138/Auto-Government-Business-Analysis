# 代码发布说明

当前发布入口为[WAKI12138/Auto-Government-Business-Analysis](https://github.com/WAKI12138/Auto-Government-Business-Analysis)。项目来源和许可证见[README](../README.md)及[LICENSE](../LICENSE)。

仅发布程序、技能、规则及合成测试。业务原件、历史参考答案、案件、成果、密钥、依赖环境和本机路径配置不进入仓库。`cordis.patch.yml`与`pipeline-root.txt`由每台机器运行`prepare_bundle.py`生成。

发布前运行`verify_project.py`，核对Skill副本、README链接、待提交清单和实际提交版本。业务验证另按[独立会话验证](gui-session-acceptance.md)执行。
