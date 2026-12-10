#!/usr/bin/env python3
"""Render an explicit Stage 2 snapshot before supplementation, without approving Gates."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from validate_stage2 import validate, sha256
from workflow_evidence import build_models, model_evidence_errors
from swimlane_rendering import render_drawio_file, department_filename, RENDERER_VERSION
from system_modules import module_label


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def missing_model(item, assessment, row):
    """A visibly non-business gap, never a fabricated application/approval chain."""
    return {
        'item_id': item['item_id'], 'item_text': item['item_text'],
        'page_name': f"行{row}-{item['item_text'][:18]}",
        'lanes': [{'lane_id': 'L1', 'name': '责任主体待确认'}],
        'nodes': [{'node_id': 'PREVIEW_GAP', 'lane_id': 'L1', 'type': 'placeholder',
                   'label': '办理流程待补充\n此框是缺口说明', 'evidence_status': 'unresolved',
                   'preview_annotation': True}], 'edges': [],
        'completeness': 'partial', 'status': 'draft',
        'digital_status': assessment['digital_status'],
        'system_notes': [module_label(s) for s in assessment['systems']],
        'unresolved_questions': list(dict.fromkeys(assessment['unresolved_questions'] +
            ['尚无结构化流程；当前系统线索不直接等于本事项办理链。'])),
        'process_basis': 'unknown', 'preview_kind': 'evidence-gap',
    }


def generate(case_dir, stage2_path, output, round_name='first'):
    case_dir, output = Path(case_dir).resolve(), Path(output).resolve()
    source = (case_dir / stage2_path).resolve()
    if round_name not in ('first', 'second'):
        raise ValueError('round 必须为 first 或 second')
    if not source.is_relative_to(case_dir):
        raise ValueError('Stage 2 文件必须属于本案件')
    if output.exists():
        raise ValueError('预览目录已存在；请另存新版本，不能覆盖第一轮快照')
    if output.is_relative_to(case_dir) and not output.is_relative_to(case_dir/'stage-2/previews'):
        raise ValueError('案件内预览只允许写入 stage-2/previews；不能写入批准或审核目录')
    manifest = read(case_dir/'case.json')
    stage1_path = (case_dir/manifest['stage_1_approved_artifact']).resolve()
    decision_path = (case_dir/manifest['stage_1_approval']).resolve()
    if not all(p.is_relative_to(case_dir) for p in (stage1_path, decision_path)):
        raise ValueError('Stage 1 路径超出案件')
    stage1_bytes, stage2_bytes = stage1_path.read_bytes(), source.read_bytes()
    upstream_hash = hashlib.sha256(stage1_bytes).hexdigest()
    draft_hash = hashlib.sha256(stage2_bytes).hexdigest()
    decision = read(decision_path)
    if (decision.get('decision') != 'approved'
            or decision.get('reviewed_draft_sha256') != upstream_hash
            or manifest.get('stage_1_approved_sha256') != upstream_hash):
        raise ValueError('Stage 1 批准失效，不能基于未确认事项生成阶段预览')
    errors, _ = validate(case_dir, source)
    if errors:
        raise ValueError('；'.join(errors))
    stage1, stage2 = json.loads(stage1_bytes), json.loads(stage2_bytes)
    if round_name == 'first' and stage2.get('round_context', {}).get('round', 1) > 1:
        raise ValueError('第二轮合并稿不能标为第一轮')
    label = '第一轮' if round_name == 'first' else '第二轮'
    item_map = {i['item_id']: i for i in stage1['items']}
    models, coverage = [], []
    for row, assessment in enumerate(stage2['assessments'], 2):
        item = item_map[assessment['item_id']]
        if 'workflow_evidence' in assessment:
            current = build_models(item, {**assessment,
                'system_notes': [module_label(s) for s in assessment['systems']]}, row)
            for model in current:
                if model_evidence_errors(model):
                    raise ValueError('流程证据映射失效：'+assessment['item_id'])
                # An empty evidenced graph must still leave a visible item page.
                if not model['nodes']:
                    model['nodes'] = copy.deepcopy(missing_model(item, assessment, row)['nodes'])
                    model['preview_kind'] = 'evidence-gap'
        else:
            current = [missing_model(item, assessment, row)]
        for model in current:
            model['round_preview'] = label
            model.setdefault('preview_kind', 'partial-flow' if model['completeness']=='partial' else 'flow')
            models.append(model)
        coverage.append({'item_id': assessment['item_id'], 'digital_status': assessment['digital_status'],
                         'pages': [m['page_name'] for m in current],
                         'kinds': [m['preview_kind'] for m in current]})
    if not models:
        raise ValueError('本轮没有纳入事项，不生成空图')
    historical = manifest.get('stage') in ('stage-3', 'gate-3')
    artifact = {'schema_version': '0.1.0', 'mode': 'stage2-round-preview', 'status': 'draft',
                'case_id': manifest['case_id'], 'round': round_name,
                'source_stage2_sha256': draft_hash, 'source_stage1_sha256': upstream_hash,
                'generated_at': datetime.now(timezone.utc).isoformat(),
                'historical_replay': historical, 'renderer_version': RENDERER_VERSION,
                'models': models, 'coverage': coverage}
    name = Path(department_filename(manifest.get('organization', {}).get('department_name', ''))).stem
    filename = name+'-'+label+'泳道草图.drawio'
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.round-preview-', dir=output.parent) as temp:
        staged = Path(temp)/'output';staged.mkdir()
        (staged/'stage1-snapshot.json').write_bytes(stage1_bytes)
        (staged/'stage2-snapshot.json').write_bytes(stage2_bytes)
        (staged/'swimlane-preview.json').write_text(json.dumps(artifact, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        render_drawio_file(artifact, staged/filename, preview=True)
        notes = [f'# {label}泳道草图', '', '状态：供查看与补充材料使用，未批准；不推进或修改任何 Gate。',
                 '没有连线表示交接顺序尚无依据；缺口框不是业务步骤。系统名称不作为泳道。',
                 '历史重放：依据显式指定的旧快照在当前重新生成，不冒充当时已有图。' if historical else '本轮分析快照已保存，第二轮另存，不覆盖。', '',
                 '图形须在 draw.io 中查看或实际导出 PNG；生成 XML 不代表已目视验收。', '']
        for assessment in stage2['assessments']:
            notes += ['## '+assessment['item_id']+' '+item_map[assessment['item_id']]['item_text'],
                      '', '数字化：'+assessment['digital_status'], '', assessment['process_narrative'], '',
                      '待确认：', *['- '+q for q in assessment['unresolved_questions']], '', '本轮材料引用：']
            for ref in assessment['evidence_refs']:
                notes += ['- '+ref['evidence_id']+'｜'+ref.get('filename', ref['document_id'])+'｜'+ref['locator']+'：'+ref['quote']]
            notes.append('')
        (staged/'阅读说明.md').write_text('\n'.join(notes)+'\n',encoding='utf-8')
        if sha256(source)!=draft_hash or sha256(stage1_path)!=upstream_hash:
            raise ValueError('生成期间上游文件改变，未发布预览')
        staged.rename(output)
    return {'output': str(output), 'drawio': str(output/filename), 'page_count': len(models),
            'gap_pages': sum(m['preview_kind']=='evidence-gap' for m in models),
            'status': 'draft', 'historical_replay': historical, 'gate_changed': False,
            'note': '先展示本轮图形与缺口，再接收补充材料；最终图仍按 Gate 2/3 正式审核。'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('case_dir')
    p.add_argument('--stage2', required=True, help='显式指定本轮 Stage 2 JSON，相对案件目录')
    p.add_argument('--round', choices=['first', 'second'], default='first')
    p.add_argument('--output', required=True, help='尚不存在的新预览目录')
    a = p.parse_args()
    print(json.dumps(generate(a.case_dir, a.stage2, a.output, a.round),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
