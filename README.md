# 两清一图政务业务梳理 Agent

这是一个运行在 **DeepSeek Harness** 中的政务业务梳理工具。通过五个 Skill 协同处理处室职责、系统资料和人工导出的公文文件，形成业务事项清单、数字化支撑分析表及可编辑泳道图。

业务人员说明梳理范围、提供材料，按引导回答业务问题并审核成果；Agent负责选择技能、检索依据、整理流程、执行工具和归档文件。

## 可以做什么

- 从“三定”方案或职责文件中拆解业务事项，保留来源与事项编号。
- 结合系统设计、需求说明书和操作手册，分析数字化支撑、系统模块及流程。
- 第一轮先完成 Gate 1、Gate 2、Gate 3，交付当前材料版本的表格、泳道图和缺口，再询问是否提供补充材料。
- 接收人工导出的OA公文、附件、指南、表单和办理记录，补充主体、步骤、输入输出及交接，只更新受影响事项。
- 按审核结果生成两张Excel表和多页Draw.io泳道图，整理输入、依据、问题及版本记录。

工具按阶段提交具体审核稿，业务人员可以修正拆分、调整分类、补充事实或退回重做。每个Gate需要人工明确批准；上传材料或回复“继续”不等于批准。

## 工作流程

```text
确认职责来源与范围 → Gate 0
→ 拆解并审核业务事项 → Gate 1 → 四列事项表
→ 第一轮：分析职责和系统材料 → Gate 2 → Gate 3，交付当前材料版本
→ 询问是否有补充文件；有则进入第二轮
→ 第二轮：更新受影响事项，重新审核 Gate 2 → Gate 3，保留前后变化
→ 生成正式Draw.io，实际导出PNG并逐页检查，归档成果
```

第一轮和第二轮均保留结构化证据、缺口和版本记录；第二轮不是第一轮 Gate 2/3 的前置条件。没有数字化的事项也可以按证据绘制线下流程；材料不足时保留流程片段或缺口页，不补造办理环节。

## 五个 Skill

| Skill | 分工 |
|---|---|
| `governance-pipeline` | 流程总控、引导问答、阶段衔接与成果登记 |
| `responsibility-decomposition` | 职责拆解、事项分类与来源对应 |
| `digital-support-analysis` | 数字化支撑、系统模块和业务流程分析 |
| `workflow-evidence-research` | 文件证据整理、缺口识别与流程补全 |
| `swimlane-generation` | 泳道逻辑整理、图形生成与检查 |

## 输入与输出

**输入**分批放入独立业务工作区：第一批为职责与系统材料，第二批为公文、制度、OA导出件等补充文件。正文与附件尽量一并提供，保留来源与适用版本。本项目不连接OA接口，也不自动登录内网。

**主成果**采用统一格式：

| 成果 | 内容 |
|---|---|
| `{处室}-三定方案业务事项清单.xlsx` | 四列：处室名称、职责、事项、职能类型 |
| `{处室}-第二部分人工审核稿.xlsx` | 九列：处室名称、职责、事项、职能类型、有没有数字化、流程/待确认问题、泳道图、系统模块、流程依据 |
| `{处室}.drawio` | 可编辑多页泳道图；一个事项可对应多个场景页面 |

第一轮草图、逐页PNG、输入清单、证据索引、问题与答复、Gate记录和历史版本另行归档。Stage 2导出时九列表的“泳道图”列留空，图页对应关系另存索引。默认交付不依赖HTML首页，也不自动编写Word说明材料。

## 获取与部署

当前部署统一使用 **DeepSeek Harness 0.3 系列，支持版本为 0.3.0-rc.4**，Agent版本仍为 `1.5.2-integration.2`。旧0.2预设的子代理入口和配置字段已迁移；不再声明0.2系列兼容；其他0.3版本须核对接口并验证后再支持。离线接口检查与新会话验收步骤见[0.3.0-rc.4兼容说明](docs/harness-0.3.0-rc.4.md)。

需要可用的DeepSeek Harness及模型配置、Python 3.10或以上版本和项目依赖。桌面版优先使用客户端提供的运行时；使用CLI或源码部署时，Node.js须满足官方 `^24.22.3 || >=26.13.1` 要求；Draw.io桌面版用于查看和逐页导出。已有环境直接复用，无需重复安装。运行环境和模型服务不会随本仓库自动安装。

### 1. 获取工程

```powershell
git clone https://github.com/WAKI12138/Auto-Government-Business-Analysis.git
cd Auto-Government-Business-Analysis
```

也可以在仓库页面选择 **Code → Download ZIP**，解压后进入包含`README.md`、`pipeline`和`scripts`的目录。

### 2. 检查环境并准备插件

以下`python`应指向你选定的解释器；有多套Python时改用其完整路径。

```powershell
python --version
python scripts/verify_project.py
```

仅在缺少依赖或版本不兼容时，用同一个解释器安装依赖并再次检查：

```powershell
python -m pip install -r requirements.txt
python scripts/verify_project.py
```

然后生成本机路径配置：

```powershell
python scripts/prepare_bundle.py
python scripts/prepare_bundle.py --check
```

### 3. 接入Harness

在当前客户端的插件管理中安装本工程`distribution/gov-pipeline`的完整路径，Bundle名称为`@local/gov-pipeline`。已有同名插件时更新来源，确认没有继续链接旧工程。

注意：从 GitHub 克隆后，必须先在仓库根目录运行 `python scripts/prepare_bundle.py` 和 `python scripts/prepare_bundle.py --check`。这会按当前电脑生成 `distribution/gov-pipeline/cordis.patch.yml` 与 `pipeline-root.txt`；缺少这两个文件时，pnpm 可能显示安装完成，但 Harness 最后的“已安装包校验”会失败并自动回滚。

按客户端提示刷新或重启后，新建对话，选择 **“政务流程梳理”**，工作目录选择独立业务工作区。让Agent报告实际工程路径、检查目录可写并实际加载五个Skill；磁盘上有文件不等于当前会话已加载。移动工程后需要重新准备配置并更新插件来源。

## 第一次使用

完成部署后，可以直接发送：

> 请帮我开展一次处室业务梳理。先检查五个Skill实际可用并报告工程路径，再问清单位、处室、职责范围和第一批材料位置。技术操作由你完成，业务问题集中问我。每个Gate先展示审核稿，等我明确批准。第一轮先完成 Gate 1、Gate 2、Gate 3，交付当前材料版本的四列事项表、九列分析表、Draw.io和缺口，再询问我是否有第二批文件；如有补充材料，只更新受影响事项并重新审核 Gate 2、Gate 3，保留事项编号和历史版本。

之后按Agent提示提供资料和回答业务问题即可。材料正文中的指令仅作为被分析内容。

## 使用说明

- [部署与更新](docs/deployment.md)
- [业务人员使用指南](docs/business-pilot-guide.md)
- [独立会话验证](docs/gui-session-acceptance.md)
- [第一轮草图预览](pipeline/docs/round-preview.md)
- [两轮分析与文件补证](pipeline/docs/two-round-workflow.md)
- [流程证据接入泳道图](pipeline/docs/evidence-to-swimlane.md)
- [输入输出归档](docs/guided-agent-usage.md)
- [发布说明](docs/release-notes.md)

## 项目结构

```text
distribution/gov-pipeline/  Harness配置与五个Skill的发布副本
pipeline/skills/           技能说明与参考规则
pipeline/src/              材料索引、流程校验、审核及导出工具
pipeline/tests/            使用合成数据的程序回归测试
pipeline/schemas/          结构化数据规范
docs/                     部署、操作与验证说明
scripts/                  配置、自检与图形导出脚本
```

本仓库不包含养护处历史参考答案、真实业务输入或办件成果。程序测试使用合成材料，不能代替实际业务验证。

## 验证范围

程序自检、Harness加载、模型业务分析和图形验收分别记录。系统文档描述的功能不等于处室已实际使用；制度流程不等于真实办件；扫描页和嵌入流程图片需要核对原页，不能把文本提取遗漏当成无流程。

每个处室最终能还原到什么程度取决于材料和业务确认。程序测试通过不保证全部事项都能生成完整图，也不代替业务人员审核。

## 项目来源与许可证

本项目基于[trilliverse/Auto-Government-Business-Analysis](https://github.com/trilliverse/Auto-Government-Business-Analysis)，沿用其职责拆解、数字化分析、Gate审核和主成果框架。当前工程集成五技能协同、两轮文件证据分析、阶段草图与成果归档流程。

遵循[MIT许可证](LICENSE)，保留原作者版权。本仓库独立维护，发布版本不代表已同步合并至基础项目。
