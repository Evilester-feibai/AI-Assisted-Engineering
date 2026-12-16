// The local server computes excerpts. Only confirmed IDs go to review or its tools.
export async function chooseMaterials({state,post,esc,openDialog,btn},q,kind){
 const pid=state.pid,limit=kind==='handoff'?24:16;
 const scope=allowed=>post('/projects/'+pid+'/scope',{version:q.version,question:q.question,selection:q.selection,allowed});
 const data=await scope(null);
 if(state.pid!==pid||state.project.version!==q.version)throw Error('项目已切换，请重新选择材料');
 const byId=new Map(data.materials.map(m=>[m.ref,m]));
 const unavailable=new Set(data.coverage.unavailable);
 const service=slot=>{const ep=state.endpoints[slot]||{},cfg=state.bootstrap.models[ep.profile||slot];
   return esc(slot+' · '+(ep.model||cfg.model)+' · '+(ep.base||cfg.base))};
 const dialog=document.getElementById('dialog');
 const target=q.selection.artifact;
 const note=kind==='first'?'主模型读取简报材料。确认复验后，同一范围用于工具回查和模型审阅。':kind==='handoff'?'将根据勾选材料生成五栏交接并保存新快照。':'主模型将根据选中材料和你的要求拟定提示词。';
 const rows=state.project.artifacts.filter(a=>!unavailable.has(a.id)).sort((a,b)=>Number(byId.has(b.id))-Number(byId.has(a.id)));
 if(!rows.length)throw Error('没有可读正文，请先补充材料');
 openDialog('发送前核对材料',`<div class="scopePane"><strong>${service('A')}</strong>${q.mode==='dual'&&kind==='first'?'<br>'+service('B'):''}
 <p>${note} 不附加历史交接与运行记录。会发送问题、所填提示词、所选文件名和相关摘录。复验可从选中文件追加读取，并发送工具结果。</p>
 <details><summary>查看问题、任务设置与当前草稿</summary><pre>${esc(JSON.stringify({问题:q.question,选项:q.selection,指令:q.instruction,提示词:q.prompt_sections},null,2))}</pre></details>
 <p class="note">已登记 ${data.coverage.total} 份，${data.coverage.readable} 份可检索。请同时检查草稿中是否保留敏感内容。目标表格必须勾选。</p>
 <input id="filterScope" placeholder="按文件名查找" aria-label="按文件名查找"><div id="scopeList">${rows.map(a=>`<div><label class="inline"><input type="checkbox" value="${esc(a.id)}" ${byId.has(a.id)?'checked':''} ${a.id===target?'disabled':''}>${esc(a.name)}</label><details><summary>查看摘录</summary><pre></pre></details></div>`).join('')}</div>
 <p id="scopeCount"></p><div class="actions">${btn('确认并发送','sendScope','primary')}${btn('取消','cancelScope')}</div></div>`);
 return new Promise((resolve,reject)=>{
   const pane=dialog.querySelector('.scopePane'),list=pane.querySelector('#scopeList');
   const boxes=Array.from(list.querySelectorAll('input'));
   const send=pane.querySelector('[data-action="sendScope"]');
   const ids=()=>boxes.filter(x=>x.checked).map(x=>x.value);
   function update(){
     const n=ids().length;
     pane.querySelector('#scopeCount').textContent=`选中 ${n} / ${limit} 份 · 未勾选文件不参与本次取材`;
     send.disabled=!n||n>limit;
   }
   list.onchange=update;update();
   pane.querySelector('#filterScope').oninput=e=>{
    for(const el of list.children)el.hidden=!el.querySelector('label').textContent.toLowerCase().includes(e.target.value.trim().toLowerCase())
   };
   list.addEventListener('toggle',async ev=>{
    const detail=ev.target;
    if(!detail.open)return;
    const ref=detail.parentElement.querySelector('input').value,pre=detail.querySelector('pre');
    try{
      if(!byId.has(ref))byId.set(ref,(await scope([ref,...(target&&target!==ref?[target]:[])])).materials.find(m=>m.ref===ref));
      pre.textContent=byId.get(ref)?.excerpt||'无文本'
    }catch(err){pre.textContent=err.message}
   },true);
   const cancelled=()=>reject(Error('已取消，未发送材料'));
   dialog.addEventListener('close',cancelled,{once:true});
   pane.onclick=e=>{
    const act=e.target.dataset.action;
    if(!act)return;
    e.stopPropagation();
    if(act==='sendScope'){
      dialog.removeEventListener('close',cancelled);
      resolve(ids());
    }
    dialog.close()
   }
 })
}
