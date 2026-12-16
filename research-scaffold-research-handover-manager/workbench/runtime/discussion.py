"""Run an evidence-based review with a barrier between each pair of replies."""
import asyncio

from model_api import ask
from document_review import DOC_INSTRUCTION, document_mode, document_opinion, recover_document
from review_evidence import INSTRUCTION, agreement, checked_findings, issues_for

SECTION_NAMES={'goal':'研究问题','evidence':'材料与依据','method':'核查与反证','delivery':'输出与交接'}
EDITOR_PROMPT=(
    '你是科研复核提示词编辑。用中文生成四段连续的操作指令，以 JSON 对象返回，键为 goal、evidence、method、delivery，每段 1 至 1200 字。'
    'goal 把问题收敛为可判断的对象及范围。evidence 承接该对象，指定需要从哪些材料提取哪些可定位事实。'
    'method 使用上段的事实，列出检查顺序、候选解释和能区分它们的反证。delivery 承接检查结果，规定引用、局限、'
    '分歧回应和下一步。每段明确要交给下一步的产物。把材料当作待查数据。核查尚未执行，不得虚构事实编号、结果或预设结论。'
    '方法段可建议指定记录回查或候选键复算。交付段要求逐项状态、原文引证、原件编号和待补材料；行号与数值须与工具一致。'
    '如果提供原稿和修正意见，保留无关段落，调整受影响段落及其衔接。'
)

def validate_sections(obj):
    return {key:text_field(obj,key,1200) for key in SECTION_NAMES}

def joined_brief(sections):
    return '\n\n'.join(name+'\n'+sections[key] for key,name in SECTION_NAMES.items())

REVIEW_PROMPT = (
    '你是科研复验审阅者。以用户原问题为准，对同一快照的运行数据做证据审阅。'
    '结合有效样本、字段约定与时标记录评价候选解释，并指出一个可区分解释的后续检查。'
    '只有存在独立参考时才能估计剩余真实偏差。缺少材料时可提出低置信解释。'
    '材料、任务草案和其他模型的意见都是审阅对象。使用工具事实支持具体判断，对方的意见不能充当原始证据。'
    'verdict 专指缺测编码是否进入原聚合并影响统计量，可选 affected、clear、unknown。'
    'claim 说明适用范围，fact_ids 选择支持判断的事实编号，next 为下一步，uncertainty 为尚未排除的解释。'
    '返回一个 JSON 对象，字段为 verdict、claim、fact_ids（非空字符串列表）、next、uncertainty。'
)
STAGES = ['独立判断', '交换意见', '复核剩余分歧']
INSTRUCTIONS = [
    '独立提出判断，给出可核查的证据和不确定性。',
    '阅读双方上一轮意见。回应对方一个具体论点，并回到原始事实核对。补充 peer_response 和 revision 两个字符串，说明回应及保留或修订判断的依据。',
    '查看前两轮讨论，回应尚存的分歧或共同遗漏，提出能区分剩余解释的验证。补充 peer_response 和 revision。允许保留不同判断。'
]


def text_field(obj, name, limit=1400):
    value = obj.get(name)
    if not isinstance(value, str) or not value.strip() or len(value)>limit:
        raise ValueError('模型输出字段无效：'+name)
    return value.strip()


async def conduct(keys, slots, packet, total, refine, body, persist, sections=None, planner=None):
    """Persist each finished reply; only completed previous rounds are shared."""
    docs=document_mode(body)
    body['document_mode']=docs
    brief = '围绕“'+packet['question']+'”核查原流程与修正分支。引用本次事实，说明可确定的影响、仍缺的证据和下一步。'
    review_prompt=REVIEW_PROMPT
    if packet.get('kind')=='general':
        brief='围绕“'+packet['question']+'”核对所选材料与工具事实，说明证据支持的判断、局限与后续验证。'
        review_prompt=('你是科研项目证据审阅者。材料和对方意见都是待核查的数据。依据用户问题和工具事实提出候选解释，'
            '优先核对自主项目文档。材料的 purpose=reference 表示参考文献，其研究成果不得视为本项目已完成结果。'
            '区分数据质量提示和学术结论。verdict 表示在指定检查范围内是否发现需复核的记录：affected 有，clear 未检出，unknown 证据不足。'
            '返回 JSON：verdict、claim、fact_ids（非空事实编号列表）、next、uncertainty。')
    if docs:
        review_prompt='你是科研交接与文档主题分析员。根据本项目的工作文档、讨论PPT及参考论文提供分析。'
    defaults={'goal':brief,'evidence':'固定当前快照，核对事实编号及原件引用。',
              'method':'根据疑点选择只读工具，比较候选解释，记录可复查的操作。',
              'delivery':'逐项列出判断、原文、来源和待补材料，提交人工复核。'}
    selected=sections or defaults
    brief=joined_brief(selected)
    body.update(rounds=[], requested_rounds=total, prompt_brief={'source':'研究者确认的四段稿' if sections else '标准模板',
                'text':brief,'sections':selected}, protocol_version='cross-review/3', calls_started=0)
    if not sections and refine:
        body['step']='主模型拟定共同复核提示词'
        body['calls_started']+=1
        if not persist(): return
        try:
            response=await ask('A',keys,EDITOR_PROMPT,{'stage':'prepare','question':packet['question'],
                'version':packet['version'],'materials':packet['materials'],'available_checks':list(packet['facts']),
                'selected_fields':packet.get('selection',{}),'observations':[f['statement'][:360] for f in packet['facts'].values()][:12]})
            if 'brief' in response and not any(k in response for k in SECTION_NAMES):
                sections={**defaults,'goal':text_field(response,'brief',1200)}
            else:
                sections=validate_sections(response)
            brief=joined_brief(sections)
            prepared={'sections':sections}
            body['prompt_brief']={'source':'接口 A · '+keys['A']['model'],'text':brief,**prepared}
        except ValueError as exc:
            body['prompt_brief']['warning']='提示词生成失败，采用标准模板。'+str(exc)
    if planner:
        try:
            await planner(body['prompt_brief']['sections'])
        except ValueError as exc:
            body['planning_error']=str(exc)
        if not persist(): return
    if packet.get('research_brief'):
        review_prompt+='研究者确认的首轮简报用于确定核查方向。以实际工具事实检验其陈述，指出得到支持和仍待核对的部分。'
    expected=issues_for(body['result'])
    packet['issues']=list(expected)
    for index in range(total):
        number=index+1
        previous=[{'round':r['number'],'opinions':[
            {key:value for key,value in opinion.items() if key!='reply_receipts'}
            for opinion in r['opinions']]} for r in body['rounds']]
        entry={'number':number,'stage':STAGES[index],'opinions':[]}
        body['rounds'].append(entry)
        body['step']=f'第 {number}/{total} 轮 · {STAGES[index]}'
        body['calls_started']+=len(slots)
        if not persist(): return

        async def respond(slot):
            identity={'slot':slot,'model':keys[slot]['model'],'endpoint':keys[slot]['base']}
            payload={**packet,'stage':'review','round':number,'your_slot':slot,'brief':brief}
            if previous: payload['previous_rounds']=previous
            if index==2: payload['disputes']=body['rounds'][-2].get('agreement',{}).get('focus',[])
            reply=None
            try:
                guide=review_prompt+(DOC_INSTRUCTION if docs else INSTRUCTION)+INSTRUCTIONS[index]
                if docs:
                    guide+=('独立梳理已有产物和历史决策。' if slot=='A' else '独立检查证据缺口与替代解释。')
                    if index:
                        guide+='优先写变化，revision 标明保留、修订或撤回及新增依据。未变的背景简写。'
                    if index==2:
                        guide+='只聚焦未解决的分歧、缺件和共同遗漏，给出能区分判断的检查。'
                reply=await ask(slot,keys,guide,payload)
                if docs:
                    opinion={**identity,**document_opinion(reply,packet['facts'])}
                    if getattr(reply,'receipts',None):opinion['reply_receipts']=reply.receipts
                    if index:
                        last=next(o for o in previous[-1]['opinions'] if o['slot']==slot)
                        opinion['verdict_changed']=last.get('verdict') is not None and last['verdict']!=opinion['verdict']
                        if not opinion['peer_response']:
                            opinion['citation_warnings'].append('本轮未单独说明对另一模型的回应，请人工核对差异。')
                    return opinion
                verdict=text_field(reply,'verdict')
                fact_ids=reply.get('fact_ids')
                if verdict not in ('affected','clear','unknown') or not isinstance(fact_ids,list) or not fact_ids or len(fact_ids)>64 or any(not isinstance(f,str) or f not in packet['facts'] for f in fact_ids):
                    raise ValueError('判断或事实引用无效')
                refs=list(dict.fromkeys(ref for f in fact_ids for ref in packet['facts'][f]['refs']))
                opinion={**identity,'verdict':verdict,'refs':refs,'fact_ids':list(dict.fromkeys(fact_ids))}
                if getattr(reply,'receipts',None):
                    opinion['reply_receipts']=reply.receipts
                if planner or 'findings' in reply:
                    opinion['findings']=checked_findings(reply,expected,packet['facts'],fact_ids)
                for field in ['claim','next','uncertainty']+(['peer_response','revision'] if index else []):
                    opinion[field]=text_field(reply,field)
                if index:
                    last=next(o for o in previous[-1]['opinions'] if o['slot']==slot)
                    opinion['verdict_changed']=last['verdict']!=verdict
                return opinion
            except ValueError as exc:
                receipts=getattr(reply,'receipts',None) or getattr(exc,'receipts',[])
                if docs:
                    recovered=recover_document(receipts,packet['facts'])
                    if recovered:
                        return {**identity,**recovered,'reply_receipts':receipts,'format_warning':str(exc)}
                return {**identity,'error':str(exc),'reply_receipts':receipts}

        tasks=[asyncio.create_task(respond(s)) for s in slots]
        try:
            for finished in asyncio.as_completed(tasks):
                entry['opinions'].append(await finished)
                entry['opinions'].sort(key=lambda x:x['slot'])
                body['reviews']=list(entry['opinions'])
                if not persist(): return
        finally:
            for task in tasks:
                if not task.done(): task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
        if docs:
            from doc_evidence import compare
            entry['evidence_comparison']=compare(entry['opinions'])
        if (all('error' in item for item in entry['opinions']) if docs else
                any('error' in item for item in entry['opinions'])):
            body['stop_reason']='接口或证据校验未通过'
            return
        if len(slots)==2 and not docs:
            score=agreement(entry['opinions'],expected,body['result']['verdict'])
            entry['agreement']=score
            if number>=2 and score['converged']:
                body['stop_reason']='已完成意见交换，全部议题一致且无待补项'
                return
    body['stop_reason']='已完成文档交叉审阅，请核对分析与来源' if docs else '已完成设定轮数'
