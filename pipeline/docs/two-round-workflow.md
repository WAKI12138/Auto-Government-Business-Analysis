# 两轮梳理：第一轮先审核交付，第二轮补证后重新审核

> 当前主线见 [原框架与主成果口径](../skills/governance-pipeline/references/original-workflow-contract.md)：正式梳理默认 Gate 0—3，主成果为原版四列 Excel、九列 Excel、处室 Draw.io。两轮补证嵌入 Stage 2；本文研究包/三表/工作簿命令仅用于明确选择的预研或辅助材料，不能替换原版主交付。

这是统一的业务口径。两轮是工作组织方式，不新增或替代 Gate 0—3，不把“第二轮”当作 Stage 2 的别名。第一轮先使用已登记材料完成 Gate 1、Gate 2、Gate 3，交付当前材料版本；交付后才询问补充材料。第二轮定向补证后，对受影响版本重新提交 Gate 2、Gate 3。两轮使用同一事项 ID、同一流程结构、同一审核和绘图工具。

## 状态必须分开

| 维度 | 字段/取值 | 含义 |
|---|---|---|
| 数字化支撑 | digital_status：有、部分、无、待确认 | 是否有实际数字化支撑；不决定是否进入补证或绘图 |
| 梳理范围 | 不纳入本次梳理范畴 | 为兼容原版保留在digital_status中的范围标记，不是数字化程度 |
| 流程证据 | ready-for-review可送审、needs-evidence待补证、insufficient暂无法展开 | 依据节点及交接结构判断；可送审不等于已批准 |
| 补证处理 | 第一轮基础梳理、保留第一轮结果、第二轮已处理待核验 | 记录哪些事项被补证；不代表缺口经人工确认关闭 |
| 缺口回应 | still-open仍开放、addressed提出已回应待核验 | addressed须有定位原文和说明；不是“已核实” |
| 人工审核 | draft/reviewed/approved/rejected及原Gate记录 | 原审核机制控制；机器不代替业务人员批准 |
| 证据性质 | regulatory制度、observed实际记录、mixed并存、unknown待确认 | 实际记录支持特定办件；不能直接推广为所有常态流程 |

原工作簿中的“部分数字化”在对照页原样保留；正式Stage 2受控值为“部分”。兼容归一化只处理同义表达，不把“部分”升级为“有”。只有数据/关键词线索、未确认实际使用的仍为“待确认”。原表数字化结论在补证过程中不自动改变。

## 第一轮：基础梳理

### 操作方式：Agent 全程编排，人员按需答疑

用户提供目标和材料后，由总控 Agent 调用下面的工具并连续执行；本文命令是工具接口说明，不要求业务人员逐条运行。材料足够时继续处理，只在业务事实缺失、材料需人工导出或阶段成果需批准时集中请求输入。同一材料能回答的多个问题合并提出，后台保留各事项及缺口对应关系。收到答复或补件后自动续跑，不需要用户再发下一条命令。

Agent 将引导问答及续跑位置保存到业务工作区的 `交互记录`，保留版本并链接成果。普通答复属于人工补充，不自动获得原始证据或批准效力。“没有材料”可保留为未解决，并继续其他事项；不为完成出图虚构节点。已有表格预研和正式案件仍按原规则区分。具体交互规则见 `pipeline/skills/governance-pipeline/references/agent-led-workflow.md`。

1. 原框架核验职责和事项（Gate 0/1）。已有事项表仍先核对职责来源和批准链；仅用户明确选择时先做独立预研，不自动取得批准。
2. 基于现有材料分析数字化与流程。所有纳入事项都使用相同的proposal结构：证据足够的填写节点/交接；不够的保留已知节点或空结构、具体问题和补件任务。
3. 用现有`evidence_research.py prepare`取得事项及资料快照，由Host Agent核读并填写`proposal.json`；Python不代替这一步语义分析。
4. 第一轮结束时生成不可变分流底稿：

```powershell
python pipeline/src/workflow_rounds.py plan --run "D:/试点/研究记录/runs/<第一轮ID>" --proposal "D:/试点/第一轮提案.json" --output "D:/试点/分流"
```

返回`round-plan.json`和分流HTML/CSV。无节点→暂无法展开；结构缺口→待补证；结构完整→可送审。完整事项也有疑点或需补查时，用`--item <事项ID>`显式纳入。问题数量和数字化状态不用于假定流程完整性。

第一轮分析完成后，先生成 Stage 2 审核稿并取得 Gate 2 批准，再生成 Stage 3 逻辑审核稿并取得 Gate 3 批准。Gate 3 通过后交付第一轮四列/九列表、Draw.io、图形核验结果和缺口清单，再询问是否有补充材料。材料不足时可保留流程片段、待确认项或缺口页，但不能用“等待第二批”代替当前版本的 Gate 审核；若当前模型无法通过 Gate，应展示审核稿并等待用户补证或修改决定。`preview_stage2.py` 只在 Gate 无法通过或用户明确要求提前查看时使用，不是正常第二轮入口。

## 第二轮：按事项补证

人工按集中补件清单检索、导出正文、附件及办理记录，不连接OA接口。

重新prepare时保留第一轮同一个事项来源和范围，提供当前完整资料集合（原材料目录加新增目录）。使用相同研究输出根目录会记录差异。第一轮已纳入的原资料不要因未选中而从新资料集合中删除。

```powershell
python pipeline/src/evidence_research.py prepare --workbook "D:/试点/事项表.xlsx" --catalog "D:/试点/原材料/目录.csv" --catalog "D:/试点/补充材料/目录.csv" --source-kind internal-export --as-of 2026-12-07 --output "D:/试点/研究记录"
python pipeline/src/workflow_rounds.py template --plan "D:/试点/分流/<版本>/round-plan.json" --run "D:/试点/研究记录/runs/<第二轮ID>" --output "D:/试点/第二轮更新.json"
```

如果第一轮使用`--select`限定工作表行，第二轮沿用相同选项。正式案件两轮都用`--case`而非`--workbook`，只能承接相同的已批准事项。有数字化底稿时，两轮prepare均传`--base-stage2 "stage-2/drafts/已有候选.json"`，从第一轮起保留数字化、系统与人工意见并绑定底稿版本。底稿改变时重建第一轮，不能静默混用。

模板仅包含被选中的事项。Agent核读新材料后更新其中的`assessments`，并逐条填写`gap_reviews`。不能只替换运行哈希并复制旧提案。引用取自第二轮新快照；原文、范围、效力及实际办件关系须重新核对。

`gap_reviews`每条含事项ID、稳定缺口ID、still-open/addressed、说明、原文引用。仍开放的问题会自动保留到合并稿；提出已回应必须有该事项候选中的连续原文引用，业务含义仍待人核验。不要为了让图完整而把所有问题改为addressed。

## 合并并统一出图

```powershell
python pipeline/src/workflow_rounds.py merge --plan "D:/试点/分流/<版本>/round-plan.json" --run "D:/试点/研究记录/runs/<第二轮ID>" --updates "D:/试点/第二轮更新.json" --output "D:/试点/第二轮合并提案.json"
python pipeline/src/export_research_package.py --run "D:/试点/研究记录/runs/<第二轮ID>" --proposal "D:/试点/第二轮合并提案.json" --output "D:/试点/成果包" --title "某处室两轮梳理成果"
```

合并恢复第一轮全部事项及顺序，只更新所选事项；其他事项保留原提案。若未选事项的候选材料、效力/范围信息或基准日变化，拒绝静默沿用，要求显式加入复核（template的`--item`可重复）。事项源文件/批准版本改变则需重建第一轮，不能把变更当成补材料。

工作包有“两轮处理台账”和“缺口处置记录”，同一页可看到第一轮状态、第二轮处理、当前状态及未批准标记。所有图形复用原转换器，不将每个事项拼成一张总图。

正式接入时，第一轮提案通过 `export-stage2` 后进入 Gate 2；prepare 已绑定数字化底稿时 `export-stage2` 自动沿用同一底稿；旧运行未绑定时，导出必须传 `--base-stage2` 保留系统、模块和人工意见。没有底稿就保留待确认，不把流程证据当数字化证据。第一轮 Gate 2 审核后由原 Stage 3 工具生成逻辑稿，Gate 3 审核后输出第一轮 Draw.io。补充材料合并后再次通过 `export-stage2`，对受影响事项重新走 Gate 2 和 Gate 3，第一轮产物不覆盖。

当前正式 Gate 3 按整份当前版本模型审核：包含 partial 模型时不能整包批准。第一轮 Gate 3 通过后是“当前材料版本”交付，不代表未来补证不会产生新版本；第二轮必须产生新的 Stage 2/3 审核链，不能覆盖第一轮产物。如果需要各事项独立正式发布，应单独设计批准范围，当前不伪装已支持。两轮可以反复开展，但每次新版本都要保留缺口处置与审核链。

## 本地验证

```powershell
python scripts/verify_project.py
python scripts/demo_two_rounds.py --output "D:/试点/合成两轮演示"
```

打开演示目录的`00_演示导航.html`。一项无数字化但流程完整，另一项部分数字化却缺流程；第二轮只补后者，两项统一成图。所有资料与提案均为固定合成数据，不调用模型，不批准业务Gate。真实Host模型运行和业务核验需另行测试。
