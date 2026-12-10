#!/usr/bin/env python3
"""Preview research with the shared swimlane renderer; never create approvals."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from evidence_research import load_bundle, read_json, validate_proposal, assert_current_sources, write_json
from research_sources import object_hash
from workflow_evidence import pack_workflow, build_models, model_evidence_errors
from swimlane_rendering import render_drawio_file, render_preview, department_filename, RENDERER_VERSION


def make_artifact(bundle, proposal):
    """Build the same validated draft for a diagram preview or a delivery pack."""
    errors = validate_proposal(bundle, proposal)
    if errors:
        raise ValueError('；'.join(errors))
    assert_current_sources(bundle['payload'])
    items = {i['item_id']: i for i in bundle['payload']['items']}
    models = []
    for a in proposal['assessments']:
        item = items[a['item_id']]
        original = item['original']
        assessment = {'item_id': a['item_id'], 'workflow_evidence': pack_workflow(bundle, a),
                      'process_narrative': a['proposed_process'],
                      'digital_status': original.get('digital_status', '待确认'),
                      'system_notes': ['原表系统记录（本次未独立确认）：'+(original.get('systems') or '未填写'),
                                       original.get('system_notes') or '系统办理环节待核'],
                      'unresolved_questions': a['unresolved_questions']}
        for model in build_models(item, assessment, item.get('row', len(models)+2)):
            if model_evidence_errors(model):raise ValueError('泳道模型与补证结构不一致')
            models.append(model)
    departments = {i['department'] for i in items.values()}
    return {'schema_version': '0.1.0', 'mode': 'research-preview', 'status': 'draft',
                'department': next(iter(departments)) if len(departments) == 1 else '',
                'run_sha256': bundle['run_sha256'], 'proposal_sha256': object_hash(proposal),
                'generation_mode': 'evidence-graph-to-swimlane', 'models': models}


def generate(run, proposal_path, output=None):
    run = Path(run).resolve()
    bundle = load_bundle(run)
    proposal = read_json(proposal_path)
    artifact = make_artifact(bundle, proposal)
    models = artifact['models']
    # Content-addressed preview: edits to a proposal never overwrite an older diagram.
    directory = (Path(output).resolve() if output else run/'swimlane-previews') / object_hash({'artifact': artifact, 'renderer_version': RENDERER_VERSION})[:20]
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory/'swimlane-models.json', artifact)
    drawio = render_drawio_file(artifact, directory/department_filename(artifact['department']), preview=True)
    preview = render_preview(artifact, directory)
    return {'output_dir': str(directory), 'html': str(preview), 'drawio': str(drawio),
            'models': len(models), 'partial_models': sum(m['completeness'] == 'partial' for m in models),
            'status': 'draft', 'note': '与正式 Stage 3 共用结构转换及渲染；未创建案件批准，不能冒充最终交付。'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', required=True)
    p.add_argument('--proposal', required=True)
    p.add_argument('--output', help='Preview output root; defaults to the research run')
    a = p.parse_args()
    print(json.dumps(generate(a.run, a.proposal, a.output), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    import sys
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
