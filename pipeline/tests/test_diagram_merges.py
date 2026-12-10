"""Synthetic branch/merge regressions; no business source documents included."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from business_diagram import geometry_issues, plan_page


def model(nodes, edges):
    return {'item_text':'合成分工场景','page_name':'合成','completeness':'partial',
            'lanes':[{'lane_id':x,'name':x} for x in sorted({n[1] for n in nodes})],
            'nodes':[{'node_id':i,'lane_id':lane,'type':kind,'label':label} for i,lane,kind,label in nodes],
            'edges':[{'edge_id':str(i),'source':a,'target':b,'label':label} for i,(a,b,label) in enumerate(edges)]}


class MergeGeometryTests(unittest.TestCase):
    def check_model(self, value):
        before=copy.deepcopy(value)
        plan=plan_page(value)
        self.assertEqual([],geometry_issues(plan))
        self.assertEqual(before,value)
        self.assertEqual({e['edge_id'] for e in value['edges']},set(plan['routes']))
        for edge in value['edges']:
            if edge['label'] in ('是','否'):
                self.assertEqual(edge['label'],plan['routes'][edge['edge_id']]['label'])
                self.assertIsNotNone(plan['routes'][edge['edge_id']]['label_box'])

    def test_decision_bypass_leaves_nearer_cross_lane_handoff_open(self):
        self.check_model(model([
            ('D','L2','decision','需要复核？'),('A','L2','activity','通知复核'),
            ('B','L1','activity','专家复核'),('C','L2','activity','形成报告')],
            [('D','A','是'),('D','C','否'),('A','B',''),('B','C','')]))

    def test_separate_evaluation_scopes_merge_without_shared_stubs(self):
        self.check_model(model([
            ('A','L1','activity','地方评价'),('B','L1','activity','报送评价'),
            ('C','L2','activity','本级项目评价'),('D','L2','activity','机构评价'),
            ('E','L2','activity','汇总结果'),('F','L3','activity','审定结果')],
            [('A','B',''),('B','E',''),('C','E',''),('D','E',''),('E','F','')]))

    def test_category_branches_rejoin_before_cross_lane_report(self):
        self.check_model(model([
            ('D','L1','decision','属于延续？'),('A','L2','activity','书面审查'),
            ('B','L1','activity','通知现场核查'),('C','L2','activity','现场核查'),
            ('E','L2','activity','形成意见'),('F','L2','activity','报送报告'),
            ('G','L1','activity','综合评定')],
            [('D','A','是'),('D','B','否'),('B','C',''),('A','E',''),('C','E',''),('E','F',''),('F','G','')]))


if __name__=='__main__':unittest.main()
