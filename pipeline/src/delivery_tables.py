"""Export three linked review tables; never infer authority or system use."""
from __future__ import annotations

import csv
from io import BytesIO
import math
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def evidence_text(graph, entity=None):
    catalog = graph.get('evidence_catalog', {})
    ids = [r['candidate_id'] for r in entity.get('evidence_refs', [])] if entity is not None else list(catalog)
    return '\n'.join(dict.fromkeys(catalog[i]['title']+' · '+catalog[i]['locator'] for i in ids)) or '待补证'


def build_tables(bundle, proposal, artifact):
    items = {i['item_id']: i for i in bundle['payload']['items']}
    assessments = {a['item_id']: a for a in proposal['assessments']}
    tables = [
        ('表1-职能清表', ['序号','事项ID','处室','业务事项','原表职责及职能类型','流程参与主体','事项依据（文件名及定位）','梳理后流程','原表数字化状态','图号及页签','待确认事项','审核状态'], []),
        ('表2-应用清表', ['序号','事项ID','承载业务事项','原表系统名称或模块','原表系统说明','原表数字化状态','本次系统核对记录','应用及在用状态核验','图号及页签'], []),
        ('表3-事项流程节点对照表', ['表1序号','事项ID','业务事项','图号及页签','节点ID','节点名称','业务主体（原文）','输入材料','输出材料或结果','后续节点及条件','节点依据（文件名及定位）','表2序号','核验状态'], [])]
    for number, model in enumerate(artifact['models'], 1):
        iid=model['item_id']; item=items[iid]; a=assessments[iid]; original=item['original']
        graph=model['workflow_evidence']
        figure=f'图{number:02d} · {model["page_name"]}'
        tables[0][2].append([number,iid,item['department'],item['item_text'],
            '；'.join(v for v in (item.get('responsibility',''),item.get('category','')) if v) or '待确认',
            '；'.join(l['name'] for l in model['lanes']),evidence_text(graph),graph['process_narrative'],
            original.get('digital_status') or '待确认',figure,'；'.join(model['unresolved_questions']) or '未列额外缺口；仍待人工核验',
            '缺证草稿' if model['completeness']=='partial' else '流程结构可成图；待业务审核'])
        tables[1][2].append([number,iid,item['item_text'],original.get('systems') or '未提供',
            original.get('system_notes') or '未提供',original.get('digital_status') or '待确认',
            '；'.join(model['system_notes']) or '缺少系统核验资料',
            '沿用原表，未由本次打包独立核验；无资料不等于无系统',figure])
        for node in graph['nodes']:
            edges=[e for e in graph['edges'] if e['source']==node['node_id']]
            next_steps='\n'.join(e['target']+'：'+e.get('branch_label',e['condition']) for e in edges)
            if not next_steps:
                next_steps='形成上述结果并结束' if model['completeness']=='complete' else '后续交接待确认，不能据此断定结束'
            tables[2][2].append([number,iid,item['item_text'],figure,node['node_id'],node['action'],
                node['actor'],node['inputs'],node['outputs'],next_steps,evidence_text(graph,node),number,
                {'direct':'有原文引用；待业务审核','inferred':'分析整理；待业务审核','unresolved':'待补证'}[node['evidence_kind']]])
        if not graph['nodes']:
            tables[2][2].append([number,iid,item['item_text'],figure,'待补证','暂无有依据的流程节点','待确认','待确认','待确认','待确认','待补证',number,'缺证草稿，不虚构节点'])
    if any(m.get('scenario') for m in artifact['models']):
        scopes = {i:m.get('scenario', '见流程说明') for i,m in enumerate(artifact['models'],1)}
        for _, headers, rows in tables:
            headers.append('本图场景范围')
            for row in rows:
                row.append(scopes[row[0]])
    return tables


def plain(value):
    # Excel XML cannot contain control characters; retain all readable content.
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(value if value is not None else ''))


def export_tables(root, bundle, proposal, artifact, diagram_path):
    root=Path(root)
    tables=build_tables(bundle,proposal,artifact)
    wb=Workbook(); wb.remove(wb.active)
    note='待核验草稿。三表按事项ID关联；参与主体不等于法定负责主体；原表系统记录未独立确认。'
    for name,headers,rows in tables:
        ws=wb.create_sheet(name)
        ws.merge_cells(start_row=1,start_column=1,end_row=1,end_column=len(headers))
        ws.cell(1,1,name).font=Font(name='微软雅黑',size=18,bold=True,color='FFFFFF')
        ws.cell(1,1).fill=PatternFill('solid',fgColor='23465D')
        ws.row_dimensions[1].height=34
        ws.merge_cells(start_row=2,start_column=1,end_row=2,end_column=len(headers))
        ws.cell(2,1,note).font=Font(name='微软雅黑',size=11,color='665522')
        ws.cell(2,1).alignment=Alignment(wrap_text=True,vertical='center')
        ws.row_dimensions[2].height=32
        ws.append(headers)
        widths=[]
        for col,label in enumerate(headers,1):
            width=10 if label in ('序号','表1序号','表2序号') else 28 if label=='事项ID' else 19 if label in ('节点ID','处室','原表数字化状态') else 40
            widths.append(width);ws.column_dimensions[get_column_letter(col)].width=width
            cell=ws.cell(3,col);cell.font=Font(name='微软雅黑',size=11,bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='3B6178');cell.alignment=Alignment(wrap_text=True,vertical='center')
        ws.row_dimensions[3].height=34
        for row_index,row in enumerate(rows,4):
            lines=1
            for col,value in enumerate(row,1):
                cell=ws.cell(row_index,col,plain(value))
                cell.data_type='s'  # User material can begin with '=', '+', or '@'.
                cell.font=Font(name='微软雅黑',size=11,color='222222')
                cell.alignment=Alignment(wrap_text=True,vertical='top')
                cell.fill=PatternFill('solid',fgColor='F1F5F8' if row_index%2==0 else 'FFFFFF')
                cell.border=Border(bottom=Side(style='hair',color='CED8DE'))
                lines=max(lines,sum(max(1,math.ceil(len(part)*1.8/widths[col-1])) for part in plain(value).split('\n')))
            ws.row_dimensions[row_index].height=min(300,max(42,lines*16+10))
        ws.freeze_panes='D4';ws.auto_filter.ref=f'A3:{get_column_letter(len(headers))}{max(3,ws.max_row)}'
        ws.sheet_view.zoomScale=75
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A3
        ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
        ws.print_title_rows='1:3';ws.print_options.horizontalCentered=True
        ws.print_area=f'A1:{get_column_letter(len(headers))}{ws.max_row}'
        with (root/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(headers)
            writer.writerows(["'"+plain(v) if plain(v).lstrip().startswith(('=','+','-','@')) else plain(v) for v in row] for row in rows)
        def md(value):
            return plain(value).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('|','&#124;').replace('\n','<br>')
        content=['# '+name,'',note,'','| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']
        content += ['| '+' | '.join(md(v) for v in row)+' |' for row in rows]
        (root/(name+'.md')).write_text('\n'.join(content)+'\n',encoding='utf-8')
    target=root/'两清一图-梳理表格.xlsx'
    wb.save(target);wb.close()
    # Some openpyxl 3.1.x read-only iterators retain file handles after close().
    # Validate the generated bytes so Windows can safely move the delivery folder.
    check=load_workbook(BytesIO(target.read_bytes()),read_only=True,data_only=False)
    try:
        for name,headers,rows in tables:
            ws=check[name]
            if list(next(ws.iter_rows(min_row=3,max_row=3,values_only=True))) != headers or ws.max_row != len(rows)+3:
                raise ValueError('Excel导出表头或行数不一致：'+name)
            for excel_row,expected in zip(ws.iter_rows(min_row=4),rows):
                if [c.value or '' for c in excel_row] != [plain(v) for v in expected] or any(c.data_type=='f' for c in excel_row):
                    raise ValueError('Excel导出文本变化或出现未授权公式：'+name)
    finally:
        check.close()
    (root/'交付说明.md').write_text(f'''# 两清一图工作包交付说明

本包为待核验草稿，不代表业务部门已确认或批准。资料基准日：{bundle['payload']['as_of']}。

## 查看顺序

1. 双击 `00_成果导航.html`，查看输入材料、事项、图形和原文。
2. 用 Excel 打开 `两清一图-梳理表格.xlsx`，三个页签对应三张表；CSV和Markdown为同源版本。
3. 用 draw.io 打开 `{diagram_path}`，共{len(artifact['models'])}页；图旁附逐行工作记录。
4. 查看 `04_依据与待确认` 的证据索引、补件清单和两轮处理台账。

## 三表口径

- 表1-职能清表：事项、原表职责类型、流程参与主体、流程依据和待确认问题。节点参与不等于法定责任分工，不自动填组织/负责/督导/参与的主协标记。
- 表2-应用清表：逐事项记录原表系统、模块、数字化原值和核对边界。不凭“缺少材料”推断“无系统”，不自动编造平台编码、运营方或在用状态。
- 表3-事项流程节点对照表：同一事项ID连接表1、表2和图中业务节点，保留输入、输出、后续条件及依据。开始/结束等结构符号不冒充业务节点；缺证事项明确保留占位说明。

原材料副本与可读正文位于 `01_输入材料`，机器过程记录位于 `05_过程记录`。HTML/SVG是核验预览，实际draw.io逐页导出图片由 `scripts/export_drawio_pages.py` 执行并目视检查，不能用近似预览代替。

本打包命令整理已有分析提案，不自主调用模型。拿到新的原始资料后，先索引、由Agent核读并修订提案，再导出新版本。引航样例仅作格式参考，不是其他业务事项的事实依据。
''',encoding='utf-8')
    return target
