"""Read user-selected project materials without running project code."""
import csv
import io
import json
import math
import re
import statistics
import zipfile
from pathlib import PurePosixPath
from xml.etree import ElementTree

from records import dump, parse_file

FILE_LIMIT = 60 * 1024 * 1024
BATCH_LIMIT = 640 * 1024 * 1024
FILE_COUNT = 2500
ROW_LIMIT = 20000
CELL_LIMIT = 300000
TEXT_EXT = {'.md','.txt','.rst','.log','.tex','.yaml','.yml','.toml','.ini','.xml',
            '.py','.r','.sql','.js','.m','.ipynb','.bib','.html','.css','.json'}
SKIP_DIR = {'node_modules','__pycache__','venv','env','.venv','__macosx'}
TABULAR = {'.csv','.tsv','.tab','.xlsx','.xlsm','.ods','.json','.jsonl','.ndjson'}
PROTECTED_EXT = {'.key','.pem','.p12','.pfx','.sqlite','.sqlite3'}

def clean_path(name):
    parts = name.replace('\\','/').split('/')
    if any(p in ('','.','..') or ':' in p or any(ord(c)<32 for c in p) for p in parts):
        raise ValueError('文件路径无效')
    if len(name)>500:
        raise ValueError('文件路径过长')
    if any(p.startswith('.') or p.lower() in SKIP_DIR for p in parts) or PurePosixPath(name).suffix.lower() in PROTECTED_EXT:
        return None
    return '/'.join(parts)

def decode(raw):
    for encoding in ('utf-8-sig','utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'gb18030'):
        try:
            value=raw.decode(encoding)
            if '\x00' not in value:
                return value
        except UnicodeError:
            continue
    raise ValueError('未识别文本编码')

def iter_unpack(items, stats):
    """Yield one original at a time, accepting bytes or a spooled upload stream."""
    seen=set()
    total=0
    def checked(name, raw):
        nonlocal total
        if name in seen:
            raise ValueError('同批文件路径重复：'+name)
        total+=len(raw)
        if len(raw)>FILE_LIMIT or total>BATCH_LIMIT or len(seen)>=FILE_COUNT:
            raise ValueError('每份材料限 60 MiB，单批限 2500 份、640 MiB')
        seen.add(name)
        return name,raw
    for name,source in items:
        name=clean_path(name)
        if not name:
            stats['skipped']+=1
            continue
        stream=io.BytesIO(source) if isinstance(source,bytes) else source
        stream.seek(0)
        if name.lower().endswith('.zip'):
            with zipfile.ZipFile(stream) as archive:
                if len(archive.infolist())>40000:
                    raise ValueError('压缩包目录过大')
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    path=clean_path(info.filename)
                    if not path:
                        stats['skipped']+=1
                        continue
                    if info.file_size>FILE_LIMIT or total+info.file_size>BATCH_LIMIT or info.flag_bits & 1:
                        raise ValueError('压缩包超限或受密码保护')
                    prefix='' if len(items)==1 else name[:-4]+'/'
                    yield checked(prefix+path,archive.read(info))
        else:
            yield checked(name,stream.read(FILE_LIMIT+1))
    if not seen:
        raise ValueError('没有可导入的文件')


def unpack(items):
    stats={'skipped':0}
    files=dict(iter_unpack(items,stats))
    return files,stats['skipped']

def table(header, rows):
    cols=[str(v).strip() if v is not None else '' for v in header]
    if not cols or len(cols)>256:
        raise ValueError('表格需含 1 至 256 列')
    # Keep all columns addressable even when titles are missing or repeated.
    used=set()
    for i,base in enumerate(cols):
        base=base or f'列 {i+1}'
        col=base
        n=1
        while col in used:
            n+=1
            col=f'{base} ({n})'
        cols[i]=col
        used.add(col)
    values=[]
    for n,row in enumerate(rows,1):
        if n>ROW_LIMIT or len(cols)*n>CELL_LIMIT:
            raise ValueError('单表超过 2 万行或 30 万单元格')
        if len(row)>len(cols):
            raise ValueError(f'第 {n+1} 条记录宽于表头，请核对分隔符')
        values.append(['' if v is None else str(v) for v in row]+['']*(len(cols)-len(row)))
    return {'columns':cols,'rows':values}

def open_document(raw):
    verify_office(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return ElementTree.fromstring(z.read('content.xml'))

def ods_tables(raw):
    doc=open_document(raw)
    tab='{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
    txt='{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
    office='{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'
    sheets={}
    for sheet in doc.iter(tab+'table'):
        # ODS writers may encode very long runs of empty trailing cells/rows.
        data=[]
        pending_empty_rows=0
        for row in sheet.iter(tab+'table-row'):
            cells=[]
            pending_empty_cells=0
            for cell in row:
                if cell.tag not in (tab+'table-cell',tab+'covered-table-cell'): continue
                repeat=int(cell.get(tab+'number-columns-repeated','1'))
                value='\n'.join(''.join(p.itertext()) for p in cell.findall(txt+'p')) or cell.get(office+'value','')
                if not value:
                    pending_empty_cells+=repeat
                    continue
                if len(cells)+pending_empty_cells+repeat>256: raise ValueError('工作表超过 256 列')
                cells+=['']*pending_empty_cells+[value]*repeat
                pending_empty_cells=0
            count=int(row.get(tab+'number-rows-repeated','1'))
            if not cells:
                pending_empty_rows+=count
                continue
            if len(data)+pending_empty_rows+count>ROW_LIMIT+1: raise ValueError('工作表超过行数限制')
            data.extend([[]]*pending_empty_rows+[cells]*count)
            pending_empty_rows=0
        if data and data[0]:
            sheets[sheet.get(tab+'name','工作表')]=table(data[0],data[1:])
    return sheets

def tables(name,raw):
    ext=PurePosixPath(name).suffix.lower()
    if ext=='.ods': return ods_tables(raw)
    if ext in ('.csv','.tsv','.tab'):
        text=decode(raw)
        try: delimiter=csv.Sniffer().sniff(text[:8192],delimiters=',;\t|').delimiter
        except csv.Error: delimiter=','
        reader=csv.reader(io.StringIO(text,newline=''),delimiter='\t' if ext in ('.tsv','.tab') else delimiter)
        return {'数据表':table(next(reader,[]),reader)}
    if ext in ('.xlsx','.xlsm'):
        from openpyxl import load_workbook
        verify_office(raw)
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        try:
            result={}
            for sheet in book:
                if sheet.max_column and sheet.max_column>256:
                    raise ValueError('工作表超过 256 列')
                it=iter(sheet.values)
                header=next(it,None)
                if header and any(v is not None for v in header):
                    result[sheet.title]=table(header,it)
            return result
        finally:
            book.close()
    if ext in ('.json','.jsonl','.ndjson'):
        text=decode(raw)
        obj=json.loads(text) if ext=='.json' else [json.loads(line) for line in text.splitlines() if line.strip()]
        candidates=obj.items() if isinstance(obj,dict) else [('数据表',obj)]
        out={}
        for title,records in candidates:
            if isinstance(records,list) and records and all(isinstance(r,dict) for r in records):
                keys=dict.fromkeys(k for r in records for k in r)
                if keys:
                    out[str(title)]=table(keys,([dump(r[k]) if isinstance(r.get(k),(list,dict)) else r.get(k) for k in keys] for r in records))
        return out
    return {}

def verify_office(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist())>4000 or sum(x.file_size for x in z.infolist())>160*1024*1024:
            raise ValueError('Office 文档展开后超出限制')

def raster_type(raw):
    if raw.startswith(b'\x89PNG\r\n\x1a\n'): return 'image/png'
    if raw.startswith(b'\xff\xd8\xff'): return 'image/jpeg'
    if raw.startswith((b'GIF87a',b'GIF89a')): return 'image/gif'
    if raw.startswith(b'RIFF') and raw[8:12]==b'WEBP': return 'image/webp'
    return ''

def describe(name,raw):
    ext=PurePosixPath(name).suffix.lower()
    meta={'bytes':len(raw),'kind':'原件','sheets':{}}
    try:
        media=raster_type(raw)
        if media:
            meta.update(kind='图像',media=media)
            return meta,f'{media} 图像，原件 {len(raw)} 字节。'
        parsed=tables(name,raw) if ext in TABULAR else {}
        if parsed:
            meta.update(kind='数据表',sheets={k:{'columns':v['columns'],'count':len(v['rows']),'preview':v['rows'][:5]} for k,v in parsed.items()})
            text='\n\n'.join(k+'\n'+' | '.join(v['columns'])+'\n'+'\n'.join(' | '.join(r) for r in v['rows'][:80]) for k,v in parsed.items())
        elif ext in {'.xlsx','.ods','.xlsm','.jsonl','.ndjson'}:
            raise ValueError('没有可识别的带表头记录')
        elif ext in ('.pdf','.docx'):
            if ext=='.docx':
                verify_office(raw)
            text=parse_file(name,raw)
            meta['kind']='文档'
        elif ext=='.pptx':
            verify_office(raw)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                slides=sorted((int(m[1]),n) for n in z.namelist() if (m:=re.fullmatch(r'ppt/slides/slide(\d+)\.xml',n)))
                text='\n'.join(f'第 {i} 页\n'+' '.join(x.text or '' for x in ElementTree.fromstring(z.read(n)).iter('{http://schemas.openxmlformats.org/drawingml/2006/main}t')) for i,n in slides)
            meta['kind']='文档'
        elif ext=='.odt':
            doc=open_document(raw)
            text='\n'.join(''.join(el.itertext()) for el in doc.iter() if el.tag.endswith(('}p','}h')))
            meta['kind']='文档'
        elif ext=='.ipynb':
            notebook=json.loads(decode(raw))
            chunks=[]
            for i,cell in enumerate(notebook['cells'],1):
                source=cell.get('source','')
                chunks.append(f"单元 {i} / {cell.get('cell_type','')}\n"+(''.join(source) if isinstance(source,list) else source))
            text='\n\n'.join(chunks)
            meta['kind']='笔记本'
        elif ext in TEXT_EXT:
            text=decode(raw)
            meta['kind']='文本'
        else:
            meta['note']='保留原始文件，可下载'
            return meta,''
        if not text.strip():
            raise ValueError('未提取到文本')
        if len(text)>600000:
            meta['note']='文本预览保留开头、中部和末尾，共 60 万字符'
            text=text[:300000]+'\n[中部摘录]\n'+text[len(text)//2:len(text)//2+150000]+'\n[末尾摘录]\n'+text[-150000:]
        return meta,text
    except Exception as exc:
        meta.update(kind='原件',sheets={},note='仅归档：'+(str(exc)[:120] if isinstance(exc,ValueError) else '格式损坏、受保护或无法解析'))
        return meta,''

def sample_summary(numbers, type_a):
    n=len(numbers)
    try:
        sd=statistics.stdev(numbers) if n>=2 else None
    except OverflowError as exc:
        raise ValueError('统计值超出可表示范围，请调整计量单位后重试') from exc
    result={'n':n,'mean':statistics.mean(numbers) if n else None,'sd':sd}
    if type_a:
        result['u_a']=sd/math.sqrt(n) if sd is not None else None
    return result

def diagnose(con,s,selection):
    from records import evidence
    aid=selection.get('artifact')
    facts={}
    grouped=[]
    examples=[]
    def fact(key,title,statement,refs,rows=()):
        facts[key]={'title':title,'statement':statement,'refs':refs,'rows':list(rows)[:24]}
    if not aid:
        from material_context import ordered_paths
        docs=[s['files'][path] for path in ordered_paths(s)]
        supported=sum(m['kind']!='原件' for m in s['catalog'].values())
        fact('inventory','材料清点',f'共登记 {len(docs)} 份材料，其中 {supported} 份可查看文本、表结构或图像预览。',docs)
        for i,ref in enumerate(docs[:8]):
            f=evidence(con,ref)
            if f['text'].strip():
                fact(f'material_{i+1}',f['name'],f['text'][:500],[ref])
        finding=f'已清点 {len(docs)} 份材料。研究结论及其可重复性仍待核实。'
        verdict='unknown'
    else:
        path=next((p for p,v in s['files'].items() if v==aid),None)
        if path is None: raise ValueError('材料不属于本次快照')
        raw=con.execute('SELECT content FROM artifact WHERE id=?',(aid,)).fetchone()[0]
        sheet=selection['sheet']
        t=tables(path,raw)[sheet]
        cols,rows=t['columns'],t['rows']
        val=selection.get('column') or cols[0]
        idx=cols.index(val)
        key=selection.get('key')
        pos=cols.index(key) if key else None
        missing=selection.get('missing','').strip()
        blanks=[]; codes=[]; invalid=[]; nums=[]; duplicates=[]; seen=set()
        for i,row in enumerate(rows,2):
            v=row[idx].strip()
            if not v: blanks.append(i)
            elif missing and v==missing: codes.append(i)
            else:
                try:
                    number=float(v)
                    if not math.isfinite(number): raise ValueError()
                    nums.append(number)
                except ValueError: invalid.append(i)
            identity=row[pos].strip() if key else tuple(row)
            if identity:
                if identity in seen: duplicates.append(i)
                seen.add(identity)
        fact('coverage','字段覆盖',f'{sheet} · {val}：共 {len(rows)} 条记录，空值 {len(blanks)} 条，匹配指定缺测标记 {len(codes)} 条。',[aid],sorted(blanks+codes))
        fact('duplicates','重复记录',f'按{("字段 "+key) if key else "整行"}比较，首次出现之后有 {len(duplicates)} 条重复。',[aid],duplicates)
        def issue(key,count):
            facts[key].update(value=count,records=len(rows),status=('affected' if count else 'clear') if rows else 'unknown')
        issue('coverage',len(blanks)+len(codes))
        issue('duplicates',len(duplicates))
        expected=selection.get('numeric',False)
        if expected:
            stat=f'均值 {statistics.mean(nums):.6g}，范围 {min(nums):.6g} 至 {max(nums):.6g}' if nums else '无可统计数值'
            fact('numeric','数值统计',f'{val}：有限数值 {len(nums)} 条，非数值或非有限值 {len(invalid)} 条。{stat}。',[aid],invalid)
            issue('numeric',len(invalid))
        flagged_rows=sorted(set(blanks+codes+duplicates+(invalid if expected else [])))[:24]
        markers=[(set(blanks),'空值'),(set(codes),'缺测标记'),(set(duplicates),'重复')]
        if expected: markers.append((set(invalid),'非有限数值'))
        examples=[{'row':n,'value':rows[n-2][idx],'key':rows[n-2][pos] if key else '',
                   'labels':[label for items,label in markers if n in items]} for n in flagged_rows]
        extra_stats=selection.get('statistics','off')
        if selection.get('group'):
            group_idx=cols.index(selection['group'])
            groups={}
            for n,row in enumerate(rows,2):
                g=row[group_idx] or '（空值）'
                stat=groups.setdefault(g,{'records':0,'valid':0,'numbers':[]})
                stat['records']+=1
                value=row[idx].strip()
                if not value or (missing and value==missing): continue
                if expected:
                    try: number=float(value)
                    except ValueError: continue
                    if not math.isfinite(number): continue
                    stat['numbers'].append(number)
                stat['valid']+=1
            for g,stat in list(groups.items())[:50]:
                grouped.append({'group':g,'records':stat['records'],'valid':stat['valid'],
                    'mean':statistics.mean(stat['numbers']) if stat['numbers'] else None})
            fact('groups','分组覆盖',f"按 {selection['group']} 分为 {len(groups)} 组，按首次出现顺序列出前 {len(grouped)} 组。",[aid])
            facts['groups']['values']=grouped
        if extra_stats!='off':
            type_a=extra_stats=='type_a'
            entries=([(g,stat['numbers']) for g,stat in list(groups.items())[:50]]
                     if selection.get('group') else [('全部记录',nums)])
            values=[{'group':g,**sample_summary(numbers,type_a)} for g,numbers in entries]
            scope=f"按 {selection['group']} 分组，共 {len(groups)} 组，列出前 {len(values)} 组。" if selection.get('group') else '按全表计算。'
            message=scope+'排除空白、指定缺测标记和非有限数值，保留重复记录。样本标准差采用 n−1 分母，有效数不足 2 时留空。'
            if type_a:
                message+='研究者已确认各组为独立重复测量。均值的 A 类标准不确定度 uA=s/√n，仅计重复性分量。'
            fact('sample_statistics','基础统计 · '+val,message,[aid])
            facts['sample_statistics']['values']=values
        flagged=len(blanks)+len(codes)+len(duplicates)+(len(invalid) if expected else 0)
        verdict=('affected' if flagged else 'clear') if rows else 'unknown'
        finding=f'{path} / {sheet} · {val}：检查 {len(rows)} 条记录。空值 {len(blanks)} 条，指定缺测标记 {len(codes)} 条，重复记录 {len(duplicates)} 条。'
        if expected: finding+=f' 非数值或非有限值 {len(invalid)} 条。'
    return {'kind':'general','grouped':grouped,'examples':examples,'verdict':verdict,'refs':[aid] if aid else docs,'finding':finding,
        'selection':selection,'diagnostics':{'facts':facts,'reference':'行号按表头为 1 的记录序号计算。证据编号可回查原件。领域有效性与因果解释需由研究者核实。'}}
