#!/usr/bin/env python3
"""Re-layout one single-scenario reference page without claiming business evidence."""
from __future__ import annotations

import argparse
import base64
import copy
import csv
import hashlib
import html
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'pipeline/src'))
from business_diagram import VERSION, plan_page, geometry_issues
from swimlane_rendering import render_drawio_file, render_svg


def plain(value):
    value = html.unescape(re.sub('<[^>]*>', '', value or ''))
    return re.sub(r'\s+', '', value)


def parse_reference(source, page_number):
    source = Path(source).resolve()
    pages = ET.parse(source).getroot().findall('diagram')
    if not 1 <= page_number <= len(pages):
        raise ValueError('页码不存在')
    page = copy.deepcopy(pages[page_number-1])
    graph = page.find('mxGraphModel')
    if graph is None:
        decoded = urllib.parse.unquote(zlib.decompress(base64.b64decode(page.text or ''), -15).decode())
        graph = ET.fromstring(decoded)
        page.text = None
        page.append(graph)
    cells = list(graph.iter('mxCell'))
    bands = [c for c in cells if c.get('id', '').endswith('_band')]
    if len(bands) != 1:
        raise ValueError('此对照入口仅支持单一场景页；多个场景须分别建模，不混成一条流程')
    heads = [c for c in cells if '_head_' in c.get('id', '')]
    heads.sort(key=lambda c: float(c.find('mxGeometry').get('x', 0)))
    if not heads:
        raise ValueError('未找到参考图的泳道标题')
    lanes = [{'lane_id': f'L{i+1}', 'name': plain(c.get('value'))} for i, c in enumerate(heads)]
    selected = [c for c in cells if c.get('vertex') == '1' and
                any(s in c.get('style', '') for s in ('rounded=1', 'rhombus', 'ellipse'))]
    node_ids = {c.get('id') for c in selected}
    source_edges = [c for c in cells if c.get('edge') == '1']
    if any(c.get('source') not in node_ids or c.get('target') not in node_ids for c in source_edges):
        raise ValueError('参考连线有非业务端点，需先核对，不能静默丢弃')
    nodes = []
    for cell in selected:
        g = cell.find('mxGeometry')
        cx = float(g.get('x', 0))+float(g.get('width', 0))/2
        indices = [i for i, c in enumerate(heads) if float(c.find('mxGeometry').get('x', 0)) <= cx <
                   float(c.find('mxGeometry').get('x', 0))+float(c.find('mxGeometry').get('width', 0))]
        if len(indices) != 1:
            raise ValueError('参考节点泳道归属不唯一：'+cell.get('id'))
        kind = 'decision' if 'rhombus' in cell.get('style', '') else 'activity'
        if 'ellipse' in cell.get('style', ''):
            incoming = any(e.get('target') == cell.get('id') for e in source_edges)
            outgoing = any(e.get('source') == cell.get('id') for e in source_edges)
            if incoming == outgoing:
                raise ValueError('无法识别参考起止节点：'+cell.get('id'))
            kind = 'end' if incoming else 'start'
        label = plain(cell.get('value'))
        node = {'node_id': cell.get('id'), 'lane_id': lanes[indices[0]]['lane_id'], 'type': kind,
                'label': label, 'evidence_status': 'reference-only',
                'details': {'actor': lanes[indices[0]]['name'], 'action': label,
                            'source_page': page_number, 'source_cell_id': cell.get('id')}}
        if kind in ('start', 'end'):
            node['structural'] = True
        nodes.append(node)
    edges = [{'edge_id': c.get('id'), 'source': c.get('source'), 'target': c.get('target'),
              'label': plain(c.get('value')), 'evidence_status': 'reference-only',
              'details': {'source_cell_id': c.get('id'), 'source_page': page_number}}
             for c in source_edges]
    title = next((plain(c.get('value')) for c in cells if c.get('id') == 'title'), page.get('name'))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    model = {'item_id': 'REFERENCE-PAGE-'+str(page_number), 'item_text': title.removeprefix('业务事项：'),
             'page_name': '参考图复现-'+page.get('name', ''), 'scenario': plain(bands[0].get('value')),
             'lanes': lanes, 'nodes': nodes, 'edges': edges, 'status': 'reference-only',
             'completeness': 'reference-only', 'process_basis': 'reference', 'digital_status': '未核验',
             'system_notes': ['参考图复现，不推定实际系统使用情况'],
             'unresolved_questions': ['本轮未读取对应原始业务材料，不构成独立业务梳理或正式审核。'],
             'reference_source': {'path': str(source), 'sha256': digest, 'page': page_number,
                                  'page_name': page.get('name'), 'purpose': 'drawing-benchmark-only'}}
    return model, page


def build(source, page_number, output):
    model, reference_page = parse_reference(source, page_number)
    plan = plan_page(model)
    identity = hashlib.sha256((model['reference_source']['sha256']+str(page_number)+VERSION).encode()).hexdigest()[:12]
    destination = Path(output).resolve()/('竣工验收_参考图复现_'+identity)
    if destination.exists():
        raise ValueError('对照版本已存在，请使用新的输出根目录')
    destination.mkdir(parents=True)
    artifact = {'mode': 'reference-reproduction', 'status': 'reference-only', 'models': [model]}
    for name, value in [('参考图结构.json', artifact), ('自动排版.json', plan)]:
        (destination/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    render_drawio_file(artifact, destination/'竣工验收-自动生成.drawio')
    generated = {c.get('id'): c for c in ET.parse(destination/'竣工验收-自动生成.drawio').iter('mxCell')}
    # Check actual output, not just counts in the pre-render model.
    for node in model['nodes']:
        cell = generated[node['node_id']]
        if plain(cell.get('value')) != node['label']:
            raise ValueError('生成图业务动作发生变化：'+node['node_id'])
        x = float(cell.find('mxGeometry').get('x'))
        w = float(cell.find('mxGeometry').get('width'))
        lane = next(i for i, l in enumerate(model['lanes']) if l['lane_id'] == node['lane_id'])
        if not 20+lane*440 < x+w/2 < 20+(lane+1)*440:
            raise ValueError('生成图泳道归属发生变化：'+node['node_id'])
    for edge in model['edges']:
        cell = generated[edge['edge_id']]
        label = generated.get('label-'+edge['edge_id'])
        if (cell.get('source'), cell.get('target')) != (edge['source'], edge['target']) or (plain(label.get('value')) if label is not None else '') != edge['label']:
            raise ValueError('生成图连线或标签发生变化：'+edge['edge_id'])
    if sum(c.get('edge') == '1' for c in generated.values()) != len(model['edges']):
        raise ValueError('生成图连线数量发生变化')
    (destination/'竣工验收-辅助预览.svg').write_text(render_svg(model), encoding='utf-8')
    original = ET.Element('mxfile')
    original.append(reference_page)
    ET.ElementTree(original).write(destination/'竣工验收-参考原页.drawio', encoding='utf-8', xml_declaration=True)
    with (destination/'节点对照.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['参考节点ID', '主体', '类型', '业务动作', '用途'])
        for n in model['nodes']:
            writer.writerow([n['node_id'], n['details']['actor'], n['type'], n['label'], '仅绘图对照'])
    report = {'mode': 'reference-reproduction', 'renderer_version': VERSION, 'source': model['reference_source'],
              'lanes': len(model['lanes']), 'business_nodes': sum(n['type'] not in ('start', 'end') for n in model['nodes']),
              'decisions': sum(n['type'] == 'decision' for n in model['nodes']), 'edges': len(model['edges']),
              'reference_coordinates_reused': False, 'content_preservation': 'passed',
              'geometry_issues': geometry_issues(plan),
              'business_verification': 'not-run', 'visual_review': 'pending'}
    (destination/'对照记录.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (destination/'说明.md').write_text('# 竣工验收绘图对照\n\n本版从参考图读取主体、动作和连线，重新计算位置与路径，不复用节点坐标。仅验证绘图能力，不作为从原始材料独立梳理或已批准成果。\n\n主图使用业务动作，详细输入输出保留在正式流程的工作记录中。参考图本身不补足法规、职责或实际办件证据。\n\n生成后需用现有 draw.io 实际导出并检查；SVG 是辅助预览。\n', encoding='utf-8')
    return {'output': str(destination), **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--page', type=int, required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.page, args.output), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
