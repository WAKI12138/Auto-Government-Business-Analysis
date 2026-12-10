#!/usr/bin/env python3
"""Validate swimlane logic before Draw.io rendering."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from workflow_evidence import model_evidence_errors
from flow_scenarios import page_key

SYSTEM_WORDS = ("系统", "平台", "数据库", "项目库")
TYPES = {"start", "activity", "decision", "result", "end", "placeholder"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()


def validate(case_dir, draft_path, stage2_relative=None):
    case_dir = Path(case_dir).resolve()
    draft = json.loads(Path(draft_path).read_text(encoding="utf-8"))
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    stage2_relative = stage2_relative or draft.get("stage_2_artifact_path") or manifest.get("stage_2_approved_artifact")
    if not stage2_relative:
        raise ValueError("无法确定 Stage 2 上游产物")
    stage2_path = case_dir / stage2_relative
    errors = []
    stage2 = json.loads(stage2_path.read_text(encoding='utf-8'))
    upstream = {a['item_id']: a for a in stage2['assessments']}
    if draft.get('case_id') != manifest.get('case_id'):
        errors.append('Stage 3 案件标识不匹配')
    if not draft.get('models'):
        errors.append('没有泳道模型')
    model_ids = [m['item_id'] for m in draft.get('models', [])]
    keys=[page_key(m) for m in draft.get('models',[])]
    if len(keys)!=len(set(keys)):errors.append('泳道事项及场景重复')
    expected = {a['item_id'] for a in stage2['assessments'] if 'workflow_evidence' in a and a['digital_status'] != '不纳入本次梳理范畴'}
    if not expected.issubset(set(model_ids)):
        errors.append('遗漏已批准的补证事项；无数字化不能跳过绘图')
    expected_pages={(a['item_id'],f['flow_id']) for a in stage2['assessments'] if a['item_id'] in expected for f in a['workflow_evidence'].get('flows',[])}
    expected_pages.update((a['item_id'],'') for a in stage2['assessments'] if a['item_id'] in expected and not a['workflow_evidence'].get('flows'))
    if expected_pages!={k for k in keys if k[0] in expected}:errors.append('场景页未完整对应批准的事项场景，不能漏页或增加场景')
    if draft.get("stage_2_draft_sha256") != sha256(stage2_path): errors.append("Stage 2 上游草稿哈希已失效")
    page_names = []
    for model in draft.get("models", []):
        partial = model.get('completeness') == 'partial'
        if model['item_id'] not in upstream:
            errors.append('泳道事项不存在于 Stage 2')
        elif upstream[model['item_id']].get('workflow_evidence') != model.get('parent_workflow_evidence',model.get('workflow_evidence')):
            errors.append('泳道证据未绑定批准的 Stage 2 节点及连线')
        errors.extend(model_evidence_errors(model))
        if partial and not model.get('workflow_evidence'):
            errors.append('仅结构化补证模型可标记缺证草稿')
        page_names.append(model.get("page_name"))
        lanes = model.get("lanes", [])
        lane_ids = {lane.get("lane_id") for lane in lanes}
        if not lane_ids or len(lane_ids) != len(lanes): errors.append('泳道为空或 ID 重复')
        for lane in lanes:
            if any(word in lane.get("name", "") for word in SYSTEM_WORDS): errors.append(f"{model['item_id']} 将系统画成泳道：{lane['name']}")
        nodes = model.get("nodes", [])
        node_ids = {node.get("node_id") for node in nodes}
        if len(node_ids) != len(nodes): errors.append('节点 ID 重复')
        if not partial:
            entrance_count=len(model.get('entry_scopes',[])) or 1
            if sum(node.get("type") == "start" for node in nodes) != entrance_count: errors.append(f"{model['item_id']} 开始节点须对应已注明范围的入口")
            if not any(node.get("type") == "end" for node in nodes): errors.append(f"{model['item_id']} 缺少结束节点")
            if not any(node.get("type") == "result" for node in nodes): errors.append(f"{model['item_id']} 缺少结果节点")
        for node in nodes:
            if node.get("lane_id") not in lane_ids: errors.append(f"{model['item_id']} 节点泳道无效：{node.get('node_id')}")
            if node.get("type") not in TYPES: errors.append(f"{model['item_id']} 节点类型无效")
            if len(node.get("label", "")) > 30: errors.append(f"{model['item_id']} 节点文字过长：{node.get('node_id')}")
        outgoing = {node_id: [] for node_id in node_ids}
        incoming = {node_id: [] for node_id in node_ids}
        for edge in model.get("edges", []):
            if edge.get("source") not in node_ids or edge.get("target") not in node_ids:
                errors.append(f"{model['item_id']} 边引用不存在节点：{edge.get('edge_id')}")
                continue
            outgoing[edge["source"]].append(edge)
            incoming[edge["target"]].append(edge)
        for node in nodes:
            if not partial and node['type'] == 'end':
                parents = incoming[node['node_id']]
                lookup = {n['node_id']: n for n in nodes}
                if len(parents) != 1 or lookup[parents[0]['source']]['type'] != 'result' or outgoing[node['node_id']]:
                    errors.append(f"{model['item_id']} 结束必须对应一个明确结果且没有出边")
            if node["type"] == "decision":
                labels = {edge.get("label") for edge in outgoing[node["node_id"]]}
                if len(outgoing[node["node_id"]]) < 2 or not ({"是", "否"} <= labels or {"通过", "不通过"} <= labels):
                    errors.append(f"{model['item_id']} 判断节点分支不完整：{node['node_id']}")
            if not partial and node["type"] != "start" and not incoming[node["node_id"]]: errors.append(f"{model['item_id']} 节点不可达：{node['node_id']}")
        # graph reachability
        starts = [n['node_id'] for n in nodes if n['type']=='start']
        seen, stack = set(), starts
        while stack:
            current = stack.pop()
            if current in seen: continue
            seen.add(current)
            stack.extend(edge["target"] for edge in outgoing.get(current, []))
        if not partial and seen != node_ids: errors.append(f"{model['item_id']} 存在无法从开始到达的节点")
    if len(page_names) != len(set(page_names)): errors.append("Draw.io 页签名重复")
    report = {"valid": not errors, "model_count": len(draft.get("models", [])), "page_count": len(page_names),
              "partial_models": sum(m.get('completeness') == 'partial' for m in draft.get('models', [])), "errors": errors}
    return errors, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_dir")
    parser.add_argument("--draft", default="stage-3/drafts/swimlane-models-v1.json")
    parser.add_argument("--stage2")
    args = parser.parse_args()
    case_dir = Path(args.case_dir).resolve()
    errors, report = validate(case_dir, case_dir / args.draft, args.stage2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
