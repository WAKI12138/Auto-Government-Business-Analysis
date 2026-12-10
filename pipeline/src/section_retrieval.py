"""Explicit full-section recall over immutable original chunks, without ranking caps."""
from collections import defaultdict


def section_catalog(documents, chunks):
    groups=defaultdict(list)
    for c in chunks:groups[c['document_id']].append(c)
    result=[]
    for d in documents:
        sections={}
        for c in groups[d['document_id']]:
            for h in c.get('section_path',[]):
                key=h['locator']
                if key not in sections:
                    sections[key]={'document_id':d['document_id'],'title':h['title'],
                                   'start_locator':key,'end_locator':c['locator'],'chunks':0}
                sections[key]['end_locator']=c['locator'];sections[key]['chunks']+=1
        result.extend(sections.values())
    return result


def expand_sections(items, documents, chunks, selections):
    """Ranges use extraction order, not lexicographic locator order."""
    if not isinstance(selections,list):raise ValueError('章节选择须为列表')
    item_ids={i['item_id'] for i in items};docs={d['document_id']:d for d in documents}
    grouped=defaultdict(list)
    for c in chunks:grouped[c['document_id']].append(c)
    pins=[];coverage=[]
    for s in selections:
        if not isinstance(s,dict) or not all(isinstance(s.get(k),str) and s[k].strip() for k in ('item_id','document_id','start_locator','end_locator','reason')):
            raise ValueError('章节选择须包含事项、文档、起止定位及选择理由')
        if s['item_id'] not in item_ids or s['document_id'] not in docs:raise ValueError('章节引用的事项或文档不存在')
        rows=grouped[s['document_id']];locators=[c['locator'] for c in rows]
        if s['start_locator'] not in locators or s['end_locator'] not in locators:raise ValueError('章节起止定位不存在，不能沿用旧快照定位')
        start,end=locators.index(s['start_locator']),locators.index(s['end_locator'])
        if start>end:raise ValueError('章节起止次序颠倒')
        selected=rows[start:end+1]
        pins.extend({'item_id':s['item_id'],'chunk_id':c['chunk_id'],'reason':'整段召回：'+s['reason']} for c in selected)
        coverage.append({**s,'document_sha256':docs[s['document_id']]['sha256'],
                         'selected_chunks':len(selected),'chunk_ids':[c['chunk_id'] for c in selected],
                         'status':'retrieved-not-reviewed'})
    return pins,coverage
