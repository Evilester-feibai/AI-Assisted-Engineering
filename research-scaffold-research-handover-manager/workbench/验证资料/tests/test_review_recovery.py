"""Real API entry points with deterministic provider failures and recovery."""
import json as jsonlib
import unittest
from unittest.mock import patch

import httpx
import demo_agent
import test_agent


class ReviewRecoveryTests(unittest.TestCase):
    setUp = test_agent.AgentTests.setUp
    run_review = test_agent.AgentTests.run_review

    def project(self):
        files=[('files',(f'资料{i}.md',f'研究资料 {i}：需要回查采集与处理记录。'.encode())) for i in range(12)]
        paths=jsonlib.dumps([f'资料{i}.md' for i in range(12)],ensure_ascii=False)
        return self.client.post('/api/import',data={'paths':paths},files=files).json()['id']

    def response(self, message, finish='stop'):
        return httpx.Response(200,json={'choices':[{'message':message,'finish_reason':finish}]})

    def test_tool_and_both_reviewers_recover(self):
        project=self.project()
        counts={}
        seen=[]
        async def provider(client,url,*,json:dict,headers):
            if 'tools' in json:
                counts['tool']=counts.get('tool',0)+1
                if counts['tool']==1:
                    return self.response({'content':'{"done":true,"reason":"截断'},'length')
                if not any(m['role']=='tool' for m in json['messages']):
                    source=json['tools'][0]['function']['parameters']['properties']['source']['enum'][0]
                    args=jsonlib.dumps({'source':source,'offset':0,'reason':'回查原件'})
                    return self.response({'tool_calls':[{'id':'read-1','type':'function','function':{'name':'read_excerpt','arguments':args}}]},'tool_calls')
                return self.response({'content':'{"done":true,"reason":"已收到原件回执"}'})
            payload=jsonlib.loads(json['messages'][1]['content'])
            slot=payload['your_slot']
            key=(slot,payload['round'])
            counts[key]=counts.get(key,0)+1
            if slot=='A' and payload['round']==1 and counts[key]==1:
                return self.response({'content':'{"verdict":"unknown","claim":"截断'},'length')
            if slot=='B' and payload['round']==1 and counts[key]==1:
                raise httpx.ReadTimeout('fixture')
            seen.append(payload)
            return self.response({'content':jsonlib.dumps(demo_agent.reply(slot,payload),ensure_ascii=False)})
        with patch.object(httpx.AsyncClient,'post',provider),patch('model_api.retry_delay',return_value=0):
            job=self.run_review(project,mode='dual',key_a='fixture-A',key_b='fixture-B',
                                agent_tools=True,tool_budget=2,refine_prompt=False,rounds=2)
        self.assertEqual(job['state'],'waiting_input',job['body'])
        self.assertEqual(len(job['body']['rounds']),2)
        self.assertEqual(counts[('A',1)],2)
        self.assertEqual(counts[('B',1)],2)
        self.assertEqual(len(job['body']['planning_receipts']),3)
        self.assertEqual(job['body']['actions'][0]['outcome'],'已执行')
        first=job['body']['rounds'][0]['opinions']
        self.assertEqual(len(first[0]['reply_receipts']),2)
        self.assertTrue(all('error' not in opinion for r in job['body']['rounds'] for opinion in r['opinions']))
        for payload in seen:
            for previous in payload.get('previous_rounds',[]):
                self.assertTrue(all('reply_receipts' not in opinion for opinion in previous['opinions']))

    def test_persistent_truncation_preserves_partial_run(self):
        async def provider(client,url,*,json:dict,headers):
            payload=jsonlib.loads(json['messages'][1]['content'])
            if payload['your_slot']=='A':
                return self.response({'content':'{"claim":"未完整'},'length')
            return self.response({'content':jsonlib.dumps(demo_agent.reply('B',payload))})
        with patch.object(httpx.AsyncClient,'post',provider):
            job=self.run_review(mode='dual',key_a='fixture-A',key_b='fixture-B',rounds=2,refine_prompt=False)
        self.assertEqual(job['state'],'partial')
        opinions=job['body']['rounds'][0]['opinions']
        self.assertIn('长度上限',opinions[0]['error'])
        self.assertEqual(len(opinions[0]['reply_receipts']),2)
        self.assertNotIn('verdict',opinions[0])
        self.assertIn('verdict',opinions[1])

    def test_semantic_citation_error_keeps_raw_answer(self):
        async def provider(client,url,*,json:dict,headers):
            payload=jsonlib.loads(json['messages'][1]['content'])
            slot=payload['your_slot']
            reply=demo_agent.reply(slot,payload)
            if slot=='A':
                reply['findings'][0]['source']='unrelated-source'
            return self.response({'content':jsonlib.dumps(reply)})
        with patch.object(httpx.AsyncClient,'post',provider):
            job=self.run_review(mode='dual',key_a='fixture-A',key_b='fixture-B',rounds=2,refine_prompt=False)
        self.assertEqual(job['state'],'partial')
        opinion=job['body']['rounds'][0]['opinions'][0]
        self.assertIn('引文或来源',opinion['error'])
        self.assertIn('unrelated-source',opinion['reply_receipts'][0]['text'])
