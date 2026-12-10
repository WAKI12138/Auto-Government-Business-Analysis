import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from evidence_research import include_pinned_chunks, rank_candidates


class PinnedCandidateTests(unittest.TestCase):
    def setUp(self):
        self.items = [{'item_id': 'WB-1', 'item_text': '建设市场准入管理', 'candidates': []},
                      {'item_id': 'WB-2', 'item_text': '安全生产检查', 'candidates': []}]
        self.docs = [{'document_id': 'DOC-1', 'metadata': {'title': '审批清单'}, 'warnings': ['效力待核']}]
        self.chunks = [{'chunk_id': 'CH-1', 'document_id': 'DOC-1', 'locator': 'row:4',
                        'context': '检测机构资质', 'text': '申请人注册后提交材料，中心受理并组织评审。'}]

    def test_ranking_miss_is_recoverable_with_original_text_without_changing_other_items(self):
        self.assertEqual([], rank_candidates(self.items[0], self.chunks, self.docs, 50))
        other = copy.deepcopy(self.items[1])
        pins = [{'item_id': 'WB-1', 'chunk_id': 'CH-1', 'reason': '准入细分资质审批', 'quote': '不允许注入的改写'}]
        include_pinned_chunks(self.items, self.chunks, self.docs, pins)
        candidate = self.items[0]['candidates'][0]
        self.assertEqual(self.chunks[0]['text'], candidate['quote'])
        self.assertEqual('row:4', candidate['locator'])
        self.assertEqual('candidate-only', candidate['status'])
        self.assertIn('效力待核', candidate['warnings'])
        self.assertEqual(other, self.items[1])
        include_pinned_chunks(self.items, self.chunks, self.docs, pins)
        self.assertEqual(1, len(self.items[0]['candidates']))

    def test_unindexed_passages_and_unknown_items_cannot_be_added(self):
        for item, chunk in [('fake', 'CH-1'), ('WB-1', 'fake')]:
            with self.assertRaisesRegex(ValueError, '不存在'):
                include_pinned_chunks(self.items, self.chunks, self.docs,
                                      [{'item_id': item, 'chunk_id': chunk, 'reason': 'test'}])
        self.assertEqual([], self.items[0]['candidates'])


if __name__ == '__main__':
    unittest.main()
