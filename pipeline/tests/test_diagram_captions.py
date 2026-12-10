import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from business_diagram import drawio_page, geometry_issues, plan_page


class CaptionTests(unittest.TestCase):
    def test_narrow_single_lane_long_title_reserves_height_before_business_nodes(self):
        model={'item_text':'负责权限内公路工程建设市场准入管理','page_name':'行业审查',
               'scenario':'工作交接表所述季度行业审查；到转送住建厅为止，不代表住建厅许可全流程',
               'lanes':[{'lane_id':'L1','name':'厅基本建设监管处'}],
               'nodes':[{'node_id':'N1','lane_id':'L1','type':'activity','label':'汇总申报'}],
               'edges':[],'completeness':'partial'}
        root=ET.Element('mxfile')
        plan=drawio_page(root,model,1)
        cells={c.get('id'):c for c in root.iter('mxCell')}
        def extent(name):
            g=cells[name].find('mxGeometry')
            return float(g.get('y')),float(g.get('height'))
        title_y,title_h=extent('title');status_y,status_h=extent('status')
        lane_y,lane_h=extent('head-L1');node_y,_=extent('N1')
        self.assertGreater(title_h,76)
        self.assertGreaterEqual(status_y,title_y+title_h)
        self.assertGreaterEqual(lane_y,status_y+status_h)
        self.assertGreater(node_y,lane_y+lane_h)
        self.assertEqual([],geometry_issues(plan))

    def test_return_loop_does_not_cross_forward_branch_or_initial_submission(self):
        model={'item_text':'信用评价','scenario':'录入、退回修改与年度评价',
               'lanes':[{'lane_id':'L1','name':'录入单位'},{'lane_id':'L2','name':'审核单位'}],
               'completeness':'complete','nodes':[],'edges':[]}
        for i,lane,kind,label in [(1,'L1','activity','录入信用行为'),(2,'L2','activity','审核'),
                                   (3,'L2','decision','是否需要修改'),(4,'L1','activity','修改后重新提交'),
                                   (5,'L1','activity','上报年度评价'),(6,'L2','activity','审核年度评价')]:
            model['nodes'].append({'node_id':f'N{i}','lane_id':lane,'type':kind,'label':label})
        for i,(source,target,label) in enumerate([(1,2,''),(2,3,''),(3,4,'是'),(4,2,''),(3,5,'否'),(5,6,'')],1):
            model['edges'].append({'edge_id':f'E{i}','source':f'N{source}','target':f'N{target}','label':label})
        self.assertEqual([],geometry_issues(plan_page(model)))
