#!/usr/bin/env python3
"""Package an existing AI proposal into a portable, navigable review draft.

No model calls, network access, inferred document relationships or approvals.
The input bundle/proposal remain the source of facts. CSV views open in Excel.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from evidence_research import load_bundle, read_json, write_json, assert_current_sources
from research_sources import file_hash, object_hash
from research_to_swimlane import make_artifact
from swimlane_rendering import render_drawio_file, render_preview, department_filename, RENDERER_VERSION

VERSION = '1.9'
BASIS = {'regulatory': '制度依据', 'observed': '实际办理记录', 'mixed': '制度与办理记录并存', 'unknown': '依据待确认'}
KINDS = {'direct': '直接引文', 'inferred': '分析整理', 'unresolved': '待确认'}
STYLE = '''
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#243347;font:15px/1.8 "Microsoft YaHei",system-ui,sans-serif}
main{max-width:1260px;margin:32px auto;padding:0 28px 48px}h1{font-size:30px;line-height:1.4;margin:12px 0}h2{font-size:21px;margin-top:30px}h3{font-size:17px}
a{color:#125f8c;text-decoration:none}a:hover{text-decoration:underline}p,td,li{overflow-wrap:anywhere}p{white-space:pre-wrap}
.eyebrow,.muted{color:#64748b}.eyebrow{letter-spacing:2px;font-size:12px}.notice{border-left:4px solid #c18c27;background:#fff7e6;padding:14px 18px;margin:20px 0}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}.card,section{background:white;border:1px solid #dce3eb;border-radius:10px;padding:18px 22px;margin:16px 0}
.card strong{display:block;font-size:29px;color:#174766}.card span{font-size:13px;color:#526276}.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid #e0e7ef;text-align:left;padding:12px;vertical-align:top;min-width:90px}th{background:#edf2f7;color:#37485c}td{max-width:480px}
blockquote{background:#f3f6fa;border-left:3px solid #94a8bb;margin:12px 0;padding:12px 16px;white-space:pre-wrap}.tag{display:inline-block;border-radius:5px;background:#edf2f7;padding:1px 8px;font-size:12px}
nav{display:flex;gap:20px;flex-wrap:wrap;margin:18px 0}.button{display:inline-block;background:#174766;color:white;border-radius:6px;padding:8px 16px;margin:5px 12px 5px 0}
details{margin:16px 0}summary{cursor:pointer;color:#125f8c}code{font-size:12px}img{max-width:100%}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}main{padding:0 16px}h1{font-size:24px}}
@media print{body{background:white}main{margin:0}section,.card{break-inside:avoid}a{color:inherit}}
'''


def esc(value):
    return html.escape(str(value if value is not None else ''))


def link(path, label):
    # Only caller-built local paths; external material URLs are shown as text.
    return f'<a href="{quote(str(path).replace(chr(92), "/"), safe="/#")}">{esc(label)}</a>'


def table(headers, rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+v+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def page(path, title, body, home='../00_成果导航.html'):
    path.parent.mkdir(parents=True, exist_ok=True)
    top = link(home, '← 返回成果导航') if home else '<span class="eyebrow">流程还原 · 材料与成果工作包</span>'
    path.write_text('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+'</title><style>'+STYLE+'</style></head><body><main>'+top+'<h1>'+esc(title)+'</h1>'+body+'</main></body></html>', encoding='utf-8')


def save_csv(path, headers, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    def cell(value):
        value = str(value if value is not None else '')
        return "'"+value if value.lstrip().startswith(('=', '+', '-', '@')) else value
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows([[cell(v) for v in row] for row in rows])


def copy_checked(source, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    if file_hash(target) != expected:
        raise ValueError('复制时原件发生变化：'+str(source))


def chunk_anchor(locator):
    return 'p-'+object_hash(locator)[:16]


def populate(root, title, bundle, proposal, artifact):
    payload = bundle['payload']
    for name in ['01_输入材料', '02_业务梳理', '03_泳道图', '04_依据与待确认', '05_过程记录']:
        (root/name).mkdir()
    source = payload['source']
    source_target = Path('01_输入材料/事项来源')/Path(source['path']).name
    copy_checked(source['path'], root/source_target, source['sha256'])
    if payload.get('base_stage2'):
        base=payload['base_stage2']
        copy_checked(base['path'],root/'01_输入材料/事项来源/数字化底稿.json',base['sha256'])
    docs = {d['document_id']: d for d in payload['documents']}
    doc_names = {key: f'M{n:03d}' for n, key in enumerate(docs, 1)}
    chunks = defaultdict(list)
    for c in payload['chunks']:
        chunks[c['document_id']].append(c)
    used, matched = defaultdict(set), defaultdict(set)
    item_names = {i['item_id']: i['item_text'] for i in payload['items']}
    for item, assessment in zip(payload['items'], proposal['assessments']):
        candidates = {c['candidate_id']: c for c in item['candidates']}
        for c in candidates.values():
            matched[c['document_id']].add(item['item_id'])
        for entity in assessment['nodes']+assessment['edges']+assessment.get('entry_scopes',[]):
            for ref in entity['evidence_refs']:
                used[candidates[ref['candidate_id']]['document_id']].add(item['item_id'])
        for review in proposal.get('round_context',{}).get('gap_reviews',[]):
            if review['item_id']==item['item_id']:
                for ref in review['evidence_refs']:
                    used[candidates[ref['candidate_id']]['document_id']].add(item['item_id'])
    doc_rows, doc_html = [], []
    registries = {}
    for did, d in docs.items():
        name, meta = doc_names[did], d['metadata']
        original = next((Path(p) for p in d['source_paths'] if Path(p).is_file() and file_hash(p) == d['sha256']), None)
        raw_rel = Path('原始资料')/name/original.name if original else None
        if original:
            copy_checked(original, root/'01_输入材料'/raw_rel, d['sha256'])
        registry = meta.get('registry')
        if registry and registry not in registries:
            rel = Path('01_输入材料/来源目录')/f"目录{len(registries)+1:02d}"/Path(registry).name
            copy_checked(registry, root/rel, meta['registry_sha256'])
            registries[registry] = rel.as_posix()
        usage = '已被分析引用' if used[did] else ('检索候选，未采用' if matched[did] else '本事项未匹配')
        read_status = {'ok':'已读取','needs-text':'需OCR或转录','unreadable':'读取失败'}.get(d['status'],d['status'])
        hints = '；'.join(d.get('warnings', [])+([meta['validity_note']] if meta.get('validity_note') else []))
        related = '；'.join(item_names[i] for i in sorted(used[did] or matched[did]))
        doc_rows.append([name, did, meta['title'], d['filename'], d['source_kind'], read_status, usage, related, meta['validity'], meta.get('published_on',''), meta.get('record_id',''), hints, d.get('error',''), '；'.join(d['source_paths']), raw_rel.as_posix() if raw_rel else '', d['sha256'], meta.get('url','')])
        doc_html.append([link(f'可读副本/{name}.html', name+' · '+meta['title']), esc(read_status), esc(usage), esc(related), esc(meta['validity']), esc(hints or d.get('error',''))])
        source_note = '<p>原件：'+(link('../'+raw_rel.as_posix(), d['filename']) if raw_rel else '原件不可用，详见读取异常')+'</p>'
        source_note += '<p>资料来源：'+esc(d['source_kind'])+'；原目录效力声明：'+esc(meta['validity'])+'。本工作包未重新核验文件现行效力。</p><p>'+esc(hints or d.get('error',''))+'</p><p class="muted">来源网址：'+esc(meta.get('url','未提供'))+'</p>'
        for c in chunks[did]:
            source_note += '<section id="'+chunk_anchor(c['locator'])+'"><span class="tag">'+esc(c['locator'])+'</span><p class="muted">'+esc(c.get('context',''))+'</p><p>'+esc(c['text'])+'</p></section>'
        page(root/'01_输入材料/可读副本'/f'{name}.html', meta['title'], source_note, '../../00_成果导航.html')
    save_csv(root/'01_输入材料/材料目录.csv', ['材料编号','文档ID','标题','原文件名','来源类型','读取情况','使用情况','关联事项','原目录效力声明','发布日期','办理记录编号','适用提示','读取异常','原始路径','包内原件路径','SHA256','来源网址'], doc_rows)
    page(root/'01_输入材料/材料目录.html', '输入材料目录', '<p>编号只在本成果版本内使用；稳定追溯使用文档ID与文件指纹。候选匹配不等于流程依据，未匹配也不等于文件无效。</p><p>文件标题、效力标签及效力备注沿用原目录，不作为本次确认结论。涉及替代、废止或施行日期的内容须结合基准日复核。</p><nav>'+link('材料目录.csv','用Excel查看目录')+link(source_target.relative_to('01_输入材料').as_posix(),'查看事项来源副本')+'</nav>'+table(['材料','读取','用途','关联事项','原目录效力声明','适用提示与原目录备注'], doc_html))

    diagram_path = '03_泳道图/'+department_filename(artifact.get('department'))
    render_drawio_file(artifact, root/diagram_path, preview=True)
    render_preview(artifact, root/'03_泳道图', home='../00_成果导航.html')
    write_json(root/'05_过程记录/swimlane-models.json', artifact)
    item_rows, app_rows, evidence_rows, question_rows, request_rows, index_rows, checks = [], [], [], [], [], [], []
    detail_paths = {}
    from flow_scenarios import assessment_for_model,group_models
    items_by_id={i['item_id']:i for i in payload['items']}
    assessments_by_id={a['item_id']:a for a in proposal['assessments']}
    for number, model in enumerate(artifact['models'], 1):
        item=items_by_id[model['item_id']]
        a=assessment_for_model(assessments_by_id[model['item_id']],model)
        iid, orig = item['item_id'], item['original']
        detail_paths[iid] = f'02_业务梳理/事项{number:02d}.html'
        candidates = {c['candidate_id']: c for c in item['candidates']}
        structure = '流程结构待补全' if model['completeness']=='partial' else '结构可成图，业务待审核'
        digital = orig.get('digital_status') or '待确认'
        item_rows.append([iid,item['department'],item['item_text'],item.get('category',''),item['source_locator'],digital,BASIS[a['process_basis']],orig.get('process_narrative',''),a['proposed_process'],f'图{number:02d}',model['page_name'],structure])
        app_rows.append([iid,item['item_text'],digital,orig.get('systems',''),orig.get('system_notes',''),'原表记录；本次打包未重新核实实际使用情况'])
        text = '<p class="muted">'+esc(item['department']+' · '+item['source_locator'])+'</p><div class="notice">'+esc(BASIS[a['process_basis']]+' · '+structure+'。未通过业务核验。')+'</div>'
        text += '<nav>'+link(f'../03_泳道图/流程预览-{number}.svg',f'图{number:02d}预览')+link('../'+diagram_path,'可编辑Draw.io')+'</nav>'
        text += '<section><h2>原表与补充建议</h2><h3>原表流程</h3><p>'+esc(orig.get('process_narrative','未提供'))+'</p><h3>本次补充</h3><p>'+esc(a['proposed_process'])+'</p><h3>补充理由</h3><p>'+esc(a['change_reason'])+'</p><p>原表数字化状态：'+esc(digital)+'；本次未重新核实系统使用。</p></section>'
        entities = [('节点',n['node_id'],n) for n in a['nodes']]+[('交接',f'E{k}',e) for k,e in enumerate(a['edges'],1)]+[('范围',s['node_id'],s) for s in model.get('entry_scopes',[])]
        text += '<h2>节点与交接依据</h2>'
        for entity_type, eid, entity in entities:
            label = entity['actor']+'：'+entity['action'] if entity_type=='节点' else entity['scope'] if entity_type=='范围' else entity['source']+' → '+entity['target']+'：'+entity['condition']
            text += '<section id="'+entity_type+eid+'"><h3>'+esc(eid+' · '+label)+'</h3><span class="tag">'+esc(KINDS[entity['evidence_kind']])+'</span>'
            if entity_type=='节点':
                text += '<p>'+esc('输入：'+entity['inputs']+'\n输出：'+entity['outputs'])+'</p>'
            if entity.get('inference_note'):
                text += '<p>整理说明：'+esc(entity['inference_note'])+'</p>'
            for ref in entity['evidence_refs']:
                c = candidates[ref['candidate_id']]
                d, name = docs[c['document_id']], doc_names[c['document_id']]
                dest = f"01_输入材料/可读副本/{name}.html#{chunk_anchor(c['locator'])}"
                text += '<blockquote>'+esc(ref['quote'])+'</blockquote><p>'+link('../'+dest,name+' · '+d['metadata']['title']+' · '+c['locator'])+'</p><p class="muted">'+esc('；'.join(c.get('warnings',[])))+'</p>'
                evidence_rows.append([iid,item['item_text'],f'图{number:02d}',entity_type,eid,label,KINDS[entity['evidence_kind']],entity.get('inference_note',''),name,d['document_id'],ref['candidate_id'],c['locator'],ref['quote'],dest,'；'.join(c.get('warnings',[]))])
            text += '</section>'
        text += '<h2>仍需确认</h2><ul>'+''.join('<li>'+esc(q)+'</li>' for q in model['unresolved_questions'])+'</ul>'
        page(root/detail_paths[iid], item['item_text']+(' / '+model['flow_title'] if model.get('flow_title') else ''), text)
        for q in model['unresolved_questions']:
            question_rows.append([iid,item['item_text'],q,'待核验'])
        for r in a['requests']:
            request_rows.append([iid,item['item_text'],r['request_id'],r['question'],'；'.join(r['requested_materials']),'；'.join(r['search_terms']),r['suggested_holder'],r['status'],'未发送，仅为人工取件建议'])
        index_rows.append([link(detail_paths[iid],item['item_text']+(' / '+model['flow_title'] if model.get('flow_title') else '')),esc(item['department']),esc(BASIS[a['process_basis']]),esc(digital),link(f'03_泳道图/流程预览-{number}.svg',f'图{number:02d}'),esc(structure)])
        checks.append([iid,item['item_text'],f'图{number:02d}',model['page_name'],len(a['nodes']),len(a['edges']),model['completeness'],'结构引用校验通过；不代表业务验收','；'.join(model['model_issues'])])
    question_rows=list({tuple(r):r for r in question_rows}.values())
    request_rows=list({tuple(r):r for r in request_rows}.values())
    app_rows=list({tuple(r):r for r in app_rows}.values())
    save_csv(root/'02_业务梳理/业务事项清单.csv',['事项ID','处室','事项','职能类型','原表定位','原表数字化状态','流程依据性质','原表流程','补充流程建议','图号','Draw.io页签','状态'],item_rows)
    save_csv(root/'02_业务梳理/应用支撑记录.csv',['事项ID','事项','原表数字化状态','原表系统','原表系统说明','核验边界'],app_rows)
    save_csv(root/'04_依据与待确认/节点交接证据索引.csv',['事项ID','事项','图号','对象类型','对象编号','动作或关系','证据性质','推导说明','材料编号','文档ID','候选ID','原文定位','原文摘录','包内原文位置','适用提示'],evidence_rows)
    save_csv(root/'04_依据与待确认/待确认问题.csv',['事项ID','事项','问题','状态'],question_rows)
    save_csv(root/'04_依据与待确认/补件清单.csv',['事项ID','事项','任务ID','待解决问题','所需材料','检索词','建议持有单位','状态','说明'],request_rows)
    save_csv(root/'04_依据与待确认/清单图形对应.csv',['事项ID','事项','图号','Draw.io页签','业务节点数','业务连线数','结构完整性','检查结果','结构缺口'],checks)
    page(root/'04_依据与待确认/核验入口.html','依据与待确认', '<nav>'+link('节点交接证据索引.csv','证据索引')+link('补件清单.csv','补件清单')+link('清单图形对应.csv','清单与图形对应')+'</nav><h2>待确认问题</h2>'+table(['事项','问题','状态'],[[esc(r[1]),esc(r[2]),esc(r[3])] for r in question_rows])+'<h2>建议补充的材料</h2>'+table(['事项','问题','材料','检索词','持有单位线索'],[[esc(r[k]) for k in (1,3,4,5,6)] for r in request_rows]))
    write_json(root/'05_过程记录/章节召回覆盖.json',payload.get('section_coverage',[]))
    write_json(root/'05_过程记录/bundle.json',bundle)
    write_json(root/'05_过程记录/proposal.json',proposal)
    from workflow_rounds import classify, LABELS, matter_model
    context=proposal.get('round_context',{})
    before={r['item_id']:r for r in context.get('baseline_items',[])}
    round_rows=[]
    grouped=group_models(artifact['models'])
    for item in payload['items']:
        model=matter_model(grouped[item['item_id']])
        iid=item['item_id']; selected=iid in context.get('selected_item_ids',[])
        previous=before.get(iid,{})
        reviews=[r for r in context.get('gap_reviews',[]) if r['item_id']==iid]
        handling=('第二轮已处理，待核验' if selected else '保留第一轮结果') if context else '第一轮基础梳理'
        round_rows.append([iid,item['item_text'],item['original'].get('digital_status','待确认'),previous.get('flow_state_label',LABELS[classify(model)]),handling,LABELS[classify(model)],sum(r['disposition']=='addressed' for r in reviews),sum(r['disposition']=='still-open' for r in reviews),'未批准'])
    save_csv(root/'04_依据与待确认/两轮处理台账.csv',['事项ID','事项','原表数字化状态','第一轮流程状态','本轮处理','当前流程状态','提出已回应的旧缺口数','仍开放的旧缺口数','本包审核状态'],round_rows)
    gap_rows=[]
    gap_html=[]
    for r in context.get('gap_reviews',[]):
        baseline=before[r['item_id']]
        question=next(g['question'] for g in baseline['gaps'] if g['gap_id']==r['gap_id'])
        gap_rows.append([r['item_id'],r['gap_id'],question,'提出已回应，待核验' if r['disposition']=='addressed' else '仍需补证',r['explanation'],json.dumps(r['evidence_refs'],ensure_ascii=False)])
        candidates={c['candidate_id']:c for item in payload['items'] if item['item_id']==r['item_id'] for c in item['candidates']}
        evidence=[]
        for ref in r['evidence_refs']:
            c=candidates[ref['candidate_id']];name=doc_names[c['document_id']]
            evidence.append(link(f"../01_输入材料/可读副本/{name}.html#{chunk_anchor(c['locator'])}",name+' · '+c['locator'])+'<blockquote>'+esc(ref['quote'])+'</blockquote>')
        gap_html.append([esc(item_names[r['item_id']]),esc(question),esc(gap_rows[-1][3]),esc(r['explanation']),''.join(evidence) or '尚无新增依据'])
    save_csv(root/'04_依据与待确认/缺口处置记录.csv',['事项ID','缺口ID','原问题','处置建议','说明','原文引用'],gap_rows)
    page(root/'04_依据与待确认/两轮处理.html','两轮梳理 · 一个制图出口','<p>数字化、流程完整性、补证处理和人工审核分别记录。提出已回应不等于业务人员确认；未补证事项沿用第一轮结果。</p>'+table(['事项','原表数字化','第一轮流程','本轮处理','当前流程','本包审核'],[[esc(r[k]) for k in (1,2,3,4,5,8)] for r in round_rows])+'<h2>旧缺口处置</h2>'+table(['事项','原问题','处置建议','说明','依据'],gap_html)+'<nav>'+link('两轮处理台账.csv','下载两轮台账')+link('缺口处置记录.csv','下载缺口处置')+'</nav>')
    summary = {'status':'draft','documents':len(docs),'readable_documents':sum(d['status']=='ok' for d in docs.values()),'cited_documents':sum(bool(used[d]) for d in docs),'items':len(payload['items']),'nodes':sum(len(a['nodes']) for a in proposal['assessments']),'edges':sum(len(a['edges']) for a in proposal['assessments']),'diagram_pages':len(artifact['models']),'partial_diagrams':sum(m['completeness']=='partial' for m in artifact['models']),'questions':len(question_rows),'requests':len(request_rows),'as_of':payload['as_of']}
    write_json(root/'05_过程记录/summary.json',summary)
    from delivery_tables import export_tables
    export_tables(root,bundle,proposal,artifact,diagram_path)
    notes = '''# 下一步与AI佐证记录

本包是已有分析的整理与制图草稿，不是自动完成业务判断的新模型。

1. 先打开根目录的「00_成果导航.html」，查看事项、材料、图形和待确认问题。
2. 选定一个实际专项，从OA或公文检索中人工导出可提供的通知、分工附件、报送及反馈记录。材料不齐也保留缺口。
3. 原件放在新的输入目录，保留文号、发文单位、日期及实际办件关联信息。复制网页正文时注明检索来源；不要只给标题。
4. 重新prepare，让Agent逐项核读新证据、修订proposal，再导出新工作包。此打包脚本本身不运行AI、不关联新公文。
5. 沿原框架审核并冻结后才形成正式成果；本包不会批准任何阶段。

## 建议保留的AI佐证

| 环节 | 应保存内容 | 当前状态 |
|---|---|---|
| 原始问题 | 原事项及原表流程缺口 | 本包保留事项来源副本及原表对照 |
| 输入与整理 | 文件来源、材料目录及读取异常 | 本包已生成 |
| 分析依据 | 节点和交接对应的原文 | 本包已生成，业务含义待核 |
| 人工修正 | 实际发生的修订前后及确认意见 | 待真实核验，不虚构审核人或截图 |
| 图形衔接 | 同一事项的Draw.io与证据对应 | 本包提供待核验图形 |
| 结果评价 | 耗时、人工修改、未解决问题 | 待实测；文件数量不是正确率 |

截图建议：成果首页、输入目录、一个节点的原文、泳道图、一次真实人工修正。
据此再撰写《AI辅助公文流程还原与成果组织应用佐证材料》，明确官网试点与真实OA验证的区别。
'''
    (root/'下一步与AI佐证记录.md').write_text(notes,encoding='utf-8')
    cards = '<div class="cards">'+''.join(f'<div class="card"><strong>{v}</strong><span>{esc(k)}</span></div>' for k,v in [('输入资料',summary['documents']),('被分析引用的资料',summary['cited_documents']),('业务节点',summary['nodes']),('待补件任务',summary['requests'])])+'</div>'
    body = '<p class="muted">待核验工作包 · 资料基准日 '+esc(payload['as_of'])+'</p><div class="notice">本包用于查看和核验现有证据，不代表处室实际流程已经确认。资料基准日沿用分析输入；效力声明未重新核实。</div>'+cards
    body += '<section><h2>从这里开始</h2><nav>'+link('01_输入材料/材料目录.html','① 查看输入材料')+link('03_泳道图/泳道图核验预览.html','② 查看泳道图')+link('04_依据与待确认/核验入口.html','③ 核对依据和缺口')+link('下一步与AI佐证记录.md','④ 准备真实案例与AI佐证')+'</nav><p>清单可用Excel打开；事项名称进入原表对照、节点和原文定位。整包移动后仍可查看，输入原件保留原文件名。</p></section>'
    body += '<h2>事项与图形</h2>'+table(['事项','处室','依据性质','原表数字化','图形','当前状态'],index_rows)
    body += '<section><h2>三张梳理表</h2><nav>'+link('两清一图-梳理表格.xlsx','Excel：职能清表／应用清表／节点对照表')+link('表1-职能清表.md','表1-职能清表')+link('表2-应用清表.md','表2-应用清表')+link('表3-事项流程节点对照表.md','表3-事项流程节点对照表')+link('交付说明.md','交付说明')+'</nav><p>三表与图形使用同一事项ID和节点依据；参与主体不自动认定为审批主体，系统原表记录不等于已核验现状。</p></section>'
    body += '<section><h2>两轮处理进度</h2><p>第一轮完成基础梳理和缺口分流；第二轮按事项补证，再汇入相同制图出口。</p>'+link('04_依据与待确认/两轮处理.html','查看第一轮结果、第二轮处置和当前状态')+'</section>'
    body += '<section><h2>下载清单与可编辑图</h2><nav>'+link('02_业务梳理/业务事项清单.csv','业务事项清单')+link('02_业务梳理/应用支撑记录.csv','应用支撑记录')+link(diagram_path,'可编辑泳道图')+link(str(Path(diagram_path).with_suffix(''))+'-逐行工作记录.md','逐行工作记录')+link('04_依据与待确认/节点交接证据索引.csv','节点与交接证据')+link('04_依据与待确认/补件清单.csv','补件清单')+'</nav></section>'
    body += '<p class="muted">已读取 '+str(summary['readable_documents'])+'/'+str(summary['documents'])+' 份材料；'+str(summary['partial_diagrams'])+' 页图仍需补全。文件引用、结构校验和业务核验是不同的检查。</p>'
    page(root/'00_成果导航.html',title,body,home=None)
    return summary


def export_package(run, proposal_path, output, title='业务流程补充与成果导航'):
    bundle, proposal = load_bundle(Path(run)), read_json(proposal_path)
    artifact = make_artifact(bundle,proposal)
    identity = {'package_version':VERSION,'renderer_version':RENDERER_VERSION,'title':title,'run_sha256':bundle['run_sha256'],'proposal_sha256':object_hash(proposal)}
    digest = object_hash(identity)
    output = Path(output).resolve()
    # Refuse any placement that could overwrite sources or live case stages.
    if output.is_relative_to(Path(run).resolve()) or Path(run).resolve().is_relative_to(output):
        raise ValueError('成果输出与研究运行目录必须分开')
    for raw in [bundle['payload']['source']['path']]+[p for d in bundle['payload']['documents'] for p in d['source_paths']]:
        if output.is_relative_to(Path(raw).resolve()) or Path(raw).resolve().is_relative_to(output):
            raise ValueError('成果输出不能包含输入原件或与原件重合')
    safe_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', title).strip('. ')[:50] or '业务流程成果'
    destination = output/(safe_title+'_'+digest[:12])
    if destination.exists():
        manifest = read_json(destination/'05_过程记录/package-manifest.json')
        if manifest['identity'] != identity:
            raise ValueError('已有工作包标识不匹配')
        for rel, expected in manifest['files'].items():
            p = (destination/rel).resolve()
            if not p.is_relative_to(destination) or not p.is_file() or file_hash(p)!=expected:
                raise ValueError('已有工作包被改动，请另选输出目录：'+rel)
        return {'package_dir':str(destination),'navigation':str(destination/'00_成果导航.html'),'reused':True,**manifest['summary']}
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.package-',dir=output) as temp:
        root = Path(temp)/'content'
        root.mkdir()
        summary = populate(root,title,bundle,proposal,artifact)
        assert_current_sources(bundle['payload'])
        files = {p.relative_to(root).as_posix():file_hash(p) for p in root.rglob('*') if p.is_file()}
        write_json(root/'05_过程记录/package-manifest.json',{'identity':identity,'summary':summary,'files':files})
        root.rename(destination)
    return {'package_dir':str(destination),'navigation':str(destination/'00_成果导航.html'),'reused':False,**summary}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True)
    p.add_argument('--proposal',required=True)
    p.add_argument('--output',required=True)
    p.add_argument('--title',default='业务流程补充与成果导航')
    a=p.parse_args()
    try:
        print(json.dumps(export_package(a.run,a.proposal,a.output,a.title),ensure_ascii=False,indent=2))
        return 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print('ERROR: '+str(exc))
        return 1


if __name__=='__main__':
    import sys
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
