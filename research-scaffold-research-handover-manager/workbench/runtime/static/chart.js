export function chart(series){
 const num=n=>Number.isFinite(n)?n.toLocaleString("zh-CN",{maximumFractionDigits:3}):"—";
 const W=700,H=216,left=52,right=24,top=16,bottom=32;
 const values=series.flatMap(s=>s.data.map(r=>r.mean).filter(Number.isFinite));
 const corrected=series.find(s=>s.name==='修正分支');
 const gaps=(corrected?.data||[]).filter(r=>r.n===0 && r.mean===null);
 const timeLabel=h=>String(h).padStart(2,'0')+':00';
 if(!values.length)return '<p class="empty">当前范围没有可绘制的有效观测。</p>'+(gaps.length?`<p class="gapNote">有效 n=0 的时段 · ${gaps.map(r=>timeLabel(r.hour)).join('、')}</p>`:'');
 let min=Math.min(0,...values),max=Math.max(0,...values);if(min===max)max=min+1;
 const x=h=>left+h/23*(W-left-right),y=v=>top+(max-v)/(max-min)*(H-top-bottom);
 const lines=Array.from({length:4},(_,i)=>{const n=min+(max-min)*i/3;return `<line x1="${left}" x2="${W-right}" y1="${y(n)}" y2="${y(n)}" stroke="#d5dde5" stroke-dasharray="3 4"/><text x="${left-7}" y="${y(n)+4}" text-anchor="end">${num(n)}</text>`}).join('');
 const hours=[0,4,8,12,16,20,23].map(h=>`<text x="${x(h)}" y="${H-8}" text-anchor="middle">${String(h).padStart(2,'0')}时</text>`).join('');
 const colors=['#305f8c','#cc7d39'];
 const gapMarks=gaps.map(r=>`<line x1="${x(r.hour)}" x2="${x(r.hour)}" y1="${top}" y2="${H-bottom}" stroke="#985b14" stroke-dasharray="4 4"><title>${timeLabel(r.hour)} 有效 n=0</title></line>`).join('');
 const gapLabels=gaps.length?`<p class="gapNote">修正分支 · ${gaps.map(r=>timeLabel(r.hour)).join('、')} 有效 n=0，小时均值无法估计。</p>`:'';
 const gapCallout=gaps.length===1?`<text x="${x(gaps[0].hour)+(gaps[0].hour>16?-6:6)}" y="${H-bottom-12}" text-anchor="${gaps[0].hour>16?'end':'start'}" fill="#72460f" stroke="white" stroke-width="3" paint-order="stroke" font-size="13">${timeLabel(gaps[0].hour)} · n=0</text>`:'';
 return `<svg role="img" aria-label="CO 浓度按小时均值折线图" class="chart" viewBox="0 0 ${W} ${H}"><g font-size="11" fill="#586b69">${lines}${hours}</g>${gapMarks}${series.map((s,i)=>{const d=new Map(s.data.map(r=>[r.hour,r.mean]));let pen=false,path='';for(let h=0;h<24;h++){if(Number.isFinite(d.get(h))){path+=(pen?' L':' M')+x(h)+' '+y(d.get(h));pen=true}else pen=false}return `<path d="${path}" stroke="${colors[i]}" fill="none" stroke-width="2.7" stroke-linejoin="round"/>`+s.data.filter(r=>Number.isFinite(r.mean)).map(r=>`<circle cx="${x(r.hour)}" cy="${y(r.mean)}" r="3" fill="${colors[i]}"><title>${r.hour}时 · ${num(r.mean)}</title></circle>`).join('')}).join('')}${gapCallout}</svg><div class="legend">${series.map((s,i)=>`<span><i class="${i?'second':''}"></i>${s.name}</span>`).join('')}</div>${gapLabels}`
}
