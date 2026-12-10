"""First-round views must preserve incomplete matters and never advance approval."""
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

import test_workflow_swimlane as fixtures
import preview_stage2


class RoundPreviewTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.SwimlaneIntegrationTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.case = self.fx.case
        self.source = self.fx.stage2(approve=False)
        self.dest = self.fx.fx.root/'first-preview'

    def run_preview(self, source=None, output=None, round_name='first'):
        return preview_stage2.generate(self.case, str(source or self.source), output or self.dest, round_name)

    def test_offline_flow_before_gate2_preserves_case_and_frozen_input(self):
        before={str(p):p.read_bytes() for p in self.case.rglob('*') if p.is_file()}
        result=self.run_preview()
        self.assertFalse(result['gate_changed'])
        self.assertFalse((self.case/'reviews/gate-2-decision.json').exists())
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.case.rglob('*') if p.is_file()})
        artifact=preview_stage2.read(self.dest/'swimlane-preview.json')
        self.assertEqual('无',artifact['models'][0]['digital_status'])
        self.assertEqual(self.source.read_bytes(),(self.dest/'stage2-snapshot.json').read_bytes())
        text=Path(result['drawio']).read_text(encoding='utf-8')
        self.assertIn('第一轮',text)
        self.assertNotIn('已审核逻辑',text)
        self.assertFalse(list(self.dest.glob('*.html')))

    def test_missing_structure_still_gets_page_without_fabricated_chain(self):
        data=preview_stage2.read(self.source)
        data['assessments'][0].pop('workflow_evidence')
        self.source.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        result=self.run_preview()
        model=preview_stage2.read(self.dest/'swimlane-preview.json')['models'][0]
        self.assertEqual(1,result['gap_pages'])
        self.assertEqual([],model['edges'])
        self.assertTrue(all(n['type']=='placeholder' for n in model['nodes']))
        self.assertEqual('partial',model['completeness'])
        self.assertEqual(1,len(ET.parse(result['drawio']).getroot().findall('diagram')))

    def test_disconnected_nodes_are_not_connected_for_appearance(self):
        source=self.fx.stage2(approve=False,partial=True)
        result=self.run_preview(source)
        model=preview_stage2.read(self.dest/'swimlane-preview.json')['models'][0]
        self.assertEqual([],model['edges'])
        self.assertEqual(3,len(model['nodes']))
        self.assertEqual('partial',model['completeness'])
        self.assertEqual(0,result['gap_pages'])

    def test_revoked_stage1_and_changed_upstream_are_rejected(self):
        manifest=preview_stage2.read(self.case/'case.json')
        decision=self.case/manifest['stage_1_approval']
        data=preview_stage2.read(decision);data['decision']='rejected'
        decision.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'批准失效'):self.run_preview()
        self.assertFalse(self.dest.exists())

    def test_second_round_retains_first_bytes_and_rejects_overwrite(self):
        self.run_preview()
        before={p.name:p.read_bytes() for p in self.dest.iterdir()}
        with self.assertRaisesRegex(ValueError,'覆盖'):self.run_preview()
        data=preview_stage2.read(self.source)
        data['assessments'][0]['unresolved_questions'].append('第二轮新增待核问题')
        data['round_context']={'round':2}
        updated=self.source.with_name('second.json')
        updated.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'第二轮合并稿'):self.run_preview(updated,self.dest.parent/'invalid')
        self.run_preview(updated,self.dest.parent/'second-preview','second')
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.dest.iterdir()})

    def test_cannot_write_preview_into_approved_case_locations(self):
        with self.assertRaisesRegex(ValueError,'批准或审核目录'):
            self.run_preview(output=self.case/'stage-3/approved/not-a-real-approval')


if __name__=='__main__':unittest.main()
