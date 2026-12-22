#!/usr/bin/env python3
"""Export a source-only integration snapshot and ZIP, preserving MIT attribution."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()


def build(repo, output):
    repo, output=Path(repo).resolve(),Path(output).resolve()
    if output.is_relative_to(repo) or repo.is_relative_to(output):
        raise ValueError('整合发布目录与开发目录必须分开')
    def git(*args):
        return subprocess.check_output(['git','-c',f'safe.directory={repo}',*args],cwd=repo)
    paths=git('ls-files','--cached','--others','--exclude-standard','-z').decode('utf-8').split('\0')
    files={}
    top={'LICENSE','README.md','requirements.txt','.gitignore'}
    dirs={'docs','pipeline','distribution','scripts'}
    for raw in sorted(set(paths)):
        if not raw:
            continue
        relative=Path(raw)
        if raw not in top and (relative.parts[0] not in dirs or relative.suffix not in {'.md','.py','.ps1','.cjs','.json','.yml','.yaml','.txt','.html'}):
            continue
        if '__pycache__' in relative.parts or raw.endswith('.local.json') or relative.name in {'cordis.patch.yml','pipeline-root.txt'}:
            continue
        source=(repo/relative).resolve()
        if not source.is_relative_to(repo) or not source.is_file():
            raise ValueError('源文件路径无效：'+raw)
        files[relative.as_posix()]=sha(source)
    for required in ['LICENSE','README.md','scripts/verify_project.py','pipeline/src/export_research_package.py']:
        if required not in files:
            raise ValueError('发布源缺少：'+required)
    version=json.loads((repo/'distribution/gov-pipeline/package.json').read_text(encoding='utf-8'))['version']
    manifest={'base_commit':git('rev-parse','HEAD').decode().strip(),'version':version,'files':files,
              'note':'源码交付快照；来源以base_commit与逐文件哈希为准。无Git历史、真实业务材料、依赖环境或模型配置。'}
    digest=hashlib.sha256(json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:12]
    name='Auto-Government-Business-Analysis_整合版_'+digest
    destination=output/name
    archive=output/(name+'.zip')
    if destination.exists() or archive.exists():
        raise ValueError('此源码版本已存在；请保留原包或选择新发布目录')
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.release-',dir=output) as tmp:
        stage=Path(tmp)/name
        stage.mkdir()
        for rel,expected in files.items():
            target=stage/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(repo/rel,target)
            if sha(target)!=expected:
                raise ValueError('打包过程中源码发生变化：'+rel)
        (stage/'INTEGRATION_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        zipped=Path(tmp)/'source.zip'
        with zipfile.ZipFile(zipped,'w',zipfile.ZIP_DEFLATED) as z:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    z.write(path,path.relative_to(Path(tmp)).as_posix())
        with zipfile.ZipFile(zipped) as z:
            if z.testzip():
                raise ValueError('ZIP完整性检查失败')
        stage.rename(destination)
        zipped.rename(archive)
    return {'project_dir':str(destination),'zip':str(archive),'source_files':len(files),'base_commit':manifest['base_commit'],'zip_sha256':sha(archive)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True)
    a=p.parse_args()
    print(json.dumps(build(Path(__file__).resolve().parents[1],a.output),ensure_ascii=False,indent=2))


if __name__=='__main__':
    import sys
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
