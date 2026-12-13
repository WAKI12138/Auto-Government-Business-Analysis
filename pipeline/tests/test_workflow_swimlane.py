"""Evidence-to-swimlane integration tests using synthetic cases only."""
import contextlib
import copy
import io
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import test_evidence_research as fixtures
import evidence_research as research
import build_stage3_baseline
import render_drawio
import research_to_swimlane
import review_stage2
import review_stage3
import validate_stage2
import validate_stage3
import workflow_rounds
from workflow_evidence import build_model, pack_workflow, model_evidence_errors


class SwimlaneIntegrationTests(unittest.TestCase):
    def test_approved_gate_requires_current_human_confirmation_phrase(self):
        base = self.stage2(approve=False)
        with self.assertRaisesRegex(ValueError, '明确的'):
            review_stage2.decide(Namespace(case_dir=str(self.case),
                                           draft=base.relative_to(self.case).as_posix(),
                                           decision='approved', reviewer='synthetic-test-reviewer',
                                           comments='Synthetic only', confirmation_text=None))

    def test_stage2_default_export_uses_current_department(self):
        import export_stage2_excel
        from openpyxl import load_workbook
        self.stage2()
        department = '合成测试检查处'
        (self.case / 'inputs').mkdir(exist_ok=True)
        research.write_json(self.case / 'inputs/responsibilities.json', {
            'organization': {'department_name': department},
            'responsibilities': [{'responsibility_id': 'R001', 'source_text': '监督普通公路安全生产工作'}],
        })
        with patch.object(sys, 'argv', ['export_stage2_excel.py', str(self.case)]), contextlib.redirect_stdout(io.StringIO()):
            export_stage2_excel.main()
        output = self.case / 'deliverables' / f'{department}-第二部分人工审核稿.xlsx'
        self.assertTrue(output.is_file())
        workbook = load_workbook(output)
        self.addCleanup(workbook.close)
        self.assertEqual(export_stage2_excel.HEADERS, [cell.value for cell in workbook.active[1]])
        self.assertEqual(department, workbook.active['A2'].value)

    def test_scenario_survives_evidence_and_rendering_and_cannot_be_widened(self):
        from swimlane_rendering import render_svg, work_record
        proposal = copy.deepcopy(self.proposal)
        proposal['assessments'][0]['scenario'] = '仅测试项目整改主线，不含其他专项'
        artifact = research_to_swimlane.make_artifact(self.bundle, proposal)
        model = artifact['models'][0]
        self.assertEqual(proposal['assessments'][0]['scenario'], model['scenario'])
        self.assertEqual(model['scenario'], model['workflow_evidence']['scenario'])
        self.assertIn(model['scenario'], render_svg(model))
        self.assertIn(model['scenario'], work_record(model))
        model['scenario'] = '全部专项'
        self.assertTrue(model_evidence_errors(model))
        proposal['assessments'][0]['scenario'] = ['invalid']
        self.assertTrue(research.validate_proposal(self.bundle, proposal))

    def setUp(self):
        self.fx = fixtures.ResearchTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.case = self.fx.make_case()
        (self.case/'reviews').mkdir()
        self.fx.doc.write_text('<article><p>检查处发出安全生产整改通知；经营单位收到通知后提交整改报告；检查处收到整改报告后现场复查并形成复查记录。</p></article>', encoding='utf-8')
        manifest = self.fx.input/'catalog.csv'
        manifest.write_text('path,source_kind,document_type,record_id\nprocedure.html,internal-export,case-record,TEST-001\n', encoding='utf-8')
        self.fx.args.case, self.fx.args.workbook = str(self.case), None
        self.fx.args.input, self.fx.args.catalog = [], [str(manifest)]
        self.run, self.bundle = self.fx.bundle()
        self.proposal = self.fx.proposal(self.bundle)
        a = self.proposal['assessments'][0]
        a['process_basis'] = 'observed'
        a['proposed_process'] = '检查处通知整改，经营单位提交报告，检查处复查留存记录。'
        c = self.bundle['payload']['items'][0]['candidates'][0]
        refs = [{'candidate_id': c['candidate_id'], 'quote': c['quote']}]
        a['nodes'] = [dict(node_id=nid, actor=actor, action=action, inputs=inputs, outputs=outputs,
                           claim_basis='observed', evidence_kind='direct', evidence_refs=copy.deepcopy(refs))
                      for nid, actor, action, inputs, outputs in [
                          ('N1','检查处','发出整改通知','安全生产检查事项','整改通知'),
                          ('N2','经营单位','提交整改报告','整改通知','整改报告'),
                          ('N3','检查处','现场复查并形成记录','整改报告','复查记录')]]
        a['edges'] = [dict(source='N1',target='N2',condition='经营单位收到整改通知',evidence_kind='direct',evidence_refs=copy.deepcopy(refs)),
                      dict(source='N2',target='N3',condition='检查处收到整改报告',evidence_kind='direct',evidence_refs=copy.deepcopy(refs))]
        self.assertEqual([], research.validate_proposal(self.bundle,self.proposal))
        self.proposal_path=self.run/'proposal.json'
        research.write_json(self.proposal_path,self.proposal)

    def stage2(self, approve=True, partial=False):
        proposal=copy.deepcopy(self.proposal)
        if partial:
            proposal['assessments'][0]['edges']=[]
        result=research.export_stage2(self.bundle,proposal)
        path=Path(result['stage2_candidate'])
        # Synthetic human confirmation of offline operation; do not filter it
        # from Stage 3 just because it has no business system.
        data=research.read_json(path)
        data['assessments'][0]['digital_status']='无'
        data['assessments'][0]['human_additions']=['测试业务人员确认：线下报送，无业务系统。']
        path=path.with_name('offline-review.json')
        research.write_json(path,data)
        if approve:
            args=Namespace(case_dir=str(self.case),draft=path.relative_to(self.case).as_posix(),decision='approved',reviewer='synthetic-test-reviewer',comments='Synthetic test only',confirmation_text='批准 Gate 2，合成测试')
            with contextlib.redirect_stdout(io.StringIO()):
                review_stage2.decide(args)
                review_stage2.freeze(Namespace(case_dir=str(self.case)))
        return path

    def test_two_round_merge_preserves_partial_digital_through_formal_stage3(self):
        base=self.stage2(approve=False)
        data=research.read_json(base)
        data['assessments'][0]['digital_status']='部分'
        data['assessments'][0]['human_additions']=['合成测试：仅报送环节使用系统，检查与复查线下办理。']
        research.write_json(base,data)
        iid=self.proposal['assessments'][0]['item_id']
        plan=workflow_rounds.create_plan(self.run,self.proposal_path,self.fx.root/'rounds',[iid])
        update=self.fx.root/'round-update.json'
        workflow_rounds.template(plan['plan'],self.run,update)
        merged=self.fx.root/'round-merged.json'
        workflow_rounds.merge(plan['plan'],self.run,update,merged)
        exported=research.export_stage2(self.bundle,research.read_json(merged),base.relative_to(self.case).as_posix())
        candidate=Path(exported['stage2_candidate'])
        new=research.read_json(candidate)
        self.assertEqual('部分',new['assessments'][0]['digital_status'])
        self.assertEqual(data['assessments'][0]['human_additions'],new['assessments'][0]['human_additions'])
        self.assertEqual(2,new['round_context']['round'])
        with contextlib.redirect_stdout(io.StringIO()):
            review_stage2.decide(Namespace(case_dir=str(self.case),draft=candidate.relative_to(self.case).as_posix(),decision='approved',reviewer='synthetic-test-reviewer',comments='Synthetic test only',confirmation_text='批准 Gate 2，合成测试'))
            review_stage2.freeze(Namespace(case_dir=str(self.case)))
        draft=self.build()
        self.assertEqual('部分',research.read_json(draft)['models'][0]['digital_status'])
        self.assertEqual([],validate_stage3.validate(self.case,draft)[0])

    def test_new_stage3_rejects_missing_structured_flow_instead_of_using_legacy_template(self):
        base=self.stage2(approve=False)
        data=research.read_json(base);data['assessments'][0].pop('workflow_evidence')
        research.write_json(base,data)
        with contextlib.redirect_stdout(io.StringIO()):
            review_stage2.decide(Namespace(case_dir=str(self.case),draft=base.relative_to(self.case).as_posix(),decision='approved',reviewer='synthetic-test-reviewer',comments='Synthetic only',confirmation_text='批准 Gate 2，合成测试'))
            review_stage2.freeze(Namespace(case_dir=str(self.case)))
        with self.assertRaisesRegex(ValueError,'缺少统一流程结构'):
            self.build()

    def test_prepare_binds_digital_base_and_export_reuses_it_without_reset(self):
        base=self.stage2(approve=False)
        data=research.read_json(base);data['assessments'][0]['digital_status']='部分'
        research.write_json(base,data)
        self.fx.args.base_stage2=base.relative_to(self.case).as_posix()
        run,bundle=self.fx.bundle()
        self.assertEqual('部分',bundle['payload']['items'][0]['original']['digital_status'])
        proposal=self.fx.proposal(bundle)
        exported=research.export_stage2(bundle,proposal)
        new=research.read_json(exported['stage2_candidate'])
        self.assertEqual('部分',new['assessments'][0]['digital_status'])
        data['assessments'][0]['digital_status']='有';research.write_json(base,data)
        with self.assertRaisesRegex(ValueError,'数字化底稿已变更'):
            research.assert_current_sources(bundle['payload'])

    def build(self):
        out=io.StringIO()
        with patch.object(sys,'argv',['build_stage3_baseline.py',str(self.case)]),contextlib.redirect_stdout(out):
            build_stage3_baseline.main()
        return Path(json.loads(out.getvalue())['output'])

    def test_internal_offline_case_round_trip_to_approved_drawio(self):
        self.stage2()
        # Frozen structure is self-contained, independent of the research folder.
        (self.run/'bundle.json').unlink()
        draft=self.build()
        data=research.read_json(draft)
        model=data['models'][0]
        self.assertEqual('无',model['digital_status'])
        self.assertEqual('complete',model['completeness'])
        self.assertEqual({'检查处','经营单位'},{l['name'] for l in model['lanes']})
        self.assertEqual(2,len([e for e in model['edges'] if not e.get('structural')]))
        self.assertEqual('复查记录',next(n['label'] for n in model['nodes'] if n['type']=='result'))
        self.assertTrue(all(c['record_id']=='TEST-001' for c in model['workflow_evidence']['evidence_catalog'].values()))
        self.assertEqual([],validate_stage3.validate(self.case,draft)[0])
        args=Namespace(case_dir=str(self.case),draft=draft.relative_to(self.case).as_posix(),decision='approved',reviewer='synthetic-test-reviewer',comments='Synthetic test only',confirmation_text='批准 Gate 3，合成测试')
        with contextlib.redirect_stdout(io.StringIO()):
            review_stage3.decide(args)
            review_stage3.freeze(Namespace(case_dir=str(self.case)))
            with patch.object(sys,'argv',['render_drawio.py',str(self.case)]):
                render_drawio.main()
        output=self.case/'deliverables/业务泳道图.drawio'
        root=ET.parse(output).getroot()
        self.assertEqual(1,len(root.findall('diagram')))
        self.assertIn('复查记录',output.read_text(encoding='utf-8'))
        self.assertNotIn('养护技术服务处',output.read_text(encoding='utf-8'))

    def test_partial_graph_never_invents_handoffs_or_approval(self):
        self.stage2(partial=True)
        draft=self.build()
        model=research.read_json(draft)['models'][0]
        self.assertEqual('partial',model['completeness'])
        self.assertFalse(model['edges'])
        self.assertFalse(any(n['type'] in ('start','end','result') for n in model['nodes']))
        self.assertEqual([],validate_stage3.validate(self.case,draft)[0])
        args=Namespace(case_dir=str(self.case),draft=draft.relative_to(self.case).as_posix(),decision='approved',reviewer='test',comments='test')
        with self.assertRaisesRegex(ValueError,'缺证'):
            review_stage3.decide(args)

    def test_first_round_partial_gate3_is_versioned_and_renderable(self):
        self.stage2(partial=True)
        draft=self.build()
        args=Namespace(case_dir=str(self.case),draft=draft.relative_to(self.case).as_posix(),decision='approved',reviewer='test',comments='第一轮当前材料版本审核',confirmation_text='批准第一轮 Gate 3，当前材料版本',round_name='first')
        with contextlib.redirect_stdout(io.StringIO()):
            review_stage3.decide(args)
            review_stage3.freeze(Namespace(case_dir=str(self.case)))
            with patch.object(sys,'argv',['render_drawio.py',str(self.case)]):
                render_drawio.main()
        manifest=research.read_json(self.case/'case.json')
        self.assertEqual('first-round',manifest['stage_3_approval_scope'])
        output=self.case/'deliverables/业务泳道图-第一轮.drawio'
        self.assertTrue(output.exists())

    def test_stage2_merge_preserves_digital_data_and_embeds_graph(self):
        base=self.stage2(approve=False)
        before=base.read_bytes()
        result=research.export_stage2(self.bundle,self.proposal,base.relative_to(self.case).as_posix())
        data=research.read_json(result['stage2_candidate'])
        a=data['assessments'][0]
        self.assertEqual('无',a['digital_status'])
        self.assertTrue(a['human_additions'])
        self.assertEqual(3,len(a['workflow_evidence']['nodes']))
        self.assertEqual(before,base.read_bytes())
        self.assertEqual([],validate_stage2.validate(self.case,Path(result['stage2_candidate']))[0])

    def test_changed_narrative_cannot_reuse_old_graph(self):
        draft=self.stage2(approve=False)
        data=research.read_json(draft)
        data['assessments'][0]['process_narrative']='改为由中心审批。'
        research.write_json(draft,data)
        self.assertTrue(any('不一致' in e for e in validate_stage2.validate(self.case,draft)[0]))

    def test_revoked_gate2_blocks_diagram_generation(self):
        self.stage2()
        decision=self.case/'reviews/gate-2-decision.json'
        data=research.read_json(decision);data['decision']='rejected';research.write_json(decision,data)
        with self.assertRaisesRegex(ValueError,'批准'):
            self.build()

    def test_invented_structural_edge_or_renamed_actor_rejected(self):
        self.stage2()
        draft=self.build()
        model=research.read_json(draft)['models'][0]
        forged=copy.deepcopy(model)
        forged['edges'].append({'edge_id':'fake','source':'N1','target':'N3','label':'自动批准','structural':True})
        self.assertTrue(model_evidence_errors(forged))
        forged=copy.deepcopy(model);forged['lanes'][0]['name']='厅审批处'
        self.assertTrue(model_evidence_errors(forged))

    def test_preview_uses_shared_models_without_mutating_gates(self):
        before=(self.case/'case.json').read_bytes()
        result=research_to_swimlane.generate(self.run,self.proposal_path)
        self.assertEqual(before,(self.case/'case.json').read_bytes())
        self.assertFalse((self.case/'reviews/gate-2-decision.json').exists())
        self.assertTrue(Path(result['drawio']).is_file())
        self.assertIn('待审核草稿',Path(result['html']).read_text(encoding='utf-8'))
        second=research_to_swimlane.generate(self.run,self.proposal_path)
        self.assertEqual(result['output_dir'],second['output_dir'])
        changed=copy.deepcopy(self.proposal);changed['run_sha256']='0'*64
        research.write_json(self.proposal_path,changed)
        with self.assertRaisesRegex(ValueError,'过期'):
            research_to_swimlane.generate(self.run,self.proposal_path)

    def test_evidenced_decision_return_preserves_both_branches(self):
        self.fx.doc.write_text('<article><p>检查处发出安全生产整改通知；经营单位收到通知后提交整改报告；检查处复查整改是否到位，通过则形成确认记录，不通过则退经营单位补充整改并重新提交报告。</p></article>',encoding='utf-8')
        self.run,self.bundle=self.fx.bundle()
        self.proposal['run_sha256']=self.bundle['run_sha256']
        a=self.proposal['assessments'][0]
        c=self.bundle['payload']['items'][0]['candidates'][0]
        refs=[{'candidate_id':c['candidate_id'],'quote':c['quote']}]
        a['proposed_process']='检查处通知整改，经营单位提交报告，检查处复查；通过则形成确认记录，不通过退经营单位整改并重新提交。'
        a['nodes'][2].update(action='整改是否到位？',outputs='复查结论',node_type='decision')
        a['nodes'].append(dict(node_id='N4',actor='检查处',action='形成确认记录',inputs='复查通过结论',outputs='确认记录',claim_basis='observed',evidence_kind='direct',evidence_refs=copy.deepcopy(refs)))
        a['edges'] += [dict(source='N3',target='N4',condition='复查通过',branch_label='通过',evidence_kind='direct',evidence_refs=copy.deepcopy(refs)),
                       dict(source='N3',target='N2',condition='复查不通过，经营单位补充整改后重新提交报告',branch_label='不通过',evidence_kind='direct',evidence_refs=copy.deepcopy(refs))]
        for entity in a['nodes']+a['edges']:
            entity['evidence_refs']=copy.deepcopy(refs)
        self.assertEqual([],research.validate_proposal(self.bundle,self.proposal))
        self.stage2()
        draft=self.build()
        model=research.read_json(draft)['models'][0]
        self.assertEqual('complete',model['completeness'])
        self.assertEqual('decision',next(n['type'] for n in model['nodes'] if n['node_id']=='N3'))
        self.assertEqual({'通过','不通过'},{e['label'] for e in model['edges'] if e['source']=='N3'})
        self.assertEqual([],validate_stage3.validate(self.case,draft)[0])


if __name__=='__main__':
    unittest.main()
