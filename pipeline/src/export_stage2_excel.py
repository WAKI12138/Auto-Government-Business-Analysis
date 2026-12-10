#!/usr/bin/env python3
"""Export approved Stage 2 assessments to the nine-column review workbook."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from system_modules import module_text

HEADERS = ['处室名称', '职责', '事项', '职能类型', '有没有数字化',
           '流程/待确认问题', '泳道图', '系统模块', '流程依据']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case_dir')
    parser.add_argument('--output')
    args = parser.parse_args()
    case = Path(args.case_dir).resolve()
    manifest = json.loads((case / 'case.json').read_text(encoding='utf-8'))
    if manifest.get('stage') != 'gate-2' or manifest.get('status') != 'approved':
        raise ValueError('Gate 2 未批准')
    stage1 = json.loads((case / manifest['stage_1_approved_artifact']).read_text(encoding='utf-8'))
    stage2 = json.loads((case / manifest['stage_2_approved_artifact']).read_text(encoding='utf-8'))
    source = json.loads((case / 'inputs/responsibilities.json').read_text(encoding='utf-8'))
    items = {item['item_id']: item for item in stage1['items']}
    responsibilities = {item['responsibility_id']: item for item in source['responsibilities']}
    rows = []
    for assessment in stage2['assessments']:
        item = items[assessment['item_id']]
        basis = [f"【直接证据】{ref.get('filename', '')} {ref['locator']}：{ref['quote']}"
                 for ref in assessment['evidence_refs']]
        basis.extend('【分析整理】' + text for text in assessment['inference_notes'])
        basis.extend('【人工补充】' + text for text in assessment['human_additions'])
        rows.append([
            source['organization']['department_name'],
            responsibilities[item['source_responsibility_id']]['source_text'],
            item['item_text'], item['category'], assessment['digital_status'],
            assessment['process_narrative'], '', module_text(assessment), '\n'.join(basis),
        ])
    if not rows:
        raise ValueError('没有可导出的 Stage 2 事项')
    output = (Path(args.output).resolve() if args.output else
              case / 'deliverables' / f"{source['organization']['department_name']}-第二部分人工审核稿.xlsx")
    output.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '三定方案业务梳理'
    sheet.append(HEADERS)
    for row in rows:
        sheet.append(row)
    if len(rows) > 1:
        sheet.merge_cells(start_row=2, start_column=1, end_row=len(rows) + 1, end_column=1)
    group_start = 2
    previous = items[stage2['assessments'][0]['item_id']]['source_responsibility_id']
    for row_number, assessment in enumerate(stage2['assessments'][1:], start=3):
        current = items[assessment['item_id']]['source_responsibility_id']
        if current != previous:
            if row_number - 1 > group_start:
                sheet.merge_cells(start_row=group_start, start_column=2,
                                  end_row=row_number - 1, end_column=2)
            group_start, previous = row_number, current
    if len(rows) + 1 > group_start:
        sheet.merge_cells(start_row=group_start, start_column=2,
                          end_row=len(rows) + 1, end_column=2)
    thin = Side(style='thin', color='000000')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill('solid', fgColor='BFBFBF')
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = border
    for row_number in range(2, len(rows) + 2):
        for column in range(1, 10):
            cell = sheet.cell(row_number, column)
            cell.border = border
            cell.alignment = Alignment(horizontal='center' if column in (1, 4, 5, 7) else 'left',
                                       vertical='center', wrap_text=True)
        sheet.row_dimensions[row_number].height = 96
    for column, width in zip('ABCDEFGHI', [18, 50, 42, 12, 14, 80, 18, 70, 90]):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = 'A2'
    workbook.save(output)
    print(json.dumps({'output': str(output), 'item_count': len(rows),
                      'g_nonempty': sum(bool(row[6]) for row in rows)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
