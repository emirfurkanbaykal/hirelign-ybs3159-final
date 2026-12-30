const DAY=86400000, offset=10800000
const midnight=t=>Math.floor((t+offset)/DAY)*DAY-offset
const iso=t=>new Date(t+offset).toISOString().slice(0,10)
const dateTR=(t,time=false)=>new Date(t).toLocaleString('tr-TR',{day:'numeric',month:'short',...(time?{hour:'2-digit',minute:'2-digit'}:{}),timeZone:'Europe/Istanbul'})
const pct=(n,d)=>d?'%'+(100*n/d).toLocaleString('tr-TR',{maximumFractionDigits:1}):'—'
const num=n=>n.toLocaleString('tr-TR')
const distinct=rows=>new Set(rows.map(x=>x.u)).size
const kinds={analysis:'CV–ilan analizi',cv:'CV okuma',opt:'CV optimizasyonu',interview:'Mülakat soruları',feedback:'Mülakat geri bildirimi'}
const segments=['Yeni','Takılan','Keşfeden','Aktif','Pasifleşen','Geri dönen','Pilot','Geçmiş yetersiz','Devre dışı','Arşiv']
function segment(p,now){
 if(p.archived)return 'Arşiv'
 if(p.pilot)return 'Pilot'
 if(p.active===false)return 'Devre dışı'
 const hit=p.hits
 if(!hit.length)return p.tries.length?'Takılan':now-p.t>90*DAY?'Geçmiş yetersiz':'Yeni'
 if(now-hit[0].t>=30*DAY)return 'Pasifleşen'
 if(hit[1]&&hit[0].t-hit[1].t>=30*DAY)return 'Geri dönen'
 return hit[1]&&now-hit[1].t<30*DAY?'Aktif':'Keşfeden'
}
function aggregate(rows,since,key){
 let map=new Map()
 for(let [day,label,total,missing] of rows){
   if(day<iso(since))continue
   let item=map.get(label)||{label,total:0,missing:0}
   item.total+=total;item.missing+=missing;map.set(label,item)
 }
 return [...map.values()].filter(x=>x[key]>0).sort((a,b)=>b[key]-a[key]||a.label.localeCompare(b.label,'tr'))
}
function measure(db,now,days){
 const start=midnight(now)-(days-1)*DAY
 const entries=[...db.entries].sort((a,b)=>b.t-a.t)
 const tickets=entries.filter(x=>x.type==='ticket'),open=tickets.filter(x=>x.state!=='Çözüldü')
 const users=db.users.map(p=>({...p})),people=[...users,...entries.filter(x=>x.type==='contact').map(x=>({...x,pilot:true}))]
 const by=new Map(people.map(p=>[p.id,p]))
 for(let p of people){p.logs=[];p.items=[]}
 for(let x of entries){
   let p=by.get(x.u)
   if(!p)continue
   p.items.push(x)
   if(x.type==='profile')Object.assign(p,{name:x.name,allow:x.allow,channel:x.channel,archived:x.archived,profile:x})
 }
 const logs=[...db.logs].sort((a,b)=>b.t-a.t)
 for(let l of logs)by.get(l.u)?.logs.push(l)
 for(let p of people){
   p.tries=p.logs.filter(l=>l.k==='analysis')
   p.hits=p.tries.filter(l=>l.ok)
   p.seg=segment({...p,hits:p.hits.filter(x=>x.t>=now-90*DAY),tries:p.tries.filter(x=>x.t>=now-90*DAY)},now)
 }
 people.sort((a,b)=>b.t-a.t)
 const period=logs.filter(x=>x.t>=start),attempts=period.filter(x=>x.k==='analysis'),ok=attempts.filter(x=>x.ok)
 const recent=users.filter(p=>p.t>=start),mature=recent.filter(p=>p.t<=now-7*DAY)
 const steps=[mature.length,...['tries','hits'].map(k=>mature.filter(p=>p[k].some(x=>x.t<p.t+7*DAY)).length),mature.filter(p=>p.hits.filter(x=>x.t<p.t+7*DAY).length>=2).length]
 const rated=ok.filter(x=>x.rating),good=rated.filter(x=>x.rating>=4)
 let cohorts=[]
 const lastMonday=midnight(now)-((new Date(now+offset).getUTCDay()+6)%7)*DAY
 for(let n=8;n>=1;n--){
   let week=lastMonday-n*7*DAY
   let rows=users.filter(p=>p.t>=now-90*DAY&&p.hits.length&&p.hits.at(-1).t>=week&&p.hits.at(-1).t<week+7*DAY)
   cohorts.push({week,count:rows.length,rates:[1,2,3,4].map(i=>week+(i+2)*7*DAY>now?null:rows.filter(p=>p.hits.some(h=>Math.floor((h.t-p.hits.at(-1).t)/(7*DAY))===i)).length)})
 }
 return {by,people,users,entries,tickets,open,period,attempts,ok,recent,mature,steps,rated,good,cohorts,start}
}
