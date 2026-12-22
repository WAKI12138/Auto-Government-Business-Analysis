# 工程使用与验证

当前部署基准为 **DeepSeek Harness 0.3.0-rc.4**，Agent版本为 **1.5.2-integration.2**。不再声明0.2系列兼容。接口迁移、官方依据及验证边界见[兼容说明](harness-0.3.0-rc.4.md)。

本项目由五个Skill协同工作，按Gate 0—3审核，主成果为四列事项表、九列分析表及Draw.io。第一轮先完成 Gate 1、Gate 2、Gate 3 并交付当前材料版本，再接收补充材料；审核异议会退回当前 Gate 重新生成草稿，不会自动进入第二轮。

## 获取与运行

从[当前仓库](https://github.com/WAKI12138/Auto-Government-Business-Analysis)克隆或下载源码，按[README](../README.md)和[部署说明](deployment.md)完成依赖检查、Bundle准备与Harness接入。已有Python可直接使用；解释器和工程路径以实际机器为准。

业务目录与工程分开。真实材料、案件、模型配置和密钥不提交代码仓库。人工导出的OA文件作为补充输入，不依赖内网接口。

## 三层验证

1. 程序：运行`python scripts/verify_project.py`，检查源文件、五个Skill及合成回归测试；再运行Bundle准备和检查。
2. 会话：按[独立会话验证](gui-session-acceptance.md)核对实际工程、技能调用、两轮分析、人工Gate和主成果。
3. 业务：人工确认来源、角色、办理顺序、数字化和实际系统使用；用真实图形逐页检查可读性。未决问题如实保留。

合成演示`python scripts/demo_two_rounds.py --output <新目录>`仅供开发者检查数据链路，不调用模型，不代表业务效果或正式案件批准。其辅助研究包不替代主成果。

## 使用边界

- Stage 3要求纳入事项具备结构化流程证据；缺少时返回建模或补证，不提供旧处室模板套用入口。
- 线下流程可建模，系统文档的功能描述不能自动证明处室实际使用。
- 图片流程和扫描件需核读原页；提取失败不等于原文没有流程。
- 真实业务材料不随源码分发，独立会话需由使用者提供材料与模型服务。

## 来源与协作

基础项目为[trilliverse/Auto-Government-Business-Analysis](https://github.com/trilliverse/Auto-Government-Business-Analysis)，遵循MIT许可证。贡献代码使用功能分支和Pull Request，保留来源、批准记录与验证证据，不强制覆盖其他人的提交。
