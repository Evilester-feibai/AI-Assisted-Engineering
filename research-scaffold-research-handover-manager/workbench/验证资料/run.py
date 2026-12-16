"""Predict without answers, then score committed prediction files separately."""
import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'runtime' if (root/'runtime/tools/diagnostics.py').is_file() else root))
from tools.diagnostics import inspect
from model_api import ask,resolve

LABELS={'encoding','duplicate','gap','needs_dictionary'}
PROMPT='对给定单站单序列每小时 CO 数据做审查，仅返回 JSON {"labels":[...]}。encoding 表示明确的缺测编码实际进入原聚合，duplicate 表示时间键重复，gap 表示观测区间内整小时缺口，needs_dictionary 表示缺少字段定义。没有命中的标签返回空列表。'

def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')

def inputs(path):
    for folder in sorted(p for p in path.iterdir() if p.is_dir()):
        raw=(folder/'data.csv').read_text()
        ctx=json.loads((folder/'context.json').read_text())
        yield folder.name,raw,ctx

async def predict(args):
    output={}
    key=resolve('A',{}) if args.arm=='direct-api' else None
    for case,raw,ctx in inputs(args.visible):
        if key:
            reply=await ask('A',{'A':key},PROMPT,{'csv':raw,'context':ctx})
            labels=reply['labels']
            if not isinstance(labels,list) or not set(labels)<=LABELS: raise ValueError('无效标签')
        else:
            labels=inspect(raw,ctx['missing_code'],ctx['exclude_declared_missing'],temporal=args.arm=='full')['labels']
        output[case]=sorted(set(labels))
    write(args.out,output)

def score(args):
    gold=json.loads(args.answers.read_text()); pred=json.loads(args.predictions.read_text())
    if gold.keys()!=pred.keys(): raise ValueError('案例编号不匹配')
    rows=[]
    tp=fp=fn=0
    for k in sorted(gold):
        a=set(gold[k]); b=set(pred[k]);tp+=len(a&b);fp+=len(b-a);fn+=len(a-b)
        rows.append({'case':k,'expected':sorted(a),'predicted':sorted(b),'exact':a==b})
    write(args.out,{'n':len(rows),'exact':sum(r['exact'] for r in rows),'tp':tp,'fp':fp,'fn':fn,
                    'predictions_sha256':hashlib.sha256(args.predictions.read_bytes()).hexdigest(),'rows':rows})

if __name__=='__main__':
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('predict');a.add_argument('visible',type=Path);a.add_argument('arm',choices=['full','encoding-only','direct-api']);a.add_argument('out',type=Path)
    a=sub.add_parser('score');a.add_argument('answers',type=Path);a.add_argument('predictions',type=Path);a.add_argument('out',type=Path)
    args=p.parse_args()
    if args.command=='predict': asyncio.run(predict(args))
    else: score(args)
