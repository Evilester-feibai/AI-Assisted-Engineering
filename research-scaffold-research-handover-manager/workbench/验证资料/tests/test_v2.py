import asyncio
import json
import time
import threading
import unittest
from unittest.mock import patch

import fitz
import test_project_files
from document_review import document_opinion, DOC_INSTRUCTION
from doc_evidence import LABELS, compare
from review_evidence import checked_findings


class CitationTests(unittest.TestCase):
    def opinion(self,**kwargs):
        item=dict(issue_id='material_1',quote='完成',source=['d'],status='部分支持',missing='需日志')
        item.update(kwargs)
        return document_opinion({'claim':'待审阅','findings':[item]},
                                {'material_1':{'statement':'完成','refs':['d']}})

    def test_schema_and_legacy(self):
        for k in LABELS:
            self.assertIn(k,DOC_INSTRUCTION)
        op=self.opinion()
        self.assertEqual(op['findings']['material_1']['status'],'partial')
        self.assertEqual(op['citation_status'],'quotes_checked')
        self.assertEqual(compare([dict(slot='A',**op)])[0]['A'],'部分支持')

    def test_partial_checks_are_independent(self):
        bad=self.opinion(status='invented')
        self.assertEqual(bad['findings'],{})
        self.assertTrue(bad['citation_checks'][0]['quote_ok'])
        for opts in [dict(quote='虚构'),dict(source=['d','other']),dict(missing=''),dict(row=2),
                     dict(source='wrong'),dict(status={}),dict(value=999)]:
            self.assertEqual(self.opinion(**opts)['citation_status'],'needs_review')
        with self.assertRaises(ValueError):
            checked_findings({'findings':[dict(issue_id='i',status='supported',source='d',quote='a')]},
                             ['i'],{'i':{'refs':['d'],'statement':'a'}},['i'])


class WorkflowTests(unittest.TestCase):
    setUp=test_project_files.ProjectFileTests.setUp
    upload=test_project_files.ProjectFileTests.upload
    wait_for_run=test_project_files.ProjectFileTests.wait_for_run

    def project(self):
        items={f'notes/{i:03}.md':b'ordinary' for i in range(30)}
        items.update({'notes/zzz.md':'中期方案：回查微量降水'.encode(),
                      'notes/private.md':b'EXCLUDED_FIXTURE','archive.dly':b'raw'})
        pid=self.upload(items).json()['id']
        self.path='/api/projects/'+pid
        self.ids=self.client.get(self.path).json()['files']

    def test_retrieval_preview_and_limits(self):
        self.project()
        data=self.client.post(self.path+'/scope',json={'version':1,'question':'微量降水'}).json()
        self.assertEqual(data['materials'][0]['ref'],self.ids['notes/zzz.md'])
        self.assertEqual(data['coverage']['readable'],32)
        self.assertEqual(data['coverage']['selected'],16)
        self.assertEqual(data['coverage']['unavailable'],[self.ids['archive.dly']])
        for ids in [[],['x'],list(self.ids.values())[:17]]:
            self.assertEqual(self.client.post(self.path+'/runs',json={'version':1,'allowed':ids}).status_code,422)

    def test_only_confirmed_sources_reach_planning_and_review(self):
        self.project()
        aid=self.ids['notes/zzz.md']
        import demo_agent
        decisions=[];packets=[]
        real=demo_agent.decision
        def capture(registry,packet,actions):
            decisions.append(list(registry.files))
            packets.append(json.dumps(packet))
            return real(registry,packet,actions)
        with patch('demo_agent.decision',capture):
            res=self.client.post(self.path+'/runs',json=dict(version=1,mode='mock',allowed=[aid]))
            jid=res.json()['id']
            j=self.wait_for_run(jid)
        self.assertEqual(j['state'],'waiting_input')
        self.assertTrue(decisions)
        for selection in decisions:self.assertEqual(selection,[aid])
        self.assertNotIn('EXCLUDED_FIXTURE',str(packets))
        self.assertNotIn(self.ids['notes/private.md'],str(packets))
        pdf=self.client.get('/api/runs/'+jid+'/report?format=pdf')
        with fitz.open(stream=pdf.content,filetype='pdf') as doc:
            self.assertIn('审阅报告',doc[0].get_text().replace(' ',''))
        out=self.client.post('/api/runs/'+jid+'/publish',json=dict(version=1,decision='审阅意见',task='核对来源'))
        self.assertEqual(out.json()['version'],2)
        self.assertEqual(self.client.get(self.path).json()['findings'][-1]['task'],'核对来源')

    def test_background_brief(self):
        self.project()
        a=self.client.post(self.path+'/brief-jobs',json=dict(version=1,mode='mock',allowed=[self.ids['notes/zzz.md']])).json()
        for _ in range(120):
            j=self.client.get('/api/brief-jobs/'+a['id']).json()
            if j['state']!='running':break
            time.sleep(.02)
        self.assertEqual(j['state'],'succeeded')
        self.assertEqual(j['result']['materials'][0]['ref'],self.ids['notes/zzz.md'])

    def test_cancel_brief_and_snapshot_change(self):
        self.project()
        import app
        started, finished = threading.Event(), threading.Event()
        read = app.read_scope
        def slow_read(*args):
            started.set()
            try:
                time.sleep(.15)
                return read(*args)
            finally:
                finished.set()
        with patch('app.read_scope', slow_read), patch('app.receive_brief') as receive:
            j=self.client.post(self.path+'/brief-jobs',json=dict(version=1,mode='mock')).json()
            url='/api/brief-jobs/'+j['id']
            self.assertTrue(started.wait(3))
            self.assertEqual(self.client.post(url+'/cancel').json()['state'],'cancelled')
            self.assertTrue(finished.is_set(), '取消返回前应释放后台读取资源')
            receive.assert_not_called()
        self.upload({'new.md':b'new','notes/zzz.md':b'new'},pid=self.path.split('/')[-1],version=1)
        delta=self.client.get(self.path).json()['delta']
        self.assertEqual(delta['新增材料'],['new.md'])
        self.assertEqual(delta['内容变化'],['notes/zzz.md'])
