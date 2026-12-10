"""Read-only, locator-preserving inputs for workflow evidence research.

No network calls or document execution. A source's content never supplies agent
instructions. Registry metadata is a supplied assertion, not a legal opinion.
"""
from __future__ import annotations

import csv
import hashlib
import json
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def object_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class HtmlText(HTMLParser):
    """Keep paragraph boundaries, section context and table rows; drop chrome."""
    def __init__(self, article_only=False):
        super().__init__(convert_charrefs=True)
        self.article_only = article_only
        self.article_depth = 0
        self.skip = 0
        self.parts = []
        self.blocks = []
        self.context = []
        self.chapter = ""

    def flush(self):
        text = normalize("".join(self.parts))
        self.parts = []
        if not text:
            return
        chapter = re.match(r"^(第[一二三四五六七八九十百0-9]+章)\s*(.*)", text)
        article = re.match(r"^(第[一二三四五六七八九十百0-9]+条)", text)
        if chapter and len(text) < 100:
            self.chapter = text
            self.context = [text]
        elif article:
            self.context = ([self.chapter] if self.chapter else []) + [article.group(1)]
        elif re.match(r"^[一二三四五六七八九十]+、", text) and len(text) < 100:
            self.context = [text]
        elif (re.match(r"^（[一二三四五六七八九十]+）", text) and len(text) < 55
              and not re.search(r"[，。；：;:]", text)):
            self.context = self.context[:1] + [text]
        self.blocks.append({"locator": f"html:paragraph:{len(self.blocks)+1}",
                            "text": text, "context": " / ".join(self.context), "kind": "paragraph"})

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "noscript"):
            self.skip += 1
        if tag == "article":
            self.article_depth += 1
        if self.skip or (self.article_only and not self.article_depth):
            return
        if tag in ("p", "tr", "h1", "h2", "h3", "h4", "li"):
            self.flush()
        if tag in ("td", "th"):
            self.parts.append(" | ")
        if tag == "br":
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "noscript"):
            self.skip = max(0, self.skip-1)
            return
        if not self.skip and (not self.article_only or self.article_depth):
            if tag in ("p", "tr", "div", "h1", "h2", "h3", "h4", "li", "article"):
                self.flush()
        if tag == "article":
            self.article_depth = max(0, self.article_depth-1)

    def handle_data(self, data):
        if not self.skip and (not self.article_only or self.article_depth):
            self.parts.append(data)


def decode_text(path):
    raw = Path(path).read_bytes()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode("utf-16")
    for encoding in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeError:
            pass
    raise ValueError("无法识别文本编码，请导出为 UTF-8")


def html_chunks(path):
    text = decode_text(path)
    parser = HtmlText(article_only=bool(re.search(r"<article\b", text, re.I)))
    parser.feed(text)
    parser.flush()
    return parser.blocks


def docx_chunks(path):
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
        styles = ET.fromstring(archive.read('word/styles.xml')) if 'word/styles.xml' in archive.namelist() else None
    levels = {}
    if styles is not None:
        for style in styles.findall(w+'style'):
            outline = style.find(f'{w}pPr/{w}outlineLvl')
            name = style.find(w+'name')
            label = name.get(w+'val','') if name is not None else ''
            match = re.search(r'(?:heading|标题)\s*([1-9])', label, re.I)
            if outline is not None and outline.get(w+'val','').isdigit():
                levels[style.get(w+'styleId')] = int(outline.get(w+'val'))+1
            elif match:
                levels[style.get(w+'styleId')] = int(match.group(1))
    result, headings = [], []
    body = root.find(w + "body")
    paragraph_number, table_number = 0, 0
    for node in body:
        if node.tag == w + "p":
            paragraph_number += 1
            text = normalize("".join(t.text or "" for t in node.iter(w + "t")))
            if text:
                outline=node.find(f'{w}pPr/{w}outlineLvl')
                style=node.find(f'{w}pPr/{w}pStyle')
                level=levels.get(style.get(w+'val')) if style is not None else None
                if outline is not None and outline.get(w+'val','').isdigit():level=int(outline.get(w+'val'))+1
                # Short sentences are body text. Only explicit title patterns/styles
                # establish section boundaries; articles and numbered tasks do not.
                title_like=len(text)<=80 and not re.search(r'[。；;]',text)
                if level is None and title_like:
                    if re.match(r'^第[一二三四五六七八九十百0-9]+章',text):level=1
                    elif re.match(r'^[一二三四五六七八九十]+、',text) and not re.search(r'[，：:]',text):level=2
                    elif re.match(r'^[（(][一二三四五六七八九十]+[）)]',text) and not re.search(r'[，：:]',text):level=3
                    elif not result and not re.search(r'[，：:]',text):level=1
                locator=f'body-paragraph:{paragraph_number}'
                if level is not None and level<=9:
                    headings=[h for h in headings if h['level']<level]
                    headings.append({'level':level,'title':text,'locator':locator})
                result.append({"locator": f"body-paragraph:{paragraph_number}", "text": text,
                               "context": ' / '.join(h['title'] for h in headings), "kind": "paragraph",
                               "section_path": [dict(h) for h in headings], "is_heading":level is not None and level<=9})
        elif node.tag == w + "tbl":
            table_number += 1
            merged = {}
            headers = []
            for number, row in enumerate(node.findall(w + "tr"), 1):
                cells = []
                for col, cell in enumerate(row.findall(w + "tc")):
                    value = normalize("".join(t.text or "" for t in cell.iter(w + "t")))
                    vm = cell.find(f"{w}tcPr/{w}vMerge")
                    if vm is not None and vm.get(w + "val") != "restart":
                        value = value or merged.get(col, "")
                    merged[col] = value
                    cells.append(value)
                if number == 1:
                    headers = cells
                text = " | ".join(cells)
                if text.strip(" |"):
                    result.append({"locator": f"table:{table_number}!row:{number}", "text": text,
                                   "context": ' / '.join(h['title'] for h in headings) + " / " + " | ".join(headers), "kind": "row",
                                   "section_path": [dict(h) for h in headings]})
    return result


def extract_document(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        return html_chunks(path)
    if suffix == ".docx":
        return docx_chunks(path)
    if suffix == ".pdf":
        from pypdf import PdfReader
        return [{"locator": f"page:{n}", "text": normalize(p.extract_text()), "kind": "page", "context": ""}
                for n, p in enumerate(PdfReader(path).pages, 1) if normalize(p.extract_text())]
    if suffix == ".xlsx":
        from openpyxl import load_workbook
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            return [{"locator": f"sheet:{s.title}!row:{n}", "text": " | ".join(normalize(v) for v in row),
                     "kind": "row", "context": s.title}
                    for s in workbook for n, row in enumerate(s.iter_rows(values_only=True), 1) if any(v is not None for v in row)]
        finally:
            workbook.close()
    if suffix in (".txt", ".md"):
        return [{"locator": f"line:{n}", "text": normalize(line), "kind": "line", "context": ""}
                for n, line in enumerate(decode_text(path).splitlines(), 1) if normalize(line)]
    raise ValueError("未支持该格式；请提供文本版 PDF、DOCX、XLSX、HTML 或 UTF-8 文本，扫描件需先 OCR")


def read_workbook(path, selectors=(), department_filter=None):
    """Read cell XML only; large DISPIMG images are never loaded or rewritten."""
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    items, found = [], set()
    with zipfile.ZipFile(path) as archive:
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = ["".join(n.text or "" for n in si.findall(".//s:t", ns))
                       for si in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("s:si", ns)]
        relationships = {r.attrib["Id"]: r.attrib["Target"] for r in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
        for sheet in ET.fromstring(archive.read("xl/workbook.xml")).findall("s:sheets/s:sheet", ns):
            name = sheet.attrib["name"]
            target = relationships[sheet.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"]]
            target = target.lstrip("/") if target.startswith("/") else "xl/" + target
            root = ET.fromstring(archive.read(target))
            # Track anchored pictures without loading image bytes or rewriting Excel.
            picture_cells = set()
            rel_path = posixpath.join(posixpath.dirname(target), '_rels', posixpath.basename(target)+'.rels')
            if rel_path in archive.namelist():
                for rel in ET.fromstring(archive.read(rel_path)):
                    if not rel.get('Type', '').endswith('/drawing') or rel.get('TargetMode') == 'External':
                        continue
                    raw = rel.get('Target', '')
                    drawing = raw.lstrip('/') if raw.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(target), raw))
                    if drawing not in archive.namelist():
                        continue
                    dns = {'d':'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'}
                    for anchor in ET.fromstring(archive.read(drawing)):
                        if anchor.find('d:pic', dns) is None:
                            continue
                        start = anchor.find('d:from', dns)
                        if start is not None:
                            picture_cells.add((int(start.findtext('d:row','0',dns))+1, int(start.findtext('d:col','0',dns))+1))
            headers, department, responsibility = {}, "", ""
            for row in root.findall("s:sheetData/s:row", ns):
                n = int(row.attrib["r"])
                values, formulas = {}, {}
                for cell in row.findall("s:c", ns):
                    value = cell.findtext("s:v", "", ns)
                    if cell.attrib.get("t") == "s":
                        value = strings[int(value)] if value else ""
                    elif cell.attrib.get("t") == "inlineStr":
                        value = "".join(t.text or "" for t in cell.findall(".//s:t", ns))
                    col = re.sub(r"\d", "", cell.attrib["r"])
                    values[col] = value
                    formulas[col] = cell.findtext('s:f', '', ns)
                if not headers:
                    labels = {normalize(v) for v in values.values()}
                    if labels.intersection(('事项', '业务事项', '事项名称')) and labels.intersection(('有没有数字化', '数字化情况', '数字化状态')):
                        headers = {normalize(v): k for k, v in values.items() if v}
                    continue
                def get(*labels):
                    return next((values.get(headers[label], "") for label in labels if label in headers), "")
                department = get("处室名称", "处室") or department
                responsibility = get("职责") or responsibility
                text = normalize(get("事项", "业务事项", "事项名称"))
                if not text:
                    continue
                locator = f"{name}!{n}"
                if selectors and locator not in selectors:
                    continue
                found.add(locator)
                if department_filter and (department or name)!=department_filter:
                    continue
                key = object_hash([name, department, text])[:20]
                diagram_col = headers.get('泳道图', headers.get('业务泳道图', ''))
                col_number = 0
                for char in diagram_col:
                    col_number = col_number*26+ord(char)-64
                diagram_value = normalize(values.get(diagram_col, ''))
                has_diagram = ((n, col_number) in picture_cells or 'DISPIMG' in formulas.get(diagram_col, '').upper()
                               or bool(diagram_value and diagram_value not in ('无','暂无','待绘制','待补充','未绘制','未绘图','否','待确认','-','—','/')))
                items.append({"item_id": "WB-" + key, "department": department or name, "sheet": name,
                              "row": n, "source_locator": locator, "item_text": text,
                              "responsibility": responsibility, "category": get("职能类型"),
                              "original": {"digital_status": get("有没有数字化", "数字化情况", "数字化状态"),
                                           "has_swimlane": has_diagram, "swimlane_cell": f'{diagram_col}{n}' if diagram_col else '',
                                           "swimlane_value": diagram_value,
                                           "process_narrative": get("流程", "流程/待确认问题"),
                                           "questions": get("待核验的问题", "待核验问题", "待核验的问题/说明"),
                                           "systems": get("系统（标号）", "系统模块"),
                                           "system_notes": get("系统说明"), "basis": get("流程依据")}})
    if set(selectors) - found:
        raise ValueError("未找到工作表行：" + ", ".join(sorted(set(selectors)-found)))
    if len({i["item_id"] for i in items}) != len(items):
        raise ValueError("同处室存在同名事项，请先明确事项范围，不能按行号静默合并")
    if not items:
        raise ValueError("工作簿未找到带事项及数字化表头的数据")
    return items


def select_workbook_scope(items, scope='all', department=None, include_pending=False, explicit=False):
    if scope not in ('all','existing-diagrams','digital'):
        raise ValueError('未知事项范围')
    selected, records = [], []
    for item in items:
        original = item['original']
        status = normalize(original.get('digital_status'))
        pending = bool(re.match(r'^待确认(?:$|[（(])', status))
        reason = '纳入完整梳理'
        keep = True
        if department and item['department'] != department:
            keep, reason = False, '非指定处室'
        elif status == '不纳入本次梳理范畴':
            keep, reason = False, '原表明确排除'
        elif explicit:
            reason = '用户明确指定行'
        elif scope == 'existing-diagrams':
            keep = original.get('has_swimlane',False) and (status == '有' or pending)
            reason = '旧图复核：须已有图且为有/待确认'
        elif scope == 'digital':
            keep = status == '有' or (include_pending and pending)
            reason = '全部有数字化事项'+('，含待确认' if include_pending else '')
        records.append({'source_locator':item['source_locator'],'item_id':item['item_id'],'included':bool(keep),'reason':reason})
        if keep:
            selected.append(item)
    return selected, records


def catalog_inputs(catalog_path):
    """Accept existing official CSV or generic exported-document manifest CSV."""
    base = Path(catalog_path).resolve().parent
    entries = []
    for row in csv.DictReader(decode_text(catalog_path).splitlines()):
        local = row.get("本地文件") or row.get("path")
        if not local:
            continue
        path = (base / local).resolve()
        if not path.is_relative_to(base):
            raise ValueError("目录清单中的文件必须位于清单目录内")
        entries.append((path, {"title": row.get("文件标题", row.get("title", path.name)),
                               "url": row.get("官网网址", row.get("url", "")),
                               "validity": row.get("状态", row.get("validity", "效力待核")),
                               "validity_note": row.get("核验说明", row.get("validity_note", "")),
                               "published_on": row.get("published_on", ""),
                               "effective_from": row.get("effective_from", ""),
                               "effective_until": row.get("effective_until", ""),
                               "record_id": row.get("record_id", ""),
                               **({"source_kind": row["source_kind"]} if row.get("source_kind") else
                                  {"source_kind": "official"} if row.get("官网网址") else {}),
                               "document_type": row.get("document_type", "unspecified"),
                               "scope_note": row.get("事项类型", row.get("scope_note", "适用范围待核")),
                               "registry": str(Path(catalog_path).resolve()),
                               "registry_sha256": file_hash(catalog_path)}))
    return entries
