#!/usr/bin/env python3
"""Merge explicitly authored scenes into a full current-run proposal, preserving other matters."""
from __future__ import annotations
import argparse
import copy
import json
import re
from pathlib import Path
from evidence_research import load_bundle,read_json,write_json,validate_proposal,assert_current_sources
from research_sources import object_hash


def compose(bundle,base,manifest):
    errors=validate_proposal(bundle,base)
    if errors:raise ValueError('基础提案无效：'+'；'.join(errors))
    if not isinstance(manifest,dict) or manifest.get('run_sha256')!=bundle['run_sha256'] or manifest.get('base_proposal_sha256')!=object_hash(base):
        raise ValueError('场景补充必须绑定当前运行和完整基础提案，不能重绑旧引用')
    changes=manifest.get('changes')
    if not isinstance(changes,list) or not changes:raise ValueError('changes 须为非空列表')
    result=copy.deepcopy(base);mapping={a['item_id']:a for a in result['assessments']};seen=set()
    for change in changes:
        if not isinstance(change,dict):raise ValueError('场景修改须为对象')
        iid=change.get('item_id');fid=change.get('flow_id')
        if not isinstance(iid,str) or iid not in mapping or not isinstance(fid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',fid):raise ValueError('事项或场景标识无效')
        if (iid,fid) in seen:raise ValueError('同一场景重复修改')
        seen.add((iid,fid))
        if change.get('mode') not in ('add','replace') or not isinstance(change.get('reason'),str) or not change['reason'].strip():raise ValueError('须明确 add/replace 及修改理由')
        if not all(isinstance(change.get(k),str) for k in ('title','scenario','process_narrative')):raise ValueError('场景标题、范围、流程说明须为文本')
        a=mapping[iid]
        if not a.get('flows'):
            if a['nodes']:
                keep=change.get('retain_base_as')
                if not isinstance(keep,dict):raise ValueError('已有流程须用 retain_base_as 明确保留为一个场景，不能静默删除')
                if not all(isinstance(keep.get(k),str) for k in ('flow_id','title','scenario')):raise ValueError('保留场景须有标识、标题及范围')
                a['flows']=[{**keep,'node_ids':[n['node_id'] for n in a['nodes']],'process_narrative':a['proposed_process']}]
            else:a['flows']=[]
        existing=next((f for f in a['flows'] if f.get('flow_id')==fid),None)
        if (change['mode']=='add' and existing) or (change['mode']=='replace' and not existing):raise ValueError('add/replace 与已有场景不匹配')
        nodes=copy.deepcopy(change.get('nodes'));edges=copy.deepcopy(change.get('edges'))
        scopes=copy.deepcopy(change.get('entry_scopes',[]))
        from flow_scenarios import structure_errors
        shape=structure_errors({'nodes':nodes,'edges':edges,'entry_scopes':scopes})
        if shape:raise ValueError('；'.join(shape))
        names={n['node_id']:fid+'__'+n['node_id'] for n in nodes}
        if any(e[k] not in names for e in edges for k in ('source','target')):raise ValueError('场景边引用不存在节点')
        for n in nodes:n['node_id']=names[n['node_id']]
        for e in edges:e.update(source=names[e['source']],target=names[e['target']])
        for s in scopes:s['node_id']=names[s['node_id']]
        if existing:
            remove=set(existing['node_ids'])
            a['nodes']=[n for n in a['nodes'] if n['node_id'] not in remove]
            a['edges']=[e for e in a['edges'] if e['source'] not in remove and e['target'] not in remove]
            a['entry_scopes']=[s for s in a.get('entry_scopes',[]) if s['node_id'] not in remove]
        flow={k:change.get(k) for k in ('flow_id','title','scenario','process_narrative')}
        flow['node_ids']=list(names.values())
        if existing:a['flows'][a['flows'].index(existing)]=flow
        else:a['flows'].append(flow)
        a['nodes'].extend(nodes);a['edges'].extend(edges)
        if scopes:a.setdefault('entry_scopes',[]).extend(scopes)
        questions=change.get('unresolved_questions',[])
        if not isinstance(questions,list) or not all(isinstance(q,str) for q in questions):raise ValueError('场景问题须为文本列表')
        a['unresolved_questions']=list(dict.fromkeys(a['unresolved_questions']+questions))
        a['proposed_process']='\n'.join(f['title']+'：'+f.get('process_narrative','') for f in a['flows'])
        a['change_reason']+='\n'+change['reason']
        bases={n.get('claim_basis') for n in a['nodes']}
        a['process_basis']='observed' if bases=={'observed'} else 'mixed' if 'observed' in bases else 'regulatory' if 'regulatory' in bases else 'unknown'
    errors=validate_proposal(bundle,result)
    if errors:raise ValueError('合并后未通过完整提案校验：'+'；'.join(errors))
    result['scenario_composition']={'base_proposal_sha256':object_hash(base),'manifest_sha256':object_hash(manifest),'changed_scenes':sorted([list(x) for x in seen]),'status':'draft'}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('run','base','manifest','output'):p.add_argument('--'+key,required=True)
    args=p.parse_args()
    try:
        target=Path(args.output)
        if target.exists():raise ValueError('输出必须为新文件，不覆盖基础提案')
        bundle=load_bundle(args.run);assert_current_sources(bundle['payload'])
        result=compose(bundle,read_json(args.base),read_json(args.manifest))
        target.parent.mkdir(parents=True,exist_ok=True);write_json(target,result)
        print(json.dumps({'output':str(target),'items':len(result['assessments']),'status':'draft'},ensure_ascii=False))
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print('ERROR: '+str(exc));return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
