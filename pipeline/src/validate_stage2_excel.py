#!/usr/bin/env python3
"""Validate Stage 2 nine-column workbook and required blank swimlane column."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import load_workbook

from export_stage2_excel import HEADERS
from system_modules import module_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case_dir')
    parser.add_argument('workbook')
    args = parser.parse_args()
    case = Path(args.case_dir).resolve()
    manifest = json.loads((case / 'case.json').read_text(encoding='utf-8'))
    stage1 = json.loads((case / manifest['stage_1_approved_artifact']).read_text(encoding='utf-8'))
    stage2 = json.loads((case / manifest['stage_2_approved_artifact']).read_text(encoding='utf-8'))
    source = json.loads((case / 'inputs/responsibilities.json').read_text(encoding='utf-8'))
    items = {item['item_id']: item for item in stage1['items']}
    responsibilities = {item['responsibility_id']: item for item in source['responsibilities']}
    sheet = load_workbook(Path(args.workbook), data_only=False)['三定方案业务梳理']
    errors = []
    if [sheet.cell(1, column).value for column in range(1, 10)] != HEADERS:
        errors.append('表头不匹配')
    if sheet.max_row != len(stage2['assessments']) + 1 or sheet.max_column != 9:
        errors.append(f'尺寸错误 {sheet.max_row}x{sheet.max_column}')
    department = responsibility = None
    for row_number, assessment in enumerate(stage2['assessments'], start=2):
        item = items[assessment['item_id']]
        if sheet.cell(row_number, 1).value is not None:
            department = sheet.cell(row_number, 1).value
        if sheet.cell(row_number, 2).value is not None:
            responsibility = sheet.cell(row_number, 2).value
        actual = [department, responsibility] + [sheet.cell(row_number, c).value for c in range(3, 6)]
        expected = [source['organization']['department_name'],
                    responsibilities[item['source_responsibility_id']]['source_text'],
                    item['item_text'], item['category'], assessment['digital_status']]
        if actual != expected:
            errors.append(f'第{row_number}行A-E不匹配')
        if sheet.cell(row_number, 7).value not in (None, ''):
            errors.append(f'第{row_number}行G列应为空')
        if (sheet.cell(row_number, 8).value or '') != module_text(assessment):
            errors.append(f'第{row_number}行系统模块列不匹配')
    if sheet.freeze_panes != 'A2':
        errors.append('未冻结首行')
    result = {'valid': not errors, 'rows': sheet.max_row, 'columns': sheet.max_column,
              'g_nonempty': sum(sheet.cell(row, 7).value not in (None, '')
                                for row in range(2, sheet.max_row + 1)), 'errors': errors}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
