'use strict'
const $=id=>document.getElementById(id)
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
const ic=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${(ICONS[name]||[]).map(([tag,attr])=>'<'+tag+' '+Object.entries(attr).map(([k,v])=>k+'="'+v+'"').join(' ')+'/>').join('')}</svg>`
const live=true,API='/api/v1'
let startDemo,allDb,originMode='all',careerFilter='',fromDate='',toDate='',inboxFilter=''
const sources=['Organik','LinkedIn','Üniversite','Referans','Form','Motor','CRM']
const labels=[['Genel bakış','LayoutDashboard'],['Adaylar','Users'],['Analizler','FileText'],['Yaşam döngüsü','ChartNoAxesCombined'],['Beceri bulutu','Cloud'],['Yapay zekâ','Sparkles'],['Gelen kutusu','Headphones'],['Kampanyalar','Megaphone'],['Yöntem ve ayarlar','Settings']]
const keyStore='hirelign.crm.v4'
let token='',db,now,m,page=0,days=30,cloudKey='total',search='',filter='',order='new',cursor=0,trend='analysis',cloudList=false,cloudObserver,noticeTimer
function notify(msg){if($('modal').open){let n=$('formNotice');if(!n){n=document.createElement('p');n.id='formNotice';n.setAttribute('role','alert');$('modal').append(n)}n.textContent=msg;n.scrollIntoView({block:'nearest'});return}clearTimeout(noticeTimer);$('toast').textContent=msg;$('toast').classList.add('on');noticeTimer=setTimeout(()=>$('toast').classList.remove('on'),3300)}
async function request(path,data){
 const session=token
 let r
 try{r=await fetch(API+path,{method:data?'POST':'GET',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined,cache:'no-store'})}
 catch{throw Error('Sunucuya ulaşılamadı.')}
 const result=await r.json()
 if(!r.ok){if(r.status===401&&token&&token===session)logout();throw Error(result.detail||'İşlem tamamlanamadı.')}
 return result
}
function login(){
 $('shell').innerHTML=`<div class="center"><form id="login" class="card login"><img width="150" src="logo.svg"><h1>Ekip girişi</h1><p>Hirelign CRM · Ortak veritabanı</p>${field('email','E-posta','',true,150,'email')}${field('password','Parola','',true,100,'password')}<button class="primary">Giriş yap</button><a href="/test/" target="_blank">Başvuru ve iletişim formları ↗</a></form></div>`
 $('login').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;b.textContent='Veriler yükleniyor…';try{token=(await request('/crm/auth/login',Object.fromEntries(new FormData(e.target)))).access_token;await reload()}catch(ex){notify(ex.message)}finally{b.disabled=false;b.textContent='Giriş yap'}}
}
function logout(){
 $('toast').textContent='';
 if(token)request('/crm/auth/logout',{}).catch(()=>{})
 stopLive();cloudObserver?.disconnect();token='';allDb=db=m=previous=null;activeRows=[];page=0;resetFilters();originMode='all';source='';periodName='30';$('modal').close();$('modal').replaceChildren();login()
}
function subset(){
 const users=allDb.users.filter(p=>originMode==='all'||(originMode==='seed')===p.is_synthetic)
 const ids=new Set(users.map(x=>x.id))
 db={...allDb,scans:allDb.scans.filter(x=>ids.has(x.u)),users,entries:allDb.entries.filter(e=>e.type==='campaign'||ids.has(e.u)),logs:allDb.logs.filter(e=>ids.has(e.u)),words:allDb.words.filter(x=>ids.has(x[6])),events:allDb.events.filter(e=>ids.has(e.u))}
}
async function reload(){
 const session=token
 $('shell').setAttribute?.('aria-busy','true')
 let next
 try{next=await request('/insights/snapshot')}finally{$('shell').removeAttribute?.('aria-busy')}
 if(token!==session||!token)return
 applySnapshot(next)
 startLive()
}
// One way in for every snapshot: the first one, the one after a save and the ones live.js reads.
function applySnapshot(next){
 const untilNow=iso(end)===iso(clock)
 allDb=next;role=next.role;now=clock=next.clock
 startDemo=midnight(Math.min(clock-89*DAY,...next.users.map(p=>p.t)))
 subset()
 if(periodName!=='custom')return dateRange(periodName)
 if(untilNow)end=clock // a chosen range that ends today keeps taking in what arrives today
 render()
}
async function save(item){
 await request('/insights/entries',{...item,scope:originMode})
 $('modal').close()
 if(item.type==='contact'&&originMode==='seed')originMode='all'
 await reload();notify('Kaydedildi')
}
function resetFilters(){careerFilter=fromDate=toDate=inboxFilter='';search='';filter='';cursor=0;order='new'}
function go(i){if(!can(i))return;page=i;resetFilters();$('modal').close();render();scrollTo(0,0)}
const btn=(action,label,icon='',cls='')=>`<button type="button" class="${cls}" data-do="${esc(action)}" title="${esc(label)}">${icon?ic(icon):''}${esc(label)}</button>`
const iconBtn=(act,n,text)=>`<button type="button" class="icon" data-do="${act}" aria-label="${text}" title="${text}">${ic(n)}</button>`
const goBtn=(n,name)=>btn('go:'+n,name,'','textlink')
const op=(value,label,selected)=>`<option value="${esc(value)}" ${value===selected?'selected':''}>${esc(label)}</option>`
const select=(id,values,current,label)=>`<select id="${id}" aria-label="${label}">${values.map(x=>Array.isArray(x)?op(...x,current):op(x,x,current)).join('')}</select>`
const none=(s='Henüz kayıt yok')=>`<div class="empty">${ic('Inbox',26)} ${s}</div>`
const badge=(s)=>`<span class="tag ${['Çözüldü','Aktif','Başarılı','Geri dönen','Davet edildi'].includes(s)?'green':['Takılan','Hata','Bekliyor','Yeni'].includes(s)?'gold':''}">${esc(s)}</span>`
const header=(s,extra='',sub='')=>`<div class="row"><div><h2>${s}</h2>${sub?'<p>'+sub+'</p>':''}</div>${extra}</div>`
function kpis(items){return '<div class="kpis">'+items.map(([name,value,desc,icon,target],i)=>`<button class="metric card color${i}" data-do="go:${target}"><span class="row">${name}<i>${ic(icon,19)}</i></span><strong>${value}</strong><span class="sub">${desc}</span></button>`).join('')+'</div>'}
function line(){
 const a=Array.from({length:days},(_,i)=>{let d=m.start+i*DAY,rows=m.ok.filter(l=>midnight(l.t)===d);return {d,n:trend==='users'?distinct(rows):rows.length}})
 const top=Math.max(4,Math.ceil(Math.max(...a.map(x=>x.n))/4)*4),w=550,h=224
 const x=i=>36+i*(w-62)/Math.max(1,days-1), y=n=>h-22-n*(h-42)/top
 const pts=a.map((p,i)=>x(i)+','+y(p.n)).join(' ')
 return `<div class="chart"><svg viewBox="0 0 550 240" role="img" aria-label="Günlük ${trend==='users'?'aday':'analiz'} sayısı"><defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#19b09d" stop-opacity=".23"/><stop offset="1" stop-color="#19b09d" stop-opacity=".01"/></linearGradient></defs>
 ${Array.from({length:5},(_,i)=>`<path d="M36 ${y(i*top/4)} H524" stroke="#e6edf7" stroke-dasharray="4 4"/><text x="27" text-anchor="end" y="${y(i*top/4)+4}">${i*top/4}</text>`).join('')}
 <polygon fill="url(#fill)" points="36,202 ${pts} 524,202"/><polyline points="${pts}" fill="none" stroke="#087e74" stroke-width="3.2" stroke-linejoin="round"/>
 ${a.map((p,i)=>`<circle cx="${x(i)}" cy="${y(p.n)}" r="${i===days-1?5:days<=7?4:2}" fill="#087e74"/>${[0,1,2,3,4].map(j=>Math.round((days-1)*j/4)).includes(i)?`<text x="${x(i)}" y="230" text-anchor="middle">${dateTR(p.d)}</text>`:''}<rect x="${x(i)-244/Math.max(1,days-1)}" y="0" width="${488/Math.max(1,days-1)}" height="205" fill="transparent" data-point="${dateTR(p.d)} · ${p.n} ${trend==='users'?'aday':'analiz'}"/>`).join('')}</svg><span id="tip"></span></div>
 <div class="caption">${ic('ChartColumn',16)} Günlük ortalama <b>${(a.reduce((s,p)=>s+p.n,0)/days).toLocaleString('tr-TR',{maximumFractionDigits:1})}</b></div>`
}
let skillRole=''
const jobOptions=()=>[...new Set(db.words.map(x=>x[5]).filter(Boolean))].sort()
const general=["Aktif dinleme", "Analitik düşünme", "Detaylara dikkat", "Empati", "Liderlik", "Müzakere", "Planlama", "Problem çözme", "Stres yönetimi", "Sunum", "Takım çalışması", "Yaratıcılık", "Zaman yönetimi", "İkna", "İletişim"],languages=["İngilizce", "Almanca", "Fransızca"],groupNames=['Mesleki','Aktarılabilir','Dil']
let groupSkill='Mesleki'
const skillKind=k=>languages.includes(k)?'Dil':general.includes(k)?'Aktarılabilir':'Mesleki'
const technical=x=>skillKind(x[1])===groupSkill
document.addEventListener('change',e=>{if(e.target.id==='skillKind'){groupSkill=e.target.value;cloudKey='total';render()}})
function skillData(a,b,key,job=''){
 return aggregate(db.words.filter(x=>technical(x)&&x[0]<=iso(b)&&(!source||x[4]===source)&&(!job||x[5]===job)),a,key)
}
function cloudRows(){return skillData(start,end,cloudKey,skillRole)}
document.addEventListener('change',e=>{
 const {id,value}=e.target
 if(id==='originMode'){originMode=value;subset();resetFilters();render();return}
 if(['fromDate','toDate','careerFilter','inboxFilter','reviewFilter'].includes(id)){
  if(id==='fromDate')fromDate=value
  if(id==='toDate')toDate=value
  if(id==='careerFilter')careerFilter=value
  if(id==='inboxFilter')inboxFilter=value
  if(id==='reviewFilter')reviewFilter=value
  cursor=0;render()
 }
 if(id==='skillJob'){skillRole=e.target.value;render()}})
function cloudCard(full){
 return `<section class="card cloudcard ${full?'big':''}">${header('Beceri bulutu',full?btn('cloudview',cloudList?'Bulut':'Liste',cloudList?'Cloud':'List'):goBtn(4,'Tümünü gör'))}
 <div class="wordTools">${select("skillKind",groupNames,groupSkill,"Beceri türü")}${select('skillJob',[['','Tüm pozisyonlar'],...jobOptions()],skillRole,'Hedef pozisyon')}<div class="seg">${btn('word:total','Aranan','',''+(cloudKey==='total'?'chosen':''))}${btn('word:missing','Eşleşmeyen','',cloudKey==='missing'?'chosen':'')}</div></div>
 ${cloudList&&full?rank(cloudRows(),true):'<div id="cloud"></div>'}
 <div class="caption">${ic('MousePointerClick',16)} Yazı boyutu analiz sayısını gösterir · Ayrıntı için seçin</div></section>`
}
function layoutCloud(){
 const c=$('cloud');if(!c)return
 c.replaceChildren()
 const rows=cloudRows(),W=c.clientWidth,H=c.clientHeight
 if(!rows.length){c.innerHTML=none('Bu dönemde beceri kaydı yok');return}
 const colors=document.body?.classList.contains('dark')?['#95c7ff','#54dfce','#ceadff','#8fe5fc','#bacafa','#89b7ff']:['#0a655e','#036d79','#5946ba','#215cac','#263c71','#087c96']
 const boxes=[],limit=page===4?48:27
 for(const [i,row] of rows.slice(0,limit).entries()){
  let b=document.createElement('button');c.append(b);b.textContent=row.label;b.dataset.do='skill:'+row.label;b.title=row.label+' · '+row[cloudKey]+' analiz'
  b.style.color=colors[i%colors.length]
  let ratio=row[cloudKey]/rows[0][cloudKey]
  let fs=Math.round(12+Math.pow(ratio,.85)*Math.min(W*.087,H*.145,46))
  b.style.fontSize=fs+'px';b.style.fontWeight=i<5?'750':'600'
  while(b.offsetWidth>W-6&&fs>12)b.style.fontSize=--fs+'px'
  let w=b.offsetWidth,h=b.offsetHeight,found=false
  for(let j=0;j<1900;j++){
    let r=2.8*Math.sqrt(j),angle=j*.37+i*1.71
    let x=Math.round(W/2-w/2+Math.cos(angle)*r*W/200),y=Math.round(H/2-h/2+Math.sin(angle)*r*H/200)
    if(x<0||y<0||x+w>W||y+h>H||boxes.some(q=>x<q.x+q.w+3&&x+w+3>q.x&&y<q.y+q.h+2&&y+h+2>q.y))continue
    boxes.push({x,y,w,h});b.style.left=x+'px';b.style.top=y+'px';found=true;break
  }
  if(!found)b.remove()
 }
}
function rank(rows,all=false){
 return '<div class="ranking">'+rows.slice(0,all?rows.length:10).map((r,i)=>`<button data-do="skill:${esc(r.label)}"><span>${i+1}. ${esc(r.label)}</span><i><em style="width:${100*r[cloudKey]/rows[0][cloudKey]}%"></em></i><b>${r[cloudKey]}</b></button>`).join('')+'</div>'+(rows.length?'':none())
}
function skillPage(){
 return `<div class="grid wide">${cloudCard(true)}<section class="card">${header('İlk 10 beceri','','Analiz sayısı · '+(cloudKey==='total'?'Aranan':'Eşleşmeyen'))}${rank(cloudRows())}</section></div>
 <section class="card">${header('CV’de eşleşme durumu','','En sık aranan 8 beceri · Kırmızı bölüm CV’de eşleşmeyenleri gösterir')}${skillData(start,end,'total',skillRole).slice(0,8).map(r=>`<button class="gapLine" data-do="skill:${esc(r.label)}"><b>${esc(r.label)}</b><i><em style="width:${100*r.missing/r.total}%"></em></i><span>${r.missing} / ${r.total} · ${pct(r.missing,r.total)}</span></button>`).join('')||none()}</section>
 <section class="card">${header('Nasıl okunur?')}<p>${live?"Eşleşmeyen sayısı yalnızca analizde eksik olarak işaretlenen terimleri kapsar. Diğerleri doğrulanmış eşleşme sayılmaz.":""} Mesleki beceriler, aktarılabilir beceriler ve diller ayrı sayılır. Bir iletişim ifadesinin CV’de geçmesi, o becerinin kanıtı değildir. Her beceri başarılı analiz başına bir kez sayılır. Aynı ilan tekrar incelenirse yeni bir analiz sayılır. “Eşleşmeyen”, ilanda aranan ancak o CV’de eşleşme bulunamayan becerileri gösterir. Bu ölçüm kişinin bilgi düzeyini kanıtlamaz. Yalnızca sözlükteki beceriler sayılır. Tam sıralama için Liste’yi seçin.</p></section>`
}
function detail(label){
 let r=skillData(start,end,"total",skillRole).find(x=>x.label===label);if(!r)return
 modal(label,`<div class="fig"><strong>${num(r.total)}</strong> analizde arandı</div>${bars([['Eşleşmeyen',r.missing],[live?'Açık olarak işaretlenmedi':'Profilde var',r.total-r.missing]],r.total)}<p>İlgili analizlerin ${pct(r.missing,r.total)} kadarında bu beceri için bir eşleşme bulunamadı.</p><p>Son ${days} gün · Aynı aday birden fazla analiz yapabilir.</p>${btn('theme:'+label,'Eğitim kampanyası tasarla','Megaphone','primary')}`)
}
function bars(items,max){return '<div class="bars">'+items.map(([name,n])=>`<div><div class="row"><span>${esc(name)}</span><b>${num(n)} <small>${pct(n,max)}</small></b></div><i><em style="width:${max?Math.min(n/max*100,100):0}%"></em></i></div>`).join('')+'</div>'}
const median=a=>{let s=[...a].sort((a,b)=>a-b);return s.length?(s[Math.floor((s.length-1)/2)]+s[Math.floor(s.length/2)])/2:0}
const duration=n=>n>=3600000?(n/3600000).toFixed(1)+' sa':n>=60000?Math.round(n/60000)+' dk':(n/1000).toLocaleString('tr-TR',{maximumFractionDigits:1})+' sn'
function quality(){
 return '<div class="quality">'+[['Başarılı analiz',pct(m.ok.length,m.attempts.length),'CircleCheck'],['Medyan analiz süresi',m.ok.length?duration(median(m.ok.map(l=>l.ms))):'—','Clock3'],['Olumlu görüş (4–5)',pct(m.good.length,m.rated.length),'Star'],['Değerlendirme sayısı',m.rated.length,'MessagesSquare']].map(([a,b,c])=>`<div>${ic(c)} ${a}<b>${b}</b></div>`).join('')+'</div>'
}
function ai(){
 let errors=m.period.filter(x=>!x.ok),counts={}
 for(let x of errors)counts[x.err||'Diğer']=(counts[x.err||'Diğer']||0)+1
 let total=0
 return `<div class="grid"><section class="card">${header('Analiz kalitesi','','Başarılı işlem ve aday görüşleri')}${quality()}<p>Yanıt oranı ${pct(m.rated.length,m.ok.length)} · ${num(m.period.reduce((s,l)=>s+l.tokens,0))} token kullanıldı (izlenen işlemler).</p></section>
 <section class="card">${header('Özellik kullanımı','','En az bir başarılı işlem yapan tekil hesaplar')}${bars(Object.entries(kinds).map(([k,name])=>[name,distinct(m.period.filter(l=>l.k===k&&l.ok))]).sort((a,b)=>b[1]-a[1]),distinct(m.period.filter(l=>l.ok)))}</section></div>
 <section class="card">${header('Hata dağılımı · Pareto','','En sık görülen hata kodlarından başlayarak toplam içindeki pay')}${errors.length?`<div class="scroll"><table><thead><tr><th>Hata</th><th>Adet</th><th>Pay</th><th>Birikimli pay</th></tr></thead><tbody>${Object.entries(counts).sort((a,b)=>b[1]-a[1]).map(([k,n])=>`<tr><td>${esc(k)}</td><td>${n}</td><td>${pct(n,errors.length)}</td><td>${pct(total+=n,errors.length)}<i><em style="width:${total/errors.length*100}%"></em></i></td></tr>`).join('')}</tbody></table></div>`:none('Bu dönemde hata yok')}</section>`
}
function avatar(p){return `<span class="avatar">${esc((p?.name||'?').split(' ').map(x=>x[0]).join('').slice(0,2).toLocaleUpperCase('tr'))}</span>`}
const norm=s=>String(s).toLocaleLowerCase('tr').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('ı','i')
function extraFilters(){
 if(page===1)return `<div class="tools extraForm"><label>Kayıt başlangıcı<input type="date" id="fromDate" value="${fromDate}"></label><label>Kayıt bitişi<input type="date" id="toDate" value="${toDate}"></label>${role==='admin'?select('careerFilter',[['','Tüm kariyer durumları'],...states,'Bilinmiyor'],careerFilter,'Kariyer durumu'):''}<b>${m.people.length} aday</b></div>`
 if(page===6)return select('inboxFilter',[['','Tüm talepler'],['message','İletişim formu'],['support','Destek']],inboxFilter,'Talep türü')
 return ''
}
function listing(){
 let choices=page===1?segments:page===2?['Başarılı','Hata']:['Yeni','İnceleniyor','Çözüldü','Kapandı']
 return (page===6?serviceOverview():"")+`<section class="card"> <div class="row"><div class="tools searchbar">${extraFilters()} <input id="search" placeholder="Ad veya kayıt ara" aria-label="Ara" value="${esc(search)}">${select('filter',[['','Tüm durumlar'],...choices],filter,'Filtre')}${select('order',[['new','En yeni'],['old','En eski'],['name','Ada göre']],order,'Sırala')}</div><small id="count"></small></div><div id="results"></div></section>`
}
function fill(){
 const rows=(page===1?m.people:page===2?m.attempts:m.tickets).map(x=>{
   let p=page===1?x:m.by.get(x.u)
   let status=page===1?p.seg:page===2?x.ok?'Başarılı':'Hata':x.state
   return {x,p,status}
 }).filter(({x,p,status})=>(page!==1||((!careerFilter||statusAt(p,clock)===careerFilter)&&(!fromDate||iso(x.t)>=fromDate)&&(!toDate||iso(x.t)<=toDate)))&&(page!==6||!inboxFilter||!!x.mail===(inboxFilter==='message'))&&(!filter||status===filter)&&norm([p?.name,p?.id,x.title,x.owner,x.err,x.id,p?.channel].join(' ')).includes(norm(search))).sort((a,b)=>order==='name'?(a.p?.name||'').localeCompare(b.p?.name||'','tr'):(a.x.t-b.x.t)*(order==='new'?-1:1))
 activeRows=rows;const size=12
 cursor=Math.min(cursor,Math.max(0,Math.ceil(rows.length/size)-1))
 $('count').textContent=rows.length+' kayıt'
 let headings=page===1?['Aday','Segment','Başarılı analiz','Son analiz','İletişim izni']:page===2?['Aday','Durum','Zaman','Süre','Değerlendirme','Skor / 100','Hedef','Kaynak']:['Aday','Durum','Konu','Sorumlu','Öncelik / SLA','Tarih']
 $('results').innerHTML=rows.length?`<div class="scroll"><table><thead><tr>${headings.map(x=>'<th>'+x+'</th>').join('')}</tr></thead><tbody>${rows.slice(cursor*size,(cursor+1)*size).map(({x,p,status})=>`<tr data-do="${page===6?'ticket:'+x.id:'person:'+p.id}"><td><button class="name">${avatar(p)}${esc(p?.name)}</button><small>${p?.is_synthetic?'Sentetik':'Test'} · ${esc(p?.src)} ${x.mail?' · '+esc(x.mail):''}</small></td><td>${badge(status)}</td>${(page===1?[p.hits.length,p.hits.length?dateTR(p.hits[0].t,true):'—',p.allow?'Var':'Yok']:page===2?[dateTR(x.t,true),duration(x.ms),x.ok?(x.rating?x.rating+'/5':'—'):x.err,x.score??'—',x.target_position||'—',x.source||'—']:[x.title,x.owner||'Atanmadı',(x.priority||'Normal')+(overdue(x)?' · Hedef aşıldı':''),dateTR(x.t,true)]).map(a=>'<td>'+esc(a)+'</td>').join('')}</tr>`).join('')}</tbody></table></div><div class="pager">${cursor?iconBtn('prev','ChevronLeft','Önceki'):''} ${cursor+1} / ${Math.ceil(rows.length/size)} ${(cursor+1)*size<rows.length?iconBtn('next','ChevronRight','Sonraki'):''}</div>`:none('Eşleşen kayıt yok')
}
function campaigns(){
 return campaignTable()+`<section class="card">${header('Kampanya taslakları','','Gönderim yapılmaz. Alıcı sayısı kaydetme anını gösterir. Yeniden kaydetmek seçili veri kaynağına göre listeyi günceller. İzinli kitlelerden son beyanı “İş buldum” veya “Ara verdim” olanlar çıkarılır. Bu tercih yeni beyana kadar korunur.')}${m.entries.filter(x=>x.type==='campaign'&&x.state!=='Simülasyon').map(x=>`<button class="item" data-do="campaign:${x.id}">${ic('Megaphone')}<span><b>${esc(x.title)}</b><small>${esc(x.target)} · ${db.events.filter(e=>e.c===x.id).length} kayıtlı alıcı</small></span>${badge('Taslak')}</button>`).join('')||none('Henüz kampanya taslağı yok')}</section>
 <section class="card">${header('İzinli kitleler')}${segments.slice(0,6).map(s=>`<button class="item" data-do="group:${s}"><span>${s}</span><b>${audience(s)} kişi</b>${ic('Plus')}</button>`).join('')}</section>`
}
function audience(s){return m.people.filter(p=>p.allow&&!paused(p,clock)&&p.seg===s&&p.active!==false).length}
function settings(){return research()+preferences()}
function preferences(){
 return backupPanel()+`<section class="card prose"><h2>Veri kaynağı</h2>${live?'<p>Yetkili ekip oturumu açık. Veriler FastAPI üzerinden okunur ve kaydedilir.</p>'+btn('logout','Çıkış yap','LogOut'):'<p>Çevrimdışı örnek veriler kullanılıyor. Bu modda yaptığınız değişiklikler tarayıcınızda saklanır. Gerçek kişisel veri girmeyin. Sunucu bağlantısı için paketteki BASLA.md dosyasına bakın.</p>'+(role==='admin'?btn('reset','Örnek verileri sıfırla','RefreshCw'):'')}
 <h2>Ölçüm kuralları</h2><p>Takvim günleri Türkiye saatine göre hesaplanır. Analiz sayıları yalnızca doğrudan eşleştirmeleri kapsar. Otomatik ilan taramaları dahil değildir.</p>
 <h3>Aday segmentleri</h3>${segments.map((s,i)=>'<p><b>'+s+'</b> · '+['Analiz denemesi görünmeyen yeni hesap','Denedi, başarılı sonuç kaydı yok','Son 30 günde tek başarılı analiz','Son 30 günde en az iki başarılı analiz','Son başarı en az 30 gün önce','Son iki analizi arasında en az 30 gün var ve son analiz güncel','Henüz hesapla ilişkilendirilmemiş kayıt','90 günden eski hesap, görünür analiz kaydı yok','Kapatılmış hesap','Geçmişi korunan arşiv kaydı'][i]+'</p>').join('')}
 <h3>Gizlilik</h3><p>Bulut yalnızca beceri sözlüğünden türetilen günlük toplamları içerir. Bir beceriye tıklamak adayları ifşa etmez. İletişim izni uygulama koşullarından bağımsızdır.</p></section>`
}
function modal(title,body){
 const d=$('modal');d.innerHTML=`<div class="row"><h2>${esc(title)}</h2>${iconBtn('close','X','Kapat')}</div>${body}`
 if(!d.open)d.showModal()
 d.scrollTop=0
}
function person(id){
 const p=allData().by.get(id);if(!p)return
 const events=[...p.items.filter(x=>x.type!=='profile'),...p.logs].sort((a,b)=>b.t-a.t)
 modal('Aday 360°',`<div class="person">${avatar(p)}<div><h2>${esc(p.name)}</h2><p>${dateTR(p.t)} · ${p.pilot?esc(p.state):esc(p.id)}</p></div>${badge(p.seg)}</div>
 <p>İletişim izni ${p.allow?'var':'yok'} · ${esc(p.channel||'İletişim bilgisi yok')}</p>
 <div class="tools">${role==='admin'?btn('edit:'+id,'Düzenle','Pencil'):''}${btn('note:'+id,'Not ekle','Plus')}${btn('help:'+id,'Talep aç','Headphones')}</div>
 ${profileCareer(p)}${infoPerson(p)}<h3>Geçmiş · ${p.hits.length} başarılı analiz</h3>${events.map(x=>`<div class="event"><small>${dateTR(x.t,true)}</small><b>${esc(x.k?kinds[x.k]+' · '+(x.ok?'Başarılı':'Hata'):x.type==='note'?'Not':x.title+' · '+x.state)}</b><p>${esc(x.body||x.err)} ${esc(x.resolution)}${x.rating?' · '+x.rating+'/5':''}</p>${['ticket','review'].includes(x.type)?btn(x.type+':'+x.id,'Talebi aç','','textlink'):''}</div>`).join('')||none('Geçmiş kaydı yok')}`)
}
function field(name,label,value='',req=false,max=120,type='text'){
 return `<label>${label}<input name="${name}" value="${esc(value)}" type="${type}" maxlength="${max}" ${req?'required':''}></label>`
}
const area=(name,title,v,required=true)=>`<label>${title}<textarea name="${name}" maxlength="${name==='resolution'?600:1500}" ${required?'required':''}>${esc(v)}</textarea></label>`
const options=(name,label,values,value)=>`<label>${label}<select name="${name}" required>${values.map(x=>Array.isArray(x)?op(...x,value):op(x,x,value)).join('')}</select></label>`
function editor(type,old={},u='',theme='',group=''){
 const p=m.by.get(u)
 let fields='',title=''
 if(type==='contact'||type==='profile'){
   title=p?'Adayı düzenle':'Aday ekle'
   fields=field('name','Ad veya takma ad',p?.name,true,80)+field('channel','İletişim bilgisi',p?.channel,false,180)+`<label class="check"><input type="checkbox" name="allow" ${p?.linked?"disabled":""} ${p?.allow?'checked':''}> Kampanya iletişimi için izin kaydı var ${p?.linked?'(motordan yönetilir)':''}</label><label class="check"><input type="checkbox" name="archived" ${p?.archived?"checked":""}> Arşivle · geçmiş korunur</label>`
   u=type==='profile'?u:''
 }else if(type==='note'){title='Aday notu';fields=area('body','Not')}
 else if(type==='ticket'){
   title=old.id?'Destek talebi':'Yeni talep'
   fields=(u?'<p>'+esc(m.by.get(u)?.name)+'</p>':options('u','Aday',m.people.map(x=>[x.id,x.name]),''))+field('title','Konu',old.title,true)+area('body','Talep',old.body)+field('owner','Sorumlu',old.owner,false,50)+options('priority','Öncelik',['Acil','Normal','Düşük'],old.priority||'Normal')+options('state','Durum',['Yeni','İnceleniyor','Çözüldü','Kapandı'].slice(Math.max(0,['Yeni','İnceleniyor','Çözüldü','Kapandı'].indexOf(old.state))),old.state)+'<p>İlk yanıt / çözüm hedefi · Acil 2 / 8 saat, normal 8 / 24 saat, düşük 24 / 72 saat. İncelemeye geçiş ilk yanıtı kaydeder.</p>'+(old.first?'<p>İlk yanıt '+dateTR(old.first,true)+'</p>':'')+area('resolution','Çözüm notu',old.resolution,false)
 }else{
   title='Kampanya taslağı'
   fields=field('title','Kampanya adı',old.title||(theme?theme+' için gelişim rehberi':''),true)+options('target','Hedef segment',segments.slice(0,6),old.target||group||'Keşfeden')+'<p id="aud"></p>'+area('body','Mesaj',old.body||(theme?theme+' becerini örnek projelerle geliştirmek ister misin?':''))+'<p>Yalnızca taslak kaydedilir. E-posta gönderilmez.</p>'
 }
 modal(title,`<form id="editor">${fields}<div class="tools">${btn('close','Vazgeç')}<button class="primary">Kaydet</button></div></form>`)
 const form=$('editor')
 if(type==='campaign'){
   const sel=form.elements.namedItem('target')
   sel.onchange=()=>$('aud').textContent=audience(sel.value)+' izinli aday';sel.onchange()
 }
 form.onsubmit=async e=>{
   e.preventDefault()
   const data=Object.fromEntries([...new FormData(form)].map(([k,v])=>[k,v.trim()]))
   if('name'in data){data.allow=p?.linked?p.allow:!!data.allow;data.archived=!!data.archived}
   if(type==='campaign')data.state='Taslak'
   if(type==='ticket'&&data.state!=='Yeni'&&!data.owner)return notify('Sorumlu kişiyi yazın.')
   if(type==='ticket'&&!data.u&&!u)return notify('Önce bir aday oluşturun.')
   if(['title','body','name'].some(k=>k in data&&!data[k]))return notify('Gerekli alanları doldurun.')
   if(['Çözüldü','Kapandı'].includes(data.state)&&!data.resolution)return notify('Çözüm notunu yazın.')
   const submit=form.querySelector('.primary');submit.disabled=true
   try{await save({type,...(u?{u}:{}),...(old.id?{id:old.id,v:old.v}:{}),...data});if(u&&['note','profile'].includes(type)&&m.by.has(u))person(u)}
   catch(error){submit.disabled=false;notify(error.message)}
 }
}
function exportWords(){
 let rows=cloudRows().map(r=>[r.label.replace(/^[=+@-]/,"'$&"),r.total,r.missing,pct(r.missing,r.total)])
 const file=new Blob(['\uFEFF'+[['Beceri','Aranan','Eşleşmeyen','Oran'],...rows].map(x=>x.join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'})
 const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download='Hirelign-beceriler-'+iso(now)+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
}
function quick(){go(1);$('search').focus()}
document.addEventListener('click',async e=>{
 const el=e.target.closest('[data-do]');if(!el)return
 let [action,id]=el.dataset.do.split(':'),item=m?.entries.find(x=>x.id===id),p=m?.by.get(id)
 try{auxClick(action,id);switch(action){
   case 'declare':declare(id);break
   case 'confirmCareer':if(role==='admin'&&!live&&states.includes($('declaration').value)&&db.users.some(x=>x.id===id))await save({type:'career',state:$('declaration').value,title:'Kariyer beyanı',u:id});break
   case 'review':reviewEditor(item);break
   case 'go':go(+id);break
   case 'menu':$('shell').classList.toggle('show');return
   case 'reload':await reload();notify('Veriler yenilendi');break
   case 'logout':logout();break
   case 'quick':quick();break
   case 'close':$('modal').close();break
   case 'person':person(id);break
   case 'skill':detail(id);break
   case 'word':cloudKey=id;render();break
   case 'cloudview':cloudList=!cloudList;render();break
   case 'csv':exportWords();break
   case 'segment':go(1);filter=id;render();break
   case 'next':case 'prev':cursor+=action==='next'?1:-1;fill();break
   case 'edit':editor('profile',p,id);break
   case 'ticket':case 'campaign':case 'contact':editor(action,item,item?.u);break
   case 'help':editor('ticket',{},id);break
   case 'note':editor('note',{},id);break
   case 'theme':editor('campaign',{},'',id);break
   case 'group':editor('campaign',{},'','',id);break
   case 'reset':if(role==='admin'&&!live&&confirm('Eklediğiniz demo kayıtları silinsin mi?')){localStorage.removeItem(keyStore);await reload()}break
 }
 $('shell').classList.remove('show')
 }catch(error){notify(error.message)}
})
document.addEventListener('change',e=>{
 let {id,value}=e.target
 if(id==='period'){days=Number(value);cursor=0;render()}
 if(id==='trend'){trend=value;render()}
 if(id==='filter'||id==='order'){if(id==='filter')filter=value;else order=value;cursor=0;fill()}
})
document.addEventListener('input',e=>{if(e.target.id==='search'){search=e.target.value;cursor=0;fill()}})
document.addEventListener('keydown',e=>{if(db&&can(1)&&!$('modal').open&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();quick()}})
document.addEventListener('pointermove',e=>{
 const tip=$('tip');if(!tip)return
 const point=e.target.dataset?.point
 tip.hidden=!point;tip.textContent=point||''
 if(point){tip.style.top=e.clientY-42+'px';tip.style.left=Math.min(e.clientX+8,innerWidth-165)+'px'}
})
