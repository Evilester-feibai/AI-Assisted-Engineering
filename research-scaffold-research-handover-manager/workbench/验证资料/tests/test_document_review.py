"""Constructed work document + discussion slides + eight papers; no live model scores."""
import io
import json as js
import unittest
import zipfile
from unittest.mock import patch

import fitz
import httpx
from docx import Document

import records
import test_agent
from document_review import document_opinion
from material_context import purpose


def mixed_materials():
    doc=Document()
    doc.add_heading('冻雨研究工作文档',0)
    doc.add_paragraph('研究目标：比较冻雨事件的机器学习识别与物理诊断。')
    doc.add_paragraph('当前进度：61种特征的EV2模型已建立，Ramer对比和TRMM验证尚未完成。')
    doc.add_paragraph('决策：先核实原始时段及训练测试划分，再比较Ramer诊断。')
    doc.add_paragraph('待补充：pipeline_v2目录、check日志、评估表和独立事件样本。')
    stream=io.BytesIO();doc.save(stream)
    slides=io.BytesIO()
    with zipfile.ZipFile(slides,'w') as bundle:
        bundle.writestr('ppt/slides/slide1.xml','<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>冻雨讨论：模型已经完成并初步验证；下一步进行TRMM验证，训练测试划分需确认。</a:t></p:sld>')
    files={f'000/参考论文/paper_{i}.pdf':paper(i) for i in range(8)}
    # Generic names and reversed upload order must not push own materials behind papers.
    files['zzz/2.pptx']=slides.getvalue()
    files['zzz/1.docx']=stream.getvalue()
    return files


def paper(i):
    doc=fitz.open();page=doc.new_page()
    page.insert_text((40,60),f'Reference {i}: Freezing rain forecasting. Compare baselines; use independent test events.\nThis is prior literature, not a result of the present project.')
    raw=doc.tobytes();doc.close()
    return raw


def fixture_opinion(payload):
    """Deliberately exercise the two incompatible citation shapes in the screenshots."""
    own=[m for m in payload['materials'] if m['purpose']=='project']
    allfacts=payload['facts'];slot=payload['your_slot']
    keys=[next(k for k,f in allfacts.items() if k.startswith('material_') and f['refs']==[m['ref']]) for m in own]
    result={'verdict':'unknown','claim':'工作文档与讨论PPT对验证是否完成的表述不一致，应回到评估产物核对。',
            'next':'先登记现有产物和缺件，再核对训练测试划分、Ramer对比及TRMM验证。',
            'uncertainty':'当前仅有文档陈述，未提交日志、脚本和评估表，不能据此确认验证完成。',
            'fact_ids':[m['ref'] for m in own] if slot=='A' else keys,
            'findings':[{'issue_id':key,'status':'unknown','quote':allfacts[key]['statement'][:100],
                         'source':allfacts[key]['refs'][0],'missing':'对应评估表和运行日志'} for key in keys],
            'document_review':{
                'theme':'建议以冻雨事件识别为主题，比较机器学习与物理诊断；独立样本、时段和评价指标需要先统一。',
                'progress':'文档称已建立61种特征的EV2模型，讨论PPT称初步验证完成；现有材料没有提供可复查的评估产物。',
                'decisions':'工作文档提出先核对时段和训练测试划分，再做Ramer对比，可作为后续验证顺序，仍待研究者确认。',
                'conflicts':'工作文档称Ramer和TRMM验证尚未完成，PPT称已初步验证。需要确认版本日期、验证含义以及对应日志。',
                'actions':'1. 列出现有脚本、模型与评估表。\n2. 统一训练测试划分。\n3. 核实Ramer对比与TRMM验证产物。',
                'literature':'八篇论文可用于选择基线、独立事件和评价方法；其结果不能当作本项目已经完成的验证。'}}
    if slot=='B':
        result['findings'].append({'issue_id':'inventory','status':'unknown','quote':'并未出现在原文中的断言',
                                   'source':own[0]['ref'],'missing':'待核对'})
    if payload['round']>1:
        result.update(peer_response='同意对方指出的验证进度冲突；补充区分模型建立、初步验证和外部验证三种状态。',
                      revision='保留待核实判断，行动项增加独立样本及版本日志核查。')
    return result


class DocumentReviewTests(unittest.TestCase):
    setUp=test_agent.AgentTests.setUp
    run_review=test_agent.AgentTests.run_review

    def project(self):
        files=mixed_materials()
        response=self.client.post('/api/import',data={'paths':js.dumps(list(files))},
                                  files=[('files',(path,raw)) for path,raw in files.items()])
        self.assertEqual(response.status_code,200,response.text)
        return response.json()['id']

    @staticmethod
    def response(value,finish='stop'):
        return httpx.Response(200,json={'choices':[{'message':value,'finish_reason':finish}]})

    def test_messy_project_multi_tool_review_and_readable_downloads(self):
        pid=self.project();seen=[];calls=[]
        async def provider(client,url,*,json:dict,headers):
            if 'tools' in json:
                observations=[m for m in json['messages'] if m['role']=='tool']
                if observations:
                    calls.extend(observations)
                    return self.response({'content':'{"done":true,"reason":"已核对文档与PPT原文"}'})
                sources=js.loads(json['messages'][1]['content'])['sources']
                own=[aid for aid,name in sources.items() if name.endswith(('.pptx','.docx'))]
                return self.response({'tool_calls':[{'id':f'call-{i}','type':'function','function':{
                    'name':'read_excerpt','arguments':js.dumps({'source':aid,'offset':0,'reason':'对照两个版本的进度表述'})}}
                    for i,aid in enumerate(own)]},'tool_calls')
            payload=js.loads(json['messages'][1]['content']);seen.append(payload)
            self.assertIn('围绕科研主题的文档分析',json['messages'][0]['content'])
            self.assertNotIn('所有议题须逐项回应',json['messages'][0]['content'])
            return self.response({'content':js.dumps(fixture_opinion(payload),ensure_ascii=False)})
        with patch.object(httpx.AsyncClient,'post',provider):
            job=self.run_review(pid,mode='dual',key_a='fixture',key_b='fixture',refine_prompt=False,
                                agent_tools=True,tool_budget=2,rounds=2,question='梳理冻雨研究主题、进展、冲突与下一步')
        body=job['body']
        self.assertEqual(job['state'],'waiting_input',body)
        self.assertNotIn('planning_error',body)
        self.assertEqual([a['outcome'] for a in body['actions']],['已执行','已执行','主动结束'])
        self.assertEqual({m['tool_call_id'] for m in calls},{'call-0','call-1'})
        self.assertEqual(len(body['context_materials']),10)
        self.assertTrue(all(m['purpose']=='project' for m in body['context_materials'][:2]))
        self.assertEqual(len(body['rounds']),2)
        for round_ in body['rounds']:
            self.assertNotIn('agreement',round_)
            for opinion in round_['opinions']:
                self.assertNotIn('error',opinion)
                self.assertIn('未提交日志',opinion['uncertainty'])
                self.assertEqual(len(opinion['document_sections']),6)
                self.assertEqual(len(opinion['findings']),2)
                self.assertTrue(all(key.startswith('material_') for key in opinion['fact_ids']))
            self.assertTrue(round_['opinions'][1]['citation_warnings'])
        self.assertIn('previous_rounds',seen[-1])
        markdown=self.client.get(f"/api/runs/{job['id']}/report?format=md")
        self.assertEqual(markdown.status_code,200)
        for part in ['审阅报告','冲突与待核对问题','八篇论文','第 2 轮','zzz/1.docx','原件索引','引用待核对']:
            self.assertIn(part,markdown.text)
        self.assertNotIn('"fact_ids"',markdown.text)
        word=self.client.get(f"/api/runs/{job['id']}/report")
        self.assertIn('attachment',word.headers['content-disposition'])
        reopened=Document(io.BytesIO(word.content))
        self.assertIn('TRMM','\n'.join(p.text for p in reopened.paragraphs))
        self.assertEqual(reopened.core_properties.author,'')
        self.assertEqual(self.client.post(f"/api/runs/{job['id']}/publish",json={'version':1}).status_code,200)
        handoff=self.client.get(f'/api/projects/{pid}/export?v=2').text
        self.assertIn('文档主题分析（待核对）',handoff)
        self.assertIn('参考论文的用途',handoff)
        self.assertIn('八篇论文',handoff)

    def test_partial_json_and_plaintext_keep_received_analysis(self):
        pid=self.project()
        async def provider(client,url,*,json:dict,headers):
            payload=js.loads(json['messages'][1]['content'])
            if payload['your_slot']=='A':
                return self.response({'content':'{"verdict":"unknown","claim":"文档与PPT的验证进度存在冲突。","next":"未收齐'},'length')
            return self.response({'content':'材料主题是冻雨识别。文档与PPT对验证完成状态的表述不一致，应核对独立事件与评估表。'})
        with patch.object(httpx.AsyncClient,'post',provider):
            job=self.run_review(pid,mode='dual',key_a='fixture',key_b='fixture',refine_prompt=False,rounds=2)
        self.assertEqual(job['state'],'partial',job['body'])
        self.assertEqual(len(job['body']['rounds']),2)
        a,b=job['body']['rounds'][-1]['opinions']
        self.assertTrue(a['response_incomplete'])
        self.assertEqual(a['claim'],'文档与PPT的验证进度存在冲突。')
        self.assertNotIn('未收齐',a['next'])
        self.assertIn('材料主题是冻雨识别',b['claim'])
        self.assertTrue(b['citation_warnings'])
        self.assertIn('运行部分完成',self.client.get(f"/api/runs/{job['id']}/report?format=md").text)

    def test_one_failed_model_preserves_other_review_and_download(self):
        pid=self.project()
        async def provider(client,url,*,json:dict,headers):
            payload=js.loads(json['messages'][1]['content'])
            if payload['your_slot']=='A':return httpx.Response(401)
            return self.response({'content':js.dumps(fixture_opinion(payload))})
        with patch.object(httpx.AsyncClient,'post',provider):
            job=self.run_review(pid,mode='dual',key_a='fixture',key_b='fixture',refine_prompt=False,rounds=2)
        self.assertEqual(job['state'],'partial')
        self.assertEqual(len(job['body']['rounds']),2)
        self.assertIn('error',job['body']['rounds'][1]['opinions'][0])
        self.assertIn('claim',job['body']['rounds'][1]['opinions'][1])
        self.assertIn('八篇论文',self.client.get(f"/api/runs/{job['id']}/report?format=md").text)

    def test_old_failed_run_has_recoverable_draft_without_rewriting_archive(self):
        pid=self.project();job=self.run_review(pid,rounds=2)
        body=job['body'];facts=body['result']['diagnostics']['facts']
        raw=js.dumps({'verdict':'unknown','claim':'旧运行：PPT与文档的进度冲突需要核对。',
                      'fact_ids':[facts['material_1']['refs'][0]]},ensure_ascii=False)
        body['rounds']=[{'number':1,'stage':'独立判断','opinions':[{
            'slot':'A','model':'old-model','error':'判断或事实引用无效',
            'reply_receipts':[{'text':raw,'finish_reason':'stop'}]}]}]
        with records.database(True) as con:
            con.execute('UPDATE job SET state=?,body=? WHERE id=?',('partial',records.dump(body),job['id']))
        restored=self.client.get('/api/runs/'+job['id']).json()
        self.assertIn('旧运行',restored['body']['rounds'][0]['opinions'][0]['readable_draft']['claim'])
        self.assertEqual(restored['state'],'partial')
        with records.database() as con:
            saved=js.loads(con.execute('SELECT body FROM job WHERE id=?',(job['id'],)).fetchone()[0])
        self.assertNotIn('readable_draft',saved['rounds'][0]['opinions'][0])
        report=self.client.get(f"/api/runs/{job['id']}/report?format=md").text
        self.assertIn('旧运行',report);self.assertIn('判断或事实引用无效',report)

    def test_inference_roles_and_uncertain_citations(self):
        self.assertEqual(purpose('unnamed/1.docx',{}),'project')
        self.assertEqual(purpose('参考论文/1.docx',{}),'reference')
        self.assertEqual(purpose('工作/1.pptx',{'purpose':'reference'}),'reference')
        opinion=document_opinion({'claim':'可读的分析。','fact_ids':['wrong'],'findings':None},{})
        self.assertEqual(opinion['verdict'],'unknown')
        self.assertEqual(opinion['findings'],{})
        self.assertTrue(opinion['citation_warnings'])
