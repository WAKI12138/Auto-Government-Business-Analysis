"""Reference reproduction must retain content without inventing business evidence."""
import base64
import hashlib
import json
import sys
import tempfile
import unittest
import urllib.parse
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scripts'))
from build_reference_benchmark import build, parse_reference
from business_diagram import geometry_issues


def fixture(path, compressed=False, broken=False):
    root = ET.Element('mxfile')
    page = ET.SubElement(root, 'diagram', name='合成参考')
    graph = ET.Element('mxGraphModel')
    cells = ET.SubElement(graph, 'root')
    def vertex(cid, label, x, y, w, h, style='text;'):
        c = ET.SubElement(cells, 'mxCell', id=cid, value=label, vertex='1', style=style)
        ET.SubElement(c, 'mxGeometry', x=str(x), y=str(y), width=str(w), height=str(h))
    vertex('title', '业务事项：合成测试', 0, 0, 800, 50)
    vertex('test_band', '仅用于代码测试', 0, 50, 800, 50)
    vertex('test_head_1', '提交单位', 0, 100, 400, 50)
    vertex('test_head_2', '接收单位', 400, 100, 400, 50)
    vertex('a', '报送材料', 70, 200, 200, 80, 'rounded=1;')
    vertex('b', '接收材料', 520, 620, 200, 80, 'rounded=1;')
    ET.SubElement(cells, 'mxCell', id='e', edge='1', source='a',
                  target='unknown' if broken else 'b', value='报送')
    if compressed:
        c = zlib.compressobj(wbits=-15)
        data = urllib.parse.quote(ET.tostring(graph, encoding='unicode')).encode()
        page.text = base64.b64encode(c.compress(data)+c.flush()).decode()
    else:
        page.append(graph)
    ET.ElementTree(root).write(path, encoding='utf-8')


class ReferenceBenchmarkTests(unittest.TestCase):
    def test_compressed_and_plain_preserve_business_content_and_original(self):
        for compressed in [False, True]:
            with self.subTest(compressed=compressed), tempfile.TemporaryDirectory() as temp:
                source = Path(temp)/'source.drawio'
                fixture(source, compressed)
                before = source.read_bytes()
                report = build(source, 1, Path(temp)/'output')
                self.assertEqual(before, source.read_bytes())
                self.assertEqual(hashlib.sha256(before).hexdigest(), report['source']['sha256'])
                self.assertEqual('passed', report['content_preservation'])
                self.assertEqual([], report['geometry_issues'])
                self.assertEqual('not-run', report['business_verification'])
                destination = Path(report['output'])
                model = json.loads((destination/'参考图结构.json').read_text(encoding='utf-8'))['models'][0]
                self.assertNotIn('workflow_evidence', model)
                self.assertEqual('reference-only', model['status'])
                self.assertEqual(['报送材料', '接收材料'], [n['label'] for n in model['nodes']])
                original = parse_reference(destination/'竣工验收-参考原页.drawio', 1)[0]
                self.assertEqual(model['nodes'], original['nodes'])
                generated = {c.get('id'): c for c in ET.parse(destination/'竣工验收-自动生成.drawio').iter('mxCell')}
                self.assertNotEqual('620', generated['b'].find('mxGeometry').get('y'))
                self.assertEqual('报送', generated['label-e'].get('value'))

    def test_unknown_endpoint_is_rejected_instead_of_silently_dropped(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/'source.drawio'
            fixture(source, broken=True)
            with self.assertRaisesRegex(ValueError, '非业务端点'):
                parse_reference(source, 1)

    def test_geometry_check_detects_crossing_and_obscured_label(self):
        plan = {'boxes': {}, 'routes': {
            'a': {'points': [(0, 50), (100, 50)], 'label_box': (40, 40, 20, 20)},
            'b': {'points': [(50, 0), (50, 100)], 'label_box': None}}}
        issues = geometry_issues(plan)
        self.assertTrue(any(i.startswith('edge-intersection:') for i in issues))
        self.assertTrue(any(i.startswith('edge-through-label:') for i in issues))


if __name__ == '__main__':
    unittest.main()
