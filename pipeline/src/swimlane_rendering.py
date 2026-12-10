"""Shared Draw.io and offline HTML preview renderer for the swimlane skill."""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from business_diagram import VERSION as RENDERER_VERSION


def department_filename(department):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', department or '').strip('. ')
    return (name or '业务泳道图_待核验') + '.drawio'


def work_record(model):
    graph = model.get('workflow_evidence', {})
    refs = list(dict.fromkeys(c['title']+' · '+c['locator'] for c in graph.get('evidence_catalog', {}).values()))
    lines = [model['page_name'], '主体：'+'、'.join(l['name'] for l in model['lanes']),
                      '场景范围：'+model.get('scenario', '见流程说明'),
                      '流程：'+graph.get('process_narrative', '见节点与连线；待业务核验'),
                      '数字化原口径：'+model.get('digital_status', '见原表与核验记录'),
                      '系统核对：'+'；'.join(model['system_notes'] or ['缺少系统核验资料，不能据此断言无系统']),
                      '依据或需核实处：'+'；'.join(refs+list(dict.fromkeys(model['unresolved_questions'])))]
    for node in model['nodes']:
        if node.get('structural'):
            continue
        d = node.get('details', {})
        lines += ['', '节点 '+node['node_id']+'：'+d.get('action', node['label']),
                  '主体：'+d.get('actor', ''), '输入：'+d.get('inputs', ''),
                  '输出：'+d.get('outputs', ''), '证据性质：'+node.get('evidence_status', '待确认')]
        for ref in d.get('evidence_refs', []):
            c = graph.get('evidence_catalog', {}).get(ref['candidate_id'], {})
            lines += ['引文：'+ref['quote'], '定位：'+c.get('title', '')+' · '+c.get('locator', '')]
    for edge in model['edges']:
        if edge.get('structural'):
            continue
        d = edge.get('details', {})
        lines += ['', '交接 '+edge['source']+' → '+edge['target']+'：'+d.get('condition', edge['label']),
                  '证据性质：'+edge.get('evidence_status', '待确认')]
        if d.get('inference_note'):
            lines.append('推断说明：'+d['inference_note'])
        for ref in d.get('evidence_refs', []):
            c = graph.get('evidence_catalog', {}).get(ref['candidate_id'], {})
            lines += ['引文：'+ref['quote'], '定位：'+c.get('title', '')+' · '+c.get('locator', '')]
    return '\n'.join(lines)


def render_drawio_file(artifact, output, preview=True):
    from business_diagram import drawio_page
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    mxfile = ET.Element('mxfile', {'host': 'app.diagrams.net', 'version': '24.7.17'})
    for index, model in enumerate(artifact['models'], 1):
        drawio_page(mxfile, model, index, preview)
    ET.indent(mxfile, space='  ')
    ET.ElementTree(mxfile).write(output, encoding='utf-8', xml_declaration=True)
    output.with_name(output.stem+'-逐行工作记录.md').write_text('\n\n'.join(work_record(m) for m in artifact['models'])+'\n', encoding='utf-8')
    return output


def render_svg(model, preview=True):
    from business_diagram import svg_page
    return svg_page(model, preview)


def render_preview(artifact, directory, home=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    back = '<a href="'+html.escape(home, quote=True)+'">← 返回成果导航</a>' if home else ''
    sections = [back, '<h1>业务流程与材料依据</h1><p>待审核草稿。先查看流程；展开下方记录可核对输入输出、引文及待确认事项。未连接节点不代表先后关系。</p>',
                '<nav>'+''.join('<a href="#item-'+str(i)+'">'+html.escape(m.get('page_title',m['item_text']))+'</a> ' for i,m in enumerate(artifact['models'],1))+'</nav>']
    for index, model in enumerate(artifact['models'], 1):
        svg = render_svg(model)
        (directory / f'流程预览-{index}.svg').write_text(svg, encoding='utf-8')
        sections += ['<h2 id="item-'+str(index)+'">'+html.escape(model.get('page_title',model['item_text']))+'</h2>', '<div class="diagram">'+svg+'</div>',
                     '<details><summary>展开节点、交接与原文依据</summary><h3>节点与内网／官方证据</h3>']
        catalog = model.get('workflow_evidence', {}).get('evidence_catalog', {})
        for node in model['nodes']:
            if node.get('structural'):
                continue
            d = node.get('details', {})
            sections += ['<p><b>'+html.escape(d.get('actor', '')+'：'+d.get('action', node['label']))+'</b></p>',
                         '<p>'+html.escape('输入：'+d.get('inputs', '')+'；输出：'+d.get('outputs', ''))+'</p>']
            for ref in d.get('evidence_refs', []):
                c = catalog[ref['candidate_id']]
                sections += ['<blockquote>'+html.escape(ref['quote'])+'</blockquote>', '<p class="source">'+html.escape(c['title']+' · '+c['locator']+' · '+c['source_kind']+' · '+c['validity'])+'</p>']
        sections += ['<h3>连线依据</h3>']
        for edge in model['edges']:
            if edge.get('structural'):
                continue
            d = edge.get('details', {})
            sections += ['<p>'+html.escape(edge['source']+' → '+edge['target']+'：'+d.get('condition', edge['label']))+'</p>']
            if d.get('inference_note'):
                sections += ['<p>'+html.escape('整理说明：'+d['inference_note'])+'</p>']
            for ref in d.get('evidence_refs', []):
                c = catalog[ref['candidate_id']]
                sections += ['<blockquote>'+html.escape(ref['quote'])+'</blockquote>', '<p class="source">'+html.escape(c['title']+' · '+c['locator'])+'</p>']
        sections += ['</details><details><summary>展开系统核对与待确认事项</summary>', '<ul>']
        sections += ['<li>'+html.escape(q)+'</li>' for q in dict.fromkeys(model['system_notes']+model['unresolved_questions'])]
        sections += ['</ul></details>']
    output = directory/'泳道图核验预览.html'
    output.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>泳道图核验预览</title><style>body{max-width:1100px;margin:32px auto;padding:0 24px;font:16px/1.8 system-ui;color:#20252b}.diagram{overflow:auto;border:1px solid #ddd}svg{display:block;width:100%}h2{margin-top:40px}blockquote{border-left:3px solid #bbb;padding-left:20px}.source{font-size:13px;color:#555}p,li{overflow-wrap:anywhere}summary{cursor:pointer;font-weight:600}details{margin:20px 0;padding:16px;border:1px solid #ddd}nav{display:flex;gap:24px;flex-wrap:wrap}</style><body>'+''.join(sections)+'</body></html>', encoding='utf-8')
    return output
