import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import guided_task as g


class GuidedTaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / '原文.txt'
        self.source.write_text('原始办理事实', encoding='utf-8')
        self.root = self.base / '任务'
        g.initialize(self.root, {'mode': 'workbook-research', 'department': '处室',
                                'goal': '全处室梳理', 'inputs': [str(self.source)]})

    def test_frozen_inputs_do_not_follow_original_edits_and_never_overwrite_task(self):
        state = g.load(self.root)
        self.source.write_text('修改后的原文', encoding='utf-8')
        self.assertEqual('passed', g.inspect(self.root, state)['integrity'])
        self.assertEqual('原始办理事实', (self.root / state['inputs'][0]['entry']).read_text(encoding='utf-8'))
        with self.assertRaises(FileExistsError):
            g.initialize(self.root, {'mode': 'workbook-research', 'department': '处室',
                                    'goal': '重复', 'inputs': [str(self.source)]})

    def test_answer_resumes_without_reasking_or_approving(self):
        g.update(self.root, 'question', {'key': 'Q1', 'item_ids': ['WB-original'], 'prompt': '谁接收？'})
        g.update(self.root, 'answer', {'key': 'Q1', 'text': '不知道', 'disposition': 'unknown'})
        state = g.load(self.root)
        self.assertFalse(g.inspect(self.root, state)['pending_questions'])
        self.assertEqual('unverified-human-input', state['questions'][0]['answers'][0]['verification'])
        self.assertNotIn('approval', state)
        with self.assertRaisesRegex(ValueError, '重复提问'):
            g.update(self.root, 'question', {'key': 'Q1', 'item_ids': ['WB-original'], 'prompt': '再问一次'})
        self.assertEqual(3, len(list((self.root / '交互记录').glob('任务-*.json'))))

    def test_missing_or_modified_package_blocks_false_progress(self):
        package = self.root / '04_交付成果/版本1'
        package.mkdir()
        (package / '导航.html').write_text('图形入口', encoding='utf-8')
        diagram = package / '图.drawio'
        diagram.write_text('图形内容', encoding='utf-8')
        g.update(self.root, 'artifact', {'path': '04_交付成果/版本1/导航.html',
                                      'package': '04_交付成果/版本1', 'label': '草稿'})
        diagram.unlink()
        self.assertEqual(['04_交付成果/版本1/图.drawio'], g.inspect(self.root, g.load(self.root))['changed_or_missing'])
        with self.assertRaisesRegex(ValueError, '变化或缺失'):
            g.update(self.root, 'checkpoint', {})

    def test_answers_are_saved_while_artifact_integrity_still_blocks_progress(self):
        g.update(self.root, 'question', {'key': 'Q1', 'item_ids': ['scope'], 'prompt': '确认范围？'})
        artifact = self.root/'04_交付成果/稿.md'
        artifact.write_text('旧稿', encoding='utf-8')
        g.update(self.root, 'artifact', {'path': '04_交付成果/稿.md', 'label': '草稿'})
        artifact.write_text('修订稿', encoding='utf-8')
        g.update(self.root, 'answer', {'key': 'Q1', 'text': '只做公路域'})
        state = g.load(self.root)
        self.assertFalse(g.inspect(self.root, state)['pending_questions'])
        self.assertEqual('changed-or-missing', g.inspect(self.root, state)['integrity'])
        self.assertEqual(['04_交付成果/稿.md'], state['questions'][0]['answers'][0]['integrity_issues_at_capture'])
        with self.assertRaisesRegex(ValueError, '变化或缺失'):
            g.update(self.root, 'checkpoint', {})

    def test_reconcile_requires_exact_old_and_new_hashes_and_preserves_history(self):
        relative = '04_交付成果/稿.md'
        artifact = self.root/relative
        artifact.write_text('旧稿', encoding='utf-8')
        old_hash = g.digest(artifact)
        g.update(self.root, 'artifact', {'path': relative, 'label': '草稿'})
        artifact.write_text('修订稿', encoding='utf-8')
        record = self.root/'02_工作过程/修复说明.md'
        record.write_text('已核对差异，旧原件暂未恢复，不是业务批准', encoding='utf-8')
        request = {'reason': '修订后未登记', 'record': '02_工作过程/修复说明.md',
                   'changes': [{'path': relative, 'old_sha256': old_hash,
                                'new_sha256': 'bad', 'reason': '调整范围'}]}
        with self.assertRaisesRegex(ValueError, '当前文件'):
            g.update(self.root, 'reconcile', request)
        request['changes'][0]['new_sha256'] = g.digest(artifact)
        g.update(self.root, 'reconcile', request)
        state = g.load(self.root)
        self.assertEqual('passed', g.inspect(self.root, state)['integrity'])
        self.assertEqual(old_hash, state['reconciliations'][0]['previous_artifacts'][0]['files'][relative])
        self.assertEqual('reconciled-draft-not-approved', state['artifacts'][0]['review_status'])

    def test_reconcile_cannot_relabel_modified_original_input(self):
        state = g.load(self.root)
        entry = state['inputs'][0]
        source = self.root/entry['entry']
        source.write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '原始输入'):
            g.update(self.root, 'reconcile', {'changes': [{'path': entry['entry']}]})

    def test_checkpoint_requires_real_registered_record_and_preserves_case_authority(self):
        record = self.root / '02_工作过程/本轮.md'
        record.write_text('事项覆盖和校验结果', encoding='utf-8')
        request = {'record': '02_工作过程/本轮.md', 'summary': '已核读',
                   'next_skill': 'swimlane-generation', 'next_action': '准备图形草稿'}
        with self.assertRaisesRegex(ValueError, '先登记'):
            g.update(self.root, 'checkpoint', request)
        g.update(self.root, 'artifact', {'path': request['record'], 'label': '工作记录'})
        g.update(self.root, 'checkpoint', request)
        state = g.load(self.root)
        self.assertEqual('swimlane-generation', g.inspect(self.root, state)['next_skill'])
        self.assertEqual('not-established-by-task-log', state['artifacts'][0]['review_status'])
        self.assertFalse(list(self.root.rglob('case.json')))

    def test_escaping_markup_and_directory_traversal(self):
        g.update(self.root, 'question', {'key': 'Q', 'item_ids': ['scope'], 'prompt': '<script>bad()</script>'})
        page = (self.root / '00_任务导航.html').read_text(encoding='utf-8')
        self.assertIn('&lt;script&gt;', page)
        self.assertNotIn('<script>', page)
        with self.assertRaisesRegex(ValueError, '超出任务目录'):
            g.update(self.root, 'artifact', {'path': '../原文.txt', 'label': '外部'})

    def test_new_batch_preserves_previous_snapshot(self):
        before = g.load(self.root)['inputs'][0]
        self.source.write_text('补充材料', encoding='utf-8')
        g.update(self.root, 'inputs', {'inputs': [str(self.source)]})
        state = g.load(self.root)
        self.assertEqual(before, state['inputs'][0])
        self.assertNotEqual(state['inputs'][0]['entry'], state['inputs'][1]['entry'])
        self.assertEqual('passed', g.inspect(self.root, state)['integrity'])


if __name__ == '__main__':
    unittest.main()
