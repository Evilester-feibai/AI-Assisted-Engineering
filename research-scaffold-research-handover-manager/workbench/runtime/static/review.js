// All rendering treats model and document text as untrusted.
const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function coverage(c){
 if(!c)return '';
 return `<div class="scopeStats">${[['登记',c.total],['可检索',c.readable],['本轮取材',c.selected],['无正文或仅图像',c.unavailable.length]].map(([label,v])=>`<span><b>${escape(v)}</b> ${label}</span>`).join('')}</div>`;
}
export function summary(b,ref){
 const r=b.rounds.at(-1);
 const opinions=r.opinions.map(o=>({slot:o.slot,...(o.readable_draft||o)}));
 const valid=opinions.filter(o=>o.claim);
 if(!valid.length)return '';
 const checks=valid.flatMap(o=>o.citation_checks||[]);
 const rows=r.evidence_comparison||[],facts=b.result.diagnostics.facts;
 const tasks=[...new Set(valid.map(o=>o.next).filter(Boolean))];
 const comparison=rows.map(row=>{
   const f=facts[row.fact],pairs=valid.flatMap(o=>Object.values(o.findings||{}).filter(v=>v.issue_id===row.fact).map(v=>[o.slot,v]));
   return `<details><summary>${escape(f?.title||row.fact)}　${['A','B'].filter(k=>row[k]).map(k=>k+' · '+escape(row[k])).join('　')}</summary>${pairs.map(([slot,v])=>`<blockquote>${slot}　${escape(v.quote)} ${ref(v.source,'原件')}${v.missing?'<p>待补　'+escape(v.missing)+'</p>':''}</blockquote>`).join('')}</details>`
 }).join('');
 return `<div class="frontSheet"><div class="barTitle">第 ${r.number} 轮 · 待审阅摘要</div>
 ${valid.map(o=>`<p><b>${o.slot}　</b>${escape(o.claim)}</p>`).join('')}
 <div class="checkStrip">引文检查　${checks.length?`候选 ${checks.length} 条　原文及来源匹配 ${checks.filter(x=>x.quote_ok&&x.source_ok).length} 条　完整校验通过 ${checks.filter(x=>x.passed).length} 条`:'本轮无逐条检查计数，请查看引文详情'}。定位成功仅确认出处。</div>
 ${comparison?'<h3>按事实比较 · 展开回查</h3>'+comparison:''}
 ${tasks.length?'<h3>建议的下一步</h3><ol>'+tasks.map(t=>'<li>'+escape(t)+'</li>').join('')+'</ol>':''}
 ${valid.some(o=>o.revision)?'<h3>本轮修订</h3>'+valid.map(o=>'<p>'+o.slot+'　'+escape(o.revision||'未说明')+'</p>').join(''):''}
 </div>`
}
export function elapsed(created){
 const sec=Math.max(0,Math.floor((Date.now()-Date.parse(created))/1000))||0;
 return String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0')
}
export function monitor(j){
 const b=j.body,round=b.rounds?.at(-1),ops=round?.opinions||[];
 const slots=['mock','dual'].includes(j.mode)?['A','B']:['A'];
 const flow=['材料清点','工具核查','独立判断',...(slots.length===2?['交换意见']:[]),'归档'];
 const idx=!b.result?0:!round?1:round.number===1?2:3;
 return `<section class="liveBoard"><div class="liveHead"><b>${escape(b.step||'正在准备')}</b><time data-elapsed="${escape(j.created)}">${elapsed(j.created)}</time></div>
 <div class="runNodes">${flow.map((k,i)=>`<span class="${i===idx?'now':i<idx?'past':''}">${k}</span>`).join('')}</div>
 ${round?slots.map(k=>{const op=ops.find(o=>o.slot===k);return `<b>${k} · ${!op?'等待回复':op.error?'未完成':op.response_incomplete?'部分返回':'已返回'}</b>　`}).join(''):''}
 <p>已执行 ${(b.actions||[]).filter(a=>a.outcome==='已执行').length} 次工具回查　最近更新 ${new Date(b.updated||j.created).toLocaleTimeString()}</p></section>`
}
export function changes(delta){
 if(!delta)return '';
 return '<article class="card"><h2>与上一版相比</h2>'+Object.entries(delta).map(([k,v])=>v.length?'<details><summary>'+escape(k)+' · '+v.length+'</summary><ul>'+v.map(x=>'<li>'+escape(x)+'</li>').join('')+'</ul></details>':'').join('')+(!Object.values(delta).some(v=>v.length)?'材料和交接栏目未变化，请查看写回记录。':'')+'</article>'
}
export function cleanExport(j){
 return JSON.stringify(j,(k,v)=>['endpoint','api_key','key_a','key_b','base_url'].includes(k)?undefined:v,2)
}
