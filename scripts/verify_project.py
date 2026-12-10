#!/usr/bin/env python3
"""Check the integrated source and run synthetic regressions, without model calls."""
from __future__ import annotations

import argparse
import ast
import contextlib
import importlib.metadata
import io
import json
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path


def check_source(repo):
    errors = []
    if sys.version_info < (3, 10):
        errors.append('需要Python 3.10或更高版本')
    for name, minimum, maximum in [('openpyxl',(3,1),(4,)),('pypdf',(5,),(7,))]:
        try:
            version = importlib.metadata.version(name)
            numeric = tuple(int(x) for x in re.findall(r'\d+',version)[:3])
            if not minimum <= numeric < maximum:
                errors.append(f'{name}版本{version}不满足requirements.txt')
        except importlib.metadata.PackageNotFoundError:
            errors.append(f'缺少{name}，请用当前解释器安装requirements.txt')
    names = {'governance-pipeline','responsibility-decomposition','digital-support-analysis','swimlane-generation','workflow-evidence-research'}
    for base in ['pipeline/skills','distribution/gov-pipeline/skills']:
        actual = {p.parent.name for p in (repo/base).glob('*/SKILL.md')}
        if actual != names:
            errors.append(base+'的Skill集合不完整或不一致')
    for name in sorted(names):
        a,b = repo/'pipeline/skills'/name/'SKILL.md',repo/'distribution/gov-pipeline/skills'/name/'SKILL.md'
        if not a.is_file() or not b.is_file():
            continue
        if a.read_bytes()!=b.read_bytes():
            errors.append('Skill源文件与发布副本不一致：'+name)
        refs_a={p.relative_to(a.parent).as_posix():p.read_bytes() for p in (a.parent/'references').rglob('*') if p.is_file()}
        refs_b={p.relative_to(b.parent).as_posix():p.read_bytes() for p in (b.parent/'references').rglob('*') if p.is_file()}
        if refs_a != refs_b:
            errors.append('Skill参考资料与发布副本不一致：'+name)
        if not a.read_text(encoding='utf-8').startswith('---\nname: '+name+'\n'):
            errors.append('Skill名称与目录不一致：'+name)
    for path in list((repo/'pipeline/src').glob('*.py'))+list((repo/'scripts').glob('*.py')):
        try:
            ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path))
        except (SyntaxError,UnicodeError) as exc:
            errors.append(str(exc))
    for path in (repo/'pipeline/schemas').glob('*.json'):
        try:
            json.loads(path.read_text(encoding='utf-8'))
        except (ValueError,UnicodeError) as exc:
            errors.append(str(exc))
    for relative in ['LICENSE','requirements.txt','distribution/gov-pipeline/agent.cordis.yml','distribution/gov-pipeline/preset.yml','pipeline/src/export_research_package.py','pipeline/src/workflow_evidence.py','pipeline/src/workflow_rounds.py','pipeline/src/business_terms.py','pipeline/docs/two-round-workflow.md','scripts/demo_two_rounds.py','docs/integration-guide.md']:
        if not (repo/relative).is_file():
            errors.append('缺少文件：'+relative)
    try:
        manifest=json.loads((repo/'distribution/gov-pipeline/package.json').read_text(encoding='utf-8'))
        if manifest['dsh']['bundle']['patch']!='./cordis.patch.yml':
            errors.append('bundle入口不正确')
    except (OSError,ValueError,KeyError) as exc:
        errors.append(str(exc))
    return errors


def verify(repo):
    errors=check_source(repo)
    record={'checked_at':datetime.now(timezone.utc).isoformat(),'python':sys.version.split()[0],
            'source_errors':errors,'status':'failed','test_count':0,
            'runtime_verification':'not-run: Harness客户端加载与模型分析需单独验证',
            'business_verification':'not-run: 真实OA材料与业务人员核验需单独验证'}
    if errors:
        return record
    suite=unittest.defaultTestLoader.discover(str(repo/'pipeline/tests'))
    log=io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(log):
        result=unittest.TextTestRunner(stream=log,verbosity=1).run(suite)
    record.update(test_count=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),status='passed' if result.wasSuccessful() and result.testsRun else 'failed',test_log=log.getvalue())
    return record


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',help='Optional JSON verification record outside source control')
    a=p.parse_args()
    repo=Path(__file__).resolve().parents[1]
    result=verify(repo)
    if a.output:
        output=Path(a.output).resolve()
        if output.is_relative_to(repo):
            raise ValueError('验证记录请保存到工程外的工作目录')
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['status']=='passed' else 1


if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
