"""Select project-authored context first and expose what was actually selected."""
import re

CONTEXT_FILES = 16
PROJECT = re.compile(r'readme|(?:^|/)(?:notes?|progress|minutes|drafts?|protocols?)(?:/|[._-]|$)|项目|进度|进展|纪要|会议记录|周报|实验记录|实验日志|研究计划|工作文档|工作记录|讨论|组会|申报|新成员|方案|测量约定|开题|初稿|草稿|交接|数据字典|任务', re.I)
REFERENCE = re.compile(r'web\s*of\s*science|参考|文献|论文学习|references?|bibliography|papers?(?:/|$)', re.I)


def purpose(path, meta):
    explicit=meta.get('purpose','auto')
    if explicit in ('project','reference'):
        return explicit
    if REFERENCE.search(path):
        return 'reference'
    if PROJECT.search(path) or path.lower().endswith(('.docx','.pptx','.odt')):
        return 'project'
    return 'other'


def ordered_paths(snapshot, selected=''):
    catalog=snapshot.get('catalog',{})
    def score(path):
        meta=catalog.get(path,{})
        kind=meta.get('kind','文本')
        return (snapshot['files'][path]!=selected if selected else False,
                {'project':0,'other':1,'reference':2}[purpose(path,meta)],
                kind not in ('文档','文本'),path.casefold())
    return sorted(snapshot['files'],key=score)


def excerpt(text, question, limit=1600):
    if len(text)<=limit:
        return text
    # Keep introductory context, then find relevant middle/end passages locally.
    terms=search_terms(question)
    chunks=[(offset,text[offset:offset+700]) for offset in range(0,len(text),700)]
    ranked=sorted(chunks[1:],key=lambda pair:sum(pair[1].casefold().count(term) for term in terms),reverse=True)
    picked=ranked[0] if ranked else chunks[0]
    if not terms or not any(term in picked[1].casefold() for term in terms):
        picked=chunks[-1]
    return (text[:700]+'\n[相关位置摘录 · 字符 '+str(picked[0])+']\n'+picked[1])[:limit]



def search_terms(question):
    words = re.findall(r'[A-Za-z][A-Za-z0-9_-]{2,}|[\u4e00-\u9fff]{2,}', question.casefold())
    return list(dict.fromkeys(part for word in words for part in
        ([word] if word.isascii() or len(word)<=4 else
         [word[i:i+2] for i in range(len(word)-1)])))[:32]


def retrieve(con, snapshot, question, selected='', limit=CONTEXT_FILES, allowed=None):
    """Scan extracted text one file at a time. Apply the explicit allowlist before ranking."""
    from records import evidence
    terms=search_terms(question)
    candidates=[]
    allow=None if allowed is None else set(allowed)
    unavailable=[]
    for path in ordered_paths(snapshot,selected):
        aid=snapshot['files'][path]
        meta=snapshot.get('catalog',{}).get(path,{})
        if meta.get('kind') in ('图像','原件'):
            unavailable.append(aid)
            continue
        data=evidence(con,aid)
        if not data['text'].strip():
            unavailable.append(aid)
            continue
        if allow is not None and aid not in allow:
            continue
        text=data['text'].casefold()
        hits=sum(term in text or term in path.casefold() for term in terms)
        role=purpose(path,meta)
        # A matching file outranks unrelated documents; among matches favour the project.
        rank=(aid!=selected,not hits,{'project':0,'other':1,'reference':2}[role],-hits)
        candidates.append((rank,aid,role,hits))
    result=[]
    for _,aid,role,hits in sorted(candidates,key=lambda x:x[0])[:limit]:
        item=evidence(con,aid)
        result.append({'ref':aid,'name':item['name'],'purpose':role,
                       'matches':hits,'excerpt':excerpt(item['text'],question)})
    total=len(snapshot['files'])
    return result,dict(total=total,selected=len(result),readable=total-len(unavailable),
                       unavailable=unavailable,excluded=total-len(unavailable)-len(candidates))


def context_materials(con,snapshot,question,selected='',limit=CONTEXT_FILES,allowed=None):
    return retrieve(con,snapshot,question,selected,limit,allowed)[0]
