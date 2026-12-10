#!/usr/bin/env python3
"""Run a reproducible synthetic two-round example without a model, network or approvals."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline/src'))
from openpyxl import Workbook
from evidence_research import prepare,load_bundle,read_json,write_json
from workflow_rounds import create_plan,template,merge
from export_research_package import export_package


def node(nid,actor,action,inputs,outputs,refs):
    return dict(node_id=nid,actor=actor,action=action,inputs=inputs,outputs=outputs,claim_basis='observed',evidence_kind='direct',evidence_refs=copy.deepcopy(refs))


def run_demo(output):
    root=Path(output).resolve()
    if root.exists():
        raise ValueError('演示输出目录已存在，请指定新的空目录，以保留上次结果')
    repo=Path(__file__).resolve().parents[1]
    if root.is_relative_to(repo) or repo.is_relative_to(root):
        raise ValueError('演示目录应放在工程外')
    first=root/'输入材料/第一批';second=root/'输入材料/第二批'
    first.mkdir(parents=True);second.mkdir()
    book=Workbook();ws=book.active;ws.title='合成演示处室'
    ws.append(['处室名称','职责','职能类型','事项','待核验的问题','有没有数字化','流程','泳道图','系统（标号）','系统说明','流程依据'])
    ws.append(['合成演示处室','负责安全生产检查','负责','组织安全生产检查','','无','由检查人员完成检查并形成记录。'])
    ws.append(['合成演示处室','负责桥梁竣工验收','负责','开展桥梁竣工验收','验收材料由谁接收，形成什么结果？','部分数字化','尚缺材料交接依据。'])
    workbook=root/'输入材料/合成事项表.xlsx';book.save(workbook)
    (first/'合成安全检查记录.txt').write_text('【合成测试资料，不是真实政务记录】检查单位组织安全生产检查并形成检查记录。本次线下办理。',encoding='utf-8')
    (first/'目录.csv').write_text('path,title,source_kind,document_type,record_id,validity\n合成安全检查记录.txt,合成安全检查记录,internal-export,case-record,DEMO-SAFETY,待核\n',encoding='utf-8')
    args=Namespace(case=None,workbook=str(workbook),select=[],input=[],catalog=[str(first/'目录.csv')],source_kind='internal-export',as_of='2026-12-07',top=20,output=str(root/'研究记录'))
    run1=Path(prepare(args)['run_dir']);bundle1=load_bundle(run1)
    proposal1=read_json(run1/'proposal-template.json');a,b=proposal1['assessments'];item1,item2=bundle1['payload']['items']
    c=item1['candidates'][0];refs=[dict(candidate_id=c['candidate_id'],quote=c['quote'])]
    a.update(process_basis='observed',proposed_process='检查单位开展检查并形成检查记录。',change_reason='合成资料固定预设，演示第一轮已有充分节点依据。',nodes=[node('N1','检查单位','开展安全生产检查','检查任务','检查记录',refs)],edges=[],unresolved_questions=[],requests=[])
    b.update(change_reason='合成演示：第一轮尚无验收记录。',unresolved_questions=['验收材料由谁接收，形成什么结果？'],requests=[dict(request_id='DEMO-REQUEST-BRIDGE',question='验收材料由谁接收，形成什么结果？',requested_materials=['同次验收的报送及接收办理记录'],search_terms=['桥梁竣工验收','报送','接收'],suggested_holder='验收承办单位（待确认）',status='awaiting-evidence')])
    path1=run1/'proposal.json';write_json(path1,proposal1)
    plan=create_plan(run1,path1,root/'第一轮分流')
    pack1=export_package(run1,path1,root/'第一轮成果','合成演示_第一轮基础梳理')
    (second/'合成桥梁验收记录.txt').write_text('【合成测试资料，不是真实政务记录】建设单位报送桥梁竣工验收材料；验收单位接收桥梁竣工验收材料后出具验收意见。',encoding='utf-8')
    (second/'目录.csv').write_text('path,title,source_kind,document_type,record_id,validity\n合成桥梁验收记录.txt,合成桥梁验收记录,internal-export,case-record,DEMO-BRIDGE,待核\n',encoding='utf-8')
    args.catalog.append(str(second/'目录.csv'))
    run2=Path(prepare(args)['run_dir']);bundle2=load_bundle(run2)
    update_path=root/'第二轮更新.json';template(plan['plan'],run2,update_path)
    updates=read_json(update_path);assessment=updates['assessments'][0]
    c=bundle2['payload']['items'][1]['candidates'][0];refs=[dict(candidate_id=c['candidate_id'],quote=c['quote'])]
    assessment.update(process_basis='observed',proposed_process='建设单位报送材料，验收单位接收后出具意见。',change_reason='合成新增记录给出两主体交接与结果。',nodes=[node('N1','建设单位','报送验收材料','竣工资料','验收材料',refs),node('N2','验收单位','接收材料并出具意见','验收材料','验收意见',refs)],edges=[dict(source='N1',target='N2',condition='建设单位报送验收材料',evidence_kind='direct',evidence_refs=refs)],unresolved_questions=[],requests=[])
    for gap in updates['gap_reviews']:
        gap.update(disposition='addressed',explanation='合成新增记录提供两个主体、材料交接与结果；提出已回应，待人工核验。',evidence_refs=copy.deepcopy(refs))
    write_json(update_path,updates)
    merged_path=run2/'proposal-merged.json';merged=merge(plan['plan'],run2,update_path,merged_path)
    pack2=export_package(run2,merged_path,root/'第二轮成果','合成演示_第二轮补证后统一出图')
    result={'synthetic':True,'model_called':False,'human_approval':False,'first_round':pack1,'routing':plan,'second_round':pack2,'merge':merged,
            'note':'所有正文和分析提案均为固定合成示例，仅验证程序衔接，不证明AI分析质量或真实业务正确性。'}
    write_json(root/'演示结果.json',result)
    from export_research_package import page,link,table,esc
    body='<div class="notice">全部为合成测试资料。未调用模型、未连接OA、未批准任何业务阶段。</div><p>事项一无数字化，但第一轮流程已完整；事项二部分数字化，第一轮缺少流程，第二轮补证后与事项一从同一出口生成两页图。</p>'
    body+='<nav>'+link(Path(pack1['navigation']).relative_to(root),'① 第一轮成果')+link(Path(plan['review']).relative_to(root),'② 第一轮分流')+link(Path(pack2['navigation']).relative_to(root),'③ 第二轮统一成果')+'</nav>'
    body+=table(['事项','第一轮','第二轮','数字化状态'],[[esc('安全生产检查'),esc('可送审'),esc('保持第一轮结果'),esc('无')],[esc('桥梁竣工验收'),esc('暂无法展开'),esc('补入依据，形成流程草稿'),esc('部分数字化，原表保留')]])
    page(root/'00_演示导航.html','两轮梳理 · 合成演示',body,home=None)
    result['navigation']=str(root/'00_演示导航.html')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);args=parser.parse_args()
    print(json.dumps(run_demo(args.output),ensure_ascii=False,indent=2))


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    main()
