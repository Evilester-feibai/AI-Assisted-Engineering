"""Process-local, cancellable brief jobs. Credentials never enter stored results."""
import asyncio
from time import monotonic
from uuid import uuid4
from fastapi import HTTPException
from records import now

_jobs={}
_tasks={}
_cancelling=set()

def cleanup():
    for key in list(_jobs):
        if key not in _tasks and monotonic()-_jobs[key]['stamp']>1800:
            del _jobs[key]

def get_brief(jid):
    cleanup()
    if jid not in _jobs:
        raise HTTPException(404,'简报任务已过期或服务重启，请重新生成。')
    return {k:v for k,v in _jobs[jid].items() if k!='stamp'}

async def cancel_brief(jid):
    task=_tasks.get(jid)
    if task and _jobs[jid]['state']=='running':
        if jid not in _cancelling:
            _cancelling.add(jid)
            task.add_done_callback(lambda _: _cancelling.discard(jid))
            task.cancel()
        await asyncio.shield(asyncio.gather(task,return_exceptions=True))
        if task.cancelled():
            _jobs[jid]['state']='cancelled'
    return get_brief(jid)

def submit(pid,request,worker):
    cleanup()
    if any(j['project']==pid and j['state']=='running' for j in _jobs.values()):
        raise HTTPException(409,'本项目的首轮简报正在生成，请稍后查看。')
    jid=uuid4().hex
    job=_jobs[jid]=dict(id=jid,project=pid,version=request.version,created=now(),
                        stamp=monotonic(),state='running')
    async def perform():
        try:
            result=await worker(pid,request)
            job.update(state='succeeded',result=result)
        except asyncio.CancelledError:
            job.update(state='cancelled')
            raise
        except HTTPException as exc:
            job.update(state='failed',error=exc.detail)
        except Exception:
            job.update(state='failed',error='简报生成中断，请检查接口和可读材料。')
        finally:
            job['stamp']=monotonic()
            asyncio.get_running_loop().call_later(1801,cleanup)
    task=_tasks[jid]=asyncio.create_task(perform())
    task.add_done_callback(lambda _: _tasks.pop(jid,None))
    return get_brief(jid)
