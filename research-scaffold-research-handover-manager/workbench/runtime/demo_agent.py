"""Deterministic protocol demonstration. No provider or network is used."""
import json


def decision(registry, packet, actions):
    if actions:
        return {'content':json.dumps({'done':True,'reason':'已收到工具回执，交两方按同一份证据复核。'})}
    if registry.columns and registry.rows():
        row = next((f['rows'][0] for f in packet['facts'].values() if f.get('rows')),2)
        name = 'inspect_record'
        args = {'row':row,'column':packet.get('selection',{}).get('column') or registry.columns[-1]}
    elif registry.sheet:
        return {'content':json.dumps({'done':True,'reason':'所选工作表没有数据记录。'})}
    else:
        aid = next((aid for aid,f in registry.files.items() if f['text']),None)
        if not aid:
            return {'content':json.dumps({'done':True,'reason':'缺少可读原件，记录补证需求。'})}
        name,args = 'read_excerpt',{'source':aid,'offset':0}
    args['reason'] = '定位一条原始依据，供另一位审阅者回查。'
    return {'tool_calls':[{'id':'demo-1','type':'function','function':
            {'name':name,'arguments':json.dumps(args,ensure_ascii=False)}}]}


def reply(slot, payload):
    if payload['stage']=='first_analysis':
        material=payload['materials'][0]
        field=payload['selection'].get('column') or '研究材料'
        source=material['name']
        def item(text,ref=''):return {'text':text,'ref':ref}
        brief={'goal':item('建议围绕“'+payload['question']+'”核对'+field+'的定义、覆盖范围和复算条件。',material['ref']),
               'progress':item('当前快照可读取 '+source+'。本轮提交了 '+str(len(payload['materials']))+' 份材料摘录，可先核对原件与工作记录。',material['ref']),
               'history':item('请从已有决策记录中确认采用过的处理方式及版本，补上尝试日期与结果。'),
               'unresolved':item('优先确认 '+field+' 的记录口径；请对照 '+source+' 和方法说明，标明仍缺的依据。',material['ref'])}
        sheet=payload.get('selected_sheet')
        if sheet:
            brief['progress']=item(f"已读入 {source} 的「{sheet['name']}」表，共 {sheet['records']} 条记录。当前关注 {field}，待按字段约定复核有效样本。",material['ref'])
        if payload.get('prior_runs'):
            last=payload['prior_runs'][0]
            brief['history']=item(f"最近运行基于 v{last['version']}。其记录为“{last.get('finding') or '待查'}”。请确认其适用范围。")
        else:
            brief['history']=item('本次提供的历史中尚无已归档复验。建议补充最初采用的处理口径及其理由。')
        sections=reply(slot,{**payload,'stage':'draft'})
        sections['goal']=brief['goal']['text']
        sections['evidence']='核对 '+source+' 的字段口径与可定位记录。结合已有交接记录复查材料版本。'
        return {'sections':sections,'research_brief':brief}
    if payload['stage'] in ('draft','prepare'):
        sections = dict(payload.get('previous') or {
            'goal':'模拟演示：核查“'+payload['question']+'”的对象与范围。',
            'evidence':'锁定当前快照，保留事实编号、记录序号及来源。',
            'method':'回查原始记录，对照字段约定，保留待补证的解释。',
            'delivery':'按议题报告判断、原文和材料编号，将分歧交给研究者。'})
        if payload.get('instruction'):
            sections['method'] = (sections['method'][:370]+' 修订要求：'+payload['instruction'])[:1200]
        return sections
    facts = payload['facts']
    findings = []
    for key in payload['issues']:
        f = facts[key]
        if key=='encoding':
            status = 'unknown' if f['value'] is None else ('affected' if f['value'] and '普通数值' in f['statement'] else 'clear')
        elif key=='inventory' or f.get('records')==0:
            status = 'unknown'
        else:
            status = f.get('status') or ('affected' if f.get('value') else 'clear')
        item = {'issue_id':key,'status':status,'quote':f['statement'],'source':f['refs'][0],
                'missing':'需要补充字段说明或独立参照' if status=='unknown' else ''}
        if f['rows']: item['row']=f['rows'][0]
        if type(f.get('value')) in (int,float): item['value']=f['value']
        findings.append(item)
    statuses = [f['status'] for f in findings]
    verdict = statuses[0] if 'encoding' in payload['issues'] else (
        'affected' if 'affected' in statuses else 'unknown' if 'unknown' in statuses else 'clear')
    opinion = {'verdict':verdict,'findings':findings,'claim':'模拟意见 · '+findings[0]['quote'],
               'fact_ids':list(payload['issues'])+[k for k in facts if k.startswith('action_')],
               'next':'人工回查标记记录并确认是否写回。','uncertainty':'原因与领域解释需要研究者确认。'}
    if payload['round']>1:
        peer = next(o for o in payload['previous_rounds'][-1]['opinions'] if o['slot']!=slot)
        opinion.update(peer_response='已核对对方关于 '+peer['fact_ids'][0]+' 的引用。',revision='模拟回应：保留当前判断。')
    return opinion
