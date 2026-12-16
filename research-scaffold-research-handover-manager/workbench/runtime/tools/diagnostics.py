"""Evidence ledger for a single nominally hourly CO series, with source locations."""
import csv
import io
from collections import defaultdict
from datetime import datetime

NAMES={'encoding':'缺测编码与计算配置','duplicate':'时间键唯一性','gap':'相邻时间间隔'}

def inspect(csv_text, code, exclude, *, temporal=True):
    rows=list(csv.DictReader(io.StringIO(csv_text)))
    by_time=defaultdict(list)
    missing=defaultdict(list)
    negatives=[]
    for line,row in enumerate(rows,2):
        stamp=datetime.fromisoformat(row['timestamp'])
        # Compare nominal local clock labels. UTC offsets are not inferred.
        stamp=stamp.replace(tzinfo=None)
        by_time[stamp].append(line)
        v=float(row['co'])
        if v==code: missing[stamp.hour].append(line)
        if v<0: negatives.append(line)
    times=sorted(by_time)
    labels=[]
    facts={}
    def record(key,title,value,statement,lines=(),dependencies=('data',)):
        facts[key]={'title':title,'value':value,'statement':statement,'rows':list(lines)[:16],'requires':list(dependencies)}
    matches=sum(len(group) for group in missing.values())
    if code is None:
        labels.append('needs_dictionary')
        msg='缺少字段说明，需补充缺测约定。'
        if negatives: msg+=f' 发现 {len(negatives)} 条负浓度读数，疑似缺测编码或测量处理异常，原因待核。'
        record('encoding',NAMES['encoding'],None,msg,negatives)
    else:
        if matches and not exclude: labels.append('encoding')
        msg=f'数据中有 {matches} 行匹配字段定义的缺测编码 {code:g}，原流程'+('已将其排除。' if exclude else '按普通数值聚合。')
        record('encoding',NAMES['encoding'],matches,msg,[n for group in missing.values() for n in group],('data','config','dictionary'))
    if not temporal:
        return {'labels':sorted(labels),'facts':facts}
    repeats=[lines for lines in by_time.values() if len(lines)>1]
    extra=sum(len(lines)-1 for lines in repeats)
    if extra: labels.append('duplicate')
    record('duplicate',NAMES['duplicate'],extra,f'同一时标有 {len(repeats)} 组重复键，共 {extra} 条额外记录。'+('需核对重复测量、导入与时钟记录。' if extra else ''),[n for group in repeats for n in group])
    gaps=[]; gap_lines=[]
    irregular=0
    for a,b in zip(times,times[1:]):
        seconds=(b-a).total_seconds()
        if seconds%3600: irregular+=1;continue
        if seconds>3600:
            gaps.append(int(seconds//3600)-1)
            gap_lines.extend((by_time[a][0],by_time[b][0]))
    if gaps: labels.append('gap')
    record('gap',NAMES['gap'],sum(gaps),f'相邻观测时间之间有 {len(gaps)} 段整小时缺口，共 {sum(gaps)} 个小时。另有 {irregular} 段间隔并非整小时。',gap_lines)
    if missing:
        hour=max(missing,key=lambda h:len(missing[h]))
        total=sum(len(lines) for t,lines in by_time.items() if t.hour==hour)
        n=len(missing[hour])
        record('coverage','缺测集中时段',n,f'{matches} 条缺测记录中有 {n} 条出现在 {hour:02d}:00。该小时有效观测 {total-n}/{total}。',missing[hour],('data','dictionary'))
    return {'labels':sorted(labels),'facts':facts,'reference':'无独立参考浓度，剩余真实偏差不可量化。缺测时段的真实值仍未知。'}
