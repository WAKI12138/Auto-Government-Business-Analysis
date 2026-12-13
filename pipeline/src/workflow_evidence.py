"""Carry evidence-backed workflow structure across Stage 2 and Stage 3."""
from __future__ import annotations

import copy
import re

from research_sources import object_hash


def pack_workflow(bundle, assessment):
    payload = bundle['payload']
    item = next(i for i in payload['items'] if i['item_id'] == assessment['item_id'])
    candidates = {c['candidate_id']: c for c in item['candidates']}
    documents = {d['document_id']: d for d in payload['documents']}
    refs = {}
    for entity in assessment['nodes'] + assessment['edges'] + assessment.get('entry_scopes',[]):
        for ref in entity['evidence_refs']:
            c = candidates[ref['candidate_id']]
            d = documents[c['document_id']]
            refs[c['candidate_id']] = {
                **copy.deepcopy(c), 'document_sha256': d['sha256'],
                'title': d['metadata']['title'], 'url': d['metadata']['url'],
                'source_kind': d['source_kind'], 'document_type': d['metadata']['document_type'],
                'record_id': d['metadata']['record_id'], 'validity': d['metadata']['validity']}
    graph = {'version': '1.0', 'item_id': assessment['item_id'],
             'run_sha256': bundle['run_sha256'], 'assessment_sha256': object_hash(assessment),
             'source_locator': item['source_locator'], 'process_basis': assessment['process_basis'],
             'process_narrative': assessment['proposed_process'],
             'nodes': copy.deepcopy(assessment['nodes']), 'edges': copy.deepcopy(assessment['edges']),
             'evidence_catalog': refs}
    if assessment.get('scenario'):
        graph['scenario'] = assessment['scenario']
    # Keep page completeness separate from whole-item coverage.  A scoped page
    # may be complete within its stated scenario while the parent matter still
    # has uncovered branches.  The Agent must explicitly confirm that the
    # scenario itself is complete before formal Gate 3 approval.
    graph['coverage'] = {
        'item_coverage': 'partial' if assessment.get('scenario') else 'complete',
        'scenario_complete': bool(assessment.get('scenario_complete', not assessment.get('scenario'))),
        'covered_sections': copy.deepcopy(assessment.get('covered_sections', [])),
        'omitted_sections': copy.deepcopy(assessment.get('omitted_sections', [])),
    }
    for key in ('flows','entry_scopes'):
        if key in assessment:graph[key]=copy.deepcopy(assessment[key])
    return {**graph, 'workflow_sha256': object_hash(graph)}


def workflow_errors(graph, item_id, narrative):
    """The frozen graph must stay aligned with the reviewed narrative and quotes."""
    if not isinstance(graph, dict):
        return ['workflow_evidence 必须为对象']
    errors = []
    if 'scenario' in graph and (not isinstance(graph['scenario'], str) or not graph['scenario'].strip() or len(graph['scenario']) > 100):
        errors.append('流程场景范围无效')
    if graph.get('workflow_sha256') != object_hash({k: v for k, v in graph.items() if k != 'workflow_sha256'}):
        errors.append('流程证据结构哈希不匹配，请重新导出补证提案')
    if graph.get('item_id') != item_id or graph.get('process_narrative') != narrative:
        errors.append('流程证据结构与事项或流程正文不一致，请重新生成节点和连线')
    coverage = graph.get('coverage')
    if coverage is not None:
        if not isinstance(coverage, dict):
            errors.append('流程覆盖说明必须为对象')
        else:
            if coverage.get('item_coverage') not in ('complete', 'partial', 'unknown'):
                errors.append('事项覆盖状态必须为 complete/partial/unknown')
            if not isinstance(coverage.get('scenario_complete'), bool):
                errors.append('场景完整性必须明确为 true 或 false')
            for key in ('covered_sections', 'omitted_sections'):
                if not isinstance(coverage.get(key), list):
                    errors.append(f'流程覆盖说明缺少列表：{key}')
    if not isinstance(graph.get('nodes'), list) or not isinstance(graph.get('edges'), list) or not isinstance(graph.get('evidence_catalog'), dict):
        return errors + ['流程证据结构缺少节点、连线或证据目录']
    ids = [n.get('node_id') for n in graph['nodes'] if isinstance(n, dict)]
    if len(ids) != len(graph['nodes']) or any(not isinstance(i, str) or not i for i in ids):
        return errors + ['流程节点 ID 无效']
    if len(ids) != len(set(ids)):
        errors.append('流程节点 ID 重复')
    from flow_scenarios import structure_errors
    errors.extend(structure_errors(graph))
    if errors:return errors
    for entity in graph['nodes'] + graph['edges'] + graph.get('entry_scopes',[]):
        if not isinstance(entity, dict):
            return errors + ['流程节点或连线不是对象']
        refs = entity.get('evidence_refs')
        if not isinstance(refs, list):
            return errors + ['流程引用必须为列表']
        kind = entity.get('evidence_kind')
        if kind not in ('direct', 'inferred', 'unresolved'):
            errors.append('流程证据性质无效')
        if kind in ('direct', 'inferred') and not refs:
            errors.append('流程节点或连线缺少证据')
        if kind == 'inferred' and not entity.get('inference_note'):
            errors.append('流程推导缺少说明')
        for ref in refs:
            if not isinstance(ref, dict) or not isinstance(ref.get('candidate_id'), str):
                return errors + ['流程引用格式无效']
            c = graph['evidence_catalog'].get(ref['candidate_id'])
            quote = ref.get('quote')
            if not c or not isinstance(quote, str) or not quote or quote not in c['quote']:
                errors.append('流程引用与冻结的证据原文不一致')
            elif entity.get('claim_basis') == 'observed' and (c['source_kind'] != 'internal-export' or c['document_type'] not in ('case-record', 'confirmed-interview') or not c['record_id']):
                errors.append('实际办理节点缺少内网办件或确认记录')
    for node in graph['nodes']:
        if not all(isinstance(node.get(k), str) and node[k].strip() for k in ('actor', 'action', 'inputs', 'outputs', 'claim_basis')):
            errors.append('流程节点缺少主体、动作、输入输出或依据性质')
        elif any(word in node['actor'] for word in ('系统', '平台', '数据库', '项目库')):
            errors.append('流程主体不能是系统、平台或数据库；请填写实际业务单位')
        if node.get('node_type', 'activity') not in ('activity', 'decision', 'placeholder'):
            errors.append('补证节点类型仅支持 activity/decision/placeholder')
    for edge in graph['edges']:
        if edge.get('source') not in ids or edge.get('target') not in ids or not edge.get('condition'):
            errors.append('流程连线端点或条件无效')
        if 'branch_label' in edge and edge['branch_label'] not in ('是', '否', '通过', '不通过'):
            errors.append('判断分支标签须为是/否或通过/不通过')
    return errors


def short(text, size=28):
    return text if len(text) <= size else text[:size-1] + '…'


def workflow_review_lines(graph):
    lines = ['### 供泳道 skill 使用的结构化流程证据', '',
             '流程性质：'+graph['process_basis']+'；来源：'+graph['source_locator'], '']
    for s in graph.get('entry_scopes',[]):
        lines += ['并列入口：'+s['node_id']+'；适用范围：'+s['scope']]
    for n in graph['nodes']:
        lines += [f"- {n['node_id']}｜{n['actor']}：{n['action']}",
                  '  输入：'+n['inputs']+'；输出：'+n['outputs']]
        for ref in n['evidence_refs']:
            c = graph['evidence_catalog'][ref['candidate_id']]
            lines += ['  依据：'+c['title']+' · '+c['locator']+' · '+c['validity'], '  原文：'+ref['quote']]
        if n.get('inference_note'):
            lines += ['  整理说明：'+n['inference_note']]
    for e in graph['edges']:
        lines += [f"- {e['source']} → {e['target']}：{e['condition']}（{e['evidence_kind']}）"]
        for ref in e['evidence_refs']:
            c = graph['evidence_catalog'][ref['candidate_id']]
            lines += ['  交接依据：'+c['title']+' · '+c['locator']+'：'+ref['quote']]
        if e.get('inference_note'):
            lines += ['  整理说明：'+e['inference_note']]
    return lines + ['']


def build_models(item, assessment, row):
    """One matter may have several explicitly partitioned process pages."""
    graph=assessment['workflow_evidence']
    errors=workflow_errors(graph,assessment['item_id'],assessment['process_narrative'])
    if errors:raise ValueError('；'.join(errors))
    if not graph.get('flows'):return [build_model(item,assessment,row)]
    from flow_scenarios import scoped_graph
    result=[]
    for flow in graph['flows']:
        scoped=scoped_graph(graph,flow)
        model=build_model(item,{**assessment,'workflow_evidence':scoped,'process_narrative':scoped['process_narrative']},row)
        model.update(flow_id=flow['flow_id'],flow_title=flow['title'],page_title=flow['title'],
                     page_name=f"行{row}-{flow['flow_id']}-{flow['title']}",
                     parent_workflow_evidence=copy.deepcopy(graph))
        result.append(model)
    return result


def actor_display(value):
    # Presentation aliases only; the quoted source and original actor survive in details.
    actor = re.sub(r'（[^）]*待[核确][^）]*）', '', value).strip().replace('中交中心', '综交中心')
    aliases = {level + suffix: level + '交通运输局'
               for level in ('县级', '市级')
               for suffix in ('交通运输部门', '交通运输主管部门')}
    return aliases.get(actor, actor)


def actor_order(actor):
    # Unknown names retain their source order. Never manufacture a missing level.
    if '厅领导' in actor:
        return 5
    if actor.startswith('县级') or actor in ('项目单位', '项目办', '项目建设单位'):
        return 0
    if actor.startswith('市级'):
        return 1
    if '综交中心' in actor:
        return 2
    if actor.startswith(('厅', '省交通运输厅')):
        return 4
    return 3


def build_model(item, assessment, row):
    """Use supplied edges only. Disconnected evidence stays visibly disconnected."""
    graph = assessment['workflow_evidence']
    errors = workflow_errors(graph, assessment['item_id'], assessment['process_narrative'])
    if errors:
        raise ValueError('；'.join(errors))
    lanes, nodes, edges, lane_keys = [], [], [], {}
    for n in graph['nodes']:
        # Different uncertainty annotations on the same generic authority do
        # not establish different departments; retain them in node details.
        actor = actor_display(n['actor'])
        if actor not in lane_keys:
            lid = f'L{len(lanes)+1}'
            lane_keys[actor] = lid
            lanes.append({'lane_id': lid, 'name': actor})
        nodes.append({'node_id': n['node_id'], 'lane_id': lane_keys[actor], 'type': n.get('node_type', 'activity'),
                      'label': short(n['action']), 'evidence_status': n['evidence_kind'],
                      'source_node_id': n['node_id'], 'details': copy.deepcopy(n)})
    lanes.sort(key=lambda lane: actor_order(lane['name']))
    for index, edge in enumerate(graph['edges'], 1):
        edges.append({'edge_id': f'E{index}', 'source': edge['source'], 'target': edge['target'],
                      'label': edge.get('branch_label') or edge.get('scope_label') or short(edge['condition']), 'evidence_status': edge['evidence_kind'],
                      'source_edge_index': index-1, 'details': copy.deepcopy(edge)})
    issues = []
    ids = [n['node_id'] for n in nodes]
    incoming = {i: [] for i in ids}
    outgoing = {i: [] for i in ids}
    for e in edges:
        incoming[e['target']].append(e['source'])
        outgoing[e['source']].append(e['target'])
    starts = [i for i in ids if not incoming[i]]
    ends = [i for i in ids if not outgoing[i]]
    if not ids:
        issues.append('没有足够证据生成业务节点')
    scopes={s['node_id']:s for s in graph.get('entry_scopes',[])}
    for node in nodes:
        if node['node_id'] in scopes:node['scope_caption']=scopes[node['node_id']]['scope']
    scoped_entries=bool(scopes) and set(scopes)==set(starts)
    if scopes and not scoped_entries:
        issues.append('并列入口说明与实际无入边节点不一致')
    if (len(starts) != 1 and not scoped_entries) or not ends:
        issues.append('缺少统一的场景起止或节点间交接证据；独立职责不强行串联')
    for n in nodes:
        out = [e for e in edges if e['source'] == n['node_id']]
        if n['type'] == 'decision':
            labels = {e['label'] for e in out}
            if len(out) != 2 or not ({'是', '否'} == labels or {'通过', '不通过'} == labels):
                issues.append('判断节点缺少有证据的两条条件分支')
        elif len(out) > 1 and n['details'].get('branch_mode')!='by-scope':
            issues.append('一个活动存在多条去向，需泳道 skill 明确判断或并行语义')
    seen, todo = set(), starts[:] if scoped_entries else starts[:1]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        todo.extend(outgoing[current])
    if seen != set(ids):
        issues.append('节点之间尚未形成同一条可追溯办理链')
    if scoped_entries and len(starts)>1:
        descendants=[]
        for start in starts:
            found=set();queue=[start]
            while queue:
                nid=queue.pop()
                if nid in found:continue
                found.add(nid);queue.extend(outgoing[nid])
            descendants.append(found)
        if not set.intersection(*descendants):
            issues.append('并列入口未汇入共同办理链；应拆为独立场景')
    reached, todo = set(), ends[:]
    while todo:
        current = todo.pop()
        if current in reached:
            continue
        reached.add(current)
        todo.extend(incoming[current])
    if reached != set(ids):
        issues.append('存在无法到达成果的节点或无出口循环')
    if any(any(t in n[k] for t in ('待核', '待确认', '未知')) for n in graph['nodes'] for k in ('actor', 'inputs', 'outputs')):
        issues.append('主体权限、输入或成果仍有待确认字段')
    if any(n['evidence_kind'] == 'unresolved' for n in graph['nodes']) or any(e['evidence_kind'] == 'unresolved' for e in graph['edges']):
        issues.append('业务节点或交接尚缺证据')
    coverage = graph.get('coverage', {})
    if graph.get('scenario') and coverage.get('scenario_complete') is not True:
        issues.append('场景范围虽已限定，但尚未确认该场景内部流程完整；不能标为完整页面')
    if coverage.get('item_coverage') in ('partial', 'unknown'):
        item_coverage_status = coverage.get('item_coverage')
    else:
        item_coverage_status = 'complete'
    if not lanes:
        lanes = [{'lane_id': 'L1', 'name': '责任主体待确认'}]
    # Begin/end merely mark the evidenced chain boundary. The result comes
    # from the terminal node's supplied output, never a generic invented step.
    if not issues:
        def unique(base):
            while base in ids:
                base += '_'
            ids.append(base)
            return base
        for start in starts:
            first=next(n for n in nodes if n['node_id']==start)
            begin_id=unique('BOUNDARY_START')
            nodes=[{'node_id':begin_id,'lane_id':first['lane_id'],'type':'start','label':'开始',
                    'evidence_status':'inferred','structural':True,
                    **({'scope_entry':start} if scoped_entries else {})}]+nodes
            edges.append({'edge_id':f'E{len(edges)+1}','source':begin_id,'target':start,'label':'范围开始','structural':True})
        for terminal in ends:
            last = next(n for n in nodes if n['node_id'] == terminal)
            result_id, end_id = unique('OUTPUT_RESULT'), unique('BOUNDARY_END')
            nodes.extend([{'node_id': result_id, 'lane_id': last['lane_id'], 'type': 'result',
                           'label': short(last['details']['outputs']), 'evidence_status': last['evidence_status'],
                           'source_node_id': last['source_node_id'], 'structural': True,
                           'details': copy.deepcopy(last['details'])},
                          {'node_id': end_id, 'lane_id': last['lane_id'], 'type': 'end', 'label': '结束', 'evidence_status': 'inferred', 'structural': True}])
            for source, target, label in ((last['node_id'], result_id, '输出展示'), (result_id, end_id, '范围结束')):
                edges.append({'edge_id': f'E{len(edges)+1}', 'source': source, 'target': target, 'label': label, 'structural': True})
    return {'item_id': item['item_id'], 'item_text': item['item_text'],
            'page_name': f"行{row}-{item['item_text'][:18]}", 'lanes': lanes, 'nodes': nodes, 'edges': edges,
            'system_notes': assessment.get('system_notes', []),
            'unresolved_questions': list(dict.fromkeys(assessment['unresolved_questions'] + issues)),
            'status': 'draft', 'completeness': 'partial' if issues else 'complete',
            'item_coverage_status': item_coverage_status,
            'model_issues': issues, 'process_basis': graph['process_basis'],
            **({'scenario': graph['scenario']} if graph.get('scenario') else {}),
            **({'entry_scopes':copy.deepcopy(graph['entry_scopes'])} if graph.get('entry_scopes') else {}),
            'digital_status': assessment['digital_status'], 'workflow_evidence': copy.deepcopy(graph)}


def model_evidence_errors(model):
    """Reject lost or altered graph mappings rather than validating only layout."""
    graph = model.get('workflow_evidence')
    if graph is None:
        return []
    parent=model.get('parent_workflow_evidence')
    if parent is not None:
        parent_errors=workflow_errors(parent,model['item_id'],parent.get('process_narrative'))
        if parent_errors:return parent_errors
        matches=[f for f in parent.get('flows',[]) if f['flow_id']==model.get('flow_id')]
        if len(matches)!=1:return ['场景页无法对应上游场景定义']
        from flow_scenarios import scoped_graph
        if scoped_graph(parent,matches[0])!=graph:return ['场景页节点、交接或证据偏离上游场景']
        if model.get('flow_title')!=matches[0]['title'] or model.get('page_title')!=matches[0]['title']:return ['场景页标题偏离上游场景']
    elif model.get('flow_id'):
        return ['场景页缺少完整事项证据结构']
    errors = workflow_errors(graph, model['item_id'], graph.get('process_narrative'))
    if errors:
        return errors
    expected = build_model({'item_id': model['item_id'], 'item_text': model['item_text']},
                           {'item_id': model['item_id'], 'workflow_evidence': graph,
                            'process_narrative': graph['process_narrative'],
                            'digital_status': model.get('digital_status', '待确认'),
                            'unresolved_questions': []}, 0)
    if model.get('scenario') != expected.get('scenario'):
        errors.append('泳道场景范围与补证映射不一致；请回补证提案更新后重建')
    for key in ('lanes', 'nodes', 'edges', 'completeness', 'model_issues', 'item_coverage_status', 'process_basis','entry_scopes'):
        if model.get(key) != expected.get(key):
            errors.append('泳道 ' + key + ' 与补证映射不一致；请回补证提案更新后重建')
    source_nodes = {n['node_id']: n for n in graph['nodes']}
    activity = [n for n in model['nodes'] if not n.get('structural')]
    if {n.get('source_node_id') for n in activity} != set(source_nodes) or len(activity) != len(source_nodes):
        errors.append('泳道节点丢失或重复映射补证节点')
    lanes = {l['lane_id']: l['name'] for l in model['lanes']}
    for n in activity:
        source = source_nodes.get(n.get('source_node_id'))
        if source:
            actor = actor_display(source['actor'])
            if n.get('details') != source or lanes.get(n['lane_id']) != actor or n['label'] != short(source['action']):
                errors.append('泳道节点主体或动作已偏离补证依据，请回补证提案更新')
    business_edges = [e for e in model['edges'] if not e.get('structural')]
    if len(business_edges) != len(graph['edges']):
        errors.append('泳道业务连线丢失或增加了无依据连线')
    for e in business_edges:
        index = e.get('source_edge_index')
        if not isinstance(index, int) or not 0 <= index < len(graph['edges']):
            errors.append('泳道连线缺少来源定位')
            continue
        source = graph['edges'][index]
        if e.get('details') != source or e['source'] != source['source'] or e['target'] != source['target'] or e['label'] != (source.get('branch_label') or source.get('scope_label') or short(source['condition'])):
            errors.append('泳道交接已偏离补证依据')
    return errors
