"""Two-round integration with two synthetic items, never actual business approvals."""
import copy
import json
import unittest
from pathlib import Path

from openpyxl import load_workbook
import test_evidence_research as fixtures
import evidence_research as research
import workflow_rounds as rounds
from research_to_swimlane import make_artifact
from export_research_package import export_package
from business_terms import normalize_digital


class RoundTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixtures.ResearchTests();self.fx.setUp();self.addCleanup(self.fx.doCleanups)
        book=load_workbook(self.fx.workbook);ws=book.active
        ws.cell(2,5).value=None;ws.cell(2,6).value='无'
        ws.append(['测试处室','负责桥梁验收','负责','开展桥梁竣工验收工作','验收材料交给谁？','有','缺少办理记录'])
        book.save(self.fx.workbook)
        self.fx.doc.write_text('<article><p>主管部门组织安全生产检查并形成检查记录。</p></article>',encoding='utf-8')
        catalog=self.fx.input/'catalog.csv'
        catalog.write_text('path,source_kind,document_type,record_id\nprocedure.html,internal-export,case-record,SAFETY-001\n',encoding='utf-8')
        self.fx.args.input=[];self.fx.args.catalog=[str(catalog)]
        self.run,self.bundle=self.fx.bundle()
        self.proposal=self.fx.proposal(self.bundle)
        a=self.proposal['assessments'][0];a['process_basis']='observed';a['nodes'][0]['claim_basis']='observed';a['unresolved_questions']=[];a['requests']=[]
        second=research.read_json(self.run/'proposal-template.json')['assessments'][1]
        self.proposal['assessments'].append(second)
        self.path=self.run/'proposal.json';research.write_json(self.path,self.proposal)
        self.plan_path=Path(rounds.create_plan(self.run,self.path,self.fx.root/'plans')['plan'])
        self.id1,self.id2=[i['item_id'] for i in self.bundle['payload']['items']]

    def supplement(self):
        doc=self.fx.input/'bridge.html'
        doc.write_text('<article><p>建设单位报送桥梁竣工验收材料，验收单位接收桥梁竣工验收材料并出具验收意见。</p></article>',encoding='utf-8')
        catalog=self.fx.input/'bridge-catalog.csv'
        catalog.write_text('path,source_kind,document_type,record_id\nbridge.html,internal-export,case-record,BRIDGE-001\n',encoding='utf-8')
        self.fx.args.catalog.append(str(catalog))
        run,bundle=self.fx.bundle()
        updates=self.fx.root/'updates.json'
        rounds.template(self.plan_path,run,updates)
        data=research.read_json(updates);a=data['assessments'][0]
        candidate=bundle['payload']['items'][1]['candidates'][0]
        refs=[{'candidate_id':candidate['candidate_id'],'quote':candidate['quote']}]
        a.update(process_basis='observed',proposed_process='建设单位提交验收材料，验收单位接收并出具意见。',change_reason='补入同次桥梁验收记录。',unresolved_questions=[],requests=[])
        a['nodes']=[dict(node_id=nid,actor=actor,action=action,inputs=inputs,outputs=outputs,claim_basis='observed',evidence_kind='direct',evidence_refs=copy.deepcopy(refs)) for nid,actor,action,inputs,outputs in [('N1','建设单位','报送验收材料','项目竣工资料','验收材料'),('N2','验收单位','接收材料并出具意见','验收材料','验收意见')]]
        a['edges']=[dict(source='N1',target='N2',condition='建设单位报送验收材料',evidence_kind='direct',evidence_refs=copy.deepcopy(refs))]
        for r in data['gap_reviews']:
            r.update(disposition='addressed',explanation='新增记录给出提交和接收主体及结果；提出已回应，仍待业务核验。',evidence_refs=copy.deepcopy(refs))
        research.write_json(updates,data)
        return run,bundle,updates

    def test_route_by_workflow_not_digital_and_merge_without_overwriting_ready_item(self):
        plan=rounds.load_plan(self.plan_path)
        self.assertEqual(['ready-for-review','insufficient'],[r['flow_state'] for r in plan['payload']['items']])
        self.assertEqual([False,True],[r['selected_for_round2'] for r in plan['payload']['items']])
        run,bundle,updates=self.supplement();output=self.fx.root/'merged.json'
        result=rounds.merge(self.plan_path,run,updates,output)
        self.assertEqual(1,result['carried_items'])
        merged=research.read_json(output)
        self.assertEqual(self.proposal['assessments'][0],merged['assessments'][0])
        artifact=make_artifact(bundle,merged)
        self.assertEqual(['无','有'],[m['digital_status'] for m in artifact['models']])
        self.assertEqual(['complete','complete'],[m['completeness'] for m in artifact['models']])
        pack=export_package(run,output,self.fx.root/'delivery','合成两轮案例')
        self.assertEqual(2,pack['diagram_pages']);self.assertEqual('draft',pack['status'])
        page=(Path(pack['package_dir'])/'04_依据与待确认/两轮处理.html').read_text(encoding='utf-8')
        self.assertIn('保留第一轮结果',page);self.assertIn('第二轮已处理，待核验',page)
        self.assertEqual(self.proposal,research.read_json(self.path))

    def test_unreviewed_gap_cannot_disappear_and_edited_merge_is_rejected(self):
        run,bundle,updates=self.supplement();data=research.read_json(updates)
        data['gap_reviews'].pop();research.write_json(updates,data)
        with self.assertRaisesRegex(ValueError,'逐条'):
            rounds.merge(self.plan_path,run,updates,self.fx.root/'bad.json')
        template=self.fx.root/'open.json';rounds.template(self.plan_path,run,template)
        opened=research.read_json(template);opened['assessments']=data['assessments'];research.write_json(template,opened)
        output=self.fx.root/'open-merged.json';rounds.merge(self.plan_path,run,template,output)
        proposal=research.read_json(output)
        self.assertIn('验收材料交给谁？',proposal['assessments'][1]['unresolved_questions'])
        proposal['assessments'][1]['unresolved_questions']=[]
        self.assertTrue(any('两轮记录' in e for e in research.validate_proposal(bundle,proposal)))

    def test_stale_plan_and_changes_to_unselected_item_cannot_be_silently_carried(self):
        run,bundle,updates=self.supplement()
        data=research.read_json(updates);data['plan_sha256']='0'*64;research.write_json(updates,data)
        with self.assertRaisesRegex(ValueError,'不匹配'):
            rounds.merge(self.plan_path,run,updates,self.fx.root/'bad.json')
        # Another candidate for the ready safety item now needs explicit review.
        added=self.fx.input/'safety2.txt';added.write_text('主管部门开展安全生产检查并报送安全生产整改通知。',encoding='utf-8')
        self.fx.args.input=[str(added)]
        run,bundle=self.fx.bundle();fresh=self.fx.root/'fresh.json';rounds.template(self.plan_path,run,fresh)
        with self.assertRaisesRegex(ValueError,'追加复核'):
            rounds.merge(self.plan_path,run,fresh,self.fx.root/'bad2.json')

    def test_missing_quote_cannot_close_gap_and_partial_digital_is_not_yes(self):
        self.assertEqual('部分',normalize_digital('部分数字化'))
        run,bundle,updates=self.supplement();data=research.read_json(updates)
        data['gap_reviews'][0]['evidence_refs']=[];research.write_json(updates,data)
        with self.assertRaisesRegex(ValueError,'原文引用'):
            rounds.merge(self.plan_path,run,updates,self.fx.root/'bad.json')

    def test_changed_workbook_requires_new_first_round(self):
        book=load_workbook(self.fx.workbook);book.active.cell(2,6).value='部分数字化';book.save(self.fx.workbook)
        run,bundle=self.fx.bundle()
        with self.assertRaisesRegex(ValueError,'重建第一轮'):
            rounds.template(self.plan_path,run,self.fx.root/'changed.json')


if __name__=='__main__': unittest.main()
