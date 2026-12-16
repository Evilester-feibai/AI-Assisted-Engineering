"""Capacity, atomic streaming import, and project-authored context regressions."""
import io
import json
import unittest
import zipfile
from unittest.mock import patch

import test_project_files
from material_context import excerpt, ordered_paths
from project_files import FILE_LIMIT, BATCH_LIMIT, FILE_COUNT


class LargeProjectTests(unittest.TestCase):
    setUp=test_project_files.ProjectFileTests.setUp
    upload=test_project_files.ProjectFileTests.upload

    def test_new_capacity_constants(self):
        self.assertEqual((FILE_LIMIT,BATCH_LIMIT,FILE_COUNT),(60*1024**2,640*1024**2,2500))

    def test_multipart_supports_2500_files(self):
        files={f'notes/{i}.md':b'project progress' for i in range(2500)}
        response=self.upload(files)
        self.assertEqual(response.status_code,200,response.text)
        project=self.client.get('/api/projects/'+response.json()['id']).json()
        self.assertEqual(len(project['artifacts']),2500)

    def test_streamed_batch_accepts_640_mib(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as bundle:
            block=b'\x00'*(60*1024**2)
            for i in range(10):
                bundle.writestr(f'raw/{i}.bin',block)
            bundle.writestr('raw/last.bin',block[:40*1024**2])
        response=self.upload({'materials.zip':archive.getvalue()})
        self.assertEqual(response.status_code,200,response.text)
        project=self.client.get('/api/projects/'+response.json()['id']).json()
        self.assertEqual(sum(meta['bytes'] for meta in project['catalog'].values()),640*1024**2)
        self.assertEqual(max(meta['bytes'] for meta in project['catalog'].values()),FILE_LIMIT)

    def test_zip_oversize_original_rolls_back(self):
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr('first.md',b'valid content')
            bundle.writestr('oversize.bin',b'\x00'*(FILE_LIMIT+1))
        before=self.client.get('/api/bootstrap').json()['projects']
        response=self.upload({'bad.zip':archive.getvalue()})
        self.assertEqual(response.status_code,422)
        self.assertEqual(self.client.get('/api/bootstrap').json()['projects'],before)

    def test_project_priority_override_and_context_visibility(self):
        files={f'000/参考文献/paper{i}.md':b'reference paper' for i in range(20)}
        files['zzz/项目进展.md']='当前进展与待办。'.encode()
        files['zzz/实验记录.md']='实验读数待核对。'.encode()
        result=self.upload(files).json()
        pid=result['id']
        snapshot=self.client.get('/api/projects/'+pid).json()
        paths=ordered_paths(snapshot)
        self.assertTrue(paths[0].startswith('zzz/'))
        first=self.client.post('/api/projects/'+pid+'/first-analysis',json={'version':1,'mode':'mock'}).json()
        self.assertEqual(first['context_total'],22)
        self.assertEqual(len(first['materials']),16)
        self.assertTrue(all(m['purpose']=='project' for m in first['materials'][:2]))
        changed=self.client.post('/api/projects/'+pid+'/material-purpose',json={
            'version':1,'path':'000/参考文献/paper0.md','purpose':'project'})
        self.assertEqual(changed.status_code,200,changed.text)
        newest=self.client.get('/api/projects/'+pid).json()
        self.assertEqual(newest['version'],2)
        self.assertEqual(newest['material_purposes']['000/参考文献/paper0.md'],'project')
        previous=self.client.get('/api/projects/'+pid+'?v=1').json()
        self.assertEqual(previous['material_purposes']['000/参考文献/paper0.md'],'reference')

    def test_question_excerpt_includes_relevant_middle(self):
        text='开头说明。'+'无关内容。'*2500+'关键试验结论为需要复测。'+'末尾内容。'*500
        picked=excerpt(text,'请核对关键试验结论')
        self.assertIn('关键试验结论',picked)
        self.assertLessEqual(len(picked),1600)


class TenMinuteWaitTests(unittest.IsolatedAsyncioTestCase):
    async def test_generation_and_connection_allow_ten_minutes(self):
        import asyncio
        import httpx
        from first_brief import receive_brief, PROMPTS, ITEMS
        from model_api import completion, test_connection, TASK_SECONDS
        raw=json.dumps({'sections':dict.fromkeys(PROMPTS,'指令'),
                        'research_brief':{k:{'text':'简报','ref':''} for k in ITEMS}})
        response=httpx.Response(200,json={'choices':[{'message':{'content':raw},'finish_reason':'stop'}]})
        keys={'A':{'model':'fixture','base':'https://example.test/v1','key':'fixture'}}
        wait=asyncio.wait_for
        with patch.object(httpx.AsyncClient,'post',return_value=response),patch('model_api.asyncio.wait_for',wraps=wait) as waiter:
            await completion('A',keys,[],'review')
            await test_connection('A',keys['A'])
            await receive_brief(keys,'JSON',{})
        self.assertEqual(TASK_SECONDS,600)
        self.assertEqual(waiter.call_count,3)
        for call in waiter.call_args_list:
            self.assertGreater(call.args[1],590)
            self.assertLessEqual(call.args[1],600)
