"""Document findings use evidence strength, independent of numerical verdicts."""
from collections import Counter
from review_evidence import checked_findings

LABELS = {'supported':'有依据', 'partial':'部分支持', 'conflict':'材料冲突',
          'missing':'待补证', 'suggestion':'研究建议'}
ALIASES = {'支持':'supported', '有直接材料支持':'supported', '部分支持':'partial',
           'partially_supported':'partial', 'needs_check':'missing', 'unknown':'missing',
           '待核实':'missing','冲突':'conflict','建议':'suggestion', **{v:k for k,v in LABELS.items()}}
SCHEMA = (
    '每条 findings.status 只能是 '+ '、'.join(f'{k}（{v}）' for k,v in LABELS.items())+
    '。与总 verdict 分开。issue_id 用事实键，source 为该事实 refs 中的一个字符串。'
    'quote 从 statement 复制连续原文，不要拼接。partial、missing、conflict 需写明 missing。'
    '例 {"issue_id":"material_1","source":"原件编号","status":"partial",'
    '"quote":"计划完成数据提取","missing":"缺提取日志"}。一条只写一个依据。'
)

def assess(item, key, facts):
    """Preserve independent checks even if another check fails."""
    fact = facts.get(key,{})
    source = item.get('source')
    if isinstance(source,list) and len(source)==1:
        source=source[0]
    raw=item.get('status')
    status=ALIASES.get(raw,raw) if isinstance(raw,str) else None
    quote=item.get('quote')
    checks={'fact':key, 'status':status if status in LABELS else None,
            'source_ok':isinstance(source,str) and source in fact.get('refs',[]),
            'quote_ok':isinstance(quote,str) and bool(quote.strip()) and quote in fact.get('statement','')}
    if not key or not checks['status']:
        return checks,None,'事实编号或文档证据状态无效'
    if not checks['source_ok'] or not checks['quote_ok']:
        return checks,None,'引文或来源与议题事实不符'
    # Reuse strict row, scalar and source verification; never infer the meaning of a quote.
    needs=status in ('partial','conflict','missing')
    candidate={**item,'issue_id':key,'source':source,'status':'unknown' if needs else 'clear'}
    try:
        verified=checked_findings({'findings':[candidate]},[key],facts,[key])[key]
    except ValueError as exc:
        return checks,None,str(exc)
    verified.update(status=status,raw_status=raw)
    return checks,verified,None

def compare(opinions):
    """Group claims by shared fact only. Equal labels do not imply consensus."""
    rows={}
    for original in opinions:
        op=original.get('readable_draft',original)
        for f in op.get('findings',{}).values():
            key=f['issue_id']
            label=LABELS.get(f.get('status'),'历史判断')
            pair=rows.setdefault(key,{})
            choices=pair.setdefault(original['slot'],[])
            if label not in choices:
                choices.append(label)
    return [{'fact':key, **{slot:'、'.join(values) for slot,values in pair.items()}}
            for key,pair in rows.items()]

def counts(opinions):
    total=Counter()
    for o in opinions:
        for check in o.get('readable_draft',o).get('citation_checks',[]):
            total.update(received=1,located=int(check['quote_ok'] and check['source_ok']),
                         passed=int(check['passed']))
    return total
