#!/usr/bin/env python3
"""Two work rounds sharing one proposal and one swimlane renderer; no approvals."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from evidence_research import load_bundle, read_json, write_json, validate_proposal, assert_current_sources
from research_sources import object_hash
from research_to_swimlane import make_artifact
from flow_scenarios import group_models

LABELS = {'ready-for-review':'可送审', 'needs-evidence':'待补证', 'insufficient':'暂无法展开'}


def classify(model):
    if not model['workflow_evidence']['nodes']:
        return 'insufficient'
    return 'ready-for-review' if model['completeness']=='complete' else 'needs-evidence'


def matter_model(models):
    """Aggregate pages for routing without counting pages as new matters."""
    return {'workflow_evidence':{'nodes':[n for m in models for n in m['workflow_evidence']['nodes']]},
            'completeness':'complete' if models and all(m['completeness']=='complete' for m in models) else 'partial',
            'unresolved_questions':list(dict.fromkeys(q for m in models for q in m['unresolved_questions'])),
            'model_issues':list(dict.fromkeys(q for m in models for q in m['model_issues']))}


def gaps_for(item, model):
    # Original questions remain in scope even if an initial AI draft omitted them.
    questions=list(dict.fromkeys(model['unresolved_questions']+([item['original']['questions']] if item['original'].get('questions') else [])))
    return [{'gap_id':'GAP-'+object_hash([item['item_id'],q])[:16], 'question':q} for q in questions]


def plan_payload(bundle,proposal,extra=()):
    artifact=make_artifact(bundle,proposal)
    ids={i['item_id'] for i in bundle['payload']['items']}
    if not set(extra)<=ids:
        raise ValueError('选择了不存在的事项ID')
    rows=[]
    grouped=group_models(artifact['models'])
    for item in bundle['payload']['items']:
        model=matter_model(grouped[item['item_id']])
        state=classify(model)
        rows.append({'item_id':item['item_id'],'item_text':item['item_text'],
                     'digital_status':item['original'].get('digital_status','待确认'),
                     'flow_state':state,'flow_state_label':LABELS[state],
                     'selected_for_round2':state!='ready-for-review' or item['item_id'] in extra,
                     'gaps':gaps_for(item,model),'model_issues':model['model_issues']})
    return {'schema_version':'1.0','round':1,'status':'draft','bundle':bundle,'proposal':proposal,
            'extra_items':sorted(set(extra)),'items':rows}


def create_plan(run,proposal_path,output,extra=()):
    payload=plan_payload(load_bundle(run),read_json(proposal_path),extra)
    digest=object_hash(payload)
    result={'plan_sha256':digest,'payload':payload}
    directory=Path(output).resolve()/('round1-'+digest[:16])
    directory.mkdir(parents=True,exist_ok=True)
    target=directory/'round-plan.json'
    if target.exists() and read_json(target)!=result:
        raise ValueError('同名第一轮底稿已被修改')
    write_json(target,result)
    from export_research_package import save_csv, page, table, esc
    save_csv(directory/'第一轮事项分流.csv',['事项ID','事项','原表数字化状态','流程状态','进入第二轮','待核问题数'],
             [[r['item_id'],r['item_text'],r['digital_status'],r['flow_state_label'],'是' if r['selected_for_round2'] else '否',len(r['gaps'])] for r in payload['items']])
    save_csv(directory/'集中补件清单.csv',['事项ID','事项','缺口ID','待核问题'],
             [[r['item_id'],r['item_text'],g['gap_id'],g['question']] for r in payload['items'] if r['selected_for_round2'] for g in r['gaps']])
    page(directory/'第一轮分流.html','第一轮：基础梳理与缺口分流','<p>可送审只表示结构可进入审核，不表示业务已批准。数字化状态不参与流程分流。第二轮只修改所选事项，其他事项保留。</p>'+table(['事项','数字化','流程状态','第二轮'],[[esc(r['item_text']),esc(r['digital_status']),esc(r['flow_state_label']),'补证/复核' if r['selected_for_round2'] else '保留第一轮结果'] for r in payload['items']]),home=None)
    return {'plan':str(target),'review':str(directory/'第一轮分流.html'),'selected_items':[r['item_id'] for r in payload['items'] if r['selected_for_round2']],'status':'draft'}


def load_plan(path):
    plan=read_json(path)
    data=plan['payload']
    if object_hash(data)!=plan['plan_sha256'] or object_hash(data['bundle']['payload'])!=data['bundle']['run_sha256']:
        raise ValueError('第一轮快照已被修改')
    errors=validate_proposal(data['bundle'],data['proposal'])
    if errors:
        raise ValueError('第一轮提案无效：'+'；'.join(errors))
    # Recompute routing from immutable content, not user-editable status labels.
    from workflow_evidence import pack_workflow,build_models
    expected=[]
    for item,a in zip(data['bundle']['payload']['items'],data['proposal']['assessments']):
        model=matter_model(build_models(item,{'item_id':item['item_id'],'workflow_evidence':pack_workflow(data['bundle'],a),'process_narrative':a['proposed_process'],'digital_status':item['original'].get('digital_status','待确认'),'unresolved_questions':a['unresolved_questions']},item.get('row',2)))
        state=classify(model)
        expected.append({'item_id':item['item_id'],'item_text':item['item_text'],'digital_status':item['original'].get('digital_status','待确认'),'flow_state':state,'flow_state_label':LABELS[state],'selected_for_round2':state!='ready-for-review' or item['item_id'] in data['extra_items'],'gaps':gaps_for(item,model),'model_issues':model['model_issues']})
    if expected!=data['items']:
        raise ValueError('第一轮分流与结构证据不一致')
    return plan


def compare_runs(plan,bundle):
    old=plan['payload']['bundle']['payload']; new=bundle['payload']
    if old['source']!=new['source']:
        raise ValueError('事项源文件或案件批准版本已变化，请重建第一轮，不能套用旧分流')
    if old.get('base_stage2') != new.get('base_stage2'):
        raise ValueError('数字化底稿版本已变化，请重建第一轮并重新核验')
    if [i['item_id'] for i in old['items']]!=[i['item_id'] for i in new['items']]:
        raise ValueError('第二轮必须保留第一轮全部事项及顺序')
    for before,after in zip(old['items'],new['items']):
        keys=('item_id','item_text','department','original','source_locator','category')
        if any(before.get(k)!=after.get(k) for k in keys):
            raise ValueError('事项底稿已变化，请重建第一轮：'+before['item_id'])


def template(plan_path,run,output,extra=()):
    plan=load_plan(plan_path); bundle=load_bundle(run)
    assert_current_sources(bundle['payload'])
    compare_runs(plan,bundle)
    ids={i['item_id'] for i in bundle['payload']['items']}
    if not set(extra)<=ids:
        raise ValueError('追加复核事项不存在')
    selected=[r['item_id'] for r in plan['payload']['items'] if r['selected_for_round2'] or r['item_id'] in extra]
    if not selected:
        raise ValueError('没有待补证事项，无需第二轮；有新疑点时用--item指定复核事项')
    old={a['item_id']:a for a in plan['payload']['proposal']['assessments']}
    reviews=[{'item_id':r['item_id'],'gap_id':g['gap_id'],'disposition':'still-open','explanation':'待核读补充材料','evidence_refs':[]} for r in plan['payload']['items'] if r['item_id'] in selected for g in r['gaps']]
    data={'plan_sha256':plan['plan_sha256'],'run_sha256':bundle['run_sha256'],'status':'draft','selected_item_ids':selected,
          'assessments':[copy.deepcopy(old[i]) for i in selected], 'gap_reviews':reviews}
    target=Path(output).resolve()
    if target.exists():
        raise ValueError('模板路径已存在，请保留已有分析并使用新路径')
    write_json(target,data)
    return {'template':str(target),'selected_items':selected,'note':'模板中的旧引用需按新快照核读；尚未合并或批准。'}


def merge(plan_path,run,updates_path,output):
    plan=load_plan(plan_path); bundle=load_bundle(run); updates=read_json(updates_path)
    assert_current_sources(bundle['payload']); compare_runs(plan,bundle)
    if updates.get('plan_sha256')!=plan['plan_sha256'] or updates.get('run_sha256')!=bundle['run_sha256'] or updates.get('status')!='draft':
        raise ValueError('第二轮更新与第一轮底稿/新研究版本不匹配')
    rows=plan['payload']['items']; selected=updates.get('selected_item_ids',[])
    ids=[r['item_id'] for r in rows]
    required={r['item_id'] for r in rows if r['selected_for_round2']}
    if not selected or len(set(selected))!=len(selected) or not required<=set(selected)<=set(ids):
        raise ValueError('第二轮须覆盖分流事项；额外复核须显式列入已有事项ID')
    if selected!=[i for i in ids if i in selected]:
        raise ValueError('第二轮事项顺序须与第一轮一致')
    changed=updates.get('assessments',[])
    if not isinstance(changed,list) or [a.get('item_id') for a in changed]!=selected:
        raise ValueError('仅提交且完整提交所选事项，不能覆盖其他事项')
    current={a['item_id']:copy.deepcopy(a) for a in changed}
    old=plan['payload']['bundle']['payload']; new=bundle['payload']
    old_docs={d['document_id']:d for d in old['documents']}; new_docs={d['document_id']:d for d in new['documents']}
    old_items={i['item_id']:i for i in old['items']}; new_items={i['item_id']:i for i in new['items']}
    # Adding a document can expose a contradiction in a previously ready item.
    # Such an item must be explicitly reviewed rather than silently carried over.
    for iid in set(ids)-set(selected):
        before,after=old_items[iid],new_items[iid]
        if old['as_of']!=new['as_of'] or before['candidates']!=after['candidates']:
            raise ValueError('未选事项的适用日期或候选证据变化，请追加复核：'+iid)
        relevant={c['document_id'] for c in before['candidates']}
        if any(old_docs[d]!=new_docs.get(d) for d in relevant):
            raise ValueError('未选事项的证据材料已变化，请追加复核：'+iid)
    gaps={(r['item_id'],g['gap_id']):g for r in rows if r['item_id'] in selected for g in r['gaps']}
    reviews=updates.get('gap_reviews',[])
    if not isinstance(reviews,list) or len(reviews)!=len(gaps) or {(r.get('item_id'),r.get('gap_id')) for r in reviews}!=set(gaps):
        raise ValueError('必须逐条处置第一轮缺口，不得遗漏或重复')
    for r in reviews:
        iid=r['item_id']; q=gaps[(iid,r['gap_id'])]['question']
        if r.get('disposition') not in ('still-open','addressed') or not isinstance(r.get('explanation'),str) or not r['explanation'].strip():
            raise ValueError('缺口处置须填写still-open/addressed和说明')
        refs=r.get('evidence_refs')
        if not isinstance(refs,list) or (r['disposition']=='addressed' and not refs):
            raise ValueError('提出已回应缺口时必须提供新快照的原文引用，仍待人工核验')
        candidates={c['candidate_id']:c for c in new_items[iid]['candidates']}
        for ref in refs:
            c=candidates.get(ref.get('candidate_id'))
            if not c or not isinstance(ref.get('quote'),str) or not ref['quote'].strip() or ref['quote'] not in c['quote']:
                raise ValueError('缺口回应引用无效或属于其他事项')
        if r['disposition']=='still-open':
            questions=current[iid].setdefault('unresolved_questions',[])
            if q not in questions:
                questions.append(q)
    assessments=[current[a['item_id']] if a['item_id'] in current else copy.deepcopy(a) for a in plan['payload']['proposal']['assessments']]
    trace={'round':2,'plan_sha256':plan['plan_sha256'],'baseline_run_sha256':plan['payload']['bundle']['run_sha256'],
           'selected_item_ids':selected,'carried_item_ids':[i for i in ids if i not in selected],
           'gap_reviews':reviews,'baseline_items':rows,'approval_status':'draft'}
    trace['run_sha256']=bundle['run_sha256']
    trace['assessments_sha256']=object_hash(assessments)
    trace['context_sha256']=object_hash(trace)
    result={'run_sha256':bundle['run_sha256'],'status':'draft','assessments':assessments,'round_context':trace}
    errors=validate_proposal(bundle,result)
    if errors:
        raise ValueError('第二轮合并提案无效：'+'；'.join(errors))
    make_artifact(bundle,result)
    target=Path(output).resolve()
    if target.exists():
        raise ValueError('合并输出已存在，请使用新版本路径')
    write_json(target,result)
    return {'proposal':str(target),'updated_items':len(selected),'carried_items':len(ids)-len(selected),'status':'draft','note':'缺口回应仅为分析建议，未关闭人工核验或批准任何Gate。'}


def context_errors(bundle,proposal):
    """Check round provenance before exporting a merged proposal through any exit."""
    ctx=proposal.get('round_context')
    if ctx is None: return []
    if not isinstance(ctx,dict): return ['两轮记录格式无效']
    if (ctx.get('round')!=2 or ctx.get('approval_status')!='draft'
            or ctx.get('run_sha256')!=bundle['run_sha256']
            or ctx.get('assessments_sha256')!=object_hash(proposal['assessments'])
            or ctx.get('context_sha256')!=object_hash({k:v for k,v in ctx.items() if k!='context_sha256'})):
        return ['两轮记录与当前提案不匹配；修改后请重新merge，不能直接覆盖合并稿']
    ids=[a['item_id'] for a in proposal['assessments']]
    selected=ctx.get('selected_item_ids',[]); carried=ctx.get('carried_item_ids',[])
    if (not isinstance(selected,list) or not isinstance(carried,list) or len(selected)+len(carried)!=len(ids)
            or set(selected)&set(carried) or set(selected+carried)!=set(ids)):
        return ['两轮事项覆盖范围不一致']
    return []


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('plan'); q.add_argument('--run',required=True); q.add_argument('--proposal',required=True); q.add_argument('--output',required=True); q.add_argument('--item',action='append',default=[])
    q=sub.add_parser('template'); q.add_argument('--plan',required=True); q.add_argument('--run',required=True); q.add_argument('--output',required=True); q.add_argument('--item',action='append',default=[])
    q=sub.add_parser('merge'); q.add_argument('--plan',required=True); q.add_argument('--run',required=True); q.add_argument('--updates',required=True); q.add_argument('--output',required=True)
    a=p.parse_args()
    try:
        if a.command=='plan': result=create_plan(a.run,a.proposal,a.output,a.item)
        elif a.command=='template': result=template(a.plan,a.run,a.output,a.item)
        else: result=merge(a.plan,a.run,a.updates,a.output)
        print(json.dumps(result,ensure_ascii=False,indent=2)); return 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print('ERROR: '+str(exc)); return 1


if __name__=='__main__':
    import sys
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
