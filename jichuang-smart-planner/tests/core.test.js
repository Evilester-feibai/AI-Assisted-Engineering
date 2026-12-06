import assert from 'node:assert/strict';
import * as C from '../src/core';
import {normalizeBase,credentialForEndpoint} from '../src/security';
import {surveyHTML} from '../src/vendor/studio';
import * as bridge from '../src/bridge';
import fs from 'node:fs';
import vm from 'node:vm';
let n=0;function check(label,fn){fn();console.log('PASS '+label);n++;}
function fill(s,k){C.apply(s,k,C.draft(s,k),'离线规则模板');}
const s=C.newState();
check('未确认不能生成产品',()=>assert.throws(()=>fill(s,'product')));
check('无规划不能锁定',()=>assert.throws(()=>C.lock(s)));
check('高风险需主动确认',()=>{const a=C.newState({...C.sample,industry:'医疗健康'});assert.throws(()=>fill(a,'plan'));C.current(a).ack=true;fill(a,'plan');assert.equal(C.current(a).plans.length,1);});
check('首次生成与三次修订',()=>{for(let i=0;i<4;i++)fill(s,'plan');assert.equal(C.current(s).revisions,3);assert.throws(()=>fill(s,'plan'));});
check('预算不得超出项目输入',()=>{const a=C.newState();assert.throws(()=>C.apply(a,'plan',{...C.draft(a,'plan'),budget:201},'API'));});
check('锁定后不能改规划',()=>{C.lock(s);assert.throws(()=>fill(s,'plan'));});
check('生成产品和有截止日期的任务',()=>{fill(s,'product');assert.equal(C.current(s).tasks.length,3);assert.match(C.current(s).tasks[0].due,/^\d{4}-\d{2}-\d{2}$/);assert.throws(()=>fill(s,'product'));});
check('拒绝无数据复盘、负数与漏斗倒置',()=>{assert.throws(()=>fill(s,'review'));assert.throws(()=>C.addMetric(s,{reach:1,inquiries:3,paid:1,revenue:0,cost:0,feedback:''}));assert.throws(()=>C.addMetric(s,{reach:-1,inquiries:0,paid:0,revenue:0,cost:0,feedback:''}));});
check('问卷及海报生成遵守结构',()=>{fill(s,'survey');fill(s,'poster');assert.equal(C.current(s).survey.data.questions.length,6);});
let response;check('答卷验证与防重复',()=>{const survey=C.current(s).survey;response={kind:'jichuang-response',asset_id:survey.id,survey_updated_at:survey.updated,response_id:'test-response',submitted_at:new Date().toISOString(),answers:{q1:'偶尔',q2:['免费资料'],q3:'3',q4:'准备展示时内容不清楚',q5:['真实样例'],q6:'希望先看样例'}};assert.throws(()=>C.importAnswer(s,{...response,asset_id:'old'}));assert.throws(()=>C.importAnswer(s,{...response,answers:{...response.answers,q1:'虚构选项'}}));C.importAnswer(s,response);assert.throws(()=>C.importAnswer(s,response));assert.throws(()=>fill(s,'survey'));});
check('2名付费不误判为3名门槛',()=>{C.addMetric(s,{reach:80,inquiries:8,paid:2,revenue:78,cost:10,feedback:'不清楚服务收益'});fill(s,'review');assert.match(C.current(s).review.summary,/尚不足以支持/);});
check('备份恢复保留复盘和答卷',()=>{const restored=C.readBackup(JSON.stringify(s));assert.deepEqual(restored.cycles,s.cycles);assert.equal(restored.pending,null);});
check('新周期不复用旧产品，历史保留',()=>{const old=structuredClone(C.current(s));C.nextCycle(s);assert.equal(s.cycles.length,2);assert.deepEqual(s.cycles[0],old);assert.equal(C.current(s).revisions,0);assert.throws(()=>fill(s,'review'));assert.throws(()=>C.addMetric(s,{reach:1,inquiries:0,paid:0,revenue:0,cost:0,feedback:''}));});
check('网页任务ID与格式校验',()=>{const r=C.request(s,'plan');const output={request_id:r.id,kind:'plan',data:C.draft(s,'plan')};assert.throws(()=>C.parseOutput(JSON.stringify({...output,request_id:'other'}),r.id,'plan'));assert.throws(()=>C.parseOutput('nonsense',r.id,'plan'));const fenced='说明\n```json\n'+JSON.stringify(output)+'\n```';C.applyRequest(s,r,fenced,'网页');assert.equal(C.current(s).plans.length,1);assert.throws(()=>C.applyRequest(s,r,fenced,'网页'));});
check('AI输出拒绝多余结构错误',()=>{assert.throws(()=>C.surveySchema.parse({title:'x',description:'x',purpose:'x',questions:[{id:'q',type:'single',title:'x',required:true,options:['一样','一样']}]}));assert.throws(()=>C.posterSchema.parse({...C.draft({...s,cycles:[s.cycles[0]]},'poster'),title:'长'.repeat(41)}));});
check('问卷导出不注入脚本',()=>{const q=structuredClone(s.cycles[0].survey.data);q.title='</script><script>alert(1)</script>';const html=surveyHTML(q,'asset','date');assert.equal((html.match(/<script>/g)||[]).length,1);assert.equal((html.match(/<\/script>/g)||[]).length,1);assert.ok(html.includes('\\u003c/script>'));assert.ok(!html.includes('Bearer'));});
check('零分母复盘不捏造百分比',()=>{const a=C.newState();fill(a,'plan');C.lock(a);fill(a,'product');C.addMetric(a,{reach:0,inquiries:0,paid:0,revenue:0,cost:0,feedback:''});fill(a,'review');assert.ok(C.current(a).review.evidence.some(v=>v.includes('暂无分母')));});
check('备份拒绝损坏状态',()=>{const a=C.newState();C.current(a).locked=true;assert.throws(()=>C.readBackup(JSON.stringify(a)));assert.throws(()=>C.readBackup('x'.repeat(5000001)));});
check('产物离线完整且JS有效',()=>{const html=fs.readFileSync('即创-离线工作台.html','utf8');assert.ok(!/<script[^>]+src=/.test(html));assert.ok(!/<link[^>]+stylesheet/.test(html));const script=html.match(/<script>([\s\S]*)<\/script>/)[1];new vm.Script(script);new vm.Script(fs.readFileSync('extension/app.js','utf8'));assert.ok(html.length>100000);});
check('扩展权限与CSP',()=>{const m=JSON.parse(fs.readFileSync('extension/manifest.json','utf8'));assert.equal(m.manifest_version,3);assert.deepEqual(m.host_permissions,['https://chat.deepseek.com/*']);assert.ok(!m.permissions.includes('cookies'));assert.ok(!m.permissions.includes('debugger'));assert.ok(!m.content_security_policy.extension_pages.includes('unsafe-eval'));const html=fs.readFileSync('extension/index.html','utf8');assert.ok(!html.includes('<script>'));});
check('密钥不得跨 API 域名或端口沿用',()=>{const key='example-session-credential';assert.equal(credentialForEndpoint(key,'https://api.example.com','https://api.example.com/v1'),key);assert.throws(()=>credentialForEndpoint(key,'https://api.example.com','https://other.example.com/v1'));assert.throws(()=>credentialForEndpoint(key,'http://localhost:8000','http://localhost:9000'));assert.throws(()=>credentialForEndpoint('','','https://api.example.com'));});
check('接口地址拒绝凭据、查询参数和远程HTTP',()=>{for(const url of ['https://user:password@example.com','https://example.com?token=example','https://example.com#secret','http://example.com'])assert.throws(()=>normalizeBase(url));assert.equal(normalizeBase('http://127.0.0.1:8000/v1'),'http://127.0.0.1:8000/v1/chat/completions');});
check('备份导入丢弃设置中的额外密钥字段',()=>{const restored=C.readBackup(JSON.stringify({...C.newState(),settings:{base:'https://other.example.com',model:'example-model',apiKey:'example-session-credential'}}));assert.deepEqual(restored.settings,{base:'https://other.example.com',model:'example-model'});});
// Functional adapter tests with mocked Chrome API; not a live DeepSeek/browser integration test.
globalThis.location={protocol:'chrome-extension:'};let focused=false,executeCalls=0;
globalThis.chrome={tabs:{get:async()=>({id:7,url:'https://chat.deepseek.com/a/chat'}),query:async()=>[{id:7,url:'https://chat.deepseek.com/a/chat'}],update:async()=>{focused=true;}},scripting:{executeScript:async spec=>{executeCalls++;assert.equal(spec.target.tabId,7);assert.ok(Array.isArray(spec.args));return [{result:executeCalls===1?{ok:true}:{text:'{"request_id":"x"}'}}];}},permissions:{contains:async()=>false,request:async()=>true}};
assert.equal(await bridge.fillDeepSeek('test prompt',7),7);assert.ok(focused);assert.equal(await bridge.readDeepSeek({id:'x'},7),'{"request_id":"x"}');await bridge.requestApiPermission('https://example.com');console.log('PASS 扩展填入/读取/域名授权消息路径（模拟）');n++;
console.log(`\n${n} checks passed. Live browser, real API and DeepSeek DOM still require user-environment verification.`);
