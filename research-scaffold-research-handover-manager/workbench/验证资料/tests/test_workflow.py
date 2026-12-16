"""Exercise the public routes. Remote model responses are explicit protocol fixtures."""
import json
from json import loads, dumps
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import records
from app import app


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for key,val in [('DATA',Path(self.temp.name)),('DB',Path(self.temp.name)/'test.db')]:
            obj=patch.object(records,key,val); obj.start(); self.addCleanup(obj.stop)
        self.client=TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)

    def launch(self,pid='error',**extra):
        res=self.client.post('/api/projects/'+pid+'/runs',json={'version':1,**extra})
        self.assertEqual(res.status_code,200,res.text)
        for _ in range(250):
            j=self.client.get('/api/runs/'+res.json()['id']).json()
            if j['state'] not in ('running','queued'): return j
            time.sleep(.02)
        self.fail('job did not finish')

    def test_three_cases_and_writeback(self):
        for case,verdict in [('error','affected'),('normal','clear'),('missing','unknown')]:
            j=self.launch(case)
            self.assertEqual(j['body']['result']['verdict'],verdict)
            self.assertEqual(j['body']['reviews'],[])
            post=lambda:self.client.post('/api/runs/'+j['id']+'/publish',json={'version':1})
            self.assertEqual(post().json()['version'],2)
            self.assertEqual(post().json()['version'],2)
            self.assertEqual(self.client.get('/api/projects/'+case+'?v=1').json()['findings'],[])

    def test_supplement_and_version_conflict(self):
        j=self.launch('missing')
        definition='{"field":"co","unit":"mg/m³","missing_code":-200}'
        r=self.client.post('/api/projects/missing/artifacts',data={'version':'1','role':'dictionary'},
                           files={'file':('field.json',definition.encode())})
        self.assertEqual(r.json()['version'],2)
        self.assertEqual(self.client.post('/api/runs/'+j['id']+'/publish',json={'version':1}).status_code,409)
        self.assertEqual(self.launch('missing',version=2)['body']['result']['verdict'],'affected')

    def test_cross_api_modes(self):
        calls=[]
        behavior={'fail':False}
        async def provider(client,url,*,json:dict,headers):
            slot=headers['Authorization'][-1]
            p=loads(json['messages'][1]['content'])
            calls.append((slot,p))
            if behavior['fail'] and slot=='B' and p.get('round')==2:
                return httpx.Response(503)
            if p['stage']=='prepare':
                value={'brief':'核查凌晨有效观测和原均值，说明仍未知的量。'}
            else:
                n=p['round']
                self.assertEqual(len(p.get('previous_rounds',[])),n-1)
                for prev in p.get('previous_rounds',[]):
                    self.assertEqual([o['slot'] for o in prev['opinions']],['A','B'])
                    self.assertEqual([o['claim'] for o in prev['opinions']],
                                     [f"{s}-{prev['round']}" for s in ('A','B')])
                value={'verdict':'clear' if slot=='B' and n<3 else 'affected','claim':f'{slot}-{n}',
                       'next':'核查时段覆盖率','uncertainty':'缺失位置浓度未知','fact_ids':['coverage']}
                if n>1: value.update(peer_response='已对照另一方引用的小时分母',revision='依据同一份字段约定复核')
            return httpx.Response(200,json={'choices':[{'message':{'content':dumps(value)}}]})
        with patch.object(httpx.AsyncClient,'post',provider):
            self.assertEqual(self.launch(mode='single',key_a='testA')['state'],'succeeded')
            self.assertEqual([s for s,p in calls],['A'])
            for count,refine in [(2,False),(3,True)]:
                calls.clear()
                j=self.launch(mode='dual',rounds=count,refine_prompt=refine,key_a='testA',key_b='testB')
                b=j['body']
                self.assertEqual(j['state'],'succeeded',b)
                self.assertEqual(len(calls),count*2+refine)
                if refine:
                    self.assertTrue(all(p['brief']==b['prompt_brief']['text'] for _,p in calls[1:]))
                    self.assertTrue(b['reviews'][1]['verdict_changed'])
                else: self.assertIn('分歧',b['comparison'])
                self.assertNotIn('testB',dumps(j))
            behavior['fail']=True
            j=self.launch(mode='dual',rounds=3,key_a='testA',key_b='testB')
            self.assertEqual(j['state'],'partial')
            self.assertEqual(len(j['body']['rounds']),2)
            self.assertEqual(j['body']['rounds'][0]['opinions'][1]['claim'],'B-1')
            self.assertEqual(j['body']['result']['verdict'],'affected')

    def test_corrected_segment_handoff(self):
        original=dict(goal='研究问题',evidence='材料依据',method='检查过程',delivery='交接要求')
        revised={**original,'method':'逐行核对并给出反证'}
        async def editor(slot,keys,system,payload):
            self.assertEqual(slot,'A')
            self.assertEqual(payload['previous'],original)
            self.assertEqual(payload['instruction'],'补充反证')
            return revised
        req=dict(version=1,key_a='testA',prompt_sections=original,instruction='补充反证')
        with patch('app.ask',editor):
            response=self.client.post('/api/projects/error/prompt-draft',json=req)
        self.assertEqual(response.json(),{'sections':revised})
        seen=[]
        async def reviewer(slot,keys,system,payload):
            seen.append((slot,payload['round'],payload['brief']))
            return dict(verdict='affected',claim='核查记录',fact_ids=['encoding'],next='核对字段',
                        uncertainty='缺少参照',peer_response='同意对照',revision='维持判断')
        with patch('discussion.ask',reviewer):
            job=self.launch(mode='dual',key_a='testA',key_b='testB',prompt_sections=revised)
        archive=job['body']['prompt_brief']
        self.assertEqual(archive['sections'],revised)
        self.assertEqual({(slot,n) for slot,n,_ in seen},{('A',1),('B',1),('A',2),('B',2)})
        self.assertTrue(all(brief==archive['text'] for _,_,brief in seen))
        self.assertIn(revised['method'],archive['text'])

    def test_brief_fallback_and_invalid_evidence(self):
        async def answer(slot,keys,system,payload):
            if payload['stage']=='prepare':
                return {'unexpected':True}
            self.assertIn('核查原流程',payload['brief'])
            return {'claim':'fixture','verdict':'unknown','uncertainty':'待补材料','next':'核对文档',
                    'fact_ids':['invented' if slot=='B' else 'encoding']}
        with patch('discussion.ask',answer):
            j=self.launch(mode='dual',key_a='testA',key_b='testB')
        self.assertEqual(j['state'],'partial')
        self.assertIn('warning',j['body']['prompt_brief'])
        self.assertEqual(len(j['body']['rounds']),1)
        self.assertIn('error',j['body']['reviews'][1])
        self.assertEqual(j['body']['calls_started'],3)

    def test_handoff_import_export_and_history(self):
        res=self.client.post('/api/projects/error/artifacts',data={'version':'1','role':'material'},
                             files={'file':('new.md','新增交接说明'.encode())})
        self.assertEqual(res.status_code,200,res.text)
        snapshot=self.client.get('/api/projects/error').json()
        self.assertEqual(snapshot['version'],2)
        evidence_id=snapshot['files']['material:new.md']
        self.assertEqual(self.client.get('/api/evidence/'+evidence_id).json()['text'],'新增交接说明')
        async def fake(*args):
            return {t:{'text':'测试交接，需人工核查','ref':evidence_id} for t in records.TITLES}
        with patch('app.ask',fake):
            r=self.client.post('/api/projects/error/handoff',json={'version':2,'mode':'single','key_a':'testA'})
            self.assertEqual(r.json()['version'],3)
        r=self.client.get('/api/projects/error/export?v=3')
        self.assertIn(evidence_id,r.text)
        self.assertNotIn(evidence_id,self.client.get('/api/projects/error/export?v=1').text)
        self.assertIn('科研支架',self.client.get('/').text)

    def test_cancellation_prevents_late_writeback(self):
        import asyncio
        async def slow(*args):
            await asyncio.sleep(5)
            return {'action':'check_encoding','reason':'fixture'}
        with patch('discussion.ask',slow):
            req=self.client.post('/api/projects/error/runs',json={'version':1,'mode':'single','key_a':'testA'})
            jid=req.json()['id']
            self.assertEqual(self.client.post('/api/runs/'+jid+'/cancel').json()['state'],'cancelled')
            self.assertEqual(self.client.post('/api/runs/'+jid+'/publish',json={'version':1}).status_code,422)

    def test_unconfigured_dual(self):
        with patch.dict('os.environ',{'MODEL_B_API_KEY':''}):
            r=self.client.post('/api/projects/error/runs',json={'version':1,'mode':'dual','key_a':'testA'})
            self.assertEqual(r.status_code,422)

if __name__=='__main__':
    unittest.main()
