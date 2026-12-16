"""Mechanical citation checks and a per-issue measure of reviewer agreement."""
STATUSES = {'affected','clear','unknown'}
INSTRUCTION = (
    '按 issues 中的每个 issue_id 输出 findings 列表。每项包含 issue_id、status（affected/clear/unknown）、'
    'quote（从该编号工具陈述逐字摘录的依据）、source（其 refs 之一）、missing（缺少何种证据，无则空串）。'
    '在 fact_ids 引用全部这些议题和实际使用的补查事实。引用行号时另填 row（必须来自该事实的 rows），'
    '复述事实的标量时另填 value（必须等于其 value）。unknown 必须说明缺什么。'
    'quote 只摘录最相关的连续原文，尽量不超过 80 字；其他说明字段尽量各不超过 120 字。'
    '即使没有额外不确定性，也请用一句话填写 uncertainty；第二轮起必须填写 peer_response 和 revision。'
    'findings 格式示例为 [{"issue_id":"本次议题ID","status":"unknown","quote":"该事实的原文",'
    '"source":"该事实refs中的材料ID","missing":"所缺证据"}]。所有议题须逐项回应。仅提交可公开的依据摘要。'
)


def issues_for(result):
    facts = result['diagnostics']['facts']
    if result.get('kind')=='general':
        if 'inventory' in facts:
            return {'inventory':'unknown'}
        return {k:f['status'] for k,f in facts.items() if 'status' in f}
    return {'encoding':result['verdict'], **{k:'affected' if facts[k]['value'] else 'clear'
                                             for k in ('duplicate','gap')}}


def checked_findings(reply, issues, facts, fact_ids):
    items = reply.get('findings')
    if not isinstance(items,list) or len(items)!=len(issues):
        raise ValueError('请逐项回应本次核查议题')
    checked = {}
    for item in items:
        if not isinstance(item,dict):
            raise ValueError('议题格式无效')
        key = item.get('issue_id')
        if not isinstance(key,str) or key not in issues or key in checked or key not in fact_ids:
            raise ValueError('议题遗漏、重复或未引用关联事实')
        fact = facts[key]
        status, quote, source = (item.get(k) for k in ('status','quote','source'))
        missing = item.get('missing','')
        if not isinstance(status,str) or status not in STATUSES or not isinstance(missing,str) or len(missing)>600:
            raise ValueError('议题判断或待补材料格式无效')
        if status=='unknown' and not missing.strip():
            raise ValueError('证据不足须说明缺失材料')
        if source not in fact['refs'] or not isinstance(quote,str) or not quote.strip() or quote not in fact['statement']:
            raise ValueError('引文或来源与议题事实不符')
        evidence = {'issue_id':key,'status':status,'quote':quote,'source':source,'missing':missing.strip()}
        if 'row' in item:
            if type(item['row']) is not int or item['row'] not in fact.get('rows',[]):
                raise ValueError('记录序号与事实不符')
            evidence['row'] = item['row']
        if 'value' in item:
            if type(item['value']) not in (int,float) or item['value']!=fact.get('value'):
                raise ValueError('标量与事实不符')
            evidence['value'] = item['value']
        checked[key] = evidence
    return checked


def agreement(opinions, expected, verdict):
    a,b = opinions
    agreed,focus = [],[]
    for key,tool in expected.items():
        left,right = (o.get('findings',{}).get(key) for o in (a,b))
        if not left or not right:
            focus.append({'issue':key,'reason':'缺少结构化判断'})
            continue
        if left['status']!=right['status']:
            reason = '双方意见不同'
        else:
            agreed.append(key)
            if left['status']=='unknown' or left['missing'] or right['missing']:
                reason = '仍需补证'
            elif left['status']!=tool:
                reason = '一致意见与工具记录冲突'
            else:
                continue
        focus.append({'issue':key,'reason':reason})
    if a['verdict']!=b['verdict'] or a['verdict']!=verdict or verdict=='unknown':
        focus.append({'issue':'总体判断','reason':'总判断存在分歧、与工具不符或仍待补证'})
    return {'agreed':agreed,'total':len(expected),'rate':len(agreed)/len(expected) if expected else None,
            'focus':focus,'converged':bool(expected) and not focus}
