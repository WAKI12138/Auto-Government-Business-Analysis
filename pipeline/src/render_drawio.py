#!/usr/bin/env python3
"""Render validated Stage 3 logic models into an uncompressed multi-page Draw.io file."""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def add(container, tag, **attrs):
    return ET.SubElement(container, tag, {key: str(value) for key, value in attrs.items()})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_dir")
    parser.add_argument("--draft", help="Approved Stage 3 artifact; defaults to case manifest pointer")
    parser.add_argument("--output")
    args = parser.parse_args()
    case_dir = Path(args.case_dir).resolve()
    manifest = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    draft_relative = args.draft or manifest.get("stage_3_approved_artifact")
    if not draft_relative:
        raise ValueError("Draw.io 只能从批准的 Stage 3 产物渲染，或显式指定草稿用于开发预览")
    draft_path = case_dir / draft_relative
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    from validate_stage3 import validate, sha256
    errors, _ = validate(case_dir, draft_path)
    if errors:
        raise ValueError('；'.join(errors))
    preview = bool(args.draft)
    first_round = False
    if not preview and manifest.get('stage_3_approval'):
        decision = json.loads((case_dir / manifest['stage_3_approval']).read_text(encoding='utf-8'))
        first_round = decision.get('approval_scope') == 'first-round'
    if not preview and not first_round:
        decision = json.loads((case_dir / manifest['stage_3_approval']).read_text(encoding='utf-8'))
        if (decision.get('decision') != 'approved'
                or decision.get('reviewed_draft_sha256') != sha256(draft_path)
                or manifest.get('stage_3_approved_sha256') != sha256(draft_path)
                or draft['stage_2_draft_sha256'] != manifest.get('stage_2_approved_sha256')
                or any(m.get('completeness') == 'partial' for m in draft['models'])):
            raise ValueError('正式图形需有效 Gate 3 批准且不能有缺证模型')
    elif not preview and first_round:
        decision = json.loads((case_dir / manifest['stage_3_approval']).read_text(encoding='utf-8'))
        from validate_stage3 import sha256
        if (decision.get('decision') != 'approved'
                or decision.get('reviewed_draft_sha256') != sha256(draft_path)
                or manifest.get('stage_3_approved_sha256') != sha256(draft_path)):
            raise ValueError('第一轮 Draw.io 需绑定有效的第一轮 Gate 3 批准')
    from swimlane_rendering import department_filename
    department = manifest.get('organization', {}).get('department_name', '')
    name = department_filename(department) if department else ('业务泳道图_待核验.drawio' if preview else '业务泳道图.drawio')
    if first_round and not preview:
        name = name[:-7] + '-第一轮.drawio'
    output = Path(args.output).resolve() if args.output else case_dir / 'deliverables' / name
    from swimlane_rendering import render_drawio_file
    render_drawio_file(draft, output, preview=(preview or first_round))
    print(json.dumps({'output': str(output), 'page_count': len(draft['models']), 'preview': preview, 'round': 'first' if first_round else 'final'}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
