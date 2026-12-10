#!/usr/bin/env python3
"""Build conservative reviewable swimlane logic drafts from Stage 2 baseline text."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from system_modules import module_label
from workflow_evidence import build_models

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_dir")
    parser.add_argument("--stage2", help="Approved Stage 2 artifact; defaults to case manifest pointer")
    args = parser.parse_args()
    case_dir = Path(args.case_dir).resolve()
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    if manifest.get("stage") != "gate-2" or manifest.get("status") != "approved":
        raise ValueError("只有 Gate 2 已批准案件可以生成 Stage 3 草稿")
    stage2_relative = args.stage2 or manifest.get("stage_2_approved_artifact")
    if not stage2_relative:
        raise ValueError("case.json 缺少 stage_2_approved_artifact")
    stage2_path = case_dir / stage2_relative
    stage2 = json.loads(stage2_path.read_text(encoding="utf-8"))
    approval = json.loads((case_dir / manifest['stage_2_approval']).read_text(encoding='utf-8'))
    if (stage2_relative != manifest['stage_2_approved_artifact']
            or sha256(stage2_path) != manifest.get('stage_2_approved_sha256')
            or approval.get('decision') != 'approved'
            or approval.get('reviewed_draft_sha256') != sha256(stage2_path)):
        raise ValueError('Stage 2 批准记录与产物不匹配')
    from validate_stage2 import validate
    errors, _ = validate(case_dir, stage2_path)
    if errors:
        raise ValueError('；'.join(errors))
    approved = json.loads((case_dir / manifest["stage_1_approved_artifact"]).read_text(encoding="utf-8"))
    item_map = {i["item_id"]: i for i in approved["items"]}
    missing=[a['item_id'] for a in stage2['assessments'] if a['digital_status']!='不纳入本次梳理范畴' and 'workflow_evidence' not in a]
    if missing:
        raise ValueError('以下事项缺少统一流程结构，请在第一轮建模或第二轮补证后接回Stage 2，不能按数字化状态跳过或猜图：'+','.join(missing))
    models = []
    row = 2
    for assessment in stage2["assessments"]:
        if 'workflow_evidence' in assessment and assessment['digital_status'] != '不纳入本次梳理范畴':
            assessment = {**assessment, 'system_notes': [module_label(s) for s in assessment['systems']]}
            models.extend(build_models(item_map[assessment['item_id']], assessment, row))
            row += 1
            continue
        row += 1
    result = {
        "schema_version": "0.1.0", "case_id": manifest["case_id"],
        "stage_2_draft_sha256": sha256(stage2_path),
        "stage_2_artifact_path": stage2_relative.replace("\\", "/"),
        "generation_mode": "evidence-graph",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "models": models
    }
    if any('workflow_evidence' in m for m in models):
        from research_sources import object_hash
        output_name = 'swimlane-models-evidence-' + object_hash({'upstream': result['stage_2_draft_sha256'], 'models': models})[:20] + '.json'
    else:
        output_name = 'swimlane-models-v1.json'
    output = case_dir / "stage-3" / "drafts" / output_name
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        existing = json.loads(output.read_text(encoding='utf-8'))
        if {k: v for k, v in existing.items() if k != 'generated_at'} != {k: v for k, v in result.items() if k != 'generated_at'}:
            raise ValueError('同名模型已有人工修改，未覆盖；请保留该版本并核对补证结构')
    else:
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "model_count": len(models)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
