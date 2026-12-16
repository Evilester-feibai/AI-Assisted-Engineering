import {coverage,summary,monitor,changes,cleanExport} from './review.js';
import {chooseMaterials} from './preflight.js';
import {briefPanel,pollBrief} from './job-client.js';
import {chart} from './chart.js';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const views={overview:['◫','项目总览'],handoff:['☷','科研交接'],lab:['⌁','核查与复验'],files:['▤','证据材料'],history:['◷','版本记录']};
const labels={queued:'排队中',running:'运行中',succeeded:'已完成',waiting_input:'等待补证',failed:'失败',partial:'复核未完成',cancelled:'已取消',local:'本地复算',mock:'本地模拟双审',single:'单模型复核',dual:'双模型交叉验证',affected:'处理影响结果',clear:'当前检查未见影响',unknown:'证据不足'};
const roles={data:'观测数据',config:'原流程配置',notes:'交接纪要',dictionary:'字段说明',source:'来源记录',tool:'复算工具'};
const state={pid:null,view:'overview',project:null,bootstrap:null,version:null,job:null,preview:null,session:{A:'',B:''},endpoints:{A:{},B:{}},useAI:false,mock:false,toolBudget:3,dual:false,rounds:2,refinePrompt:true,question:'CO 日变化是否受缺测编码影响？',token:0,timer:null,busy:false};
async function api(path,options={}){
 const controller=new AbortController();
 const timer=setTimeout(()=>controller.abort(),600000);
 try{
  const r=await fetch('/api'+path,{...options,cache:'no-store',signal:controller.signal});
  if(!r.ok){let msg='请求失败 '+r.status;try{const e=await r.json();if(typeof e.detail==='string')msg=e.detail}catch{}throw Error(msg)}
  return await r.json()
 }catch(error){
  if(error.name==='AbortError')throw Error('等待已达十分钟，请核对运行状态后重试');
  throw error
 }finally{clearTimeout(timer)}
}
function uploadProject(data,indicator){
 return new Promise((resolve,reject)=>{
  const request=new XMLHttpRequest();request.open('POST','/api/import');request.timeout=600000;
  request.upload.onprogress=event=>{
   if(event.lengthComputable){const percent=Math.round(100*event.loaded/event.total);indicator.textContent=percent<100?'正在上传 '+percent+'%':'上传完成，正在逐份解析并保存原件，最多等待十分钟…'}
  };
  request.onload=()=>{
   let result;try{result=JSON.parse(request.responseText)}catch{reject(Error('导入服务未返回可读取的结果'));return}
   if(request.status>=200&&request.status<300)resolve(result);else reject(Error(result.detail||'导入失败 '+request.status))
  };
  request.onerror=()=>reject(Error('导入连接中断，请核对项目库中的导入状态'));
  request.ontimeout=()=>reject(Error('等待已达十分钟，请到项目库核对导入是否完成'));
  request.send(data)
 })
}
function readableReply(value){return esc(value||'').replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>')}
function contextCoverage(materials,total){
 if(!materials?.length)return '';
 const names={project:'自主项目文档',reference:'参考文献',other:'其他材料'};
 const own=materials.filter(m=>m.purpose==='project').length;
 return `<details class="contextCoverage"><summary>本次取材 ${materials.length} / ${total||materials.length} 份 · 自主文档 ${own} 份</summary><p class="note">优先选择自主文档，结合问题提取局部段落。材料用途可在“证据材料”中调整。</p><ul>${materials.map(m=>`<li>${esc(m.name)} <small>${names[m.purpose]||'材料'}</small></li>`).join('')}</ul></details>`
}
function fitBriefFields(){document.querySelectorAll('#dialog textarea').forEach(el=>{el.style.height='auto';el.style.height=Math.min(320,Math.max(110,el.scrollHeight+2))+'px'})}

function post(path,data){return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})}
function notice(msg){$('toast').textContent=msg;$('toast').hidden=false;clearTimeout(notice.timer);notice.timer=setTimeout(()=>$('toast').hidden=true,5200)}
function btn(label,action,style='',attrs=''){return `<button class="${style}" data-action="${action}" ${attrs}>${label}</button>`}
function tag(s,style=''){return `<span class="tag ${style}">${esc(s)}</span>`}
function ref(id,name){if(!id)return '';return btn(esc(name||'查看依据')+' ↗','ref','link',`data-id="${esc(id)}"`)}
function num(n){return Number.isFinite(n)?n.toLocaleString('zh-CN',{maximumFractionDigits:3}):'—'}
function isOld(){return state.project.version!==state.project.history[0].version}
function openDialog(title,body){$('dialogTitle').textContent=title;$('dialogBody').innerHTML=body;if(!$('dialog').open)$('dialog').showModal()}
function modelWait(label){
 const phase=Math.round(performance.now()%2400);
 return `<span class="modelWait" role="status"><span class="orbitTrack" aria-hidden="true"><i style="animation-delay:-${phase}ms"></i></span><span>${esc(label)}</span></span>`
}
function jobStatus(job){return monitor(job)}
async function authorize(q,kind){
 if(!state.project.catalog||q.mode==='mock')return q;
 q.allowed=await chooseMaterials({state,post,esc,openDialog,btn},q,kind);
 return q
}
function queryBody(){return {agent_tools:state.useAI,tool_budget:state.toolBudget,selection:state.project.catalog?state.selection||{}:{},rounds:state.rounds,refine_prompt:state.refinePrompt,endpoint_a:state.endpoints.A,endpoint_b:state.endpoints.B,version:state.project.version,mode:state.mock?'mock':state.useAI?(state.dual?'dual':'single'):'local',question:state.question,key_a:state.useAI&&!state.mock?state.session.A:'',key_b:state.useAI&&state.dual&&!state.mock?state.session.B:''}}
async function refresh(keepJob=false){
 const token=++state.token;clearTimeout(state.timer);
 const pid=state.pid,v=state.version;
 const p=await api(`/projects/${pid}${v?'?v='+v:''}`);
 const chosen=keepJob&&state.job&&state.job.project===pid?state.job.id:p.jobs[0]?.id;
 const j=chosen?await api('/runs/'+chosen):null;
 if(token!==state.token)return;
 state.project=p;state.job=j;
 state.preview=p.preview;
 render();schedule()
}
function schedule(retries=0){
 clearTimeout(state.timer);
 if(!['queued','running'].includes(state.job?.state))return;
 const jid=state.job.id,pid=state.pid;
 state.timer=setTimeout(async()=>{
  try{
   const j=await api('/runs/'+jid);
   if(state.pid!==pid||state.job?.id!==jid)return;
   const active=['queued','running'].includes(j.state);
   const old=state.job;
   if(active)state.job=j;
   const pane=$('reviewOutput');
   if(state.view==='lab'&&pane&&active&&JSON.stringify(old)!==JSON.stringify(j)){
     const opened=new Set([...pane.querySelectorAll('details[open]')].map(d=>d.querySelector('summary')?.textContent));
     const y=window.scrollY;
     pane.innerHTML=result(j);
     pane.querySelectorAll('details').forEach(d=>{if(opened.has(d.querySelector('summary')?.textContent))d.open=true});
     window.scrollTo(0,y)
   }
   if(active)schedule();
   else{
    const project=await api('/projects/'+pid);
    if(state.pid!==pid||state.job?.id!==jid)return;
    state.job=j;state.project=project;
    if(state.view==='lab'&&pane&&pane.isConnected){
     pane.innerHTML=result(j);
     const button=document.querySelector('#main [data-action="run"]');
     if(button){button.disabled=false;button.textContent=state.useAI?'审阅首轮简报 →':'开始复验 →'}
    }else render(true)
   }
  }catch(e){
   if(state.pid===pid&&state.job?.id===jid){
    if(!retries)notice('状态查询中断，将自动重连。无需重复提交。');
    schedule(retries+1)
   }
  }
 },Math.min(900*2**retries,9000))
}
function heading(title,sub,extra=''){return `<div class="pagehead"><div><h1>${title}</h1><p class="sub">${sub}</p></div>${extra}</div>`}
function historySelect(){const p=state.project;return `<select aria-label="选择项目快照" id="versionPick">${p.history.map(h=>`<option value="${h.version}" ${p.version===h.version?'selected':''}>交接快照 v${h.version}</option>`).join('')}</select>`}
function observations(){
 const p=state.project,material=p.artifacts.find(a=>a.role==='data'),j=state.job;
 const corrected=j?.version===p.version&&j.body?.result?.corrected;
 const series=[{name:'原流程',data:state.preview}];if(corrected)series.push({name:'修正分支',data:corrected.curve});
 return `<article class="card"><div class="cardhead"><div><span class="smallcaps">CO(GT) / 24 h</span><h2>CO 浓度日变化</h2></div>${ref(material.id,'观测表')}</div>${chart(series)}<p class="note">按观测时间的小时分组 · ${p.files.dictionary?'mg/m³':'单位待核对'}</p></article>`
}
function overview(){
 if(state.project.catalog)return genericOverview();
 const p=state.project,pr=state.bootstrap.projects.find(x=>x.id===state.pid);
 return `<section class="hero"><div class="tags">${tag('空气质量研究')} ${tag('交接快照 v'+p.version,'neutral')}</div><h1>${esc(pr.name)}</h1><p>${esc(p.handoff['研究目标'].text)}</p><div class="actions">${btn('查看交接说明 →','goto-handoff','primary')}${btn('进入异常复验','goto-lab')}</div></section><div class="metrics">${[['项目材料',p.artifacts.length],['复验运行',p.jobs.length],['交接版本',p.history.length]].map(([t,n])=>`<div class="metric"><span>${t}</span><b>${n}</b></div>`).join('')}</div><div class="grid">${observations()}<article class="card"><div class="cardhead"><h2>当前交接事项</h2>${tag('待跟进','warm')}</div><h3>未解决问题</h3><p>${esc(p.handoff['未解决问题'].text)}</p><div class="row"><div><h3>下一步</h3><p>${esc(p.findings.at(-1)?.task||p.handoff['下一步'].text)}</p></div></div>${ref(p.handoff['未解决问题'].ref,'打开交接依据')}</article></div>`
}
function handoff(){const p=state.project;return heading('科研交接','核对研究背景、已有产物与下一步任务。',historySelect())+`<article class="card">${Object.entries(p.handoff).map(([title,f])=>`<div class="row"><div><h3>${esc(title)}</h3><p>${esc(f.text)}</p></div>${ref(f.ref)}${btn('编辑','editNote','link',`data-title="${esc(title)}" ${isOld()?'disabled':''}`)}</div>`).join('')}</article><article class="card"><h2>复验发现与后续任务</h2>${p.findings.length?p.findings.map(f=>`<div class="row"><div>${f.stale?tag('依赖已更新 · 需复查','warm'):tag('已回写')}<p>${esc(f.text)}</p><p class="note">后续任务 · ${esc(f.task)}</p></div>${btn('运行记录','job','link',`data-id="${f.run}"`)}</div>`).join(''):'<p class="empty">完成复验后，可将发现和后续任务写入交接记录。</p>'}</article><div class="actions">${btn('用主模型更新交接','generate','',isOld()?'disabled':'')}${btn('导出本版报告','export')}</div><report-prompts word></report-prompts>`}
function files(){const p=state.project;if(p.catalog)return heading('证据材料','按原始路径查看材料、解析状态与内容摘要。','<div class="actions">'+btn('导出材料 ZIP','materialZip')+btn('添加材料','append','primary',isOld()?'disabled':'')+'</div>')+fileReview()+'<article class="card">'+materialBrowser()+'</article>';return heading('证据材料','材料保留原始版本与内容哈希，点击文件可查看摘录。',btn('＋ 导入材料','upload','primary',isOld()?'disabled':''))+`<article class="card">${p.artifacts.map(a=>`<div class="row fileRow"><div><span class="fileIcon">${esc(roles[a.role]||'补充材料')}</span><h3>${ref(a.id,a.name)}</h3></div><small class="code">${esc(a.sha.slice(0,12))}</small></div>`).join('')}</article>`}
function history(){const p=state.project;return heading('版本记录','每次写回生成一份新快照，可回看当时的材料和判断。',historySelect())+changes(p.delta)+`<article class="card"><h2>项目快照</h2>${p.history.map(x=>`<div class="row"><span><strong>v${x.version}</strong>　${esc(x.change)}</span>${btn('查看快照','version','link',`data-id="${x.version}"`)}</div>`).join('')}</article><article class="card"><h2>复验运行</h2>${p.jobs.map(j=>`<div class="row"><span>${tag(labels[j.state])}　${esc(labels[j.mode])} · v${j.version} <small>${esc(j.created)}</small></span>${btn(esc(j.id),'job','link',`data-id="${j.id}"`)}</div>`).join('')||'<p class="empty">暂无运行记录。</p>'}</article>`}
function matchedEvidence(job){
 const r=job.body.result, dict=job.body.inputs?.dictionary, data=job.body.inputs?.data;
 if(!r?.examples?.length)return '';
 return `<details class="matchedEvidence"><summary>缺测编码匹配记录 · ${r.examples.length} 条${r.corrected?.hits>r.examples.length?'（节选）':''}</summary>
 <div class="evidenceBody"><p class="sourceStrip">交接快照 v${job.version}　·　运行 ${esc(job.id)}</p>
 <p>字段说明定义 CO 缺测编码为 <strong>${num(r.code)}</strong>。${dict?ref(dict.artifact,'字段说明'):''}　${data?ref(data.artifact,'观测表'):''}</p>
 <table><thead><tr><th>CSV 行号</th><th>观测时间</th><th>CO 原值</th></tr></thead><tbody>${r.examples.map(x=>`<tr><td>${x.csv_row}</td><td>${esc(x.timestamp.replace('T',' '))}</td><td>${num(x.co)}</td></tr>`).join('')}</tbody></table></div></details>`
}
function scopeNote(r){
 if(r?.scope?.checked?.length && r.scope.outside_scope?.length)return '本次核查'+r.scope.checked.join('、')+'。未覆盖'+r.scope.outside_scope.join('、')+'。';
 const full=r?.diagnostics?.facts?.duplicate && r?.diagnostics?.facts?.gap;
 return full?'本次核查缺测编码、重复时标和整小时缺口。未覆盖单位、时区、漂移及传感器卡死。':'本次运行登记了缺测编码核查。其他异常类型未经本次核实。'
}
function result(j){if(!j)return '';if(state.project.catalog)return genericResult(j);
 const b=j.body,r=b.result,active=['queued','running'].includes(j.state);
 const records=b.rounds?[]:((b.reviews?.length?b.reviews:b.plans)||[]);
 return `<article class="card"><div class="cardhead"><div><span class="smallcaps">RUN / ${esc(j.id)} · v${j.version}</span><h2>复验记录</h2></div>${tag(labels[j.state],j.state==='succeeded'?'':'warm')}</div>${reportActions(j)}<p>${esc(b.question)}</p>${b.comparison?`<p class="warning">${esc(b.comparison)}</p>`:''}${active?`${jobStatus(j)}${btn('取消运行','cancel')}`:''}${b.error?`<p class="warning">${esc(b.error)}</p>`:''}${r?`<h3 class="sectionTitle">工具发现 · ${esc(labels[r.verdict])}</h3><p>${esc(r.finding)}</p><p class="scopeNote">${esc(scopeNote(r))}</p>${chart([r.original&&{name:'原流程',data:r.original.curve},r.corrected&&{name:'修正分支',data:r.corrected.curve}].filter(Boolean))}<div class="tableWrap"><table><thead><tr><th>处理分支</th><th>全时段均值 ${esc(r.unit||'')}</th><th>纳入 / 总行数</th><th>纳入比例</th></tr></thead><tbody>${[['原流程',r.original],['修正分支',r.corrected]].filter(x=>x[1]).map(([t,a])=>`<tr><td>${t}</td><td>${num(a.mean)}</td><td>${a.n} / ${a.total}</td><td>${num(100*a.n/a.total)}%</td></tr>`).join('')}</tbody></table></div>${Number.isFinite(r.corrected?.mean)&&Number.isFinite(r.original?.mean)?`<p class="note">均值差（修正 − 原流程） ${num(r.corrected.mean-r.original.mean)} ${esc(r.unit)} · 匹配缺测编码 ${r.corrected.hits} 行</p>`:''}${matchedEvidence(j)}<div class="actions">${r.refs.map((id,i)=>ref(id,['观测表','原配置','工具代码','字段定义'][i])).join('')}</div>`:''}${records.length?`<h3 class="sectionTitle">${esc(b.comparison||'模型复核')}</h3><div class="reviewGrid">${records.map(x=>`<div class="reviewBox"><div class="smallcaps">接口 ${esc(x.slot)} · ${esc(x.model)}</div><b>${esc(x.error||labels[x.verdict]||'检查计划')}</b><p>${esc(x.claim||x.reason)}</p>${x.next?`<small>${esc(x.next)}</small>`:''}<div>${(x.refs||[]).map((id,i)=>ref(id,'依据 '+(i+1))).join('　')}</div></div>`).join('')}</div>`:''}
 ${discussionRecord(b)}<div class="actions spaced">${r&&!active&&['partial','succeeded','waiting_input'].includes(j.state)?btn(j.published?'已写回 v'+j.published:'审阅并写回交接记录','publish','primary',j.published||isOld()||j.version!==state.project.version?'disabled':''):''}${j.state==='waiting_input'?btn('补充字段说明','upload'):''}</div></article>`}
const segmentNames={goal:'研究问题',evidence:'材料与依据',method:'核查与反证',delivery:'输出与交接'};
let studio=null;
const draftCache=new Map();
function pref(key,fallback){
 try{return JSON.parse(localStorage.getItem('scaffold:'+key))??fallback}catch{return fallback}
}
function storePref(key,value){
 try{localStorage.setItem('scaffold:'+key,JSON.stringify(value))}catch{}
}
function saveDraft(d){
 const value={sections:{...d.sections},source:d.source,scope:d.scope,instruction:d.instruction,previous:d.previous,changed:d.changed,analysis:d.analysis};
 draftCache.set(d.pid,value);
 storePref('draft:'+d.pid,value);
}
function templateSections(){
 const selection=state.selection||{};
 const table=state.project.catalog&&selection.artifact;
 const inventory=state.project.catalog&&!table;
 const stats=selection.statistics&&selection.statistics!=='off';
 let method='比较原流程与修正分支，核对字段约定、有效样本和小时覆盖率。';
 if(inventory)method='从清单中选择与问题相关的原件，回查原文，把有出处的陈述和待补材料分别列出。';
 if(table)method='回查标记记录，比较重复判定键，并说明哪些记录仍需人工确认。';
 if(stats)method+=' 引用基础统计表中的有效数、均值和样本标准差，列明分组、缺测处理和单位。';
 if(selection.statistics==='type_a')method+=' 引用已计算的均值 A 类标准不确定度，说明独立重复测量条件及有效数不足的组。';
 return {
  goal:'围绕“'+state.question+'”界定比较对象，列出需要验证的问题。',
  evidence:'从当前快照提取与'+(table?selection.column:'研究问题')+'相关的事实，记录原件引用、样本范围和缺失信息。',
  method,
  delivery:'逐项报告状态、事实原文、材料编号及待补证据。引用记录序号与数值前回查依据。'+(state.dual?'交换意见后说明回应了哪条证据以及是否改判。':'给出接手者可以执行的复查步骤。')
 };
}

function promptScope(){
 return JSON.stringify([state.pid,state.project.version,state.mock,state.mock?null:state.endpoints,state.question,state.project.catalog?state.selection:null,state.dual,state.dual?state.rounds:1]);
}
function getStudio(){
 const scope=promptScope();
 if(studio?.scope===scope)return studio;
 const saved=draftCache.get(state.pid)||pref('draft:'+state.pid,null);
 const valid=saved&&Object.keys(segmentNames).every(k=>typeof saved.sections?.[k]==='string');
 const manual=valid&&saved.source!=='本地模板';
 studio={pid:state.pid,scope,active:'goal',instruction:valid?saved.instruction:'',proposal:null,previous:valid?saved.previous:null,busy:false,
  source:manual?saved.source:'本地模板',sections:manual?{...saved.sections}:templateSections(),
  analysis:valid&&saved.scope===scope&&(!state.project.catalog||state.mock||saved.analysis?.allowed)?saved.analysis:null,changed:manual&&(saved.scope!==scope||saved.changed)};
 return studio;
}
function consolePanel(){
 const d=getStudio(), count=Object.values(d.sections).filter(x=>x.trim()).length;

 const rounds=state.dual?state.rounds:1;
 return `<section class="reviewConsole"><div class="consoleHead"><h2>复核提示词</h2><span>${esc(d.source)} · ${count}/4 段</span></div>
 <p class="note">${d.changed?'任务条件已变化，已保留编辑稿。请核对适用范围，或在编辑器中按当前任务重建。':`本轮最多取 16 份可读摘录，计划最多 ${rounds} 轮。首轮先由主模型读取摘录并起草简报。`}</p>
 ${btn('编辑与修正提示词','editBrief','',isOld()?'disabled':'')}</section>`;
}
function editor(){
 const d=getStudio(),key=d.active;
 const pending=d.proposal;
 const locked=d.busy?'disabled':'';
 openDialog('编辑与修正提示词',`<div class="controls"><div class="segmentTabs">${Object.entries(segmentNames).map(([k,t],i)=>btn((i+1)+'　'+t,'briefTab',k===key?'chosen':'',`data-id="${k}"`)).join('')}</div>
 <label>${esc(segmentNames[key])}<textarea id="segmentInput" rows="4" maxlength="1200" ${d.busy||pending?'readonly':''}>${esc(d.sections[key])}</textarea></label>
 ${pending?`<article class="proposal"><h3>${state.mock?'本地模拟稿':'主模型建议稿'}</h3>${Object.keys(segmentNames).map(k=>`<details ${k===key?'open':''}><summary>${segmentNames[k]} · ${pending[k]===d.sections[k]?'沿用':'有修改'}</summary><p>${esc(pending[k])}</p></details>`).join('')}</article><div class="actions">${btn('采用建议稿','applyBrief','primary')}${btn('保留当前稿','discardBrief')}</div>`:
 `<label>修正要求<input id="briefInstruction" maxlength="800" value="${esc(d.instruction)}" ${locked} placeholder="例如：加强反证，保留样本行号，结论限于当前批次"></label>
 <div class="actions">${['补充操作步骤','强调证据引用','精简交接措辞','新成员接手','导师审阅','可复现性检查'].map((t,i)=>btn(t,'briefModifier','mini',`data-id="${i}" ${locked}`)).join('')}</div>
 ${d.busy?modelWait(state.mock?'本地模拟拟稿中…':'接口 A 正在拟稿…'):`<p class="note">${state.mock?'本地模拟拟稿，无外部请求。':'生成或修正每次调用接口 A 一次，发送问题、选择范围及材料摘录。'}</p>`}
 <div class="actions">${btn('AI 生成四段稿','draftNew','',locked)}${btn('按意见修正','draftRevise','',locked)}${d.previous?btn('撤销上次采用','undoBrief','',locked):''}${btn('按当前任务重建','resetBrief','',locked)}${btn('完成编辑','finishBrief','primary',locked)}</div>`}
 </div>`);
}
async function studioAction(act,el){
 const d=getStudio();
 if(act==='editBrief')return editor();
 if(act==='briefTab'){d.active=el.dataset.id;return editor()}
 if(act==='briefModifier'){
  const options=['将核查方法写成可执行步骤，说明每步需要的输入和产出。','给出来源、定位方式及证据不足时的处理。','精简交接措辞，保留结论范围与下一步。',
   '按新成员第一天的工作顺序列出必读材料、已知决策和三项可执行任务，为每项任务写明验收标准。',
   '面向导师汇报研究目标、阶段成果、风险和最需要决策的一件事。对照日志区分已完成、计划和待核实。',
   '回查输入、提取脚本、关键参数、运行日志和输出。列出可以复算与仍缺材料的环节，不能把脚本存在当作执行成功。'];
  d.instruction=(d.instruction+' '+options[Number(el.dataset.id)]).trim().slice(0,800);return editor();
 }
 if(act==='resetBrief'){
  d.previous={sections:{...d.sections},source:d.source,changed:d.changed};d.sections=templateSections();
  d.source='本地模板';d.changed=false;saveDraft(d);render();return editor()
 }
 if(act==='applyBrief'){d.previous={sections:{...d.sections},source:d.source};d.sections=d.proposal;d.source=state.mock?'已采用本地模拟稿':'已采用 AI 建议';d.proposal=null;d.changed=false;saveDraft(d);render();return editor()}
 if(act==='discardBrief'){d.proposal=null;return editor()}
 if(act==='undoBrief'){Object.assign(d,d.previous);d.previous=null;saveDraft(d);render();return editor()}
 if(act==='finishBrief'){
  if(Object.values(d.sections).some(x=>!x.trim()))throw Error('请填写完整的四段提示词');
  d.changed=false;saveDraft(d);$('dialog').close();render();return;
 }
 if(d.busy)return;
 if(act==='draftRevise'&&!d.instruction.trim())throw Error('请填写修正要求，或选择一项修正操作');
 if(!state.mock&&!state.session.A&&!hasServerKey('A')){settings();notice('请先配置接口 A，再回到提示词控制台');return}
 d.busy=true;editor();
 try{
  const q=queryBody();
  const draft=await authorize({...q,mode:state.mock?'mock':'single',dual_review:state.dual,key_b:'',prompt_sections:act==='draftRevise'?d.sections:null,instruction:d.instruction},'draft');
  const answer=await post('/projects/'+state.pid+'/prompt-draft',draft);
  if(state.project&&state.useAI&&promptScope()===d.scope)d.proposal=answer.sections;
 } finally {
  d.busy=false;
  if(studio===d&&(!$('dialog').open||$('dialogTitle').textContent==='编辑与修正提示词'))editor();
 }
}

const briefNames={goal:'参考研究目标',progress:'当前进度',history:'决策与历史尝试',unresolved:'未解决问题'};
function briefCards(brief,materials,editable){
 return `<div class="briefCards">${Object.entries(briefNames).map(([key,label])=>{
  const item=brief[key];
  const source=materials.find(m=>m.ref===item.ref);
  const content=editable?`<textarea aria-label="${label}" data-brief-key="${key}" data-property="text" maxlength="1200" rows="4">${esc(item.text)}</textarea>
   <label>材料依据<select data-brief-key="${key}" data-property="ref"><option value="">待补材料</option>${materials.map(m=>`<option value="${esc(m.ref)}" ${item.ref===m.ref?'selected':''}>${esc(m.name)}</option>`).join('')}</select></label>`:
   `<p>${esc(item.text)}</p>${item.ref?ref(item.ref,source?.name||'查看材料'):'<small>待补材料</small>'}`;
  return `<section class="briefTile tile-${key}"><h3>${label}</h3>${content}</section>`
 }).join('')}</div>`;
}
function showFirstAnalysis(d){
 const a=d.analysis;
 openDialog('审阅首轮研究简报',`<div class="briefIntro"><b>${esc(a.model)}</b><span>快照 v${state.project.version} · ${a.materials.length} 份材料摘录</span></div>
 ${coverage(a.coverage)}${contextCoverage(a.materials,a.context_total)}
 ${a.receipt_summary?`<p class="receiptSummary" role="status">${esc(a.receipt_summary)}</p>`:''}
 ${a.receipt_notes?.length?`<aside class="receiptNotice"><h3>收到回复，请核对草稿</h3><ul>${a.receipt_notes.map(note=>`<li>${esc(note)}</li>`).join('')}</ul></aside>`:''}
 ${a.raw_reply?`<details class="originalReply"><summary>查看模型原始回复</summary><pre>${esc(a.raw_reply)}</pre>${btn('下载完整回复','downloadFirst')}</details>`:''}
 <p class="note">核对下方四项和材料出处，可直接修改。确认稿会交给工具规划和每轮复核。</p>
 ${briefCards(a.research_brief,a.materials,true)}
 <details class="promptReview" ${a.receipt_notes?.length?'open':''}><summary>核查提示词 · 四段可编辑</summary>${Object.entries(segmentNames).map(([k,n])=>`<label>${n}<textarea data-prompt-key="${k}" maxlength="1200" rows="3">${esc(d.sections[k])}</textarea></label>`).join('')}</details>
 <div class="actions spaced">${btn('确认并开始复验','confirmFirst','primary')}${btn('稍后继续','close')}${btn('重新选材与生成','retryFirst')}</div>`);
 fitBriefFields();
}
async function prepareFirst(q,d,regenerate=false,resume=null){
 if(d.busy){if(d.job)openDialog('生成首轮研究简报',briefPanel(d.job,btn,esc));return}
 if(d.analysis&&!regenerate){showFirstAnalysis(d);return}
 d.busy=true;
 const pending='briefJob:'+d.pid;
 try{
  let info=resume;
  if(!info){
   const req=await authorize({...q,key_b:'',prompt_sections:Object.values(d.sections).every(v=>v.trim()&&Array.from(v).length<=1200)?d.sections:null},'first');
   const job=await post('/projects/'+d.pid+'/brief-jobs',req);
   info={job,allowed:req.allowed,scope:d.scope,version:q.version};
   storePref(pending,info)
  }
  d.job=info.job;
  openDialog('生成首轮研究简报',briefPanel(d.job,btn,esc));
  const a=await pollBrief(api,d.job,notice);
  a.allowed=info.allowed;
  storePref(pending,null);
  if(!state.project||!state.useAI||promptScope()!==d.scope){storePref(pending,info);return}
  d.previous={sections:{...d.sections},source:d.source,changed:d.changed};
  d.sections=a.sections;d.source=state.mock?'本地模拟首轮稿':'主模型首轮稿';d.analysis=a;saveDraft(d);
  const waiting=$('dialog').open&&$('dialogTitle').textContent==='生成首轮研究简报';
  render();if(waiting)showFirstAnalysis(d);else notice("首轮简报已返回，点击审阅首轮简报继续")
 }catch(err){
  if(d.job&&!/fetch|Network|断开/i.test(err.message))storePref(pending,null);
  if($('dialog').open && $('dialogTitle').textContent==='生成首轮研究简报' && state.pid===d.pid){
   if(d.analysis){showFirstAnalysis(d);notice(err.message)}
   else openDialog('首轮简报请求失败',`<p class="receiptNotice">${esc(err.message)}</p><div class="actions">${btn('重新请求主模型','retryFirst','primary')}${btn('关闭','close')}</div>`);
  }else notice(err.message)
 }finally{d.busy=false;d.job=null}
}

function discussionSettings(){
 if(!state.useAI)return '<p class="note">本次只在本地运行数据核查。</p>';
 const tools=`<label>工具决策步数<select id="toolBudget">${[1,2,3].map(n=>`<option value="${n}" ${state.toolBudget===n?'selected':''}>${n} 次</option>`).join('')}</select></label>`;
 const rounds=`<label>讨论轮数<select id="roundCount"><option value="2" ${state.rounds===2?'selected':''}>2 轮 · 独立判断、交换意见</option><option value="3" ${state.rounds===3?'selected':''}>最多 3 轮 · 数据议题一致可在第 2 轮结束</option></select></label>`;
 return consolePanel()+`<details><summary>高级设置</summary>${tools}${state.dual?rounds:''}</details>`;
}
function reviewReceipts(receipts){
 if(!receipts?.length)return '';
 return `<details class="reviewReceipts"><summary>查看模型实际回复 · ${receipts.length} 次</summary>${receipts.map((r,i)=>`<p class="note">第 ${i+1} 次${r.step?' · 工具步骤 '+esc(r.step):''}${r.finish_reason==='length'?' · 服务报告输出截断':''}</p><pre>${esc(r.text||'服务未返回答案正文')}</pre>`).join('')}</details>`;
}
function documentMode(body){return body.result?.kind==='general'&&!!body.result.diagnostics?.facts?.inventory}
function reportActions(job){
 if(['queued','running'].includes(job.state))return '';
 return `<div class="reportActions"><div><b>审阅报告可下载</b><small>包括分析、待核对项和材料出处</small></div><div class="actions">${btn('下载报告 · Word','downloadReport','primary','data-id="docx"')}${btn('下载 PDF','downloadReport','','data-id="pdf"')}${btn('下载 Markdown','downloadReport','','data-id="md"')}${btn('运行记录 JSON','runExport')}</div></div>`
}
async function downloadReport(format){
 const response=await fetch('/api/runs/'+state.job.id+'/report?format='+format);
 if(!response.ok)throw Error('报告下载失败，请核对本机服务状态');
 download(await response.blob(),'科研审阅报告-'+state.job.id+'.'+format);
 notice('报告已发送至浏览器下载，请查看下载列表')
}
function documentSections(opinion){
 const labels={theme:'研究主题与目标',progress:'进展与产物',decisions:'决策与尝试',conflicts:'冲突与待核对问题',actions:'下一步行动',literature:'参考论文的用途'};
 const sections=opinion.document_sections||{progress:opinion.claim,conflicts:opinion.uncertainty,actions:opinion.next};
 return Object.entries(labels).filter(([key])=>sections[key]).map(([key,label])=>`<section class="documentSection"><h4>${label}</h4><div class="replyClaim">${readableReply(sections[key])}</div></section>`).join('')
}
function documentDiscussion(body){
 const facts=body.result.diagnostics.facts;
 const rounds=body.rounds||[];
 const readable=o=>o.readable_draft||o;
 const complete=rounds.filter(r=>r.opinions.length===(body.requested_rounds>1?2:1)&&r.opinions.every(o=>readable(o).claim)).length;
 const sourceName=id=>state.project.artifacts.find(a=>a.id===id)?.name||'查看原件';
 const card=original=>{
  const opinion=readable(original);
  const entries=Object.values(opinion.findings||{});
  const warnings=opinion.citation_warnings||[];
  return `<article class="documentOpinion"><header><b>${esc(original.slot)} · ${esc(original.model)}</b><span>${opinion.claim?(original.error?'恢复的待审阅草稿':opinion.response_incomplete?'收到部分分析 · 待补齐':'分析已返回'):'本轮尚未返回分析'}</span></header>${opinion.claim?documentSections(opinion):`<p class="warning">${esc(original.error||'正在等待回复')}</p>`}${original.error&&opinion.claim?`<p class="note">原运行提示 · ${esc(original.error)}</p>`:''}${opinion.peer_response?`<section class="documentSection"><h4>回应另一模型</h4><div class="replyClaim">${readableReply(opinion.peer_response)}</div><p class="note">${esc(opinion.revision||'')}</p></section>`:''}<details class="citationReview"><summary>引文核对 · ${entries.length} 条原文可回查${warnings.length?' · 有待核对项':''}</summary>${warnings.map(w=>`<p class="note">${esc(w)}</p>`).join('')}${entries.map(f=>`<blockquote>${esc(f.quote)}<div>${ref(f.source,sourceName(f.source))}</div></blockquote>`).join('')}</details>${reviewReceipts(original.reply_receipts)}</article>`
 };
 const bodyForRound=r=>`<div class="documentReviewGrid">${r.opinions.map(card).join('')}</div>`;
 const own=body.context_materials?.filter(m=>m.purpose==='project')||[];
 if(!rounds.length)return `${coverage(body.coverage)}<p class="note">${body.model_source==='本地确定性工具'?'本轮只完成本地材料清点。选择单模型或双模型审阅，可生成主题、进展、冲突和行动分析。':'当前尚无审阅正文。'}</p>${contextCoverage(body.context_materials,body.context_total)}<details class="documentSources"><summary>本次材料摘录</summary>${Object.values(facts).filter(f=>f.title).map(f=>`<h4>${esc(f.title)}</h4><blockquote>${esc(f.statement)}</blockquote>`).join('')}</details>`;
 return `<section class="documentReview"><div class="documentReviewStatus"><b>围绕主题的文档分析</b><span>${complete} / ${body.requested_rounds||rounds.length} 轮已有可读内容</span></div>${coverage(body.coverage)}${summary(body,ref)}${contextCoverage(body.context_materials,body.context_total)}<p class="note">文档中的进度表述、模型解释和已验证产物分别审阅。引文定位用于回查，领域结论需结合实际结果确认。</p><details class="modelAppendix"><summary>逐轮意见、原文及引文检查</summary>${rounds.map((r,index)=>index===rounds.length-1?`<h3>第 ${r.number} 轮 · ${esc(r.stage)}</h3>${bodyForRound(r)}`:`<details class="previousDocumentRound"><summary>第 ${r.number} 轮 · ${esc(r.stage)} · 查看历史分析</summary>${bodyForRound(r)}</details>`).join('')}</details><details class="documentSources"><summary>自主材料原文与本次工具记录</summary>${own.map(m=>{const fact=Object.values(facts).find(f=>f.refs?.length===1&&f.refs[0]===m.ref);return fact?`<h4>${ref(m.ref,m.name)}</h4><blockquote>${esc(fact.statement)}</blockquote>`:''}).join('')}${body.actions?.length?`<h4>工具操作</h4>${body.actions.map(a=>`<p>${esc(a.tool||'结束')} · ${esc(a.outcome)} · ${esc(a.reason||a.error||'')}</p>`).join('')}`:''}${body.planning_error?`<p class="note">工具提示 · ${esc(body.planning_error)}</p>`:''}${reviewReceipts(body.planning_receipts)}</details>${body.research_brief?`<details><summary>研究者确认的首轮背景</summary>${briefCards(body.research_brief,state.project.artifacts.map(a=>({ref:a.id,name:a.name})),false)}</details>`:''}${body.stop_reason?`<p class="note">${esc(body.stop_reason)}</p>`:''}</section>`
}
function discussionRecord(body){
 if(documentMode(body))return documentDiscussion(body);
 const done=(body.rounds||[]).filter(r=>r.opinions.length===(body.requested_rounds>1?2:1)&&r.opinions.every(o=>o.verdict)).length;
 const progress=body.requested_rounds?`<div class="runTrack"><strong>讨论进度　${done} / ${body.requested_rounds} 轮</strong><progress value="${done}" max="${body.requested_rounds}"></progress><small>${esc(body.step)}</small></div>`:'';

 const facts=body.result?.diagnostics?.facts||{};
 const factsHtml=Object.entries(facts).map(([id,f])=>`<details id="fact-${esc(id)}"><summary>${esc(f.title)}</summary><p>${esc(f.statement)}</p>${f.rows?.length?`<p>对应记录序号 ${esc(f.rows.join('、'))}</p>`:''}<div class="actions">${(f.refs||[]).map((r,i)=>ref(r,'材料 '+(i+1))).join('')}</div></details>`).join('');
 const brief=body.prompt_brief;
 const comparison=body.citation_comparison;
 return `<section class="stack">${contextCoverage(body.context_materials,body.context_total)}${body.research_brief?`<h3>研究者确认的首轮简报</h3>${briefCards(body.research_brief,state.project.artifacts.map(x=>({ref:x.id,name:x.name})),false)}`:''}${body.model_source?tag(body.model_source):''}${progress}
 ${body.actions?`<div class="agentTrace"><h3>主模型工具操作 · ${esc(body.model_source)}</h3>${body.actions.map(a=>`<p><strong>${esc(a.step)} · ${esc(a.tool||'结束')}</strong>　${esc(a.outcome)}　${esc(a.reason||a.error)} ${a.parameters?esc(JSON.stringify(a.parameters)):''} ${a.fact_id?btn(esc(a.fact_id),'showFact','link',`data-id="${esc(a.fact_id)}"`):''}</p>`).join('')}</div>`:''}
 ${reviewReceipts(body.planning_receipts)}
 ${body.planning_error?`<p class="warning">工具规划未完成　${esc(body.planning_error)}</p>`:''}
 ${body.api_attempts?.length?`<details><summary>接口请求记录 · ${body.api_attempts.length} 次</summary>${body.api_attempts.map(e=>`<p>${esc(e.slot)} · ${esc(e.stage)} · 第 ${esc(e.attempt)} 次 · ${esc(e.status||'等待返回')} ${e.retry_after_s!=null?' / 退避 '+esc(e.retry_after_s)+' 秒':''}</p>`).join('')}</details>`:''}
 ${body.planning_stop?`<small>${esc(body.planning_stop)}</small>`:''}
 ${body.stop_reason?`<p>${esc(body.stop_reason)}</p>`:''}${factsHtml?`<h3>本次工具证据</h3>${factsHtml}<p class="note">${esc(body.result.diagnostics.reference)}</p>`:''}
 ${brief?`<details><summary>本次复核提示词 · ${esc(brief.source)}</summary><p class="briefText">${esc(brief.text)}</p>${brief.warning?`<p class="warning">${esc(brief.warning)}</p>`:''}</details>`:''}
 ${comparison?`<div class="citeGroups" aria-label="最终轮事实引用对照">${[['shared','共同引用'],['A_only','仅 A 引用'],['B_only','仅 B 引用']].map(([key,title])=>`<div><strong>${title} · ${comparison[key].length}</strong><p>${esc(comparison[key].map(k=>facts[k]?.title||k).join('、')||'无')}</p></div>`).join('')}</div>`:''}
 ${(body.rounds||[]).map(r=>`<article><h3>第 ${r.number} 轮 · ${esc(r.stage)}</h3>${r.agreement?`<p>议题意见一致　${r.agreement.agreed.length} / ${r.agreement.total}（${Math.round(r.agreement.rate*100)}%）</p>${r.agreement.focus.map(x=>`<small>${esc(facts[x.issue]?.title||x.issue)} · ${esc(x.reason)}　</small>`).join('')}`:''}<div class="reviewGrid">${r.opinions.map(o=>`<div class="reviewBox"><small>${esc(o.slot)} · ${esc(o.model)}</small><h3>${esc(o.error?'本轮复核未完成':(state.project.catalog?genericVerdict:labels)[o.verdict])}</h3>${o.error?`<p class="warning">${esc(o.error)}</p>`:''}<div class="replyClaim">${readableReply(o.claim)}</div>${reviewReceipts(o.reply_receipts)}${Object.values(o.findings||{}).map(f=>`<details><summary>${esc(facts[f.issue_id]?.title||f.issue_id)} · ${esc(genericVerdict[f.status])}</summary><p>${esc(f.quote)}</p>${f.row!=null?'记录 '+esc(f.row)+'　':''}${f.value!=null?'核对值 '+esc(f.value)+'　':''}${ref(f.source,'查看原件')}${f.missing?`<p>待补　${esc(f.missing)}</p>`:''}</details>`).join('')}${o.peer_response?`<p><b>回应对方</b>　${esc(o.peer_response)}</p><p>${tag(o.verdict_changed?'已改判':'维持判断',o.verdict_changed?'warm':'neutral')}　${esc(o.revision)}</p>`:''}${o.uncertainty?`<section class="replyTask"><h4>尚待核实</h4><p>${readableReply(o.uncertainty)}</p><h4>下一步</h4><p>${readableReply(o.next)}</p></section>`:''}<div class="actions">${(o.fact_ids||[]).map(id=>btn(esc(facts[id]?.title||id),'showFact','link',`data-id="${esc(id)}"`)).join('')}</div></div>`).join('')}</div></article>`).join('')}</section>`
}
function lab(){
 const pending=pref('briefJob:'+state.pid,null);
 const active=['running','queued'].includes(state.job?.state);
 return heading('核查与复验',state.project.catalog?'在固定快照上运行所选检查，保留证据与复核意见。':'在固定材料版本上复现曲线，并比较修正前后的结果。',tag('快照 v'+state.project.version))+`<section class="card controls">${state.project.catalog?scopePicker():''}<label>待复验问题<textarea id="question" rows="2" maxlength="800">${esc(state.question)}</textarea></label><div class="modes controls"><label>复核方式<select id="reviewMode"><option value="local" ${!state.useAI?'selected':''}>本地复算</option><option value="single" ${state.useAI&&!state.dual&&!state.mock?'selected':''}>单模型复核 · A</option><option value="dual" ${state.useAI&&state.dual&&!state.mock?'selected':''}>双模型交叉分析 · A + B</option><option value="mock" ${state.mock?'selected':''}>本地模拟双审 · 无需密钥</option></select></label>${discussionSettings()}</div><div class="actions">${btn(active?'运行进行中…':state.useAI?(getStudio().analysis?'审阅首轮简报 →':'生成首轮简报 →'):'开始复验 →','run','primary',active||isOld()?'disabled':'')}${btn('配置模型接口','settings')}</div></section>${pending&&state.useAI&&pending.scope===promptScope()?btn('查看后台简报','resumeBrief'):''}<div id="reviewOutput">${result(state.job)}</div>`
}
function render(preserve=false){
 const expanded=preserve?[...document.querySelectorAll('#main details')].map((el,i)=>el.open?i:-1).filter(i=>i>=0):[];
 $('projects').innerHTML='<option value="">项目库</option>'+state.bootstrap.projects.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
 $('projects').value=state.pid||'';
 if(!state.project){$('sectionName').textContent='项目库';$('nav').innerHTML=btn('项目库','library','active');$('main').innerHTML=library();return}
 $('sectionName').textContent=views[state.view][1];$('nav').innerHTML=btn('项目库','library')+Object.entries(views).map(([k,[icon,t]])=>btn(`<span class="navIcon">${icon}</span>${t}`,'goto-'+k,state.view===k?'active':'')).join('');$('main').innerHTML=(isOld()?`<p class="warning">正在查看快照 v${state.project.version}。 ${btn('返回最新版本','latest','link')}</p>`:'')+({overview,handoff,lab,files,history}[state.view])();
 if(preserve){const details=document.querySelectorAll('#main details');expanded.forEach(i=>{if(details[i])details[i].open=true})}
}
function normalizedBase(value){
 return value.trim().replace(/\/+$/,'').replace(/\/chat\/completions$/,'')
}
function hasServerKey(slot,endpoint=state.endpoints[slot]){
 const cfg=state.bootstrap.models[endpoint.profile||slot];
 return cfg.configured&&(!endpoint.base||normalizedBase(endpoint.base)===normalizedBase(cfg.base))
}
function formEndpoint(slot){
 const base=normalizedBase($('base'+slot).value);
 if(base){
  let url;try{url=new URL(base)}catch{throw Error('接口 '+slot+' 的地址格式无效')}
  if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.search||url.hash)throw Error('请填写不含账号、查询或片段的 HTTP(S) 地址')
 }
 return {base,model:$('model'+slot).value.trim(),profile:$('key'+slot).dataset.profile}
}
function clearProbe(slot){
 const status=$('probe'+slot);
 status.replaceChildren();
 status.dataset.request='';
 const profile=$('key'+slot).dataset.profile;
 $('key'+slot).placeholder=hasServerKey(slot,{profile,base:$('base'+slot).value})?'使用已配置的服务端密钥':'本次会话密钥'
}
function swapSlots(){
 for(const field of ['base','model','key']){
  const a=$(field+'A'), b=$(field+'B');
  [a.value,b.value]=[b.value,a.value]
 }
 const a=$('keyA'),b=$('keyB');
 [a.dataset.profile,b.dataset.profile]=[b.dataset.profile,a.dataset.profile];
 clearProbe('A');clearProbe('B');
 $('swapStatus').textContent='A、B 已调换，保存后生效。'
}
async function probeSlot(slot){
 const status=$('probe'+slot);
 const endpoint=formEndpoint(slot);
 const key=$('key'+slot).value.trim();
 const token=String(++probeCounter);
 status.dataset.request=token;
 status.innerHTML=modelWait('正在测试接口 '+slot+'…');
 try{
  const r=await post('/models/test',{slot,endpoint,key});
  if(status.dataset.request===token)status.textContent=`聊天连接成功 · ${r.model} · ${(r.elapsed_ms/1000).toFixed(2)} 秒`
 }catch(error){
  if(status.dataset.request===token)status.textContent='测试失败 · '+error.message
 }
}
let probeCounter=0;
function settings(){
 const profiles=state.bootstrap.models;
 const addresses=[...new Set(Object.values(profiles).map(x=>x.base))];
 openDialog('模型接口 · 连接测试与调换',`<div class="controls connectionSettings"><p class="note">填写 OpenAI 兼容服务的根地址或完整 chat/completions 地址。连接测试使用当前填写值，发送一条简短聊天请求。</p>
 <div class="actions connectionActions">${btn('A ⇄ B 调换','swapSlots','primary')}<small id="swapStatus" role="status">调换地址、模型及对应密钥，保存后用于后续任务。</small></div>
 ${['A','B'].map(slot=>{
 const choice=state.endpoints[slot],profile=choice.profile||slot,m=profiles[profile];
 return `<div class="card subtle"><h3>接口 ${slot} · ${slot==='A'?'主模型':'独立复核模型'}</h3><label>服务地址<input id="base${slot}" list="knownBases${slot}" type="url" maxlength="512" value="${esc(choice.base||m.base)}" placeholder="https://服务域名/v1"><datalist id="knownBases${slot}">${addresses.map(url=>`<option value="${esc(url)}"></option>`).join('')}</datalist></label><label>模型名称<input id="model${slot}" maxlength="160" value="${esc(choice.model||m.model)}"></label><label>API Key<input type="password" id="key${slot}" data-profile="${profile}" autocomplete="off"></label>
 <div class="actions probeLine">${btn('测试连接 '+slot,'probeSlot','',`data-id="${slot}"`)}<small id="probe${slot}" aria-live="polite"></small></div></div>`}).join('')}<div class="actions connectionSave">${btn('保存本次会话设置','saveSettings','primary')}</div></div>`);
 for(const slot of ['A','B']){$('key'+slot).value=state.session[slot];clearProbe(slot)}
}
function download(text,name){const u=URL.createObjectURL(text instanceof Blob?text:new Blob([text],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1500)}
function library(){
 const projects=state.bootstrap.projects;
 function projectTable(entries){
  return '<div class="tableWrap"><table><thead><tr><th>项目名称</th><th>工作流</th><th></th></tr></thead><tbody>'+entries.map(p=>`<tr><td><b>${esc(p.name)}</b></td><td>${p.scenario==='general'?'项目文件核查':'CO 专项复算'}</td><td>${btn('打开 →','openProject','link',`data-id="${esc(p.id)}"`)}</td></tr>`).join('')+'</tbody></table></div>';
 }
 const own=projects.filter(p=>p.scenario==='general');
 const setup=pref('onboarded',false)?'':`<section class="card"><h2>首次使用</h2><p>本机服务已就绪。导入项目或打开下方示例，即可本地核查。演示讨论可选“本地模拟双审”。</p><p>外部接口 · ${['A','B'].map(k=>k+' '+(state.session[k]||hasServerKey(k)?'已有密钥':'待配置')).join('　')}</p><div class="actions">${btn('配置外部接口','settings')}${btn('完成引导','dismissSetup')}</div></section>`;
 return heading('项目库','打开本地项目，按材料版本开展核查与交接。','<div class="signalPlate" aria-hidden="true"><i></i></div>')+`<div class="intake studioHero"><div class="intakeText"><h2>导入研究材料</h2><p>导入项目文件夹、ZIP 压缩包或多份材料。文件在本机建立快照，保留相对路径和原件。</p><div class="actions">${btn('导入项目','intake','primary')}</div></div><img class="studioArt" src="/research-studio.webp" alt="等距研究工作台插画，分区展示数据、统计图与研究记录"></div>${setup}<article class="card"><div class="cardhead"><h2>我的项目</h2><span class="count">${own.length} 项</span></div>${own.length?projectTable(own.slice().reverse()):'<p class="empty">导入第一份项目后，可在这里重新打开材料、核查记录和历史版本。</p>'}</article><details class="samples"><summary>内置示范项目 · ${projects.length-own.length} 项</summary>${projectTable(projects.filter(p=>p.scenario!=='general'))}${btn('复制示范项目','new','link')}</details>`;
}
function intake(append=false){
 state.pendingFiles=[];state.sourceFiles=[];state.append=append;
 openDialog(append?'添加或更新项目材料':'导入本地项目',`<div class="controls">${append?'':'<label>项目名称<input id="importName" maxlength="80" placeholder="默认取文件夹或首份材料名称"></label>'}<div class="actions">${[['folderPick','选择文件夹','webkitdirectory multiple'],['multiPick','选择多个文件','multiple'],['zipPick','选择 ZIP','accept=".zip"']].map(([id,t,attrs])=>`<label class="picker">${t}<input type="file" id="${id}" ${attrs}></label>`).join('')}</div><label>按相对路径筛选（可选）<input id="pathFilter" placeholder="例如 测量/ 或 .xlsx"></label><div id="pickSummary" class="selection">尚未选择文件</div><p class="note">每次可导入 2500 份文件，共 640 MiB，单个原件上限 60 MiB。默认略过隐藏文件、虚拟环境和密钥扩展名。再次导入同路径文件会建立新版本。</p>${btn('确认导入','commitFiles','primary','disabled')}</div>`);
}
function picked(input){
 const fs=Array.from(input.files);
 if(!fs.length)return;
 const root=fs[0].webkitRelativePath?.split('/')[0];
 const paths=fs.map(f=>f.webkitRelativePath?f.webkitRelativePath.split('/').slice(1).join('/'):f.name);
 const skip=p=>p.split('/').some(v=>v.startsWith('.')||['node_modules','__pycache__','venv','env','__macosx'].includes(v.toLowerCase()))||/\.(key|pem|p12|pfx|sqlite3?)$/i.test(p);
 state.sourceFiles=fs.map((f,i)=>({f,path:paths[i]})).filter(x=>!skip(x.path));
 state.autoSkipped=fs.length-state.sourceFiles.length;
 if($('importName')&&!$('importName').value)$('importName').value=(root||fs[0].name.replace(/\.[^.]+$/,'')).slice(0,80);
 updateFileSelection();
}
function updateFileSelection(){
 const q=$('pathFilter').value.trim().toLowerCase();
 state.pendingFiles=state.sourceFiles.filter(x=>x.path.toLowerCase().includes(q));
 const n=state.pendingFiles.length;
 state.clientSkipped=state.autoSkipped+state.sourceFiles.length-n;
 $('pickSummary').textContent=`已选择 ${n} 份 · 略过 ${state.clientSkipped} 份\n`+state.pendingFiles.slice(0,6).map(x=>x.path).join('\n')+(n>6?'\n…':'');
 document.querySelector('[data-action="commitFiles"]').disabled=!n||n>2500;
 if(n>2500)$('pickSummary').textContent+='\n超过 2500 份，请按目录或文件后缀筛选后分批导入。';
}
async function commitFiles(){
 const d=new FormData();
 const items=state.pendingFiles;
 if(!items.length||items.length>2500)throw Error('请选择 1 至 2500 份文件');
 if(items.some(x=>!x.path.toLowerCase().endsWith('.zip')&&x.f.size>60*1024*1024))throw Error('单份原件超过 60 MiB');
 if(items.reduce((n,x)=>n+x.f.size,0)>640*1024*1024)throw Error('总容量超过 640 MiB');
 items.forEach(({f})=>d.append('files',f,f.name));d.set('paths',JSON.stringify(items.map(x=>x.path)));
 if(state.append){d.set('pid',state.pid);d.set('version',state.project.version)}else d.set('name',$('importName').value.trim());
 const indicator=$('pickSummary');
 indicator.textContent='正在读取材料并建立快照…';
 indicator.classList.add('busyRail');
 let r;
 try{r=await uploadProject(d,indicator)}
 catch(error){indicator.textContent='导入未完成';throw error}
 finally{indicator.classList.remove('busyRail')}
 $('dialog').close();
 state.bootstrap=await api('/bootstrap');await openProject(r.id);
 notice(`已新增或更新 ${r.changed} 份，原件归档 ${r.archived} 份，略过 ${r.skipped+state.clientSkipped} 份。`);
}
async function openProject(id){
 state.pid=id;state.useAI=false;state.mock=false;state.dual=false;state.version=null;state.project=null;state.job=null;state.view='overview';state.selection=null;state.task=null;state.materialPage=0;state.materialFilter='';
 state.question=state.bootstrap.projects.find(p=>p.id===id)?.scenario==='general'?'所选材料中有哪些可核实的问题，哪些还需要补证？':'CO 日变化是否受缺测编码影响？';
 await refresh();
 if(state.project.catalog&&!Object.values(state.project.catalog).some(m=>Object.keys(m.sheets).length)){state.question='请围绕本项目主题梳理目标、已有进展、关键决策、材料冲突及待解决问题，说明参考论文可提供的方法，并给出可执行的下一步。'}
}
function tablePreview(meta){
 return `<div class="tableWrap"><table><thead><tr><th>序号</th>${meta.columns.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${meta.preview.map((r,i)=>`<tr><td>${i+2}</td>${r.map(c=>`<td>${esc(c)||'—'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function genericOverview(){
 const p=state.project;
 const title=state.bootstrap.projects.find(x=>x.id===state.pid).name;
 const tables=Object.values(p.catalog).reduce((n,v)=>n+Object.keys(v.sheets).length,0);
 const first=p.artifacts.find(a=>Object.keys(p.catalog[a.name].sheets).length);
 const entry=first&&Object.entries(p.catalog[first.name].sheets)[0];
 const preview=first?`<article class="card"><div class="cardhead"><div><h2>数据预览</h2><small>${esc(first.name)}　/　${esc(entry[0])}　·　共 ${entry[1].count} 条记录</small></div>${btn('选择工作表与字段','goto-lab','link')}</div>${tablePreview(entry[1])}</article>`:'';

 return heading(esc(title),'当前快照 · v'+p.version+'　 /　'+esc(p.time),btn('添加材料','append','',isOld()?'disabled':''))+
 `<div class="metrics">${[['项目材料',p.artifacts.length],['可核查工作表',tables],['已登记运行',p.jobs.length]].map(([t,n])=>`<div class="metric"><span>${t}</span><b>${n}</b></div>`).join('')}</div><div class="grid"><article class="card"><div class="cardhead"><h2>材料目录</h2>${btn('查看全部','goto-files','link')}</div>${catalogRows(p.artifacts.slice(0,8))}</article><article class="card"><h2>项目核查</h2><p>${tables?'选择表、字段及重复判定键，检查缺测、重复和数值范围。':'围绕主题分析文档与讨论材料，梳理进展、冲突、论文方法及下一步；可下载审阅报告。'}</p>${btn('进入核查','goto-lab','primary')}<div class="divider"></div><h3>最近运行</h3>${p.jobs[0]?`<p>${esc(labels[p.jobs[0].state])} · v${p.jobs[0].version}　${btn('查看记录','job','link',`data-id="${p.jobs[0].id}"`)}</p>`:'<p class="note">尚无运行记录</p>'}</article></div>`+fileReview()+preview;
}
function fileReview(){
 const r=state.project.file_review;if(!r)return '';
 const names=items=>items.map(f=>ref(f.ref,f.path)+(f.sheet?' / '+esc(f.sheet):'')).join('、');
 return `<article class="card fileReview"><div class="cardhead"><h2>文件整理分析</h2>${btn('导出整理摘要','fileReviewExport','link')}</div><p>${esc(r.summary)}</p>
 <p class="note">建议先看　${names(r.reading_order)}</p>
 <details><summary>整理建议 · ${r.groups.length} 类提示，${r.aligned_tables.length} 组同表头工作表</summary>
 ${r.groups.map(g=>`<div class="row"><div><h3>${esc(g.title)}</h3><p>${esc(g.detail)}</p><p>${names(g.files)}</p></div></div>`).join('')}
 ${r.aligned_tables.map(g=>`<div class="row"><div><h3>表头一致的工作表</h3><p>${names(g.files)}</p><small>${esc(g.columns.join(' / '))}</small></div></div>`).join('')}
 <p>建议目录　${r.layout.map(g=>esc(g.folder)+'（'+g.count+' 份）').join('　')}</p><p class="note">${esc(r.scope)}</p></details></article>`;
}
function materialBrowser(){
 const filter=(state.materialFilter||'').toLowerCase();
 const matches=state.project.artifacts.filter(a=>a.name.toLowerCase().includes(filter));
 const pages=Math.max(1,Math.ceil(matches.length/60));
 state.materialPage=Math.min(state.materialPage||0,pages-1);
 return `<div class="actions materialToolbar"><input id="materialFilter" aria-label="筛选材料路径" placeholder="按路径或文件名筛选" value="${esc(state.materialFilter||'')}">${btn('筛选','filterMaterials')}</div><p class="note">匹配 ${matches.length} 份 · 第 ${state.materialPage+1} / ${pages} 页 · 每页最多 60 份</p>${catalogRows(matches.slice(state.materialPage*60,(state.materialPage+1)*60))}<div class="actions">${btn('上一页','materialPrev','',state.materialPage===0?'disabled':'')}${btn('下一页','materialNext','',state.materialPage+1>=pages?'disabled':'')}</div>`
}
function catalogRows(artifacts){
 return '<div class="tableWrap"><table><thead><tr><th>相对路径</th><th>解析类型</th><th>材料用途</th><th>大小</th></tr></thead><tbody>'+artifacts.map(a=>{
  const m=state.project.catalog[a.name];
  return `<tr><td>${ref(a.id,a.name)}${m.note?`<small class="fileNote">${esc(m.note)}</small>`:''}</td><td>${esc(m.kind)}</td><td><select aria-label="材料用途 ${esc(a.name)}" data-material-purpose="${esc(a.name)}" ${isOld()?'disabled':''}><option value="auto" ${(m.purpose||'auto')==='auto'?'selected':''}>自动 · ${{project:'自主文档',reference:'参考文献',other:'其他'}[state.project.material_purposes?.[a.name]]||'其他'}</option><option value="project" ${m.purpose==='project'?'selected':''}>自主项目文档</option><option value="reference" ${m.purpose==='reference'?'selected':''}>参考文献</option></select></td><td class="code">${num(m.bytes/1024)} KiB</td></tr>`;
 }).join('')+'</tbody></table></div>';
}
function resetSelection(artifact,sheet){
 const p=state.project;
 const meta=p.catalog[p.artifacts.find(a=>a.id===artifact)?.name];
 sheet=sheet||Object.keys(meta?.sheets||{})[0]||'';
 state.selection={artifact,sheet,column:meta?.sheets[sheet]?.columns[0]||'',key:'',group:'',missing:'',numeric:false};
}
function scopePicker(){
 const p=state.project, datasets=p.artifacts.filter(a=>Object.keys(p.catalog[a.name].sheets).length);
 if(!state.task)state.task=datasets.length?'table':'inventory';
 if(!state.selection||state.selection.artifact&&!datasets.some(a=>a.id===state.selection.artifact))resetSelection(state.task==='table'?datasets[0]?.id||'':'');
 const v=state.selection, m=p.catalog[datasets.find(a=>a.id===v.artifact)?.name], t=m?.sheets[v.sheet];
 const opt=(value,label,chosen)=>`<option value="${esc(value)}" ${value===chosen?'selected':''}>${esc(label)}</option>`;
 const task=`<label>任务<select id="taskKind">${opt('inventory','文档分析 / 材料清点',state.task)}${datasets.length?opt('table','核查数据表',state.task):''}</select></label>`;
 if(state.task==='inventory')return task;
 return task+`<div class="controls"><label>核查材料<select id="targetFile">${datasets.map(a=>opt(a.id,a.name,v.artifact)).join('')}</select></label>${t?`<div class="fields"><label>工作表<select id="targetSheet">${Object.keys(m.sheets).map(k=>opt(k,k,v.sheet)).join('')}</select></label><label>核查字段<select id="targetColumn">${t.columns.map(k=>opt(k,k,v.column)).join('')}</select></label></div><details><summary>核查条件 · 重复键、分组与缺测标记</summary><div class="fields"><label>重复判定键<select id="targetKey">${opt('','整行完全相同',v.key)+t.columns.map(k=>opt(k,k,v.key)).join('')}</select></label><label>分组字段<select id="targetGroup">${opt('','全部记录',v.group)+t.columns.map(k=>opt(k,k,v.group)).join('')}</select></label><label>缺测标记（可选）<input id="targetMissing" maxlength="160" value="${esc(v.missing)}" placeholder="例如 NA，按原文匹配"></label></div><label class="inline"><input id="targetNumeric" type="checkbox" ${v.statistics&&v.statistics!=='off'?'checked disabled':v.numeric?'checked':''}>按数值字段核查，计算均值和范围</label></details>
 <label>附加基础统计<select id="statsMode">${opt('off','关闭',v.statistics||'off')}${opt('descriptive','描述统计 · 有效数、均值、样本标准差',v.statistics)}${opt('type_a','描述统计与均值的 A 类标准不确定度',v.statistics)}</select></label>
 ${v.statistics==='type_a'?`<label class="inline"><input id="independent" type="checkbox" ${v.independent_repeats?'checked':''}>我已核对重复录入，确认每组为同一被测量的独立重复测量</label>`:''}<details><summary>数据预览 · 共 ${t.count} 条，显示前 ${t.preview.length} 条</summary>${tablePreview(t)}</details>`:'<p class="note">将清点文件、摘取可定位的材料片段，研究结论需另行核实。</p>'}</div>`;
}
function findingTables(r){
 const t=(cols,rows)=>'<div class="tableWrap"><table><thead><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(c=>'<td>'+esc(c)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 const groups=r.grouped?.length?t(['分组','记录数','有效数',...(r.selection.numeric?['均值']:[])],r.grouped.map(g=>[g.group,g.records,g.valid,...(r.selection.numeric?[num(g.mean)]:[])])):'';
 const rows=r.examples?.length?t(['记录序号','字段原值','标记'],r.examples.map(e=>[e.row,e.value||'（空值）',e.labels.join('、')])):'';
 const stats=r.diagnostics?.facts?.sample_statistics;
 const typeA=r.selection.statistics==='type_a';
 const display=x=>x==null?'—':Number(x.toPrecision(7)).toString();
 const summary=stats?'<h3>基础统计</h3>'+t(['组别','有效数','均值','样本标准差',...(typeA?['均值 A 类标准不确定度']:[])],stats.values.map(g=>[g.group,g.n,display(g.mean),display(g.sd),...(typeA?[display(g.u_a)]:[])]))+'<p class="note">'+esc(stats.statement)+'</p>':'';
 return summary+(groups?'<h3 class="sectionTitle">分组汇总</h3>'+groups+'<p class="note">有效数按选定字段的缺测与数值规则统计。保留重复记录，以便核对原始汇总。</p>':'')+(rows?'<h3 class="sectionTitle">标记记录 · 最多 24 条</h3>'+rows:'');
}
function genericResult(j){
 const b=j.body,r=b.result,active=['queued','running'].includes(j.state);
 const docs=documentMode(b);
 return `<article class="card"><div class="cardhead"><h2>${docs&&b.rounds?.length?'文档主题分析':'核查记录'}</h2>${tag(docs&&j.state==='waiting_input'?'分析已形成 · 待确认':labels[j.state])}</div>${reportActions(j)}<small class="code">RUN ${esc(j.id)} / v${j.version}</small><p>${esc(b.question)}</p>${active?`${jobStatus(j)}${btn('取消运行','cancel')}`:''}${b.error?`<p class="warning">${esc(b.error)}</p>`:''}${r?docs?`<p class="documentScope">${esc(r.finding)}</p>`:`<h3>${esc(genericVerdict[r.verdict])}</h3><p>${esc(r.finding)}</p>${findingTables(r)}`:''}${b.comparison?`<p>${esc(b.comparison)}</p>`:''}${discussionRecord(b)}<div class="actions spaced">${r&&!active&&['succeeded','partial','waiting_input'].includes(j.state)?btn(j.published?'已写回 v'+j.published:'审阅并写回交接','publish','primary',j.published||isOld()||j.version!==state.project.version?'disabled':''):''}</div></article>`;
}
const genericVerdict={affected:'发现需复核的记录',clear:'所选检查未检出异常',unknown:'需补充证据'};

async function boot(){
 const instance=await api('/instance');
 if(instance.release!==document.body.dataset.release)throw Error('页面与运行服务版本不一致。请关闭旧版启动窗口，再运行本包的启动工作台脚本。');
 if(instance.build)$('buildLabel').textContent='科研交接版 2.0 · '+instance.build;
 state.endpoints=pref('endpoints',{A:{},B:{}});
 state.bootstrap=await api('/bootstrap');
 if(state.pid)await openProject(state.pid);else render()
}
async function action(act,el){
 if(['editBrief','resetBrief','briefTab','briefModifier','applyBrief','discardBrief','undoBrief','finishBrief','draftNew','draftRevise'].includes(act))return studioAction(act,el);
 if(act==='dismissSetup'){storePref('onboarded',true);render();return}
 if(act==='library'){clearTimeout(state.timer);state.token++;state.pid=null;state.project=null;state.job=null;render();return}
 if(act==='intake'||act==='append')return intake(act==='append');
 if(act==='commitFiles')return commitFiles();
 if(act==='openProject')return openProject(el.dataset.id);
 if(act.startsWith('goto-')){state.view=act.slice(5);render();return}
 const p=state.project,id=el.dataset.id;
 if(act==='cancelBrief'){await post('/brief-jobs/'+id+'/cancel',{});storePref('briefJob:'+state.pid,null);$('dialog').close();return}
 if(act==='resumeBrief'){
  const info=pref('briefJob:'+state.pid,null);
  if(info?.scope===promptScope())return prepareFirst(queryBody(),getStudio(),true,info);
  throw Error('请切回原任务设置')
 }
 if(act==='ref'){const f=await api('/evidence/'+id);openDialog(f.name,`${state.project?.catalog?.[f.name]?.media?`<img class="rasterPreview" alt="材料图像预览" src="/api/evidence/${esc(f.id)}/image">`:''}<p class="code">SHA-256 ${esc(f.sha)}</p><p><a href="/api/evidence/${esc(f.id)}/original" download>下载原始文件</a></p><pre>${esc(f.text.slice(0,600000))||'原件已归档，无可用文本预览。'}</pre>`);return}
 if(act==='showFact'){const item=$('fact-'+id);if(item){item.open=true;item.scrollIntoView({block:'center'})}return}
 if(act==='close')return $('dialog').close();
 if(act==='settings')return settings();
 if(act==='filterMaterials'){state.materialFilter=$('materialFilter').value;state.materialPage=0;render();return}
 if(act==='materialPrev'||act==='materialNext'){state.materialPage+=(act==='materialNext'?1:-1);render();return}
 if(act==='swapSlots')return swapSlots();
 if(act==='probeSlot')return probeSlot(id);
 if(act==='saveSettings'){
  const endpoints={A:formEndpoint('A'),B:formEndpoint('B')};
  state.endpoints=endpoints;
  for(const slot of ['A','B'])state.session[slot]=$('key'+slot).value.trim();
  storePref('endpoints',endpoints);$('dialog').close();render();notice('接口地址与模型已记住，密钥保存在本次会话');return
 }
 if(act==='editNote'){const t=el.dataset.title,n=p.handoff[t];openDialog('编辑交接 · '+t,`<div class="controls"><label>交接内容<textarea id="editText" rows="5" maxlength="1500">${esc(n.text)}</textarea></label><label>依据材料<select id="editRef"><option value="">待提供依据</option>${p.artifacts.map(a=>`<option value="${esc(a.id)}" ${a.id===n.ref?'selected':''}>${esc(a.name)}</option>`).join('')}</select></label>${btn('保存新版本','saveNote','primary',`data-title="${esc(t)}"`)}</div>`);return}
 if(act==='saveNote'){await post('/projects/'+state.pid+'/handoff/edit',{version:p.version,title:el.dataset.title,text:$('editText').value,ref:$('editRef').value});$('dialog').close();state.version=null;await refresh();return}
 if(act==='job'){state.job=await api('/runs/'+id);state.view='lab';render();schedule();return}
 if(act==='version'||act==='latest'){state.version=act==='latest'?null:Number(id);state.job=null;state.view='handoff';await refresh();return}
 if(act==='new')return openDialog('新建示范项目',`<div class="controls"><label>项目名称<input id="projectName" maxlength="80"></label><label>材料包<select id="scenario"><option value="error">错误版本</option><option value="normal">正常对照</option><option value="missing">证据不足</option></select></label>${btn('建立项目','create','primary')}</div>`);
 if(act==='create'){const x=await post('/projects',{name:$('projectName').value.trim(),scenario:$('scenario').value});state.pid=x.id;state.version=null;state.view='overview';$('dialog').close();await boot();return}
 if(act==='upload')return openDialog('导入版本化材料',`<div class="controls"><label>材料用途<select id="role"><option value="material">补充交接材料</option><option value="data">替换 CO 观测表</option><option value="dictionary">补充或更新字段定义</option></select></label><p class="note">观测 CSV 使用 timestamp、co 两列。字段定义 JSON 示例 <code>{"field":"co","unit":"mg/m³","missing_code":-200}</code>，请依据真实字段说明填写。</p><label>选择文件（最大 60 MiB）<input id="file" type="file" accept=".csv,.md,.txt,.py,.json,.pdf,.docx,.xlsx"></label>${btn('导入并建立新快照','import','primary')}</div>`);
 if(act==='import'){const file=$('file').files[0];if(!file)throw Error('请先选择材料');const data=new FormData();data.set('file',file);data.set('role',$('role').value);data.set('version',p.version);await api('/projects/'+state.pid+'/artifacts',{method:'POST',body:data});$('dialog').close();state.version=null;await refresh();notice('材料已登记，可使用新版本复验');return}
 if(act==='downloadReport')return downloadReport(el.dataset.id||'docx');
 if(act==='downloadFirst')return download(getStudio().analysis.raw_reply,'首轮简报_原始回复.txt');
 if(act==='retryFirst')return prepareFirst(queryBody(),getStudio(),true);
 if(act==='run'||act==='confirmFirst'){const q=queryBody();if(q.selection.statistics==='type_a'&&!q.selection.independent_repeats)throw Error('请核对并确认独立重复测量条件');if(state.useAI){const d=getStudio();if(d.busy&&d.job)return prepareFirst(q,d);if(d.proposal||d.busy)throw Error('请先完成提示词修正并处理建议稿');if(act==='run'&&d.analysis)return showFirstAnalysis(d);
  for(const [key,text] of Object.entries(d.sections)){
   if(!text.trim()||Array.from(text).length>1200)throw Error('请核对提示词「'+segmentNames[key]+'」，每段需填写 1 至 1200 字');
  }
  if(act==='run'){
   const info=pref('briefJob:'+state.pid,null);
   return prepareFirst(q,d,false,info?.scope===d.scope?info:null)
  }
  if(!d.analysis)throw Error('请先生成首轮简报');
  for(const [key,item] of Object.entries(d.analysis.research_brief)){
   if(!item.text.trim()||Array.from(item.text).length>1200)throw Error('请核对简报「'+briefNames[key]+'」，每栏需填写 1 至 1200 字');
  }
  q.allowed=d.analysis.allowed;
  if(!state.mock&&p.catalog&&!q.allowed)throw Error('请重新生成首轮简报，确认本次取材范围');
  q.research_brief=d.analysis.research_brief;q.prompt_sections=d.sections;q.refine_prompt=false}await post('/projects/'+state.pid+'/runs',q);if(act==='confirmFirst')$('dialog').close();await refresh();return}
 if(act==='generate'){if(!state.session.A&&!hasServerKey('A')){settings();return}openDialog('更新交接说明',`<p>通用项目会先确认选材，最多 24 份，不附加历史记录。内置案例将发送材料摘录与最近十条复验发现到接口 A。生成后会保存新版交接。</p><div class="actions spaced">${btn('生成新版本','confirmGenerate','primary')}</div>`);return}
 if(act==='confirmGenerate'){
  const pid=state.pid;
  const q={...queryBody(),mode:'single',key_a:state.session.A,key_b:''};
  await authorize(q,'handoff');
  openDialog('生成交接说明',modelWait('主模型正在整理五栏交接说明…'));
  const marker=$('dialogBody').firstElementChild;
  try{await post('/projects/'+pid+'/handoff',q)}
  finally{if(marker.isConnected)$('dialog').close()}
  if(state.pid===pid){state.version=null;await refresh()}return
 }
 if(act==='cancel'){await post('/runs/'+state.job.id+'/cancel',{});await refresh(true);return}
 if(act==='publish'){
  const j=state.job;
  const latest=(j.body.rounds?.at(-1)?.opinions||[]).map(o=>o.readable_draft||o);
  const todo=[...new Set(latest.map(o=>o.next).filter(Boolean))].join('\n');
  return openDialog('审阅并写回交接',`<p>运行 ${esc(j.id)} · 快照 v${j.version}。原始意见保留，未核对的解释请标为待查。</p>
   ${latest.map(o=>`<blockquote>${esc(o.claim||o.error)}<p>${esc(o.citation_warnings?.join(' '))}</p></blockquote>`).join('')}
   <label>人工审阅意见（留空保留原始摘要）<textarea maxlength="3000" rows="4" id="decision"></textarea></label>
   <label>后续任务（留空沿用默认任务）<textarea maxlength="2000" rows="3" id="todo">${esc(todo.slice(0,2000))}</textarea></label>
   ${btn('批准写入新版本','approveReview','primary',`data-id="${esc(j.id)}"`)} ${btn('取消','close')}`)
 }
 if(act==='approveReview'){await post('/runs/'+id+'/publish',{version:p.version,decision:$('decision').value,task:$('todo').value});$('dialog').close();state.version=null;state.view='handoff';await refresh(true);notice('已生成新的交接快照');return}
 if(act==='export'){const r=await fetch('/api/projects/'+state.pid+'/export?v='+p.version);if(!r.ok)throw Error('导出失败');download(await r.text(),'科研交接-v'+p.version+'.md');return}
 if(act==='fileReviewExport'){const r=await fetch('/api/projects/'+state.pid+'/file-review?v='+p.version);if(!r.ok)throw Error('整理摘要导出失败');return download(await r.text(),'文件整理摘要-v'+p.version+'.md')}
 if(act==='materialZip'){const a=document.createElement('a');a.href='/api/projects/'+state.pid+'/materials.zip?v='+p.version;a.download='';a.click();return}
 if(act==='runExport')return download(cleanExport(state.job),'复验-'+state.job.id+'.json')
}
document.addEventListener('click',async e=>{const b=e.target.closest('button[data-action]');if(!b||b.disabled)return;b.disabled=true;try{await action(b.dataset.action,b)}catch(err){notice(err.message);if($('dialog').open){let msg=$('formError');if(!msg){msg=document.createElement('p');msg.id='formError';msg.className='warning';$('dialogBody').prepend(msg)}msg.textContent=err.message}}finally{if(b.isConnected)b.disabled=false}});
document.addEventListener('input',e=>{
 const field=/^(base|model|key)(A|B)$/.exec(e.target.id);
 if(field){if(field[1]==='base')$('key'+field[2]).value='';clearProbe(field[2])}
 const target=e.target.dataset;
 if(target.briefKey||target.promptKey){
  const d=getStudio();
  if(target.promptKey)d.sections[target.promptKey]=e.target.value;
  else d.analysis.research_brief[target.briefKey][target.property]=e.target.value;
  saveDraft(d);fitBriefFields();
 }
if(e.target.id==='segmentInput'){const d=getStudio();d.sections[d.active]=e.target.value;d.source='人工编辑';saveDraft(d)}if(e.target.id==='briefInstruction'){const d=getStudio();d.instruction=e.target.value;saveDraft(d)}if(e.target.id==='pathFilter'&&state.sourceFiles?.length)updateFileSelection();if(e.target.id==='question')state.question=e.target.value;if(e.target.id==='targetMissing')state.selection.missing=e.target.value});
document.addEventListener('change',async e=>{try{
 if(e.target.dataset.materialPurpose){
  const element=e.target,pid=state.pid;
  element.disabled=true;
  try{await post('/projects/'+pid+'/material-purpose',{version:state.project.version,path:element.dataset.materialPurpose,purpose:element.value})}
  finally{if(state.pid===pid){state.version=null;await refresh()}}
  return
 }
if(['folderPick','multiPick','zipPick'].includes(e.target.id))picked(e.target);
 if(e.target.id==='taskKind'){
  state.task=e.target.value;
  const first=state.project.artifacts.find(a=>Object.keys(state.project.catalog[a.name].sheets).length);
  resetSelection(state.task==='table'?first.id:'');render()
 }
 if(e.target.id==='statsMode'){state.selection.statistics=e.target.value;state.selection.independent_repeats=false;render()}
 if(e.target.id==='independent')state.selection.independent_repeats=e.target.checked;
 if(['targetGroup','targetColumn','targetKey','targetMissing'].includes(e.target.id)){state.selection.independent_repeats=false;if($('independent'))$('independent').checked=false}
 if(e.target.id==='targetFile'){resetSelection(e.target.value);render()}
 if(e.target.id==='targetSheet'){resetSelection(state.selection.artifact,e.target.value);render()}
 if(e.target.id==='targetColumn')state.selection.column=e.target.value;
 if(e.target.id==='targetGroup')state.selection.group=e.target.value;
 if(e.target.id==='targetKey')state.selection.key=e.target.value;
 if(e.target.id==='targetNumeric')state.selection.numeric=e.target.checked;
 if(state.useAI&&['question','targetColumn','targetGroup','targetKey','targetNumeric','targetMissing'].includes(e.target.id)){const panel=document.querySelector('.reviewConsole');if(panel)panel.outerHTML=consolePanel()}
 if(e.target.id==='projects'){if(e.target.value)await openProject(e.target.value);else await action('library',e.target)}if(e.target.id==='versionPick'){state.version=Number(e.target.value);state.selection=null;state.job=null;await refresh()}if(e.target.id==='reviewMode'){state.useAI=e.target.value!=='local';state.mock=e.target.value==='mock';state.dual=state.mock||e.target.value==='dual';render()}if(e.target.id==='toolBudget')state.toolBudget=Number(e.target.value);if(e.target.id==='roundCount'){state.rounds=Number(e.target.value);render()}if(e.target.id==='refinePrompt'){state.refinePrompt=e.target.checked;render()}}catch(err){notice(err.message)}});
boot().catch(err=>{$('main').textContent='加载失败：'+err.message});
