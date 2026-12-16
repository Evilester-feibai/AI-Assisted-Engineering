import csv
import hashlib
import io
import json
import math
import os
import sqlite3
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv('SCAFFOLD_DATA',str(ROOT/'var')))
DB=DATA/'workspace.sqlite3'
TITLES=['研究目标','当前进度','决策与历史尝试','未解决问题','下一步']
CASES={'error':'缺测编码误用','normal':'正常对照','missing':'证据不足'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def dump(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False)

@contextmanager
def database(write=False):
    con=sqlite3.connect(DB,timeout=8)
    con.row_factory=sqlite3.Row
    try:
        if write: con.execute('BEGIN IMMEDIATE')
        yield con
        con.commit()
    finally:
        con.close()

def artifact(con,name,content,text):
    sha=hashlib.sha256(content).hexdigest()
    aid=hashlib.sha256((name+sha).encode()).hexdigest()[:20]
    con.execute('INSERT OR IGNORE INTO artifact VALUES(?,?,?,?,?)',(aid,name,sha,content,text))
    return aid

def snapshot(con,pid,version=None):
    q='SELECT * FROM snapshot WHERE project=?'
    args=[pid]
    if version is not None:
        q+=' AND version=?'; args.append(version)
    row=con.execute(q+' ORDER BY version DESC LIMIT 1',args).fetchone()
    if not row: raise KeyError('快照不存在')
    return json.loads(row['body'])

def save(con,pid,s):
    con.execute('INSERT INTO snapshot VALUES(?,?,?)',(pid,s['version'],dump(s)))

def artifact_index(con,s):
    """Return provenance in snapshot order, without loading file contents."""
    items=[]
    for role,aid in s['files'].items():
        row=con.execute('SELECT id,name,sha FROM artifact WHERE id=?',(aid,)).fetchone()
        items.append({**dict(row),'role':role})
    return items

def evidence(con,aid):
    row=con.execute('SELECT id,name,sha,text FROM artifact WHERE id=?',(aid,)).fetchone()
    if not row: raise KeyError('材料不存在')
    return dict(row)

def seed(con,pid,name,case):
    content=(ROOT/'demo/observations.csv').read_bytes()
    source=(ROOT/'demo/source.md').read_text(encoding='utf-8')
    notes={'研究目标':'分析 CO 参考浓度按小时的日变化，检验均值对缺测处理的敏感性。',
           '当前进度':'已提供观测表与聚合配置。曲线复现和结果核对等待本轮运行。',
           '决策与历史尝试':'按观测时间的小时分组，以组内算术平均值描述日变化。',
           '未解决问题':'现有日变化曲线是否受观测覆盖和数据处理方式影响？',
           '下一步':'复现原流程，核查字段定义，比较有效观测数并保留运行记录。'}
    memo='\n'.join(f'{k}：{v}' for k,v in notes.items())
    def doc(n,t): return artifact(con,n,t.encode(),t)
    conf={'field':'co','group_by':'hour','aggregation':'mean','exclude_declared_missing':case=='normal'}
    ids={'data':artifact(con,'observations.csv',content,content.decode('utf-8-sig')),
         'notes':doc('交接纪要.md',memo),'config':doc('聚合配置.json',dump(conf)),
         'tool':doc('aggregate.py',(ROOT/'tools/aggregate.py').read_text(encoding='utf-8'))}
    # The missing-evidence control must not disclose the missing convention via provenance.
    ids['source']=doc('数据出处.md', source if case!='missing' else '本练习材料包仅附观测表摘录。请补充字段定义和缺测约定。')
    if case!='missing':
        ids['dictionary']=doc('字段说明.json',dump({'field':'co','unit':'mg/m³','missing_code':-200,'definition':'CO 参考浓度缺测编码'}))
    con.execute('INSERT INTO project VALUES(?,?,?)',(pid,name,case))
    save(con,pid,{'version':1,'time':now(),'files':ids,'handoff':{k:{'text':v,'ref':ids['notes']} for k,v in notes.items()},'findings':[],'change':'建立项目与首份交接记录'})

def init():
    DATA.mkdir(parents=True,exist_ok=True)
    with database(True) as con:
        con.execute('CREATE TABLE IF NOT EXISTS project(id TEXT PRIMARY KEY,name TEXT,scenario TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS artifact(id TEXT PRIMARY KEY,name TEXT,sha TEXT,content BLOB,text TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS snapshot(project TEXT,version INTEGER,body TEXT,PRIMARY KEY(project,version))')
        con.execute('CREATE TABLE IF NOT EXISTS job(id TEXT PRIMARY KEY,project TEXT,version INTEGER,state TEXT,mode TEXT,body TEXT,created TEXT,published INTEGER)')
        con.execute("UPDATE job SET state='failed',body=? WHERE state IN ('queued','running')",(dump({'error':'服务重启，运行已中断，可重新运行。'}),))
        if not con.execute('SELECT 1 FROM project LIMIT 1').fetchone():
            for case,label in CASES.items():
                seed(con,case,'空气质量 · CO 日变化' if case=='error' else 'CO 日变化 · '+label,case)

def parse_file(name,raw):
    ext=Path(name).suffix.lower()
    if ext in {'.xlsx','.docx'}:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sum(x.file_size for x in archive.infolist())>80000000: raise ValueError('解压内容过大')
    if ext=='.pdf':
        import fitz
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            text='\n'.join(f'第 {i+1} 页\n{page.get_text()}' for i,page in enumerate(pdf))
            if not any(page.get_text().strip() for page in pdf): raise ValueError('需要文本型 PDF')
    elif ext=='.docx':
        from docx import Document
        doc=Document(io.BytesIO(raw))
        text='\n'.join([p.text for p in doc.paragraphs]+[' | '.join(c.text for c in row.cells) for t in doc.tables for row in t.rows])
    elif ext=='.xlsx':
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        lines=[]
        for sheet in book:
            lines.append(sheet.title)
            for i,row in enumerate(sheet.values):
                if i>=10000 or len(row)>200: raise ValueError('工作表超出首版大小限制')
                lines.append(' | '.join(str(x or '') if x!=0 else '0' for x in row))
        text='\n'.join(lines)
        book.close()
    elif ext in {'.md','.txt','.csv','.json','.py'}:
        text=raw.decode('utf-8-sig')
    else: raise ValueError('不支持该文件格式')
    if not text.strip() or len(text)>5000000: raise ValueError('解析内容为空或超过 500 万字符')
    return text

def validate_input(role,text):
    if role=='data':
        rows=list(csv.DictReader(io.StringIO(text)))
        if not rows or len(rows)>20000: raise ValueError('CSV 需含 1 至 20000 行')
        for row in rows:
            datetime.fromisoformat(row['timestamp'])
            if not math.isfinite(float(row['co'])): raise ValueError('co 必须为有限数值')
    if role=='dictionary':
        obj=json.loads(text)
        if obj.get('field')!='co' or type(obj.get('missing_code')) not in (int,float) or not math.isfinite(obj['missing_code']) or obj.get('unit')!='mg/m³':
            raise ValueError('字段说明需要 field=co、数值 missing_code 和 unit=mg/m³')
