import json
import unittest
from unittest.mock import patch

import httpx
from first_brief import ITEMS, PROMPTS, editable_brief, receive_brief


class ReceiptTests(unittest.TestCase):
    def test_wrapped_reply_and_null_refs(self):
        expected = {'sections':dict.fromkeys(PROMPTS,'指令'),
                    'research_brief':{k:{'text':'意见','ref':None} for k in ITEMS}}
        raw = '下面是简报\n```json\n'+json.dumps(expected,ensure_ascii=False)+'\n```'
        result = editable_brief(raw, 'stop', [], None)
        self.assertEqual(result['raw_reply'], raw)
        self.assertFalse(result['receipt_notes'])
        self.assertEqual(result['sections'], expected['sections'])
        self.assertEqual(result['research_brief']['goal'], {'text':'意见','ref':''})

    def test_partial_fields_and_bad_reference(self):
        raw=json.dumps({'research_brief':{'goal':{'text':'核查','ref':'fake'},'history':'长'*1201}})
        result=editable_brief(raw,'stop',[],{'method':'已有手稿'})
        self.assertEqual(result['sections']['method'],'已有手稿')
        self.assertEqual(result['research_brief']['history']['text'],'长'*1201)
        self.assertEqual(result['research_brief']['goal']['ref'],'')
        self.assertIn('超过 1200',' '.join(result['receipt_notes']))
        self.assertEqual(result['research_brief']['progress']['text'],'')

    def test_plaintext_and_length_stop(self):
        for raw in ('自然语言\n包含 <tag> 和 &', '{"sections":', ''):
            result=editable_brief(raw,'length',[],None)
            self.assertIn('上限',result['receipt_notes'][0])
            self.assertEqual(result['raw_reply'],raw)


class BriefTransportTests(unittest.IsolatedAsyncioTestCase):
    def reply(self):
        return {'sections':dict.fromkeys(PROMPTS,'核查指令'),
                'research_brief':{k:{'text':'材料中记录的意见','ref':''} for k in ITEMS}}

    def response(self, text, finish='stop'):
        return httpx.Response(200,json={'choices':[{'finish_reason':finish,'message':{'content':text}}]})

    async def test_json_mode_fallback_and_content_parts(self):
        raw=json.dumps(self.reply(),ensure_ascii=False)
        responses=[httpx.Response(400,json={'error':'response_format not supported'}),
                   httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{
                       'content':[{'type':'text','text':raw[:40]},{'type':'text','text':raw[40:]}]}}]})]
        keys={'A':{'model':'example','base':'https://example.test','key':'fixture'}}
        with patch.object(httpx.AsyncClient,'post',side_effect=responses) as send:
            received,finish,recovery=await receive_brief(keys,'JSON',{})
        self.assertEqual((received,finish),(raw,'stop'))
        self.assertEqual(send.await_count,2)
        self.assertIn('response_format',send.await_args_list[0].kwargs['json'])
        self.assertNotIn('response_format',send.await_args_list[1].kwargs['json'])
        self.assertNotIn('thinking',send.await_args_list[1].kwargs['json'])

    async def test_truncation_is_completed_without_replacing_complete_fields(self):
        # Use JSON encoding for the complete field to exercise escaped punctuation.
        first='{"sections":{"goal":'+json.dumps('原目标里有 } 和 "引号"。',ensure_ascii=False)+',"evidence":"尚未完整'
        keys={'A':{'model':'deepseek-flash','base':'https://api.deepseek.com/v1','key':'fixture'}}
        with patch.object(httpx.AsyncClient,'post',side_effect=[self.response(first,'length'),
                          self.response(json.dumps(self.reply(),ensure_ascii=False))]) as send:
            raw,finish,recovery=await receive_brief(keys,'JSON',{})
        result=editable_brief(raw,finish,[],None,recovery)
        self.assertEqual(send.await_count,2)
        self.assertEqual(result['sections']['goal'],'原目标里有 } 和 "引号"。')
        self.assertEqual(result['research_brief']['progress']['text'],'材料中记录的意见')
        self.assertFalse(result['receipt_notes'])
        self.assertIn(first,raw)
        self.assertIn('自动补收',result['receipt_summary'])
        for call in send.await_args_list:
            self.assertEqual(call.kwargs['json']['max_tokens'],8192)
            self.assertEqual(call.kwargs['json']['thinking'],{'type':'disabled'})
        self.assertIn('3000',send.await_args_list[1].kwargs['json']['messages'][-1]['content'])

    async def test_failed_followup_keeps_complete_initial_fields(self):
        first='{"sections":{"goal":"已返回的目标","evidence":"中断'
        keys={'A':{'model':'example','base':'https://example.test','key':'fixture'}}
        with patch.object(httpx.AsyncClient,'post',side_effect=[self.response(first,'length'),httpx.Response(401)]) as send:
            raw,finish,recovery=await receive_brief(keys,'JSON',{})
        result=editable_brief(raw,finish,[],None,recovery)
        self.assertEqual(send.await_count,2)
        self.assertEqual(raw,first)
        self.assertEqual(result['sections']['goal'],'已返回的目标')
        self.assertEqual(result['sections']['evidence'],'')
        self.assertIn('自动补收未完成',' '.join(result['receipt_notes']))

    async def test_repeated_truncation_stops_after_one_followup(self):
        keys={'A':{'model':'example','base':'https://example.test','key':'fixture'}}
        with patch.object(httpx.AsyncClient,'post',side_effect=[self.response('','length'),self.response(' ','length')]) as send:
            raw,finish,recovery=await receive_brief(keys,'JSON',{})
        self.assertEqual(send.await_count,2)
        result=editable_brief(raw,finish,[],None,recovery)
        self.assertIn('上限',' '.join(result['receipt_notes']))
        self.assertEqual(result['research_brief']['goal']['text'],'')

    async def test_content_filter_is_not_automatically_retried(self):
        keys={'A':{'model':'example','base':'https://example.test','key':'fixture'}}
        with patch.object(httpx.AsyncClient,'post',return_value=self.response('','content_filter')) as send:
            raw,finish,recovery=await receive_brief(keys,'JSON',{})
        self.assertEqual(send.await_count,1)
        self.assertIn('过滤',' '.join(editable_brief(raw,finish,[],None,recovery)['receipt_notes']))
