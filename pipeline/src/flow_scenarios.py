"""Explicit scenario partitions and scoped entrances; never infer business links."""
from __future__ import annotations
import copy
import re
from research_sources import object_hash


def structure_errors(value):
    errors=[]
    nodes=value.get('nodes',[]);edges=value.get('edges',[])
    if not isinstance(nodes,list) or not all(isinstance(n,dict) for n in nodes):
        return ['场景节点必须为对象列表']
    if any(not isinstance(n.get('node_id'),str) or not n['node_id'] for n in nodes):
        return ['场景节点ID须为非空文本']
    if not isinstance(edges,list) or not all(isinstance(e,dict) for e in edges):
        return ['场景连线必须为对象列表']
    if any(not isinstance(e.get(k),str) for e in edges for k in ('source','target')):
        return ['场景连线端点须为文本']
    ids={n['node_id'] for n in nodes}
    flows=value.get('flows')
    if flows is not None:
        if not isinstance(flows,list) or not flows or not all(isinstance(f,dict) for f in flows):
            return ['flows 必须为非空场景对象列表']
        flow_ids=[];members=[];owner={}
        for f in flows:
            fid=f.get('flow_id');flow_ids.append(fid)
            if not isinstance(fid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',fid):errors.append('flow_id 须为稳定的字母、数字、连字符或下划线标识')
            if not isinstance(f.get('title'),str) or not 1<=len(f['title'].strip())<=80:errors.append('场景 title 须为1至80字')
            if not isinstance(f.get('scenario'),str) or not 1<=len(f['scenario'].strip())<=100:errors.append('场景 scenario 须为1至100字')
            if 'process_narrative' in f and not isinstance(f['process_narrative'],str):errors.append('场景流程说明须为文本')
            ns=f.get('node_ids')
            if not isinstance(ns,list) or not all(isinstance(i,str) for i in ns):
                errors.append('场景 node_ids 须为节点ID列表');continue
            members.extend(ns)
            for nid in ns:owner[nid]=fid
        if any(not isinstance(x,str) for x in flow_ids) or len(set(str(x) for x in flow_ids))!=len(flow_ids):errors.append('场景ID缺失或重复')
        if len(members)!=len(set(members)) or set(members)!=ids:errors.append('场景须恰好覆盖全部节点一次，不能漏项、重叠或引用不存在节点')
        for edge in edges:
            if isinstance(edge,dict) and owner.get(edge.get('source'))!=owner.get(edge.get('target')):errors.append('不同场景之间不能直接连线；共同步骤须在相应场景中明确表达')
    scopes=value.get('entry_scopes',[])
    if not isinstance(scopes,list) or not all(isinstance(s,dict) for s in scopes):return errors+['entry_scopes 必须为对象列表']
    entrances=[]
    for s in scopes:
        nid=s.get('node_id');entrances.append(nid)
        if not isinstance(nid,str) or nid not in ids:errors.append('并列入口引用不存在节点')
        if not isinstance(s.get('scope'),str) or not s['scope'].strip():errors.append('并列入口须说明适用范围')
        if not isinstance(s.get('evidence_refs'),list) or not s['evidence_refs']:errors.append('并列入口范围须提供原文引用')
    if len(entrances)!=len(set(str(x) for x in entrances)):errors.append('并列入口重复')
    for n in nodes:
        if 'branch_mode' in n and n['branch_mode']!='by-scope':errors.append('branch_mode 只支持明确的 by-scope 分工')
        if n.get('branch_mode')=='by-scope':
            outgoing=[e for e in edges if e.get('source')==n.get('node_id')]
            labels=[e.get('scope_label') for e in outgoing]
            if n.get('node_type','activity')!='activity' or len(outgoing)<2:errors.append('按范围分工须由活动节点指向至少两个有依据的去向')
            if any(not isinstance(s,str) or not 1<=len(s.strip())<=20 for s in labels) or len(set(str(s) for s in labels))!=len(labels):errors.append('范围分工连线须有各不相同的1至20字 scope_label')
            if any(not e.get('evidence_refs') for e in outgoing):errors.append('范围分工的每条去向必须有引用')
        if 'phase' in n and (not isinstance(n['phase'],str) or not 1<=len(n['phase'].strip())<=40):errors.append('业务阶段 phase 须为1至40字')
    return errors


def scoped_graph(graph, flow):
    selected=set(flow['node_ids'])
    result=copy.deepcopy({k:v for k,v in graph.items() if k not in ('workflow_sha256','flows','entry_scopes')})
    result['nodes']=[copy.deepcopy(n) for n in graph['nodes'] if n['node_id'] in selected]
    result['edges']=[copy.deepcopy(e) for e in graph['edges'] if e['source'] in selected and e['target'] in selected]
    result['scenario']=flow['scenario']
    result['process_narrative']=flow.get('process_narrative',graph['process_narrative'])
    scopes=[copy.deepcopy(s) for s in graph.get('entry_scopes',[]) if s['node_id'] in selected]
    if scopes:result['entry_scopes']=scopes
    used={r['candidate_id'] for e in result['nodes']+result['edges']+scopes for r in e['evidence_refs']}
    result['evidence_catalog']={k:v for k,v in result['evidence_catalog'].items() if k in used}
    bases={n['claim_basis'] for n in result['nodes']}
    result['process_basis']='observed' if bases=={'observed'} else 'mixed' if 'observed' in bases else 'regulatory' if 'regulatory' in bases else 'unknown'
    result['workflow_sha256']=object_hash(result)
    return result


def assessment_for_model(assessment, model):
    """Use a page's frozen graph rather than all nodes of its parent matter."""
    graph=model['workflow_evidence']
    return {**assessment,'nodes':graph['nodes'],'edges':graph['edges'],
            'scenario':graph.get('scenario',''),'proposed_process':graph['process_narrative']}


def page_key(model):return model['item_id'],model.get('flow_id','')


def group_models(models):
    groups={}
    for model in models:groups.setdefault(model['item_id'],[]).append(model)
    return groups
