import {elapsed} from './review.js';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export function briefPanel(job,btn,esc){
 return `<div class="liveBoard"><div class="liveHead"><b>接口 A　·　首轮简报</b><time data-elapsed="${esc(job.created)}">${elapsed(job.created)}</time></div>
 <div class="runNodes"><span class="past">任务登记</span><span class="now">取材与拟稿</span><span>人工确认</span></div>
 <p>任务 ${esc(job.id.slice(0,8))}　最多等待十分钟，可离开弹窗继续查看材料。</p>
 <div class="actions">${btn('后台运行','close') }${btn('取消简报','cancelBrief','','data-id="'+esc(job.id)+'"')}</div></div>`
}
export async function pollBrief(api,job,notice){
 let failures=0;
 while(job.state==='running'){
   await wait(900);
   try{job=await api('/brief-jobs/'+job.id);failures=0}
   catch(e){
     if(++failures>5||e.message.includes('过期'))throw e;
     notice('简报状态查询中断，正在重连…');await wait(1000*failures)
   }
 }
 if(!job.result)throw Error(job.error||'首轮简报已取消');
 return job.result
}
setInterval(()=>{
 document.querySelectorAll('[data-elapsed]').forEach(el=>el.textContent=elapsed(el.dataset.elapsed))
},1000)
