"""Bundle prep is portable and never installs into a user profile."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
import prepare_bundle


class BundlePreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"含空格的工程 O'Neil"
        shutil.copytree(ROOT/'distribution/gov-pipeline',self.root/'distribution/gov-pipeline',ignore=shutil.ignore_patterns('cordis.patch.yml','pipeline-root.txt'))
        shutil.copytree(ROOT/'pipeline/skills',self.root/'pipeline/skills')
        (self.root/'pipeline/src').mkdir()
        for name in ['case_status.py','audit_case.py','evidence_research.py','export_research_package.py','guided_task.py','preview_stage2.py']:
            (self.root/'pipeline/src'/name).touch()

    def test_prepare_then_check_paths_and_unicode_without_profile_changes(self):
        result=prepare_bundle.prepare(self.root)
        self.assertEqual(5,result['skill_count'])
        patch=(self.root/'distribution/gov-pipeline/cordis.patch.yml').read_text(encoding='utf-8')
        self.assertNotIn('__GOV_PIPELINE_',patch)
        self.assertIn("O''Neil",patch)
        self.assertEqual('checked',prepare_bundle.prepare(self.root,True)['status'])

    def test_moved_project_requires_regeneration(self):
        prepare_bundle.prepare(self.root)
        moved=self.root.with_name('moved')
        self.root.rename(moved)
        with self.assertRaisesRegex(ValueError,'不匹配'):
            prepare_bundle.prepare(moved,True)
        prepare_bundle.prepare(moved)
        self.assertEqual('checked',prepare_bundle.prepare(moved,True)['status'])

    def test_unregistered_persona_variable_rejected_before_writing_patch(self):
        prepare_bundle.prepare(self.root)
        patch=self.root/'distribution/gov-pipeline/cordis.patch.yml'
        before=patch.read_bytes()
        source=self.root/'distribution/gov-pipeline/agent.cordis.yml'
        source.write_text(source.read_text(encoding='utf-8').replace('Determine the active business workspace', 'Working directory: {{cwd}}. Determine the active business workspace'),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'未注册.*cwd'):
            prepare_bundle.prepare(self.root)
        self.assertEqual(before,patch.read_bytes())

    def test_skill_drift_is_rejected_before_generated_config_changes(self):
        prepare_bundle.prepare(self.root)
        path=self.root/'distribution/gov-pipeline/cordis.patch.yml'
        before=path.read_bytes()
        (self.root/'pipeline/skills/workflow-evidence-research/SKILL.md').write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'不一致'):
            prepare_bundle.prepare(self.root)
        self.assertEqual(before,path.read_bytes())
