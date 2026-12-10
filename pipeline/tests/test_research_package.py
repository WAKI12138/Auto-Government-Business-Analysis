"""Portable delivery packs preserve provenance and draft status."""
import csv
from io import BytesIO
import shutil
import unittest
from openpyxl import load_workbook
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import test_evidence_research as fixtures
import evidence_research as research
import export_research_package as package
from research_sources import file_hash


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if 'href' in values:
            self.links.append(values['href'])
        if 'id' in values:
            self.ids.add(values['id'])


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ResearchTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.run, self.bundle = self.fx.bundle()
        self.proposal = self.fx.proposal(self.bundle)
        self.proposal_path = self.run/'proposal.json'
        research.write_json(self.proposal_path, self.proposal)
        self.output = self.fx.root/'delivery'

    def export(self):
        return package.export_package(self.run,self.proposal_path,self.output,'测试成果')

    def test_package_is_portable_and_preserves_originals_and_draft(self):
        before = file_hash(self.fx.workbook)
        result = self.export()
        root = Path(result['package_dir'])
        self.assertEqual(before,file_hash(self.fx.workbook))
        self.assertEqual('draft',result['status'])
        self.assertEqual(1,result['cited_documents'])
        copied = next((root/'01_输入材料/原始资料').rglob('procedure.html'))
        self.assertEqual(file_hash(self.fx.doc),file_hash(copied))
        with (root/'02_业务梳理/应用支撑记录.csv').open(encoding='utf-8-sig',newline='') as stream:
            row = list(csv.reader(stream))[1]
        self.assertEqual('部分数字化',row[2])
        self.assertEqual('原系统',row[3])
        moved = self.fx.root/'moved'
        shutil.copytree(root,moved)
        for path in moved.rglob('*.html'):
            if '原始资料' in path.parts:
                continue
            parser = Links()
            parser.feed(path.read_text(encoding='utf-8'))
            for href in parser.links:
                parsed = urlsplit(href)
                self.assertFalse(parsed.scheme)
                target = (path.parent/unquote(parsed.path)).resolve() if parsed.path else path.resolve()
                self.assertTrue(target.is_relative_to(moved),href)
                self.assertTrue(target.is_file(),href)
                if parsed.fragment:
                    dest = Links()
                    dest.feed(target.read_text(encoding='utf-8'))
                    self.assertIn(unquote(parsed.fragment),dest.ids)

    def test_changed_sources_and_tampered_package_are_rejected(self):
        root = Path(self.export()['package_dir'])
        self.assertTrue(self.export()['reused'])
        (root/'00_成果导航.html').write_text('modified',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'改动'):
            self.export()
        self.fx.doc.write_text('new source',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'变更'):
            self.export()

    def test_three_tables_share_item_ids_and_nodes_with_diagram(self):
        self.proposal['assessments'][0]['scenario']='仅合成测试事项主线，不扩展其他流程'
        research.write_json(self.proposal_path,self.proposal)
        root=Path(self.export()['package_dir'])
        wb=load_workbook(BytesIO((root/'两清一图-梳理表格.xlsx').read_bytes()),read_only=True,data_only=False)
        self.addCleanup(wb.close)
        self.assertEqual(['表1-职能清表','表2-应用清表','表3-事项流程节点对照表'],wb.sheetnames)
        iid=self.bundle['payload']['items'][0]['item_id']
        model=research.read_json(root/'05_过程记录/swimlane-models.json')['models'][0]
        for ws in wb:
            self.assertEqual(iid,ws.cell(4,2).value)
            self.assertTrue((root/(ws.title+'.csv')).is_file())
            self.assertTrue((root/(ws.title+'.md')).is_file())
            self.assertEqual('本图场景范围',ws.cell(3,ws.max_column).value)
            self.assertEqual(model['scenario'],ws.cell(4,ws.max_column).value)
        self.assertEqual('部分数字化',wb['表1-职能清表'].cell(4,9).value)
        self.assertEqual('原系统',wb['表2-应用清表'].cell(4,4).value)
        self.assertEqual(model['workflow_evidence']['nodes'][0]['node_id'],wb['表3-事项流程节点对照表'].cell(4,5).value)
        self.assertIn('未由本次打包独立核验',wb['表2-应用清表'].cell(4,8).value)

    def test_tables_preserve_untrusted_formula_like_text_as_text(self):
        from delivery_tables import export_tables
        from research_to_swimlane import make_artifact
        model=make_artifact(self.bundle,self.proposal)
        # Editing in-memory display fixture only; frozen proposal remains unchanged.
        model['models'][0]['workflow_evidence']['nodes'][0]['inputs']='=HYPERLINK("https://example.invalid")'
        output=self.fx.root/'table-check';output.mkdir()
        export_tables(output,self.bundle,self.proposal,model,'测试.drawio')
        wb=load_workbook(BytesIO((output/'两清一图-梳理表格.xlsx').read_bytes()),read_only=True,data_only=False)
        try:
            cell=wb['表3-事项流程节点对照表'].cell(4,8)
            self.assertEqual('s',cell.data_type)
            self.assertTrue(cell.value.startswith('=HYPERLINK'))
        finally:
            wb.close()

    def test_missing_nodes_remain_explicit_in_third_table(self):
        a=self.proposal['assessments'][0]
        a['nodes']=[];a['edges']=[]
        a['proposed_process']='';a['process_basis']='unknown'
        research.write_json(self.proposal_path,self.proposal)
        root=Path(self.export()['package_dir'])
        wb=load_workbook(BytesIO((root/'两清一图-梳理表格.xlsx').read_bytes()),read_only=True)
        try:
            self.assertEqual('待补证',wb['表3-事项流程节点对照表'].cell(4,5).value)
        finally:
            wb.close()

    def test_unreadable_input_stays_visible_and_is_not_used_as_evidence(self):
        (self.fx.input/'scan.doc').write_bytes(b'unsupported')
        self.run,self.bundle = self.fx.bundle()
        self.proposal_path=self.run/'proposal.json'
        research.write_json(self.proposal_path,self.fx.proposal(self.bundle))
        result=self.export()
        self.assertEqual(2,result['documents'])
        self.assertEqual(1,result['readable_documents'])
        directory=(Path(result['package_dir'])/'01_输入材料/材料目录.html').read_text(encoding='utf-8')
        self.assertIn('读取失败',directory)
        self.assertIn('scan.doc',directory)

    def test_csv_text_cannot_be_interpreted_as_excel_formula(self):
        path=self.fx.root/'text.csv'
        package.save_csv(path,['text'],[['=HYPERLINK("bad")'],['  @SUM(1)'],['normal']])
        with path.open(encoding='utf-8-sig',newline='') as stream:
            rows=list(csv.reader(stream))
        self.assertTrue(rows[1][0].startswith("'="))
        self.assertTrue(rows[2][0].startswith("'"))
        self.assertEqual('normal',rows[3][0])


if __name__=='__main__':
    unittest.main()
