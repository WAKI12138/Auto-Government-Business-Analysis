"""Synthetic regressions for scene composition and evidenced parallel scopes."""
import copy
import csv
import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
import test_evidence_research as fixtures
import test_workflow_swimlane as swimfixtures
import evidence_research as research
from compose_scenarios import compose
from research_sources import object_hash
from research_to_swimlane import make_artifact
from workflow_evidence import model_evidence_errors
from workflow_rounds import plan_payload,create_plan,load_plan
from delivery_tables import build_tables
from export_research_package import export_package
from business_diagram import plan_page,geometry_issues
from swimlane_rendering import render_drawio_file
import validate_stage3


def extra_scene(bundle,proposal):
    a=proposal['assessments'][0]
    return {'run_sha256':bundle['run_sha256'],'base_proposal_sha256':object_hash(proposal),
            'changes':[{'item_id':a['item_id'],'flow_id':'second','mode':'add','reason':'合成场景回归测试',
                        'retain_base_as':{'flow_id':'first','title':'常规检查','scenario':'常规检查范围'},
                        'title':'专项检查','scenario':'专项检查范围','process_narrative':'主管部门组织专项检查。',
                        'nodes':copy.deepcopy(a['nodes']),'edges':copy.deepcopy(a['edges'])}]}


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixtures.ResearchTests();self.fx.setUp();self.addCleanup(self.fx.doCleanups)
        self.run,self.bundle=self.fx.bundle();self.base=self.fx.proposal(self.bundle)

    def test_compose_preserves_base_and_exports_all_scenes_with_distinct_scope(self):
        before=copy.deepcopy(self.base);manifest=extra_scene(self.bundle,self.base)
        proposal=compose(self.bundle,self.base,manifest)
        self.assertEqual(before,self.base)
        self.assertEqual(before['assessments'][0]['nodes'][0],proposal['assessments'][0]['nodes'][0])
        art=make_artifact(self.bundle,proposal)
        self.assertEqual(2,len(art['models']))
        self.assertEqual(['first','second'],[m['flow_id'] for m in art['models']])
        self.assertTrue(all(not model_evidence_errors(m) for m in art['models']))
        tables=build_tables(self.bundle,proposal,art)
        for _,headers,rows in tables:
            self.assertEqual(['常规检查范围','专项检查范围'],[r[headers.index('本图场景范围')] for r in rows])
        self.assertEqual(1,len(plan_payload(self.bundle,proposal)['items']))
        path=self.run/'scene.json';research.write_json(path,proposal)
        plan=create_plan(self.run,path,self.fx.root/'plans');self.assertEqual(1,len(load_plan(plan['plan'])['payload']['items']))
        out=export_package(self.run,path,self.fx.root/'out','合成多场景')
        self.assertEqual(1,out['items']);self.assertEqual(2,out['diagram_pages'])
        self.assertEqual(len(self.base['assessments'][0]['requests']),out['requests'])
        self.assertEqual(1,out['questions'])
        root=Path(out['package_dir'])
        drawio=next((root/'03_泳道图').glob('*.drawio'))
        self.assertEqual(2,len(ET.parse(drawio).getroot().findall('diagram')))
        self.assertIn('专项检查',drawio.read_text(encoding='utf-8'))
        with (root/'04_依据与待确认/清单图形对应.csv').open(encoding='utf-8-sig') as f:self.assertEqual(2,len(list(csv.DictReader(f))))
        altered=copy.deepcopy(art['models'][1]);altered['workflow_evidence']['nodes']=[]
        self.assertTrue(model_evidence_errors(altered))

    def test_replacement_preserves_unselected_scene_and_rejects_stale_or_missing_base(self):
        manifest=extra_scene(self.bundle,self.base)
        bad=copy.deepcopy(manifest);bad['base_proposal_sha256']='bad'
        with self.assertRaisesRegex(ValueError,'当前运行'):compose(self.bundle,self.base,bad)
        bad=copy.deepcopy(manifest);bad['changes'][0].pop('retain_base_as')
        with self.assertRaisesRegex(ValueError,'明确保留'):compose(self.bundle,self.base,bad)
        proposal=compose(self.bundle,self.base,manifest)
        update=copy.deepcopy(manifest);update['base_proposal_sha256']=object_hash(proposal)
        update['changes'][0].update(mode='replace',title='专项检查修订')
        revised=compose(self.bundle,proposal,update)
        self.assertEqual(proposal['assessments'][0]['flows'][0],revised['assessments'][0]['flows'][0])
        self.assertEqual(2,len(make_artifact(self.bundle,revised)['models']))

    def test_parallel_entries_require_explicit_scopes_and_common_downstream(self):
        a=self.base['assessments'][0];n=a['nodes'][0];refs=n['evidence_refs']
        a['nodes']=[dict(copy.deepcopy(n),node_id=i,actor=actor,action=action) for i,actor,action in [('A','市级交通运输局','市管项目评价'),('B','省级评价单位','省管项目评价'),('C','汇总单位','汇总评价结果')]]
        a['edges']=[dict(source=i,target='C',condition='报送评价结果',evidence_kind='direct',evidence_refs=copy.deepcopy(refs)) for i in ['A','B']]
        self.assertEqual('partial',make_artifact(self.bundle,self.base)['models'][0]['completeness'])
        a['entry_scopes']=[dict(node_id=i,scope=scope,evidence_kind='direct',claim_basis='regulatory',evidence_refs=copy.deepcopy(refs)) for i,scope in [('A','市管项目'),('B','省管项目')]]
        model=make_artifact(self.bundle,self.base)['models'][0]
        self.assertEqual('complete',model['completeness'])
        self.assertEqual(2,sum(n['type']=='start' for n in model['nodes']))
        plan=plan_page(model)
        self.assertEqual([],geometry_issues(plan))
        for edge in model['edges']:
            if not edge.get('structural'):
                box=plan['boxes'][edge['source']]
                self.assertGreaterEqual(min(p[1] for p in plan['routes'][edge['edge_id']]['points']),box[1]+box[3])
        a['edges']=[];a['entry_scopes'].append(dict(a['entry_scopes'][0],node_id='C',scope='独立汇总'))
        self.assertEqual('partial',make_artifact(self.bundle,self.base)['models'][0]['completeness'])

    def test_scope_dispatch_labels_survive_and_unlabelled_branch_is_not_complete(self):
        a=self.base['assessments'][0];n=a['nodes'][0];refs=n['evidence_refs']
        a['nodes']=[dict(copy.deepcopy(n),node_id=i,actor=actor,action=action) for i,actor,action in [('A','牵头单位','按范围分发通知'),('B','市级交通运输局','办理市管项目'),('C','省级评价单位','办理省管项目')]]
        a['edges']=[dict(source='A',target=i,condition='适用范围',scope_label=label,evidence_kind='direct',evidence_refs=copy.deepcopy(refs)) for i,label in [('B','市管项目'),('C','省管项目')]]
        self.assertEqual('partial',make_artifact(self.bundle,self.base)['models'][0]['completeness'])
        a['nodes'][0]['branch_mode']='by-scope'
        model=make_artifact(self.bundle,self.base)['models'][0];plan=plan_page(model)
        self.assertEqual('complete',model['completeness'])
        self.assertEqual({'市管项目','省管项目'},{r['label'] for r in plan['routes'].values() if r['label']})
        self.assertEqual([],geometry_issues(plan))
        a['edges'][0].pop('scope_label');self.assertTrue(research.validate_proposal(self.bundle,self.base))

    def test_formal_validator_requires_every_scene_and_unchanged_parent(self):
        fx=swimfixtures.SwimlaneIntegrationTests();fx.setUp();self.addCleanup(fx.doCleanups)
        fx.proposal=compose(fx.bundle,fx.proposal,extra_scene(fx.bundle,fx.proposal))
        fx.stage2();draft=fx.build()
        self.assertEqual([],validate_stage3.validate(fx.case,draft)[0])
        data=research.read_json(draft);data['models'].pop();research.write_json(draft,data)
        self.assertTrue(any('场景页' in e for e in validate_stage3.validate(fx.case,draft)[0]))

    def test_scene_partition_rejects_cross_edges_and_malformed_ids(self):
        proposal=compose(self.bundle,self.base,extra_scene(self.bundle,self.base));a=proposal['assessments'][0]
        a['edges']=[dict(source='N1',target='second__N1',condition='无据串联',evidence_kind='direct',evidence_refs=a['nodes'][0]['evidence_refs'])]
        self.assertTrue(any('不同场景' in e for e in research.validate_proposal(self.bundle,proposal)))
        a['nodes'][0]['node_id']=[];self.assertTrue(research.validate_proposal(self.bundle,proposal))

    def test_round_two_updates_other_matter_without_losing_ready_scenes(self):
        import test_workflow_rounds as rf
        import workflow_rounds as rounds
        fx=rf.RoundTests();fx.setUp();self.addCleanup(fx.doCleanups)
        fx.proposal=compose(fx.bundle,fx.proposal,extra_scene(fx.bundle,fx.proposal))
        research.write_json(fx.path,fx.proposal)
        fx.plan_path=Path(rounds.create_plan(fx.run,fx.path,fx.fx.root/'scene-plans')['plan'])
        self.assertEqual(2,len(rounds.load_plan(fx.plan_path)['payload']['items']))
        run,bundle,updates=fx.supplement();out=fx.fx.root/'scene-merged.json'
        rounds.merge(fx.plan_path,run,updates,out)
        merged=research.read_json(out)
        self.assertEqual(fx.proposal['assessments'][0],merged['assessments'][0])
        models=make_artifact(bundle,merged)['models']
        self.assertEqual(3,len(models));self.assertEqual(2,len({m['item_id'] for m in models}))


if __name__=='__main__':unittest.main()
