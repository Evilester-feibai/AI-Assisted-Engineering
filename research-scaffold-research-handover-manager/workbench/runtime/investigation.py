import asyncio
import hashlib
import sys
import time
from agent_tools import SnapshotTools, plan
from model_api import deadline, transport_log, TASK_SECONDS

from material_context import retrieve
from discussion import conduct
from project_files import diagnose
from tools import co_check
from records import ROOT,database,dump,evidence,snapshot,artifact_index

VERDICTS={'affected':'处理影响结果','clear':'当前检查未见影响','unknown':'证据不足'}
TASKS={}

def update(jid,state,body):
    from records import now
    body['updated']=now()
    with database(True) as con:
        cursor=con.execute("UPDATE job SET state=?,body=? WHERE id=? AND state IN ('running','queued')",(state,dump(body),jid))
        return bool(cursor.rowcount)

def start(jid,coro):
    task=asyncio.create_task(coro)
    TASKS[jid]=task
    task.add_done_callback(lambda _: TASKS.pop(jid,None))

def cancel_task(jid):
    task=TASKS.get(jid)
    if task: task.cancel()

async def run(jid,pid,version,mode,keys,question,rounds=2,refine_prompt=True,selection=None,sections=None,tool_budget=0,research_brief=None,allowed=None):
    body={'step':'读取固定版本的材料','question':question,'reviews':[]}
    body['model_source']={'mock':'本地模拟','local':'本地确定性工具'}.get(mode,'外部 API')
    body['api_attempts']=[]
    clock_token=deadline.set(time.monotonic()+TASK_SECONDS)
    log_token=transport_log.set(body['api_attempts'])
    dual=mode in ('dual','mock')
    try:
        if not update(jid,'running',body): return
        with database() as con:
            s=snapshot(con,pid,version)
            paths=[] if 'catalog' in s else list(s['files'])
            files={path:evidence(con,s['files'][path]) for path in paths}
            body['inputs']={f['role']:{'artifact':f['id'],'sha256':f['sha']} for f in artifact_index(con,s)}
        slots={'local':[], 'single':['A'], 'dual':['A','B'],'mock':['A','B']}[mode]
        body['environment']={'python':sys.version.split()[0]}
        if 'catalog' in s:
            body['tool']='project_files.py'
            body['diagnostics_sha256']=hashlib.sha256((ROOT/'project_files.py').read_bytes()).hexdigest()
            def collect():
                with database() as con:
                    items,coverage=retrieve(con,s,question,(selection or {}).get('artifact',''),allowed=allowed)
                    by_id={i['ref']:evidence(con,i['ref']) for i in items}
                    return diagnose(con,s,selection or {}),items,coverage,by_id
            result,selected_materials,body['coverage'],files=await asyncio.to_thread(collect)
            if slots and not selected_materials:
                raise ValueError('没有可读取的材料，请选择有正文或表格预览的文件。')
            body['context_materials']=[{k:m[k] for k in ('ref','name','purpose')} for m in selected_materials]
            body['context_total']=len(s['files'])
            if 'inventory' in result['diagnostics']['facts']:
                # diagnose() previews the first eight paths for local viewing only.
                facts=result['diagnostics']['facts']
                result['diagnostics']['facts']={'inventory':facts['inventory']}
                for index,material in enumerate(selected_materials,1):
                    if material['excerpt'].strip():
                        result['diagnostics']['facts']['material_'+str(index)]={
                            'title':material['name'],'statement':material['excerpt'],
                            'refs':[material['ref']],'rows':[]}
            packet={'kind':'general','question':question,'version':version,'selection':selection,
                'facts':result['diagnostics']['facts'],'materials':selected_materials}
        else:
            body['tool']='aggregate.py'
            body['diagnostics_sha256']=hashlib.sha256((ROOT/'tools/diagnostics.py').read_bytes()).hexdigest()
            body['step']='复现原结果与核对处理分支'
            if not update(jid,'running',body): return
            result,packet,body['rule']=await co_check.evaluate(files,question,version)
        if research_brief:
            body['research_brief']=research_brief
            packet['research_brief']=research_brief
        verdict=result['verdict']
        body.update(result=result,step='根据同一份运行证据独立判断' if slots else '整理复算结果')
        if not update(jid,'running',body): return
        if slots:
            def persist():
                result['diagnostics']['facts'].update({k:f for k,f in packet['facts'].items() if k.startswith('action_')})
                return update(jid,'running',body)
            async def planner(brief_sections):
                registry=SnapshotTools(s,files,selection or {})
                body['tool_budget']=tool_budget
                await plan(keys,registry,packet,brief_sections,tool_budget,body,persist)
            if packet.get('kind')=='general':
                packet['facts']={k:{field:v for field,v in f.items() if field!='status'}
                                 for k,f in packet['facts'].items()}
                context_refs={m['ref'] for m in selected_materials}
                for fact in packet['facts'].values():
                    if fact['refs']:
                        fact['refs']=[ref for ref in fact['refs'] if ref in context_refs]
            await conduct(keys,slots,packet,rounds if dual else 1,refine_prompt and dual,
                          body,persist,sections,planner if tool_budget else None)
            result['diagnostics']['facts'].update({k:f for k,f in packet['facts'].items() if k.startswith('action_')})
        reviews=body['reviews']
        valid=[r for r in reviews if 'verdict' in r]
        state='waiting_input' if verdict=='unknown' else 'succeeded'
        if len(valid)<len(slots):
            body['comparison']='模型复核未完成'; state='partial'
        elif dual:
            if valid[0]['verdict']!=valid[1]['verdict']:
                body['comparison']='两模型判断有分歧，需人工审阅'
            elif valid[0]['verdict']!=verdict:
                body['comparison']='两模型判断一致，与工具证据有冲突'
            else: body['comparison']='两模型判断类别一致'
        if body.get('document_mode') and len(valid)==len(slots) and slots:
            body['comparison']='文档分析已形成，进展声明、引用与后续任务待人工确认'
        if dual and len(valid)==2:
            score=body['rounds'][-1].get('agreement',{})
            if any(x['reason'] in ('双方意见不同','一致意见与工具记录冲突','仍需补证') for x in score.get('focus',[])):
                body['comparison']='仍有分歧或待补议题，请审阅逐项记录'
            left,right=(set(x['fact_ids']) for x in valid)
            body['citation_comparison']={'shared':sorted(left & right),'A_only':sorted(left-right),
                                         'B_only':sorted(right-left)}
        if body.get('planning_error') or any(o.get('response_incomplete') for r in body.get('rounds',[]) for o in r['opinions']):
            state='partial'
        body['step']='运行已归档'
        update(jid,state,body)
    except Exception as exc:
        body['error']=str(exc) if isinstance(exc,ValueError) else '运行失败，请检查材料后重试'
        update(jid,'failed',body)
    finally:
        deadline.reset(clock_token)
        transport_log.reset(log_token)
