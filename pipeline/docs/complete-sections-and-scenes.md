# 完整章节、多场景与统一成果

本接口服务于总控、流程补证和泳道 Skill。由 Agent 执行，业务人员无需编写 JSON。保留原事项ID、数字化原口径、Gate 规则和全部未受影响事项。

## 先读完整材料

`prepare` 的关键词排名是入口，不是材料范围。DOCX 保留真实标题层级、正文段落和表行；短句不会自动覆盖章节标题。每次运行生成 `section-catalog.json`。没有可识别标题的 HTML/PDF/XLSX 仍可按 `bundle.json.payload.chunks` 中的提取顺序选明确起止定位。

Agent 查看相关章节全文、附件及适用范围后，编写章节召回文件：

```json
[{"item_id":"原事项ID","document_id":"DOC-…","start_locator":"body-paragraph:23","end_locator":"body-paragraph:57","reason":"完整覆盖受理、评审、决定及交付；相邻其他业务不纳入"}]
```

沿用全部输入重新 `evidence_research.py prepare … --sections <章节召回文件>`。明确范围内全部原文进入候选，不受 top 或单文档排名上限影响。`section-coverage.json` 记录文档哈希、起止、全部块ID和召回数量。`retrieved-not-reviewed` 只证明已召回，不证明模型读懂、效力核实或业务采用。新运行产生新哈希，需对照候选及差异重新校验提案，禁止仅改旧 run_sha256。

逐段记录映射的节点/交接或未采用理由（背景、其他场景、冲突、适用范围未明），输出到工作过程。先解决已提供材料的遗漏，再请求补件。若正文无法读取，记录需转换/OCR，不把失败当作无依据。

## 一个事项的多个场景

提案仍按原表顺序每事项一个 assessment；其全部节点ID在事项内唯一。可添加：

```json
{"flows":[
  {"flow_id":"initial","title":"首次申请","scenario":"本部门权限内首次申请，至决定交付","node_ids":["A1","A2"],"process_narrative":"该场景的流程说明。"},
  {"flow_id":"renewal","title":"延续办理","scenario":"本部门权限内延续申请","node_ids":["B1","B2"],"process_narrative":"延续流程说明。"}
]}
```

场景必须恰好覆盖全部节点一次，不跨场景连线。共用动作在各适用场景单独列出，保留各自引用；无依据的场景可保留空节点、标 partial，不从别场景借用事实。不同真实办件只能放在各自场景中，不拼接成同一办件链。

`compose_scenarios.py --run <运行> --base <完整提案> --manifest <修改清单> --output <新完整提案>` 用于把分支增补回全量提案。清单包含 `run_sha256`、`base_proposal_sha256` 和 changes，每项字段为：item_id、flow_id、mode（add/replace）、reason、title、scenario、process_narrative、nodes、edges，可选 entry_scopes、unresolved_questions。节点按 flow_id 加前缀，避免不同场景的 N1 冲突。首次给已有单场景加页时须用 `retain_base_as:{flow_id,title,scenario}` 明确保留原场景。replace 只替换指定场景；其他场景及事项不变。

该命令只接收同一当前运行的原文引用，不能搬运旧快照；不能关闭旧问题或批准业务。二轮合并稿不可直接修改：先在待更新事项上完成场景建模，再走原 `workflow_rounds template/merge`；若完整稿已有 round_context，任何修改仍须通过该链校验。

## 按监管范围并列，不制造层层审批

市、省分别评价各自项目后汇总，可用 `entry_scopes` 标明各个真实根节点：每项含 node_id、scope、evidence_kind、claim_basis、evidence_refs。范围本身须有引用。根节点集合必须恰好对应声明，且所有入口确实汇入共同办理链；否则保持 partial 或拆成不同场景。图中显示入口范围，并分别标开始，不强加一个虚构统一通知。

有依据的按范围分发可在活动节点设 `branch_mode:"by-scope"`，每条出边写不同的 `scope_label`（1–20字）、condition 及引用。表示按范围办理，不表示所有分支必然同时发生。真正的是/否判断仍使用 decision 与 branch_label。此版本不声称支持任意并行网关或自动推断并行语义。

## 同源输出与验收

正式 Stage 3 和研究预览均自动按 flows 展开页签。页保留完整父事项证据及场景子图，校验缺页、重复页、节点/交接丢失与篡改。研究三表及场景附件按“事项ID＋图号/场景”关联；原版四列表与九列表仍按批准事项保留原结构。事项总数不能按页数计算。导航、依据索引和工作记录同步出图；重复的事项级补件问题只列一次。

正式任务按 Gate 1/2 分别导出原版四列/九列 Excel，Gate 3 批准后统一导出处室多页 Draw.io。仅独立预研或研究附件用 `export_research_package.py` 打包，不以三表研究包替换正式主交付。用实际 draw.io 导出并逐页目视检查。结构完整只表示该声明场景能建模，不等于实际业务已核验或完整覆盖该事项所有变体。

## 独立 Harness 测试

按完整处室范围盘点，覆盖有材料、无材料和协同事项，保留真实问题与答复。记录实际加载的 Skills、输入指纹、运行快照、输出和人工修改。Codex 实现、程序回归测试、参考图复现、Harness 自主分析分别记录。测试前不将旧流程图或已填写提案作为答案；现有底表流程只作原表对照，不当作独立证据。真实独立运行尚未完成时，AI佐证不得写“全自动完成”“达到人工标准”或效率提升百分比。
