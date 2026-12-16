"""Reproduce the hourly CO comparison and return its evidence for review."""
import asyncio
import csv
import io
import json
import sys

from records import ROOT,dump
from tools.diagnostics import inspect

async def aggregate(csv_text,code,exclude):
    proc=await asyncio.create_subprocess_exec(sys.executable,'-I',str(ROOT/'tools/aggregate.py'),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    try:
        out,_=await asyncio.wait_for(proc.communicate(dump({'csv':csv_text,'code':code,'exclude':exclude}).encode()),10)
    except asyncio.CancelledError:
        if proc.returncode is None: proc.kill()
        await proc.wait()
        raise
    except asyncio.TimeoutError:
        proc.kill(); await proc.wait(); raise ValueError('复算超时')
    if proc.returncode: raise ValueError('聚合失败，请检查数据字段及时间格式')
    return json.loads(out)

async def evaluate(files,question,version):
    ids={role:f["id"] for role,f in files.items()}
    cfg=json.loads(files['config']['text'])
    dictionary=json.loads(files['dictionary']['text']) if 'dictionary' in files else None
    code=dictionary['missing_code'] if dictionary else None
    csv_text=files['data']['text']
    rule=json.loads((ROOT/'tools/missing_encoding.json').read_text(encoding='utf-8'))
    rule_info={k:rule[k] for k in ('id','version','limits')}
    packet={'rule':rule,'question':question,'version':version,'materials':[
        {'ref':f['id'],'name':f['name'],'excerpt':f['text'][:900]} for k,f in files.items() if k not in ('data','source')],
        'data':{'ref':ids['data'],'columns':['timestamp','co'],'preview':csv_text.splitlines()[1:4]}}
    if cfg['exclude_declared_missing'] and code is None:
        original=None
    else: original=await aggregate(csv_text,code,cfg['exclude_declared_missing'])
    corrected=await aggregate(csv_text,code,True) if dictionary else None
    verdict='unknown' if not dictionary else ('affected' if not cfg['exclude_declared_missing'] and corrected['hits'] else 'clear')
    finding={'affected':'字段说明将相应编码定义为缺测。原配置将这些记录纳入了聚合，修正分支已排除它们。',
             'clear':'在当前数据和聚合配置中，未发现缺测编码误入目标均值。',
             'unknown':'缺少 CO 字段的缺测约定。请补充来源明确的字段说明，再运行编码核查。'}[verdict]
    result={'verdict':verdict,'finding':finding,'original':original,'corrected':corrected,'code':code,
            'refs':[ids[k] for k in ('data','config','tool','dictionary') if k in ids],
            'unit':dictionary['unit'] if dictionary else None}
    result['scope']={'field':'co','group_by':'hour','aggregation':'mean','original_excludes_missing':cfg['exclude_declared_missing'],
                     'checked':['缺测编码','重复时标','整小时缺口'],'outside_scope':['单位','时区','漂移','传感器卡死']}
    if dictionary:
        matches=[]
        for line,item in enumerate(csv.DictReader(io.StringIO(csv_text)),2):
            if float(item['co'])==code:
                matches.append({'csv_row':line,'timestamp':item['timestamp'],'co':code})
                if len(matches)>=12: break
        result['examples']=matches
    ledger=inspect(csv_text,code,cfg['exclude_declared_missing'])
    if original and corrected and original['mean'] is not None and corrected['mean'] is not None:
        delta=corrected['mean']-original['mean']
        ledger['facts']['mean_change']={'title':'全时段均值对照','value':delta,
            'statement':f"原流程 {original['mean']:.4f} mg/m³（{original['n']} 行），修正分支 {corrected['mean']:.4f} mg/m³（{corrected['n']} 行），差值 {delta:+.4f} mg/m³。",
            'rows':[],'requires':['data','dictionary','config','tool']}
    for fact in ledger['facts'].values():
        fact['refs']=[ids[k] for k in fact['requires'] if k in ids]
    result['diagnostics']=ledger
    if verdict=='unknown':
        result['finding']=ledger['facts']['encoding']['statement']
    packet.update(facts=ledger['facts'],reference=ledger['reference'],original=original,corrected=corrected)
    return result,packet,rule_info
