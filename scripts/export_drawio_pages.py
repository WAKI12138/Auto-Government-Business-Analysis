#!/usr/bin/env python3
"""Export every page through the real draw.io application; visual review stays explicit."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path


def export_pages(executable, source, destination, zero_based=False):
    executable, source, destination = map(lambda p: Path(p).resolve(), (executable, source, destination))
    pages = ET.parse(source).getroot().findall('diagram')
    if not pages:
        raise ValueError('输入没有draw.io页签')
    if destination.exists():
        raise ValueError('请使用新的图片输出目录，避免旧图片混入验证结果')
    destination.mkdir(parents=True)
    records = []
    env = dict(os.environ)
    env.pop('ELECTRON_RUN_AS_NODE', None)
    for number, page in enumerate(pages):
        output = destination/f'page-{number+1:03d}.png'
        command = [str(executable), '--export', '--format', 'png', '--page-index', str(number if zero_based else number+1), '--output', str(output), str(source)]
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60, env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if result.returncode or not output.is_file() or output.read_bytes()[:8] != b'\x89PNG\r\n\x1a\n':
            raise RuntimeError(f'第{number+1}页实际导出失败：{result.stderr or result.stdout}')
        records.append({'page':number+1,'name':page.get('name'),'image':output.name,
                        'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'visual_review':'pending'})
    report = {'source':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
              'renderer':str(executable),'exported_pages':len(records),'pages':records,
              'note':'实际draw.io导出；需人工逐页查看文字、连线、分支、终点与空白；不代表业务核验。'}
    (destination/'export-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n',encoding='utf-8')
    return report


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--drawio',required=True)
    p.add_argument('--input',required=True)
    p.add_argument('--output',required=True)
    p.add_argument('--zero-based',action='store_true',help='Only for draw.io versions older than 27.0.2')
    a=p.parse_args()
    print(json.dumps(export_pages(a.drawio,a.input,a.output,a.zero_based),ensure_ascii=False,indent=2))
