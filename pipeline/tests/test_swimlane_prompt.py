"""New prompt regressions: real workbook scope, evidenced outcomes and geometry."""
import copy
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from openpyxl import Workbook
from research_sources import file_hash, object_hash, read_workbook, select_workbook_scope
from workflow_evidence import actor_display, build_model, model_evidence_errors
from swimlane_rendering import render_drawio_file, render_svg
from business_diagram import plan_page, geometry_issues


def example(return_loop=False):
    # Synthetic regulation, deliberately not an assertion about any real office.
    quote='项目单位提交材料，市级交通运输部门审核。通过后形成纳入结果；不通过则反馈不予纳入意见并结束。本合成补正场景允许退回项目单位修改后重新提交。'
    refs=[{'candidate_id':'C1','quote':quote}]
    values=[('N1','项目单位','提交材料','待报材料','提交材料','activity'),
            ('N2','市级交通运输部门','是否通过审核？','提交材料','审核结论','decision'),
            ('N3','市级交通运输部门','形成纳入结果','通过结论','纳入清单','activity')]
    if not return_loop:
        values.append(('N4','市级交通运输部门','反馈不予纳入意见','不通过结论','不予纳入意见','activity'))
    nodes=[dict(node_id=i,actor=a,action=b,inputs=c,outputs=d,node_type=t,evidence_kind='direct',claim_basis='regulatory',evidence_refs=copy.deepcopy(refs)) for i,a,b,c,d,t in values]
    edges=[dict(source='N1',target='N2',condition='提交材料',evidence_kind='direct',evidence_refs=copy.deepcopy(refs))]
    for target,label in [('N3','通过'),('N1' if return_loop else 'N4','不通过')]:
        edges.append(dict(source='N2',target=target,condition=label,branch_label=label,evidence_kind='direct',evidence_refs=copy.deepcopy(refs)))
    if return_loop:
        # Give the cycle a distinct evidenced trigger; don't invent one in converter.
        nodes.insert(0,dict(node_id='N0',actor='项目单位',action='收到办理通知',inputs='办理通知',outputs='办理要求',evidence_kind='direct',claim_basis='regulatory',evidence_refs=copy.deepcopy(refs)))
        edges.insert(0,dict(source='N0',target='N1',condition='按通知提交材料',evidence_kind='direct',evidence_refs=copy.deepcopy(refs)))
    graph=dict(version='1.0',item_id='TEST',run_sha256='0'*64,assessment_sha256='1'*64,source_locator='合成!2',process_basis='regulatory',process_narrative=quote,nodes=nodes,edges=edges,
               evidence_catalog={'C1':dict(title='合成规则',locator='line:1',quote=quote,source_kind='official',validity='仅合成测试',document_type='regulation',record_id='')})
    graph['workflow_sha256']=object_hash(graph)
    return build_model({'item_id':'TEST','item_text':'合成补正场景' if return_loop else '合成通过与不予纳入场景'},
                       {'item_id':'TEST','workflow_evidence':graph,'process_narrative':quote,'digital_status':'部分','unresolved_questions':[]},2)


class PromptTests(unittest.TestCase):
    def test_handoff_preserves_graph_and_avoids_node_interiors(self):
        model = example()
        model['nodes'] = [n for n in model['nodes'] if n['node_id'] in ('N1', 'N3')]
        model['edges'] = [{'edge_id': 'handoff', 'source': 'N1', 'target': 'N3',
                           'label': '提交后接收', 'evidence_status': 'inferred'}]
        before = copy.deepcopy(model)
        plan = plan_page(model)
        self.assertEqual([], geometry_issues(plan))
        self.assertEqual({'N1', 'N3'}, set(plan['boxes']))
        self.assertEqual({'handoff'}, set(plan['routes']))
        self.assertGreater(plan['boxes']['N3'][1], plan['boxes']['N1'][1])
        self.assertEqual(before, model)

    def test_diagram_shows_actions_and_preserves_io_in_records_without_mutation(self):
        model = example()
        model['unresolved_questions'] = ['需确认具体接收岗位。']
        before = copy.deepcopy(model)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'测试.drawio'
            render_drawio_file({'models': [model]}, output)
            cells = {c.get('id'): c for c in ET.parse(output).iter('mxCell')}
            text = cells['N1'].get('value').replace('\n', '')
            self.assertEqual('提交材料', text)
            self.assertNotIn('输入：', text)
            self.assertNotIn('需确认具体接收岗位', cells['notes'].get('value'))
            record = output.with_name('测试-逐行工作记录.md').read_text(encoding='utf-8')
            self.assertIn('需确认具体接收岗位', record)
            self.assertIn('合成规则 · line:1', record)
            self.assertIn('引文：', record)
            self.assertIn('输入：待报材料', record)
            self.assertIn('输出：提交材料', record)
            svg_text = ''.join(ET.fromstring(render_svg(model)).itertext())
            self.assertIn('提交材料', svg_text)
            self.assertNotIn('输入：待报材料', svg_text)
        self.assertEqual(before, model)

    def test_scope_detects_headers_and_image_formula_without_modifying_workbook(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'source.xlsx'
            wb=Workbook();ws=wb.active
            ws.append(['泳道图','事项名称','数字化情况','处室'])
            for row in [('=_xlfn.DISPIMG("ID",1)','甲','有','测试处室'),('图乙','乙','待确认（OA）','测试处室'),('无','丙','有','测试处室'),('图丁','丁','无','测试处室'),('图戊','戊','部分','测试处室')]:
                ws.append(row)
            wb.save(p);before=file_hash(p)
            items=read_workbook(p)
            self.assertEqual(before,file_hash(p))
            self.assertTrue(items[0]['original']['has_swimlane'])
            self.assertFalse(items[2]['original']['has_swimlane'])
            self.assertEqual(5,len(select_workbook_scope(items)[0]))
            self.assertEqual(['甲','乙'],[i['item_text'] for i in select_workbook_scope(items,'existing-diagrams')[0]])
            self.assertEqual(['甲','丙'],[i['item_text'] for i in select_workbook_scope(items,'digital')[0]])
            self.assertEqual(3,len(select_workbook_scope(items,'digital',include_pending=True)[0]))
            self.assertEqual(5,len(select_workbook_scope(items,'existing-diagrams',explicit=True)[0]))

    def test_actor_alias_is_narrow_and_source_is_retained(self):
        self.assertEqual('县级交通运输局',actor_display('县级交通运输主管部门'))
        self.assertEqual('县级公路部门',actor_display('县级公路部门'))
        self.assertEqual('综交中心发展协调处',actor_display('中交中心发展协调处'))
        model=example()
        node=next(n for n in model['nodes'] if n['node_id']=='N2')
        self.assertEqual('市级交通运输部门',node['details']['actor'])
        self.assertEqual([],model_evidence_errors(model))

    def test_distinct_outcomes_remain_distinct_and_end_directly_below_each(self):
        model=example()
        self.assertEqual('complete',model['completeness'])
        self.assertEqual(2,sum(n['type']=='end' for n in model['nodes']))
        self.assertEqual({'纳入清单','不予纳入意见'},{n['label'] for n in model['nodes'] if n['type']=='result'})
        plan=plan_page(model)
        pos,routing=plan['boxes'],plan['routes']
        for end in [n for n in model['nodes'] if n['type']=='end']:
            edge=next(e for e in model['edges'] if e['target']==end['node_id'])
            points=routing[edge['edge_id']]['points']
            self.assertEqual(2,len(points))
            self.assertEqual(points[0][0],points[1][0])
            self.assertLess(points[0][1],points[1][1])
        broken=copy.deepcopy(model);broken['nodes'].pop()
        self.assertTrue(model_evidence_errors(broken))

    def test_branch_and_return_geometry_avoids_node_interiors_and_shared_segments(self):
        for model in [example(),example(True)]:
            self.assertEqual('complete',model['completeness'])
            plan=plan_page(model)
            pos,routing=plan['boxes'],plan['routes']
            self.assertEqual([], geometry_issues(plan))
            segments=[]
            for route in routing.values():
                for (x1,y1),(x2,y2) in zip(route['points'],route['points'][1:]):
                    self.assertTrue(x1==x2 or y1==y2)
                    if (x1,y1)==(x2,y2):
                        continue
                    for x,y,w,h in pos.values():
                        hit=(x<x1<x+w and max(min(y1,y2),y)<min(max(y1,y2),y+h)) if x1==x2 else (y<y1<y+h and max(min(x1,x2),x)<min(max(x1,x2),x+w))
                        self.assertFalse(hit,(model['item_text'],route,(x,y,w,h)))
                    for a,b,c,d in segments:
                        overlap=(x1==x2==a==c and max(min(y1,y2),min(b,d))<min(max(y1,y2),max(b,d))) or (y1==y2==b==d and max(min(x1,x2),min(a,c))<min(max(x1,x2),max(a,c)))
                        self.assertFalse(overlap,(route,(a,b,c,d)))
                        crossing=(x1==x2 and b==d and min(a,c)<x1<max(a,c) and min(y1,y2)<b<max(y1,y2)) or (y1==y2 and a==c and min(x1,x2)<a<max(x1,x2) and min(b,d)<y1<max(b,d))
                        self.assertFalse(crossing,(route,(a,b,c,d)))
                    segments.append((x1,y1,x2,y2))

    def test_drawio_keeps_real_orthogonal_style_fonts_and_work_records(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/'测试处室.drawio'
            render_drawio_file({'models':[example(),example(True)]},output)
            root=ET.parse(output).getroot()
            self.assertEqual(2,len(root.findall('diagram')))
            for cell in root.iter('mxCell'):
                style=dict(part.split('=',1) for part in cell.get('style','').split(';') if '=' in part)
                if cell.get('edge')=='1':
                    self.assertEqual('orthogonalEdgeStyle',style['edgeStyle'])
                if cell.get('vertex')=='1' or cell.get('edge')=='1':
                    self.assertGreaterEqual(int(style['fontSize']),24 if cell.get('id')=='title' else 18)
            self.assertIn('系统核对：',output.with_name('测试处室-逐行工作记录.md').read_text(encoding='utf-8'))


if __name__=='__main__':
    unittest.main()
