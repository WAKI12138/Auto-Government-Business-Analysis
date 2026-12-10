"""Section completeness must survive short paragraphs, tables and top-k truncation."""
import copy
import unittest
import zipfile
from xml.sax.saxutils import escape
import test_evidence_research as fixtures
import evidence_research as research
from research_sources import docx_chunks
from section_retrieval import section_catalog,expand_sections


class SectionTests(unittest.TestCase):
    def test_other_department_duplicates_do_not_block_selected_department(self):
        from openpyxl import load_workbook
        from research_sources import read_workbook
        book=load_workbook(self.fx.workbook);sheet=book.active
        for _ in range(2):sheet.append(['其他处室','其他职责','负责','重复事项','','无'])
        book.save(self.fx.workbook)
        with self.assertRaisesRegex(ValueError,'同名'):read_workbook(self.fx.workbook)
        self.assertEqual(1,len(read_workbook(self.fx.workbook,department_filter='测试处室')))
        with self.assertRaisesRegex(ValueError,'同名'):read_workbook(self.fx.workbook,department_filter='其他处室')

    def setUp(self):
        self.fx=fixtures.ResearchTests();self.fx.setUp();self.addCleanup(self.fx.doCleanups)
        self.doc=self.fx.input/'chapter.docx'
        paragraphs=['第一章 安全生产','主管部门开展安全生产检查。']+['材料报送事项'+str(i)+'。' for i in range(60)]+['承办单位形成意见并移交成果。','第二章 其他事项','其他事项另行办理。']
        xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+''.join('<w:p><w:r><w:t>'+escape(p)+'</w:t></w:r></w:p>' for p in paragraphs)+'</w:body></w:document>'
        with zipfile.ZipFile(self.doc,'w') as z:z.writestr('word/document.xml',xml)
        self.fx.args.input=[str(self.doc)];self.fx.args.top=4

    def test_short_body_is_not_heading_and_complete_range_bypasses_ranking_limit(self):
        chunks=docx_chunks(self.doc)
        self.assertEqual('第一章 安全生产',chunks[62]['context'])
        self.assertFalse(chunks[62]['is_heading'])
        run,bundle=self.fx.bundle();payload=bundle['payload'];iid=payload['items'][0]['item_id']
        catalog=section_catalog(payload['documents'],payload['chunks'])
        first=catalog[0];self.assertEqual(63,first['chunks'])
        self.assertEqual('body-paragraph:63',first['end_locator'])
        selections=[{**{k:first[k] for k in ['document_id','start_locator','end_locator']},'item_id':iid,'reason':'完整核读适用章节及办理末端'}]
        path=self.fx.root/'sections.json';research.write_json(path,selections)
        self.fx.args.sections=str(path);new_run,new=self.fx.bundle()
        self.assertNotEqual(bundle['run_sha256'],new['run_sha256'])
        candidates=new['payload']['items'][0]['candidates']
        self.assertEqual(63,len(candidates))
        self.assertTrue(any('移交成果' in c['quote'] for c in candidates))
        self.assertFalse(any('第二章' in c['quote'] for c in candidates))
        self.assertEqual(63,new['payload']['section_coverage'][0]['selected_chunks'])
        self.assertEqual('retrieved-not-reviewed',research.read_json(new_run/'section-coverage.json')[0]['status'])
        old=self.fx.proposal(bundle)
        self.assertTrue(any('过期' in e for e in research.validate_proposal(new,old)))

    def test_reversed_or_stale_locator_rejected(self):
        _,bundle=self.fx.bundle();p=bundle['payload'];iid=p['items'][0]['item_id'];did=p['documents'][0]['document_id']
        s={'item_id':iid,'document_id':did,'start_locator':'body-paragraph:3','end_locator':'body-paragraph:1','reason':'测试'}
        with self.assertRaisesRegex(ValueError,'颠倒'):expand_sections(p['items'],p['documents'],p['chunks'],[s])
        s['end_locator']='body-paragraph:999'
        with self.assertRaisesRegex(ValueError,'不存在'):expand_sections(p['items'],p['documents'],p['chunks'],[s])

    def test_styled_heading_and_table_inherit_section_not_short_body(self):
        xml='''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
        <w:p><w:pPr><w:pStyle w:val="H1"/></w:pPr><w:r><w:t>专项办理</w:t></w:r></w:p>
        <w:p><w:r><w:t>材料报送。</w:t></w:r></w:p>
        <w:tbl><w:tr><w:tc><w:p><w:r><w:t>接收岗位</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
        </w:body></w:document>'''
        styles='''<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:styleId="H1"><w:name w:val="heading 1"/></w:style></w:styles>'''
        with zipfile.ZipFile(self.doc,'w') as z:
            z.writestr('word/document.xml',xml);z.writestr('word/styles.xml',styles)
        chunks=docx_chunks(self.doc)
        self.assertTrue(chunks[0]['is_heading'])
        self.assertEqual('专项办理 / 接收岗位',chunks[-1]['context'])
        self.assertEqual('body-paragraph:1',chunks[-1]['section_path'][0]['locator'])


if __name__=='__main__':unittest.main()
