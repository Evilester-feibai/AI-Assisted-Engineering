"""End-to-end protocol fixtures and deterministic transport tests, no live accounts."""
import asyncio
from json import loads, dumps
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
import demo_agent
import model_api
import records
from app import app
from review_evidence import checked_findings


class AgentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = temp.name
        for key,val in [('DATA',Path(folder)),('DB',Path(folder)/'test.db')]:
            obj=patch.object(records,key,val)
            obj.start()
            self.addCleanup(obj.stop)
        self.client=TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)

    def test_custom_base_isolated_credentials(self):
        endpoint='https://gateway.example.test/team/v1/chat/completions/'
        with patch.dict('os.environ',{'MODEL_A_API_KEY':'server-only'}):
            with self.assertRaisesRegex(ValueError,'API Key'):
                model_api.resolve('A',{'base':endpoint})
            cred=model_api.resolve('A',{'base':endpoint,'key':'explicit'})
            self.assertEqual(cred['base'],'https://gateway.example.test/team/v1')
            self.assertEqual(cred['key'],'explicit')
            for bad in ('file:///tmp/a','https://u:p@example.test','https://x.test/api?key=one'):
                with self.assertRaises(ValueError):model_api.resolve('A',{'base':bad,'key':'x'})

    def test_connection_probe_uses_swapped_profile_without_materials(self):
        env={'MODEL_B_BASE_URL':'https://second.example.test/v1','MODEL_B_API_KEY':'private-B',
             'MODEL_B_NAME':'second-model'}
        data={'slot':'A','endpoint':{'profile':'B'}}
        message={'choices':[{'message':{'content':'OK'}}]}
        with patch.dict('os.environ',env), patch.object(httpx.AsyncClient,'post',return_value=httpx.Response(200,json=message)) as send:
            response=self.client.post('/api/models/test',json=data)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['model'],'second-model')
            self.assertGreaterEqual(response.json()['elapsed_ms'],0)
            self.assertNotIn('private-B',response.text)
            self.assertEqual(send.call_args.args[0],env['MODEL_B_BASE_URL']+'/chat/completions')
            self.assertEqual(send.call_args.kwargs['headers']['Authorization'],'Bearer private-B')
            body=send.call_args.kwargs['json']
            self.assertEqual(body['messages'],[{'role':'user','content':'仅回复 OK。'}])
            self.assertLessEqual(body['max_tokens'],128)
            data['endpoint']['base']='https://unrelated.example.test/v1'
            self.assertEqual(self.client.post('/api/models/test',json=data).status_code,422)
            self.assertEqual(send.await_count,1)

    def test_connection_probe_reports_failure_and_empty_reply(self):
        data={'slot':'B','endpoint':{'base':'https://example.test/v1','model':'chat'},'key':'session-key'}
        for response,reason in [(httpx.Response(401),'401'),(httpx.Response(429),'429'),
                                (httpx.Response(200,json={'choices':[{'message':{'content':''}}]}),'聊天文本')]:
            with self.subTest(reason=reason), patch.object(httpx.AsyncClient,'post',return_value=response) as send:
                result=self.client.post('/api/models/test',json=data)
                self.assertEqual(result.status_code,422)
                self.assertIn(reason,result.json()['detail'])
                self.assertNotIn('session-key',result.text)
                self.assertEqual(send.await_count,1)

    def test_reviewed_first_analysis_reaches_reviewers(self):
        req={'version':1,'mode':'mock','rounds':2}
        res=self.client.post('/api/projects/error/first-analysis',json=req)
        self.assertEqual(res.status_code,200,res.text)
        initial=res.json()
        self.assertEqual(self.client.get('/api/projects/error').json()['jobs'],[])
        brief=initial['research_brief']
        brief['unresolved']['text']='人工要求核实凌晨原始采集记录'
        seen=[]
        original=demo_agent.reply
        def capture(slot,payload):
            if payload['stage']=='review':
                seen.append((slot,payload['research_brief']['unresolved']['text']))
            return original(slot,payload)
        with patch('demo_agent.reply',capture):
            job=self.run_review(rounds=2,research_brief=brief,prompt_sections=initial['sections'])
        self.assertEqual(set(seen),{(slot,brief['unresolved']['text']) for slot in ('A','B')})
        self.assertEqual(job['body']['research_brief'],brief)
        brief['history']['ref']='missing'
        self.assertEqual(self.client.post('/api/projects/error/runs',json={**req,'research_brief':brief}).status_code,422)

    def run_review(self,pid='error',**settings):
        body={'version':1,'mode':'mock','rounds':3,**settings}
        res=self.client.post('/api/projects/'+pid+'/runs',json=body)
        self.assertEqual(res.status_code,200,res.text)
        for _ in range(250):
            row=self.client.get('/api/runs/'+res.json()['id']).json()
            if row['state'] not in ('queued','running'):
                return row
            time.sleep(.02)
        self.fail('run did not finish')

    def test_offline_review_early_stop_and_export(self):
        with patch.object(httpx.AsyncClient,'post',side_effect=AssertionError('mock called network')):
            draft=self.client.post('/api/projects/error/prompt-draft',json={
                'version':1,'mode':'mock','instruction':'核对原始行号'}).json()['sections']
            self.assertIn('核对原始行号',draft['method'])
            job=self.run_review(prompt_sections=draft)
        b=job['body']
        self.assertEqual(job['state'],'succeeded',b)
        self.assertEqual(b['prompt_brief']['sections'],draft)
        self.assertEqual([a['outcome'] for a in b['actions']],['已执行','主动结束'])
        self.assertEqual(len(b['rounds']),2)
        self.assertTrue(b['rounds'][1]['agreement']['converged'])
        self.assertEqual(b['api_attempts'],[])
        self.assertEqual(self.client.post('/api/runs/'+job['id']+'/publish',json={'version':1}).status_code,200)
        exported=self.client.get('/api/projects/error/export?v=2').text
        for value in ('本地模拟','action_1','核对原始行号'):
            self.assertIn(value,exported)

    def test_mutual_unknown_continues(self):
        b=self.run_review('missing',tool_budget=1)['body']
        self.assertEqual(len(b['rounds']),3)
        score=b['rounds'][1]['agreement']
        self.assertEqual(score['rate'],1)
        self.assertFalse(score['converged'])
        self.assertTrue(any(x['issue']=='encoding' for x in score['focus']))
        self.assertEqual(len(b['actions']),1)

    def test_generic_source_limits_and_provider_tool_loop(self):
        project=self.client.post('/api/import',data={'paths':'["lab.csv"]'},
            files=[('files',('lab.csv',b'id,batch,x\n1,A,2\n2,A,3\n'))]).json()['id']
        aid=self.client.get('/api/projects/'+project).json()['files']['lab.csv']
        decisions=[]
        focus=[]
        async def provider(client,url,*,json:dict,headers):
            if 'tools' in json:
                messages=json['messages']
                if decisions:
                    decisions.append(loads(messages[-1]['content']))
                else:
                    decisions.append('started')
                if len(decisions)<=2:
                    call={'id':'c'+str(len(decisions)),'type':'function','function':{'name':'compare_duplicate_key',
                          'arguments':dumps({'column':'inaccessible' if len(decisions)==1 else 'batch','reason':'比较批次键'})}}
                    msg={'tool_calls':[call]}
                else:
                    msg={'content':'{"done":true,"reason":"已收到批次比较结果"}'}
            else:
                p=loads(json['messages'][1]['content'])
                slot=p['your_slot']
                result=demo_agent.reply(slot,p)
                if p['round']<=2 and slot=='B':
                    result['findings'][0]['status']='affected'
                if p['round']==3:
                    focus.extend(p['disputes'])
                msg={'content':dumps(result)}
            return httpx.Response(200,json={'choices':[{'message':msg}]})
        with patch.object(httpx.AsyncClient,'post',provider):
            job=self.run_review(project,mode='dual',key_a='aaa',key_b='bbb',refine_prompt=False,
                agent_tools=True,selection={'artifact':aid,'sheet':'数据表','column':'x','key':'id'})
        b=job['body']
        self.assertEqual(job['state'],'succeeded',b)
        self.assertIn('error',decisions[1])
        self.assertEqual(decisions[2]['value'],1)
        self.assertEqual(b['result']['diagnostics']['facts']['action_2']['rows'],[3])
        self.assertEqual(b['rounds'][1]['agreement']['rate'],0.5)
        self.assertIn({'issue':'coverage','reason':'双方意见不同'},focus)
        self.assertTrue(b['rounds'][2]['agreement']['converged'])
        self.assertEqual(len(b['api_attempts']),9)

    def test_rejects_misattributed_quote_row_and_number(self):
        facts={'duplicates':{'refs':['original'],'rows':[3],'value':1,'statement':'重复 1 条'}}
        item={'issue_id':'duplicates','status':'affected','quote':'重复 1 条','source':'original','row':3,'value':1}
        for change in ({'row':2},{'source':'other'},{'value':3},{'quote':'重复 3 条'},{'status':'unknown'}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                checked_findings({'findings':[{**item,**change}]},list(facts),facts,list(facts))


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def request(self):
        return await model_api.ask('A',{'A':{'base':'https://example.invalid','key':'fixture','model':'fixture'}},'test',{})

    async def test_throttling_and_permanent_errors(self):
        for statuses, outcome in [([429,503,200],True),([401],False),([403],False),([400],False),([503]*3,False)]:
            pending=list(statuses)
            async def send(*args,**kwargs):
                return httpx.Response(pending.pop(0),headers={'retry-after':'0'},
                    json={'choices':[{'message':{'content':'{}'}}]})
            log=[]
            token=model_api.transport_log.set(log)
            try:
                with patch.object(httpx.AsyncClient,'post',send):
                    if outcome: self.assertEqual(await self.request(),{})
                    else:
                        with self.assertRaises(ValueError): await self.request()
                self.assertEqual([x['status'] for x in log],statuses)
                self.assertNotIn('fixture',str(log))
            finally:
                model_api.transport_log.reset(token)

    async def test_timeout_budget_and_cancellation(self):
        with patch.object(httpx.AsyncClient,'post',side_effect=httpx.ReadTimeout('timeout')) as send, patch('model_api.retry_delay',return_value=0):
            with self.assertRaisesRegex(ValueError,'超时'): await self.request()
            self.assertEqual(send.await_count,3)
        with patch.object(httpx.AsyncClient,'post',return_value=httpx.Response(429,headers={'Retry-After':'9000'})) as send:
            with self.assertRaisesRegex(ValueError,'429'): await self.request()
            self.assertEqual(send.await_count,1)
        entered=asyncio.Event()
        async def block(*args,**kwargs):
            entered.set()
            await asyncio.sleep(60)
        with patch.object(httpx.AsyncClient,'post',block):
            task=asyncio.create_task(self.request())
            await entered.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError): await task
