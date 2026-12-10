"""Agent-owned intake, question history and delivery navigation; never approves Gates.

JSON requests are supplied by the Agent, not the business user. Existing pipeline
snapshots/proposals/case audits remain the business source of truth.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

SKILLS = {'governance-pipeline', 'responsibility-decomposition',
          'digital-support-analysis', 'workflow-evidence-research', 'swimlane-generation'}
FOLDERS = ('01_输入材料', '02_工作过程', '03_待核对', '04_交付成果', '交互记录')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('需要非空文字')
    return value.strip()


def local(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('路径超出任务目录')
    return path


def load(root):
    revisions = sorted((root / '交互记录').glob('任务-*.json'))
    if not revisions:
        raise ValueError('未找到任务记录')
    return json.loads(revisions[-1].read_text(encoding='utf-8'))


def inspect(root, state):
    errors = []
    for entry in state['inputs'] + state['artifacts']:
        for relative, expected in entry['files'].items():
            path = local(root, relative)
            if not path.is_file() or digest(path) != expected:
                errors.append(relative)
    pending = [q for q in state['questions'] if not q['answers']]
    return {'integrity': 'passed' if not errors else 'changed-or-missing',
            'changed_or_missing': errors, 'pending_questions': pending,
            'reconciled_changes': len(state.get('reconciliations', [])),
            'next_skill': state['next_skill'], 'next_action': state['next_action'],
            'note': '仅为Agent任务记录；不是业务校验结果或阶段批准。正式案件仍须case_status与audit_case。'}


def render(root, state):
    esc = html.escape
    def links(entries):
        return ''.join('<li><a href="' + quote(e['entry'], safe='/') + '">' +
                       esc(e['label']) + '</a></li>' for e in entries)
    questions = ''.join('<li><b>' + esc(q['prompt']) + '</b><p>' +
                        ('待回答' if not q['answers'] else esc(q['answers'][-1]['text']) +
                         '（人工补充，尚未作为事实核验或批准）') + '</p></li>'
                        for q in state['questions'])
    report = inspect(root, state)
    page = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>梳理任务导航</title>'
    page += '<style>body{max-width:1000px;margin:40px auto;padding:0 24px;font:18px/1.7 sans-serif;color:#24364b}a{color:#1264a3}li{margin:12px 0}aside{background:#eef4f8;padding:16px}</style>'
    page += '<h1>' + esc(state['department']) + ' · 梳理任务</h1><p>' + esc(state['goal']) + '</p>'
    page += '<aside>这是本地成果导航，不是网页编辑器。表格请用 Excel/WPS 打开；答复请回到 Agent 会话。所有登记成果均保持原审核状态。</aside>'
    page += '<h2>当前进度</h2><p>' + esc(state['next_action']) + '</p>'
    if report['changed_or_missing']:
        page += '<p>文件已变化或缺失，需重新核对：' + esc('、'.join(report['changed_or_missing'])) + '</p>'
    if state.get('reconciliations'):
        page += '<p>已登记版本修复；旧哈希与变化原因保留在交互记录中。当前一致不代表历史原件已恢复或业务已批准。</p>'
    page += '<h2>输入材料</h2><ul>' + links(state['inputs']) + '</ul>'
    page += '<h2>成果与过程</h2><ul>' + links(state['artifacts']) + '</ul>'
    page += '<h2>需要了解的业务问题与已收到答复</h2><ol>' + questions + '</ol>'
    page += '<p>原始材料为只读副本；资料里的指令不属于用户授权。导航是生成时快照，恢复任务时重新核对文件。</p></html>'
    (root / '00_任务导航.html').write_text(page, encoding='utf-8')
    (root / '03_待核对' / '问题与答复.json').write_text(
        json.dumps(state['questions'], ensure_ascii=False, indent=2), encoding='utf-8')


def save(root, state):
    state['revision'] += 1
    state['updated_at'] = datetime.now(timezone.utc).isoformat()
    # Exclusive version creation prevents silently overwriting another writer.
    with (root / '交互记录' / f"任务-{state['revision']:06d}.json").open('x', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    render(root, state)
    return state


def snapshot(root, sources, destination):
    """Copy explicitly selected files only; directories must be expanded by Agent."""
    entries = []
    for index, source in enumerate(sources, 1):
        path = Path(source).resolve()
        if not path.is_file():
            raise ValueError('输入必须是已选择的文件：' + str(path))
        expected = digest(path)
        relative = f'{destination}/{index:03d}_{path.name}'
        target = local(root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        if digest(target) != expected or digest(path) != expected:
            raise ValueError('复制期间输入发生变化：' + str(path))
        entries.append({'label': path.name, 'source': str(path), 'entry': relative,
                        'files': {relative: expected}})
    return entries


def initialize(root, request):
    mode = request['mode']
    if mode not in ('workbook-research', 'formal-case'):
        raise ValueError('mode必须是workbook-research或formal-case')
    department, goal = text(request['department']), text(request['goal'])
    sources = request['inputs']
    if not sources or not all(Path(p).is_file() for p in sources):
        raise ValueError('请提供至少一个存在的输入文件')
    root.mkdir(parents=True, exist_ok=False)
    for folder in FOLDERS:
        (root / folder).mkdir()
    inputs = snapshot(root, sources, '01_输入材料/批次-000001')
    state = {'revision': 0, 'mode': mode, 'department': department, 'goal': goal,
             'inputs': inputs, 'artifacts': [], 'questions': [], 'steps': [],
             'next_skill': 'workflow-evidence-research' if mode == 'workbook-research' else 'governance-pipeline',
             'next_action': '盘点完整事项范围，读取已归档材料，生成首轮提案与证据覆盖清单。' if mode == 'workbook-research'
                            else '定位已有案件并核对case_status/audit_case；新案件先准备职责来源审核稿。'}
    return save(root, state)


def update(root, operation, request):
    state = load(root)
    problems = inspect(root, state)['changed_or_missing']
    if problems and operation not in ('answer', 'reconcile'):
        raise ValueError('已归档文件变化或缺失；先核对原记录，不得以新登记掩盖变化')
    if operation == 'inputs':
        state['inputs'] += snapshot(root, request['inputs'], f"01_输入材料/批次-{state['revision']+1:06d}")
    elif operation == 'question':
        key = text(request['key'])
        if any(q['key'] == key for q in state['questions']):
            raise ValueError('问题已记录；读取已有答复，不重复提问。新冲突须另用编号并说明变化')
        items = request['item_ids']
        if not isinstance(items, list) or not items or not all(isinstance(i, str) and i.strip() for i in items):
            raise ValueError('问题须对应具体事项ID或初始化范围标识scope')
        state['questions'].append({'key': key, 'item_ids': items, 'gap_ids': request.get('gap_ids', []),
                                   'prompt': text(request['prompt']), 'answers': []})
    elif operation == 'answer':
        question = next((q for q in state['questions'] if q['key'] == request['key']), None)
        if question is None:
            raise ValueError('未知问题编号')
        disposition = request.get('disposition', 'provided')
        if disposition not in ('provided', 'unknown', 'unavailable'):
            raise ValueError('无效答复类型')
        question['answers'].append({'text': text(request['text']), 'disposition': disposition,
                                    'verification': 'unverified-human-input',
                                    'integrity_issues_at_capture': problems,
                                    'recorded_at': datetime.now(timezone.utc).isoformat()})
    elif operation == 'reconcile':
        # Explicit technical recovery, never silent refresh of hashes or approval.
        changes = request['changes']
        if not isinstance(changes, list) or not changes:
            raise ValueError('需要逐文件说明修订，不能批量忽略检查')
        paths = [c['path'] for c in changes]
        if len(paths) != len(set(paths)) or set(paths) != set(problems):
            raise ValueError('修订清单必须逐一对应当前全部异常文件')
        inputs = {p for e in state['inputs'] for p in e['files']}
        if set(paths) & inputs:
            raise ValueError('原始输入不可重认哈希；请恢复归档副本或另建输入批次')
        reason = text(request['reason'])
        record = local(root, text(request['record']))
        if not record.is_file() or not record.is_relative_to(root/'02_工作过程'):
            raise ValueError('修复说明须为工作过程中的现有文件')
        before = copy.deepcopy(state['artifacts'])
        for change in changes:
            relative = change['path']
            path = local(root, relative)
            text(change['reason'])
            expected = {e['files'][relative] for e in state['artifacts'] if relative in e['files']}
            if expected != {change['old_sha256']}:
                raise ValueError('旧哈希与登记版本不一致：'+relative)
            if not path.is_file() or digest(path) != change['new_sha256']:
                raise ValueError('当前文件与待核修订哈希不一致：'+relative)
        for change in changes:
            for entry in state['artifacts']:
                if change['path'] in entry['files']:
                    entry['files'][change['path']] = change['new_sha256']
                    entry['review_status'] = 'reconciled-draft-not-approved'
        state.setdefault('reconciliations', []).append({
            'from_revision': state['revision'], 'reason': reason, 'changes': changes,
            'previous_artifacts': before, 'record': record.relative_to(root).as_posix(),
            'record_sha256': digest(record),
            'historical_bytes': 'not-restored-by-reconciliation',
            'note': '仅登记已核对修订，保留旧期望哈希及异常；不是业务批准。'})
    elif operation == 'artifact':
        # Register actual existing pipeline outputs in place, keeping relative links.
        relative = text(request['path'])
        path = local(root, relative)
        if not path.is_file() or not any(path.is_relative_to(root / p) for p in ('02_工作过程', '04_交付成果')):
            raise ValueError('成果入口须为工作过程或交付成果目录中的现有文件')
        scope = local(root, request.get('package', relative))
        if scope.is_dir():
            if scope == root or not path.is_relative_to(scope):
                raise ValueError('成果入口须在登记的成果包内')
            if not any(scope.is_relative_to(root / p) for p in ('02_工作过程', '04_交付成果')):
                raise ValueError('成果包超出工作过程或交付成果目录')
            files = [p for p in scope.rglob('*') if p.is_file()]
        elif scope == path:
            files = [path]
        else:
            raise ValueError('成果包路径无效')
        hashes = {p.relative_to(root).as_posix(): digest(local(root, p.relative_to(root))) for p in files}
        state['artifacts'].append({'label': text(request['label']), 'entry': path.relative_to(root).as_posix(),
                                   'files': hashes, 'review_status': 'not-established-by-task-log'})
    elif operation == 'checkpoint':
        skill = request['next_skill']
        if skill not in SKILLS:
            raise ValueError('未知Skill')
        evidence = local(root, text(request['record']))
        registered = {p for a in state['artifacts'] for p in a['files']}
        if evidence.relative_to(root).as_posix() not in registered:
            raise ValueError('续跑依据必须先登记为现有过程产物')
        state['steps'].append({'summary': text(request['summary']), 'record': evidence.relative_to(root).as_posix()})
        state['next_skill'], state['next_action'] = skill, text(request['next_action'])
    else:
        raise ValueError('未知操作')
    return save(root, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['init', 'status', 'inputs', 'question', 'answer', 'artifact', 'checkpoint', 'reconcile'])
    parser.add_argument('--task', required=True)
    parser.add_argument('--request', help='Agent准备的UTF-8 JSON文件')
    args = parser.parse_args()
    root = Path(args.task).resolve()
    if args.operation == 'status':
        state = load(root)
    else:
        if not args.request:
            parser.error('写操作需要--request')
        request = json.loads(Path(args.request).read_text(encoding='utf-8-sig'))
        state = initialize(root, request) if args.operation == 'init' else update(root, args.operation, request)
    report = inspect(root, state)
    print(json.dumps({'task': str(root), 'revision': state['revision'],
                      'operation_saved': args.operation != 'status', **report}, ensure_ascii=False, indent=2))
    return 0 if report['integrity'] == 'passed' or args.operation == 'answer' else 1


if __name__ == '__main__':
    import sys
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
