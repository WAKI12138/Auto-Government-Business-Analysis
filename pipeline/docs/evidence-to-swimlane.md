# 内网证据补充接入“两清一图”

> 当前主线见 [原框架与主成果口径](../skills/governance-pipeline/references/original-workflow-contract.md)：正式梳理默认 Gate 0—3，主成果为原版四列 Excel、九列 Excel、处室 Draw.io。两轮补证嵌入 Stage 2；本文研究包/三表/工作簿命令仅用于明确选择的预研或辅助材料，不能替换原版主交付。

第一轮已有依据的流程和第二轮补证流程均使用本接口，先按[两轮梳理](two-round-workflow.md)合并为全量提案。无数字化不是筛图条件；缺少结构化节点不能调用旧养护模板猜测新业务。

需要统一整理输入、事项、图形和依据时，可在提案完成后导出[材料与成果导航工作包](research-delivery-package.md)。工作包始终标记待核验，正式审核路径保持不变。

核验报告是审核视图。正式传递的数据是 Stage 2 中的 `workflow_evidence`，泳道 skill 直接读取其节点、主体、输入输出、条件和引用，避免把报告重新当作无出处的流程文本。

```text
已导出内网文件／官方资料 + 既有事项
  → workflow-evidence-research：检索、Agent核读、proposal
  → validate / report：引用校验、流程核验与取件
  → export-stage2：包含 workflow_evidence 的新候选
  → Gate 2 人工审核、冻结
  → 现有 Stage 2 Excel 导出（清单）
  → swimlane-generation：业务主体、节点与交接模型
  → Gate 3 人工审核、冻结
  → Draw.io（可编辑泳道图）
```

资料缺失时，先明确缺口、输出图形核验草稿；补件后更新提案与版本。不批准、不伪造真实办理链。补证、清单和图形保持同一个事项 ID 及上下游哈希。

## 先看当前工作簿的图形草稿

在 PyCharm 项目终端运行，替换运行目录和输出位置：

```powershell
python pipeline/src/research_to_swimlane.py --run "D:/研究/runs/<运行ID>" --proposal "D:/研究/runs/<运行ID>/proposal.json" --output "D:/交付/泳道图输出"
```

生成目录包含 `swimlane-models.json`、`处室名称.drawio`（混合处室预研使用通用名）及逐行工作记录、`泳道图核验预览.html` 和每页 SVG。HTML 可直接用浏览器打开，Draw.io 可在 diagrams.net / draw.io 桌面版打开编辑。JSON 中保留长动作、原文、定位和系统备注，图内标签为简写。

该入口使用与正式 Stage 3 相同的结构转换和 Draw.io 渲染。工作簿预研不会创建虚假的 Stage 1/2/3 批准。当前官方试点仅能生成带缺口的制度图，不能声称已证实处室实际协同。只有代码和合成测试不需要真实内网访问；在真实内网材料上的语义质量须另行验收。

## 正式案件的接法

1. 沿用仓库已有的 Gate 0/1 流程，取得批准的事项。
2. `evidence_research.py prepare --case ...` 读取批准事项并分析文件。Agent 写完提案后执行 validate、report。
3. 导出 Stage 2 新候选。已有数字化底稿时使用合并参数，保留系统、模块与人工确认，不把它们重置：

```powershell
python pipeline/src/evidence_research.py export-stage2 --run "D:/研究/runs/<运行ID>" --proposal "D:/研究/proposal.json" --base-stage2 "stage-2/drafts/已有候选.json"
```

没有数字化底稿时省略 `--base-stage2`，新候选数字化标待确认。此字段与流程是否可画图是两件事。

4. 使用现有 `render_stage2_review.py --draft <新候选相对路径>` 审核，报告会显示结构化节点与交接引用；重新展示修订稿后，只有用户当前明确回复“批准 Gate 2”才能使用 `review_stage2.py decide --confirmation-text "用户原话"`/freeze。既有 Stage 2 Excel 导出消费同一批准版本。
5. 生成 Stage 3：

```powershell
python pipeline/src/build_stage3_baseline.py "D:/案件/demo"
python pipeline/src/validate_stage3.py "D:/案件/demo" --draft "stage-3/drafts/<上条返回的模型文件名>"
python pipeline/src/render_stage3_review.py "D:/案件/demo" --draft "stage-3/drafts/<模型文件名>"
```

模型文件按内容生成版本名，必须使用命令返回路径，不默认选旧的 `swimlane-models-v1.json`。构造证据泳道不再用示例处室、不按“有数字化”过滤。

6. 有需要可显式预览：`render_drawio.py <case> --draft <模型相对路径>`。默认文件名含“待核验”。人工核验完整模型并明确回复“批准 Gate 3”后，按现有 `review_stage3.py decide --confirmation-text "用户原话"`/freeze 冻结，执行 `render_drawio.py <case>` 输出正式图形。批准版本及上游哈希不匹配会拒绝渲染。

## 结构与证据规则

- 业务节点默认 activity；判断由 Agent 在补证提案节点中明确 `node_type: decision`，两条边明确 `branch_label: 是/否` 或 `通过/不通过`，同时提供真实条件和引文。退回边指向实际重办节点。并行网关暂不自动补全。
- 同一主体不同“待核”注释合并为一个通用主体泳道，完整待核文本保留在节点详情；不把不同未知职责误画成多个已确定处室。
- 未证明相互关系的节点保持独立。主体、输入、输出或分支不明时标 partial，不能通过 Gate 3 当作完整流程。
- complete 仅指当前场景可建模结构完整，不等于事项全部覆盖，也不等于业务已经被人工批准。开始/结束为范围标记，结果显示来自末节点已有输出，不创造“审批通过”等行为。事项整体覆盖状态、已读章节和未覆盖章节必须随 `workflow_evidence.coverage` 交付。
- 判断、回退及循环都必须有证据，且每个节点应能到达结果。暂未支持自动建模多入口、多结果或并行场景，先拆成清晰场景并补证。
- 官方制度与内网实际办理仍分 regulatory/observed/mixed。系统只是节点备注，不是泳道。
- 修改业务主体、动作、条件时回到补证提案，重新 export-stage2 并审核；不得仅修改模型绕过依据。Draw.io 人工排版是展示副本，不反向成为结构事实源。

## 验证范围

测试覆盖合成内网同一办件→Stage 2→Gate 2→Stage 3→Gate 3→Draw.io、线下事项不被过滤、数字化底稿合并、未证实节点不串联、撤销批准、旧版本失效、伪造结构连线拒绝和预研不改变批准状态。没有自动调用云模型的代码，Agent 的语义分析仍由当前 Host 完成。
