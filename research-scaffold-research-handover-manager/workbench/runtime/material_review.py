"""Summarize a snapshot's file organization from verifiable metadata."""
from material_context import purpose
from collections import Counter, defaultdict
from pathlib import PurePosixPath
import re


CODE = {'.py','.r','.m','.sql','.js','.ipynb','.sh','.jl'}
CATEGORIES = ['数据表','说明文档','代码与笔记本','图像','其他原件']


def category(path, meta):
    if PurePosixPath(path).suffix.lower() in CODE:
        return '代码与笔记本'
    return {'数据表':'数据表','文档':'说明文档','文本':'说明文档',
            '笔记本':'代码与笔记本','图像':'图像'}.get(meta['kind'],'其他原件')


def analyze_materials(snapshot,artifacts):
    files=[]
    catalog=snapshot.get('catalog',{})
    for item in artifacts:
        path=item['role']
        aid=item['id']
        name=item['name']
        meta=catalog.get(path,{'kind':'文本','sheets':{}})
        files.append({'path':name,'ref':aid,'sha':item['sha'],
                      'category':category(name,meta),'kind':meta['kind'],
                      'sheets':meta.get('sheets',{}),'note':meta.get('note','')})
    by_sha=defaultdict(list)
    by_name=defaultdict(list)
    by_schema=defaultdict(list)
    counts=Counter(f['category'] for f in files)
    for f in files:
        by_sha[f['sha']].append(f)
        by_name[PurePosixPath(f['path']).name.casefold()].append(f)
        for title, meta in f['sheets'].items():
            by_schema[tuple(meta['columns'])].append({'path':f['path'],'ref':f['ref'],'sheet':title})

    groups=[]
    for matches in by_sha.values():
        if len(matches)>1:
            groups.append({'title':'内容完全相同','detail':'SHA-256 一致。核对用途后，可确定一份引用主件。',
                           'files':matches})
    for matches in by_name.values():
        if len({f['sha'] for f in matches})>1:
            groups.append({'title':'同名文件内容不同','detail':'请依据来源或日期确认用途，建议补充版本或批次名称。',
                           'files':matches})
    versions=[f for f in files if re.search(r'最终|终稿|副本|拷贝|(?:final|copy|backup)(?=[\W_\d]|$)',PurePosixPath(f['path']).stem,re.I)]
    if versions:
        groups.append({'title':'名称含版本或副本标记','detail':'这些名称提供了版本线索，当前使用哪一版仍需研究者确认。',
                       'files':versions})
    unread=[f for f in files if f['kind']=='原件']
    if unread:
        groups.append({'title':'部分材料仅归档','detail':'请查看解析说明，必要时补充可读取的表格或文本。',
                       'files':unread})
    aligned=[{'columns':list(columns),'files':matches} for columns,matches in by_schema.items() if len(matches)>1]
    summary=f"本版共 {len(files)} 份材料，"+'、'.join(f'{name} {counts[name]} 份' for name in CATEGORIES if counts[name])+'。'
    summary+=f"识别到 {sum(len(f['sheets']) for f in files)} 张可核查工作表。"
    reading=sorted(files,key=lambda f:(
        {'project':0,'other':1,'reference':2}[purpose(f['path'],catalog.get(f['path'],{}))],
        0 if re.search(r'readme|说明|约定|方案|protocol|dictionary',f['path'],re.I) else 1,
        CATEGORIES.index(f['category']),f['path']))[:3]
    plan=[{'folder':folder,'count':counts[kind]} for kind,folder in zip(CATEGORIES,['数据/','说明/','代码/','图件/','其他原件/']) if counts[kind]]
    for group in groups:
        group['files']=[{'path':f['path'],'ref':f['ref'],'note':f['note']} for f in group['files']]
    reading=[{'path':f['path'],'ref':f['ref']} for f in reading]
    return {'version':snapshot['version'],'summary':summary,'groups':groups,'aligned_tables':aligned,
            'reading_order':reading,'layout':plan,'category_counts':dict(counts),
            'scope':'依据路径、解析类型、内容哈希和表头生成整理建议。表头一致的表仍需核对单位、批次和采样口径。'}


def review_markdown(review,compact=True):
    def names(items):
        return '、'.join('「'+(f['path']+(' / '+f['sheet'] if 'sheet' in f else '')).replace('\n',' ')+'」' for f in (items[:6] if compact else items))+('等' if compact and len(items)>6 else '')
    lines=['## 文件整理分析',f"快照 v{review['version']}",review['summary'],review['scope']]
    if review['reading_order']:
        lines.append('建议阅读顺序　'+' → '.join(f['path'] for f in review['reading_order']))
    for group in review['groups']:
        lines.append(group['title']+'　'+names(group['files'])+'。'+group['detail'])
    for group in (review['aligned_tables'][:4] if compact else review['aligned_tables']):
        lines.append('表头一致的工作表　'+names(group['files'])+'。可先核对单位与批次，再判断是否需要合并。')
    lines.append('建议按用途归档　'+'、'.join(p['folder'] for p in review['layout']))
    return '\n\n'.join(lines)
