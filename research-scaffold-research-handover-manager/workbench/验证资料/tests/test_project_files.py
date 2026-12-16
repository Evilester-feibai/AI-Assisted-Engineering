import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from fastapi.testclient import TestClient
from openpyxl import Workbook
import records
from app import app
from project_files import describe

def zipped(items):
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w',zipfile.ZIP_DEFLATED) as z:
        for name,raw in items.items(): z.writestr(name,raw)
    return data.getvalue()

class ProjectFileTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)
        for name,value in [('DATA',path),('DB',path/'work.db')]:
            item=patch.object(records,name,value)
            item.start()
            self.addCleanup(item.stop)
        self.client=TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)

    def wait_for_run(self,jid):
        for _ in range(250):
            job=self.client.get('/api/runs/'+jid).json()
            if job['state'] not in ('queued','running'):
                return job
            time.sleep(.02)
        self.fail('run did not finish')

    def upload(self,items,**extra):
        return self.client.post('/api/import',data={'name':'材料疲劳试验','paths':json.dumps(list(items)),**extra},
            files=[('files',(Path(path).name,raw)) for path,raw in items.items()])

    def test_optional_group_statistics_and_repeat_confirmation(self):
        pid=self.upload({'r.csv':b'g,x\nA,2\nA,4\nA,NA\nB,1\nC,junk\n'}).json()['id']
        base='/api/projects/'+pid
        aid=self.client.get(base).json()['files']['r.csv']
        selection={'artifact':aid,'sheet':'数据表','column':'x','group':'g','missing':'NA'}
        def launch():
            return self.client.post(base+'/runs',json={'selection':selection,'version':1})
        def facts():
            jid=launch().json()['id']
            return self.wait_for_run(jid)['body']['result']['diagnostics']['facts']
        self.assertNotIn('sample_statistics',facts())
        selection['statistics']='descriptive'
        groups=facts()['sample_statistics']['values']
        self.assertEqual(groups[0]['mean'],3)
        self.assertAlmostEqual(groups[0]['sd'],2**0.5)
        self.assertNotIn('u_a',groups[0])
        selection['statistics']='type_a'
        self.assertEqual(launch().status_code,422)
        selection['independent_repeats']=True
        groups=facts()['sample_statistics']['values']
        self.assertAlmostEqual(groups[0]['u_a'],1)
        self.assertIsNone(groups[1]['u_a'])
        self.assertEqual(groups[2]['n'],0)

    def test_directory_zip_and_reproducible_writeback(self):
        raw='样本,批次,载荷\nS1,A,10\nS1,A,20\nS2,B,NA\nS3,B,\nS4,B,err\n'.encode()
        items={'data/测量.csv':raw,'docs/README.md':b'Protocol','notes/README.md':b'Results','.env':b'SKIP','instrument.bin':b'raw'}
        res=self.upload({'study.zip':zipped(items)})
        self.assertEqual(res.status_code,200,res.text)
        imp=res.json()
        self.assertEqual((imp['changed'],imp['skipped'],imp['archived']),(4,1,1))
        base='/api/projects/'+imp['id']
        p=self.client.get(base).json()
        aid=p['files']['data/测量.csv']
        self.assertEqual(self.client.get('/api/evidence/'+aid+'/original').content,raw)
        self.assertNotIn('co',p['catalog']['data/测量.csv']['sheets']['数据表']['columns'])
        config={'version':1,'selection':{'artifact':aid,'sheet':'数据表','column':'载荷','key':'样本','group':'批次','missing':'NA','numeric':True}}
        jid=self.client.post(base+'/runs',json=config).json()['id']
        r=self.wait_for_run(jid)['body']['result']
        self.assertEqual(r['verdict'],'affected')
        self.assertEqual([x['row'] for x in r['examples']],[3,4,5,6])
        self.assertEqual(r['grouped'][0],{'group':'A','records':2,'valid':2,'mean':15})
        self.assertEqual(self.client.post('/api/runs/'+jid+'/publish',json={'version':1}).json()['version'],2)
        self.assertIn('载荷',self.client.get(base+'/export?v=2').text)
        self.assertEqual(self.upload({'data/测量.csv':raw},pid=imp['id'],version=2).json()['version'],2)
        self.assertEqual(self.upload({'data/测量.csv':raw+b'S5,C,3\n'},pid=imp['id'],version=2).json()['version'],3)
        self.assertTrue(self.client.get(base).json()['findings'][0]['stale'])
        self.assertEqual(self.client.get(base+'?v=1').json()['files']['data/测量.csv'],aid)
        self.assertEqual(self.upload({'x.txt':b'x'},pid=imp['id'],version=2).status_code,409)

    def test_file_organization_uses_selected_snapshot(self):
        data=b'id,mass\nS1,2\n'
        items={'raw/results.csv':data,'backup/results.csv':data,'new/results.csv':b'id,mass\nS2,3\n',
               'README.md':b'Measurement protocol','notes/final.txt':b'Record','scan.bin':b'opaque'}
        imp=self.upload(items).json()
        base='/api/projects/'+imp['id']
        p=self.client.get(base).json()
        review=p['file_review']
        self.assertEqual(review['version'],1)
        self.assertIn('6 份',review['summary'])
        self.assertEqual([g['title'] for g in review['groups']],['内容完全相同','同名文件内容不同','名称含版本或副本标记','部分材料仅归档'])
        self.assertEqual(len(review['groups'][0]['files']),2)
        self.assertEqual(len(review['groups'][1]['files']),3)
        self.assertEqual(len(review['aligned_tables'][0]['files']),3)
        self.assertEqual(review['reading_order'][0]['path'],'README.md')
        report=self.client.get(base+'/export?v=1').text
        standalone=self.client.get(base+'/file-review?v=1')
        self.assertEqual(standalone.status_code,200)
        self.assertIn(standalone.text,report)
        self.assertIn('## 文件整理分析',report)
        self.assertIn('raw/results.csv',report)
        changed={**items,'backup/results.csv':b'id,mass\nS3,4\n'}
        update=self.upload(changed,pid=imp['id'],version=1)
        self.assertEqual(update.json()['version'],2)
        titles=[g['title'] for g in self.client.get(base).json()['file_review']['groups']]
        self.assertNotIn('内容完全相同',titles)
        self.assertEqual(self.client.get(base+'?v=1').json()['file_review'],review)

    def test_documents_only_and_manual_handoff(self):
        res=self.upload({'protocol.md':'试样编号由两名记录员复核。'.encode()}).json()
        base='/api/projects/'+res['id']
        p=self.client.get(base).json()
        jid=self.client.post(base+'/runs',json={'version':1}).json()['id']
        job=self.wait_for_run(jid)
        self.assertEqual(job['state'],'waiting_input')
        self.assertIn('记录员',job['body']['result']['diagnostics']['facts']['material_1']['statement'])
        saved=self.client.post(base+'/handoff/edit',json={'version':1,'title':'研究目标','text':'核实样本编号','ref':p['files']['protocol.md']})
        self.assertEqual(saved.json()['version'],2)
        self.assertIn('核实样本编号',self.client.get(base+'/export?v=2').text)

    def test_workbook_and_text_encodings(self):
        book=Workbook()
        for sh in [book.active,book.create_sheet('第二批')]:
            sh.append(['样本','质量']);sh.append(['S2',0])
        buf=io.BytesIO();book.save(buf)
        meta,text=describe('结果.xlsx',buf.getvalue())
        self.assertEqual(meta['sheets']['第二批']['preview'],[['S2','0']])
        meta,_=describe('测试.tsv','样本\t批次\nS1\t甲'.encode('gb18030'))
        self.assertEqual(meta['sheets']['数据表']['preview'],[['S1','甲']])
        for name,data in [('x.json',b'{"obs":[{"kg":2}]}'),('x.jsonl',b'{"kg":2}\n')]:
            self.assertEqual(describe(name,data)[0]['kind'],'数据表')
        self.assertEqual(describe('x.docx',b'broken')[0]['kind'],'原件')

    def test_documents_images_and_material_export(self):
        from docx import Document
        import fitz
        document=Document()
        document.add_paragraph('sample method')
        buf=io.BytesIO();document.save(buf)
        pdf=fitz.open();page=pdf.new_page();page.insert_text((72,72),'sample results')
        text_pdf=pdf.tobytes();pdf.close()
        slide='''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>slide text</a:t></p:sld>'''
        ods='''<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
         xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
         <table:table table:name="Science"><table:table-row><table:table-cell><text:p>mass</text:p></table:table-cell></table:table-row>
         <table:table-row><table:table-cell><text:p>3.5</text:p></table:table-cell></table:table-row></table:table></office:document-content>'''
        import base64
        png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9kAAAAASUVORK5CYII=')
        items={'protocol.docx':buf.getvalue(),'results.pdf':text_pdf,'slide.pptx':zipped({'ppt/slides/slide1.xml':slide}),
               'table.ods':zipped({'content.xml':ods}),'note.ipynb':b'{"cells":[{"cell_type":"markdown","source":["record"]}]}','plot.png':png}
        imp=self.upload(items).json();base='/api/projects/'+imp['id']
        p=self.client.get(base).json()
        for name,term in [('protocol.docx','sample method'),('results.pdf','sample results'),('slide.pptx','slide text'),('note.ipynb','record')]:
            self.assertIn(term,self.client.get('/api/evidence/'+p['files'][name]).json()['text'])
        self.assertEqual(p['catalog']['table.ods']['sheets']['Science']['preview'],[['3.5']])
        image=self.client.get('/api/evidence/'+p['files']['plot.png']+'/image')
        self.assertEqual(image.content,png)
        self.assertEqual(image.headers['content-type'],'image/png')
        raw_zip=self.client.get(base+'/materials.zip?v=1').content
        clone=self.upload({'copy.zip':raw_zip}).json()
        self.assertEqual(self.client.get('/api/projects/'+clone['id']).json()['files'],p['files'])

    def test_generic_dual_review(self):
        project=self.upload({'protocol.md':b'Trial material'}).json()
        calls=[]
        async def response(slot,keys,instruction,payload):
            calls.append((slot,payload))
            if payload['stage']=='prepare': return {'brief':'清点材料并核对实验约定。'}
            self.assertNotIn('缺测编码是否进入原聚合',instruction)
            self.assertEqual(payload['kind'],'general')
            if payload['round']>1:
                self.assertEqual(len(payload['previous_rounds'][-1]['opinions']),2)
            return {'verdict':'unknown','claim':'材料包含试验说明。','fact_ids':['inventory'],
                'next':'提供结果表。','uncertainty':'缺少实验数据。','peer_response':'同意补充原始数据。','revision':'维持判断。'}
        with patch('discussion.ask',response):
            job=self.client.post('/api/projects/'+project['id']+'/runs',json={'version':1,'mode':'dual',
                'key_a':'fixture-a','key_b':'fixture-b','rounds':3})
            jid=job.json()['id']
            for _ in range(200):
                j=self.wait_for_run(jid)
                if j['state'] not in ('running','queued'): break
                time.sleep(.01)
        self.assertEqual(len(calls),7)
        self.assertEqual(j['body']['citation_comparison']['shared'],['inventory'])
        self.assertEqual(j['body']['rounds'][2]['opinions'][1]['verdict_changed'],False)

    def test_failed_batch_does_not_create_project(self):
        count=len(self.client.get('/api/bootstrap').json()['projects'])
        self.assertEqual(self.upload({'study.zip':zipped({'../x.txt':b'x'})}).status_code,422)
        self.assertEqual(len(self.client.get('/api/bootstrap').json()['projects']),count)
