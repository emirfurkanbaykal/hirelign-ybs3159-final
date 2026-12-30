
const roles={admin:'CRM yöneticisi',marketing:'Pazarlama uzmanı',support:'Destek uzmanı'}
const access={admin:[12,0,1,2,3,4,5,6,7,8,9,10,11],marketing:[0,3,4,7,8,9],support:[12,0,1,2,6,8]}
labels.push(['Kullanım yoğunluğu','Layers'],['Hizmet simülasyonu','BriefcaseBusiness'],['Kariyer sonuçları','Target'],['CV talepleri','BriefcaseBusiness'])
let role='admin',source='',end=live?Date.now():endDemo,start=midnight(end)-29*DAY,clock=end,previous,activeRows=[],rfMode=false,rfChoice=-1,collapse=false,compare=true
const can=n=>access[role].includes(n)&&!(live&&n===10)
const stampDay=s=>Date.parse(s+'T00:00:00+03:00')
const sum=(a,f)=>a.reduce((v,x)=>v+f(x),0)
const money=n=>n.toLocaleString('tr-TR',{style:'currency',currency:'TRY',maximumFractionDigits:2})
const valid=o=>o.state==='Tamamlandı'&&gross(o)>o.refund
const gross=o=>sum(o.lines,l=>l[1]*l[2])
const net=o=>valid(o)?gross(o)-o.refund:0
const windows=(x,a=start,b=end)=>x.t>=a&&x.t<=b
const isOpen=x=>['Yeni','İnceleniyor'].includes(x.state)
function sliceData(a,b){
 const users=db.users.filter(p=>p.t<=b&&(!source||p.src===source)),ids=new Set(users.map(p=>p.id))
 const entries=db.entries.filter(x=>x.t<=b&&(!source||ids.has(x.u)||x.type==='campaign'))
 const logs=db.logs.filter(l=>l.t<=b&&ids.has(l.u))
 const result=measure({users,logs,entries},b,Math.round((midnight(b)-a)/DAY)+1)
 result.open=result.tickets.filter(isOpen)
 result.tickets=result.tickets.filter(x=>windows(x,a,b))
 result.orders=(db.orders||[]).filter(x=>windows(x,a,b)&&(ids.has(x.u)||!source))
 result.period=result.period.filter(x=>x.t>=a)
 result.first=result.users.filter(p=>p.hits.length&&windows(p.hits.at(-1),a,b))
 result.active=result.users.filter(p=>p.hits.some(x=>x.t>=a))
 result.repeats=result.active.filter(p=>p.hits.filter(x=>x.t>=a).length>1)
 result.done=result.tickets.filter(x=>x.resolved&&x.resolved<=b)
 result.open=result.tickets.filter(isOpen)
 return result
}
const namesK=['Başarılı analiz','Aktif aday','İlk sonucu alan','Analiz / aktif aday','Tekrar oranı','Başarı oranı','Açık talep','Ort. çözüm']
function values(d){
 let n=d.active.length
 return [d.ok.length,n,d.first.length,n?d.ok.length/n:null,n?d.repeats.length/n*100:null,d.attempts.length?d.ok.length/d.attempts.length*100:null,d.open.length,d.done.length?sum(d.done,x=>x.resolved-x.t)/d.done.length:null]
}
function prettyK(n,i){return n==null?'—':i===7?duration(n):([4,5].includes(i)?'%':'')+n.toLocaleString('tr-TR',{maximumFractionDigits:2})}
function summary(){
 const v=values(m),old=values(previous)
 return '<div class="kpis">'+v.map((n,i)=>{
 if(role==='marketing'&&i>=6)return ''
 const l=old[i],diff=l&&n!=null?(n/l-1)*100:null
 return `<button class="metric card color${i%4}" data-do="formula:${i}"><span class="row">${namesK[i]}<i>${ic(['FileText','Users','Target','Activity','TrendingUp','CircleCheck','Headphones','Clock3'][i],17)}</i></span><strong>${prettyK(n,i)}</strong><span class="sub">${compare&&l!=null?`<b class="${(i>=6?-1:1)*diff<0?'down':'up'}">${diff==null?'—':(diff>=0?'↑ ':'↓ ')+pct(Math.abs(diff),100)}</b> Önceki ${prettyK(l,i)}`:'Karşılaştırma yok'}</span></button>`
 }).join('')+'</div>'
}
function formula(i){
 modal(namesK[i],`<div class="fig"><strong>${prettyK(values(m)[i],i)}</strong></div><p>${['Doğrudan başlatılan ve başarıyla biten analizlerin sayısı. İlan taramaları hariç.','Dönemde en az bir başarılı analiz yapan benzersiz aday.','Görülebilen geçmişte ilk başarılı analizi seçilen döneme düşen kişi.',m.ok.length+' başarılı analiz ÷ '+m.active.length+' aktif aday.',m.repeats.length+' en az iki sonuç alan kişi ÷ '+m.active.length+' aktif aday.',m.ok.length+' tamamlanan ÷ '+m.attempts.length+' analiz denemesi.','Seçilen dönemde açılmış, şu anda yeni veya incelemede olan talepler.',m.done.length+' talebin açılıştan çözüme kadar geçen ortalama süresi. Dönemde açılan ve dönem sonuna kadar çözülenler.'][i]}</p><p>Kaynak · ${i<6?'usage_logs / doğrudan analiz':'crm_entries / destek kayıtları'} · ${iso(start)} – ${iso(end)}</p>`)
}
function allData(){const src=source;source='';try{return sliceData(startDemo,clock)}finally{source=src}}
function matchStats(){
 const ids=new Set(m.users.map(x=>x.id))
 const scanned=db.scans.filter(x=>ids.has(x.u)&&x.t>=start&&x.t<=end)
 const scored=m.ok.filter(x=>Number.isFinite(x.score))
 const avg=scored.length?(sum(scored,x=>x.score)/scored.length).toLocaleString('tr-TR',{maximumFractionDigits:1}):'—'
 return '<div class="notice"><b>Otomatik tarama · '+scanned.length+' &nbsp; / &nbsp; Skorlu analiz · '+scored.length+' &nbsp; / &nbsp; Ortalama uyum · '+avg+'</b><p>Tarama olayları kullanım ve beceri hesaplarına girmez. Puanı olmayan sonuçlar ortalamaya katılmaz.</p></div>'
}
function render(){
 cloudObserver?.disconnect()
 if(!can(page))page=0
 days=Math.round((midnight(end)-start)/DAY)+1
 m=[1,7,8].includes(page)?allData():sliceData(start,end)
 previous=sliceData(start-days*DAY,start-1)
 compare=start-days*DAY>=(startDemo)
 const nav=[[0,1,12,6,7],[11,3,4,2,5],[10,8]]
 $('shell').classList.toggle('compact',collapse)
 $('shell').innerHTML=`<div id="shade" data-do="menu"></div><aside><div class="brand"><img src="logo.svg" alt="Hirelign"><span>CRM</span></div><nav>${nav.map((ids,n)=>'<small>'+['Çalışma alanı','Analitik','Yönetim'][n]+'</small>'+ids.filter(can).map(i=>`<button title="${labels[i][0]}" data-do="go:${i}" class="${page===i?'selected':''}">${ic(labels[i][1],19)}<span>${labels[i][0]}</span>${i===6?'<b>'+m.open.length+'</b>':''}</button>`).join('')).join('')}</nav><div class="account">${btn('collapse',collapse?'':'Menüyü daralt',collapse?'ChevronRight':'ChevronLeft')}${live?iconBtn('logout','LogOut','Çıkış'):''}</div></aside>
 <main><div class="top">${iconBtn('menu','Menu','Menü')}<b>${labels[page][0]}</b><span class="mode">${ic('Database',15)}${live?'Bağlı':'Sentetik veri'}</span>${live?esc(roles[role]):select('role',Object.entries(roles),role,'Rol önizlemesi')}${iconBtn('reload','RefreshCw','Yenile')}${iconBtn('themeToggle','Sparkles','Tema değiştir')}</div>
 <div class="wrap"><div class="row dataRibbon"><div class="tools">${select('originMode',[['all','Tüm kayıtlar'],['seed','Sentetik'],['test','Test']],originMode,'Kayıt türü')}<strong>${db.users.length} aday</strong><small>${db.users.filter(x=>x.is_synthetic).length} sentetik · ${db.users.filter(x=>!x.is_synthetic).length} test</small></div><a target="_blank" href="/test/">Formları aç ↗</a></div>${!page?hero():`<div class="row pageTitle"><h1>${labels[page][0]}</h1><div class="tools">${page===1?btn('peopleCSV','CSV','Download')+(role==='admin'?btn('contact','Aday ekle','Plus','primary'):''):page===6?btn('ticket','Talep oluştur','Plus','primary'):page===7?btn('campaign','Taslak oluştur','Plus','primary'):page===4?btn('csv','CSV indir','Download'):''}</div></div>`}
 ${[0,2,3,4,5,6,9,10,11,12].includes(page)?filters():page===1?'<p>Güncel adaylar · Tüm kaynaklar</p>':''}
 ${page===2?matchStats():""}${[overview,listing,listing,analytics,skillPage,ai,listing,campaigns,settings,rfPage,null,outcomes,reviewPage][page]()}
 <footer>Hirelign · ${live?'Ortak veritabanı · Test ortamı':'Sunum senaryosu · Ocak–Ekim 2026 · Yalnızca bu tarayıcı'}</footer></div></main>${botPanel()}`
 if($('cloud')){cloudObserver=new ResizeObserver(layoutCloud);cloudObserver.observe($('cloud'));layoutCloud()}
 if($('results'))fill()
 scene()
}
function filters(){
 return `<section class="card filters"><div class="tools"><label>Dönem${select('range',[['custom','Özel tarih'],['7','Son 7 gün'],['30','Son 30 gün'],['90','Son 90 gün'],['all','Tüm dönem']],periodName,'Dönem')}</label>
 ${['İlk gün','Son gün'].map((x,i)=>`<label>${x}<input type="date" id="d${i}" value="${iso(i?end:start)}" min="${iso(startDemo)}" max="${iso(clock)}"></label>`).join('')}
 ${'<label>Edinim kanalı'+select('source',[['','Tüm kanallar'],...sources],source,'Kanal')+'</label>'}
 ${btn('clear','Sıfırla','RefreshCw','textlink')}</div><p>${days} gün · ${compare?('Önceki dönem '+dateTR(start-days*DAY)+' – '+dateTR(start-DAY)):'Önceki dönem tam gözlenmedi'}${page===6?' · Açılış tarihine göre':''}</p></section>`
}
let periodName=live?'30':'m9'
function hero(){
 return `<div class="intro"><div><small>HIRELIGN &nbsp; / &nbsp; ${roles[role].toLocaleUpperCase('tr')}</small><h1>${role==='admin'?'Aday yolculuğu':role==='support'?'Destek merkezi':'Etkileşim raporu'}</h1></div>${goBtn(role==='admin'?11:role==='support'?6:3,role==='admin'?'Kariyer sonuçları':role==='support'?'Talepleri incele':'Yaşam döngüsü')}</div>`
}
function overview(){return executive()}
function feature(){
 return '<section class="card">'+header('Özellik kullanımı','','Tekil aday · başarılı işlemler')+bars(Object.entries(kinds).map(([k,name])=>[name,distinct(m.period.filter(l=>l.k===k&&l.ok))]).sort((a,b)=>b[1]-a[1]),distinct(m.period.filter(l=>l.ok)))+'</section>'
}
function latency(){return '<section class="card">'+header('Analiz süresi')+bars([['3 sn altı',m.ok.filter(l=>l.ms<3000).length],['3–8 sn',m.ok.filter(l=>l.ms>=3000&&l.ms<8000).length],['8 sn ve üstü',m.ok.filter(l=>l.ms>=8000).length]],m.ok.length)+'</section>'}
function ring(items){
 const palette=['#167f75','#15ad9c','#efa54d','#8763d8'],n=sum(items,x=>x[1]);let pos=0
 if(!n)return none()
 return `<div class="donut"><div style="background:conic-gradient(${items.map(([k,v],i)=>palette[i]+' '+pos+'% '+(pos+=v*100/n)+'%').join(',')})"><strong>${n}</strong></div><div>${items.map(([s,v],i)=>`<p><i style="background:${palette[i]}"></i>${s} <b>${v} · ${pct(v,n)}</b></p>`).join('')}</div></div>`
}
function supportDonut(){
 return role==='marketing'?latency():'<section class="card">'+header('Talep durumları',goBtn(6,'Destek'),'Dönemde açılanların güncel durumu')+ring(['Yeni','İnceleniyor','Çözüldü','Kapandı'].map(s=>[s,m.tickets.filter(t=>t.state===s).length]))+'</section>'
}
function newReturning(){return '<section class="card">'+header('Aday dağılımı','','İlk başarılı sonucun tarihine göre')+ring([['İlk kez',m.first.length],['Geri gelen',m.active.length-m.first.length]])+'</section>'}
function funnel(){
 const rows=m.steps,n=rows[0],w=v=>n?300*v/n:0
 return `<section class="card">${header('Aktivasyon hunisi','','İlk 7 günü tamamlanan yeni hesaplar')}${!n?none('Yedi günlük gözlem süresi dolan kayıt yok'):`<div class="funnel"> <svg viewBox="0 0 320 260" role="img" aria-label="Aktivasyon hunisi">${rows.map((v,i)=>{let a=w(v)/2,b=w(rows[i+1]??v)/2,y=i*66;return `<polygon points="${160-a},${y} ${160+a},${y} ${160+b},${y+60} ${160-b},${y+60}" fill="${['#143f4d','#14697a','#1f9499','#20856e'][i]}"/>${a+b>44?`<text x="160" y="${y+37}" text-anchor="middle" fill="white" font-size="21" font-weight="bold">${v}</text>`:''}`}).join('')}</svg><div>${rows.map((v,i)=>`<div><b>${['Kayıt','İlk deneme','İlk sonuç','İkinci sonuç'][i]}</b><small>${v} kişi · ${pct(v,n)}</small></div>`).join('')}</div></div><p>${n-rows[1]} kişi denemedi. ${rows[1]-rows[2]} kişi denedi ancak sonuç alamadı.</p>`}</section>`
}

const regions=[
 ['15+ gün · 5+',1,2,5,5,'Kariyer durumu ve iletişim izni uygunsa geri bildirim isteyin.'],
 ['4–14 gün · 4+',3,4,4,5,'İleri mülakat provası önerin.'],
 ['0–3 gün · 4+',5,5,4,5,'Gönüllü ürün testine davet edin.'],
 ['15+ gün · 3–4',1,2,3,4,'İş arayışının sürüp sürmediğini sorun.'],
 ['8–14 gün · 3',3,3,3,3,'Hedef role uygun bir eğitim önerin.'],
 ['0–7 gün · 2–3',4,5,2,3,'Kayıtlı ilan özelliğini tanıtın.'],
 ['15+ gün · 1–2',1,2,1,2,'İzin varsa güncel fırsatları paylaşın.'],
 ['8–14 gün · 1–2',3,3,1,2,'Yeni ilan eklemeyi hatırlatın.'],
 ['4–7 gün · 1',4,4,1,1,'İkinci analiz için rehber sunun.'],
 ['0–3 gün · 1',5,5,1,1,'İlk sonuç raporunun nasıl okunacağını gösterin.']]
function scores(p,ref=end){
 const items=rfMode?m.orders.filter(o=>o.u===p.id&&valid(o)):p.hits.filter(x=>x.t>=midnight(ref)-89*DAY&&x.t<=ref)
 if(!items.length)return {idx:-1}
 const gap=(midnight(ref)-midnight(Math.max(...items.map(x=>x.t))))/DAY
 const r=gap<=3?5:gap<=7?4:gap<=14?3:gap<=30?2:1,f=Math.min(5,items.length),val=rfMode?sum(items,net):0
 return {r,f,gap,val,moneyScore:val>2000?5:val>1200?4:val>700?3:val>350?2:1,idx:regions.findIndex(([,a,b,c,d])=>a<=r&&r<=b&&c<=f&&f<=d)}
}
let rfGroup=''
function rfPage(){
 const all=m.people.filter(p=>!rfGroup||p.seg===rfGroup).map(p=>({...p,...scores(p)})),list=all.filter(p=>p.idx===rfChoice).sort((a,b)=>b.val-a.val)
 return `<section class="card">${header('Kullanım yoğunluğu · R/F',(live||role!=='admin')?'':select('rfmode',[['use','Başarılı analizler'],['sales','Hizmet simülasyonu']],rfMode?'sales':'use','Ölçüm'),'Referans günü '+iso(end)+(rfMode?' · Dönem siparişleri':' · Son 90 günün başarılı analizleri'))}<div class="tools"><label>Yaşam döngüsü ${select('rfGroup',[['','Tüm segmentler'],...segments],rfGroup,'Yaşam döngüsü segmenti')}</label><p>Hücrelerde son işlemden geçen gün ve işlem adedi gösterilir.</p></div><div class="mapgrid"><div><p>F · İşlem sıklığı ↑</p><div class="rf">${regions.map(([name,a,b,c,d],i)=>`<button data-do="rf:${i}" class="zone z${i} ${rfChoice===i?'marked':''}" style="grid-area:${6-d}/${a}/${7-c}/${b+1}">${name}<b>${all.filter(p=>p.idx===i).length}</b></button>`).join('')}</div><p>R · Son işlem yakınlığı → &nbsp; 1 — 2 — 3 — 4 — 5</p>${btn('rf:-1','İşlemsiz · '+all.filter(p=>p.idx===-1).length,'','textlink')}</div><div><h2>${regions[rfChoice]?.[0]||'İşlemsiz'} · ${list.length}</h2><p>${regions[rfChoice]?.[5]||'Gözlem aralığında geçerli işlemi olmayanlar puanlanmaz.'}</p><div class="rfList">${list.map(p=>`<button class="item" data-do="${role==='admin'?'person:'+p.id:'rf:'+rfChoice}"><span>${esc(role==='admin'?p.name:p.id.slice(0,8))}</span>${p.r?'R'+p.r+' F'+p.f+(rfMode?' M'+p.moneyScore:''):''}</button>`).join('')||none()}</div></div></div>
 <p>R puanı 5’ten 1’e doğru 0–3, 4–7, 8–14, 15–30 ve 31+ gün. F puanı 1, 2, 3, 4, 5+ işlem. ${rfMode?'M sınırları 350, 700, 1.200 ve 2.000 TL. Üst sınır dahildir. Liste net tutara göre sıralanır.':'Ücretsiz analizlerde parasal değer hesaplanmaz.'} Bunlar proje için seçilen eşiklerdir. R/F kullanım haritası dönem sonundan geriye 90 günü kapsar. Kayıt geçmişi daha kısaysa yalnızca mevcut günler gözlenir.</p></section>`
}
function cohort(){
 let data=new Map(),month=t=>{let d=new Date(t+offset);return d.getUTCFullYear()*12+d.getUTCMonth()}
 for(const p of m.users){
   const first=p.hits.at(-1)
   if(!first||first.t<start)continue
   let k=month(first.t)
   if(!data.has(k))data.set(k,[])
   data.get(k).push(new Set(p.hits.map(x=>month(x.t))))
 }
 const len=Math.min(10,month(end)-month(start)+1)
 return `<section class="card">${header('Aylık geri dönüş','','İlk başarılı analiz ayına göre · M0 başlangıç ayı')}${!data.size?none():`<div class="scroll"><table class="heat"><thead><tr><th>İlk ay</th>${Array.from({length:len},(_,i)=>'<th>M'+i+'</th>').join('')}</tr></thead><tbody>${[...data].sort((a,b)=>a[0]-b[0]).map(([k,set])=>`<tr><th>${new Date(2026,k%12,1).toLocaleString('tr-TR',{month:'long'})}</th>${Array.from({length:len},(_,i)=>{
 let hits=set.filter(x=>x.has(k+i)).length,partial=k+i===month(end)&&month(end+DAY)===month(end)||k===month(start)&&iso(start).slice(-2)!=='01'
 return k+i>month(end)?'<td>Gözlenmedi</td>':`<td style="background:rgba(57,141,237,${.07+.43*hits/set.length})">${pct(hits,set.length)}<small>${hits}/${set.length}${partial?' · Kısmi':''}</small></td>`
 }).join('')}</tr>`).join('')}</tbody></table></div>`}<p>Aynı kişi bir ayda bir kez sayılır. Bağlı modda yalnızca kayıt başlangıcı gözlenebilen hesaplar kullanılır.</p></section>`
}
function analytics(){return `<div class="grid">${funnel()}<section class="card">${header('Yaşam döngüsü','','Dönem sonu · 30 günlük hareket')}${bars(segments.map(s=>[s,m.people.filter(p=>p.seg===s).length]).filter(a=>a[1]),m.people.length)}</section></div>${rfPage()}${cohort()}<div class="grid">${feature()}${latency()}</div>`}
function overdue(t){return isOpen(t)&&((!t.first&&clock-t.t>sla(t)[0]*3600000)||clock-t.t>sla(t)[1]*3600000)}
const sla=t=>t.priority==='Acil'?[2,8]:t.priority==='Düşük'?[24,72]:[8,24]
let reviewFilter=''
const reviewStates=['Bekliyor','İnceleniyor','Tamamlandı','İptal']
function reviewPage(){
 const list=m.entries.filter(x=>x.type==='review'&&x.t>=start)
 return `<div class="kpis">${reviewStates.map(s=>'<div class="card metric">'+s+'<strong>'+list.filter(e=>e.state===s).length+'</strong></div>').join('')}</div><section class="card">${header('CV inceleme talepleri',select('reviewFilter',[['','Tüm durumlar'],...reviewStates],reviewFilter,'Durum'),'Başvuru tarihine göre · Kayıt açmak için satırı seçin')}${list.filter(x=>!reviewFilter||x.state===reviewFilter).map(x=>{
 const p=m.by.get(x.u)
 return `<button class="item" data-do="review:${x.id}">${avatar(p)}<span><b>${esc(p?.name)} · ${esc(x.title)}</b><small>${dateTR(x.t,true)} · ${p?.is_synthetic?'Sentetik':'Test'} · ${esc(x.owner||'Atanmadı')} · ${esc(x.id)}</small></span>${badge(x.state)}</button>`
 }).join('')||none('Seçilen aralıkta talep yok')}</section>`
}
function reviewEditor(x){
 if(!x||x.type!=='review')return
 const p=m.by.get(x.u),index=reviewStates.indexOf(x.state)
 modal('CV inceleme talebi',`<p>${esc(p.name)} · ${esc(p.channel)}</p><b>${esc(x.title)}</b><p>${esc(x.body)}</p><form id="reviewForm">${field('owner','Sorumlu',x.owner||'',false,50)}${options('state','Durum',index>1?[x.state]:reviewStates.slice(index),x.state)}${area('resolution','Sonuç veya iptal gerekçesi',x.resolution,false)}<button class="primary">Kaydet</button></form>`)
 $('reviewForm').onsubmit=async e=>{
  e.preventDefault()
  const form=Object.fromEntries(new FormData(e.target))
  if(form.state!=='Bekliyor'&&!form.owner.trim())return notify('Sorumlu girin.')
  if(reviewStates.indexOf(form.state)>1&&!form.resolution.trim())return notify('Sonuç veya iptal gerekçesi girin.')
  try{await save({type:'review',u:x.u,id:x.id,v:x.v,title:x.title,body:x.body,...form})}catch(err){notify(err.message)}
 }
}
function campaignTable(){
 
 return `<section class="card">${header('Kampanya sonuçları','','Simülasyon · 30 gün içinde başarılı analiz · ROI için maliyet ve gelir yok')}<div class="scroll"><table><thead><tr><th>Kampanya</th><th>Ulaşılan</th><th>Tıklayan</th><th>Dönüşen</th><th>Oran</th><th>ROI</th></tr></thead><tbody>${m.entries.filter(x=>x.type==='campaign'&&x.state==='Simülasyon').map(x=>{
 const rows=db.events.filter(e=>e.c===x.id),n=distinct(db.logs.filter(l=>l.c===x.id))
 return `<tr><td>${esc(x.title)}<small>${dateTR(x.t)}${x.t+30*DAY>clock?' · Kısmi':''}</small></td><td>${distinct(rows)}</td><td>${distinct(rows.filter(x=>x.click))}</td><td>${n}</td><td>${pct(n,distinct(rows))}</td><td>—</td></tr>`
 }).join('')}</tbody></table></div><p>Yalnızca izinli kişilere simüle edilir. Her analiz son uygun tıklamaya bağlanır. Dönüşüm oranının paydası ulaşılan tekil adaylardır.</p></section>`
}
function backupPanel(){return `<section class="card prose"><h2>Yetkiler ve yöntem</h2><p>Yönetici tüm modülleri yönetir. Destek uzmanı aday geçmişini inceleyebilir, not ve talep yazabilir. Pazarlama uzmanı toplu sonuçlar ile kampanya taslaklarına erişir. ${live?'Yetki API tarafından kontrol edilir.':'Çevrimdışı rol değişimi bir sunum simülasyonudur.'}</p><p>Yaşam döngüsü kuralları Amplitude Lifecycle yaklaşımından uyarlanmıştır. Kullanım sıklığı ve son işlem zamanı için dersin 10 bölgeli R/F haritası ayrıca gösterilir. Eşikler iş kuralıdır.</p>${!live&&role==='admin'?'<div class="tools">'+btn('backup','JSON yedeği','Download')+'<label>Yedek yükle <input type="file" id="restore" accept=".json"></label></div>':''}</section>`}
function download(filename,str){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([str]));a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
}
function dateRange(v){
 periodName=v;end=clock
 if(v==='all')start=startDemo
 else if(v.startsWith('m')){
   let i=+v.slice(1);start=Date.UTC(2026,i,1)-offset;end=Math.min(clock,Date.UTC(2026,i+1,1)-offset-1)
 }else if(v!=='custom')start=midnight(clock)-(+v-1)*DAY
 render()
}
function infoPerson(p){
 const hist=[...(db.orders||[]).filter(x=>x.u===p.id&&role==='admin').map(o=>({t:o.t,title:o.state+' · '+money(net(o))})),...(db.events||[]).filter(x=>x.u===p.id&&role==='admin').map(x=>({t:x.t,title:'Kampanya · '+db.entries.find(c=>c.id===x.c)?.title+(x.click?' · Tıkladı':'')}))]
 const bought=(db.orders||[]).filter(o=>o.u===p.id&&valid(o))
 const score=scores(p,page===1?clock:end)
 return `<p>${score.r?'R'+score.r+' · F'+score.f+(rfMode?' · M'+score.moneyScore:'')+' · '+regions[score.idx][0]:'Gözlem aralığında işlem yok'}</p><p>${esc(p.job||'')} · ${esc(p.src||'Doğrudan')} · Son sonuç ${p.hits.length?dateTR(p.hits[0].t):'—'}</p>${!live&&role==='admin'?`<p>Hizmet simülasyonu · ${bought.length} sipariş · ${money(sum(bought,net))}</p>`:''}${hist.length?'<details><summary>Kampanya geçmişi</summary>'+hist.sort((a,b)=>b.t-a.t).map(x=>'<p>'+dateTR(x.t)+' · '+esc(x.title)+'</p>').join('')+'</details>':''}`
}

function auxClick(action,id){
 if(action==='collapse'){collapse=!collapse;render()}
 if(action==='themeToggle'){document.body.classList.toggle('dark');render()}
 if(action==='clear'){source='';reviewFilter='';dateRange(live?'30':'m9')}
 if(action==='formula')formula(+id)
 if(action==='rf'){rfChoice=+id;render()}
 if(action==='peopleCSV'&&can(1)){
 const escape=x=>'"'+String(x).replace(/^[=+\-@\s]/,"'$&").replaceAll('"','""')+'"'
 download('Adaylar.csv','\uFEFF'+[['Kod','Ad','Segment','Analiz','İzin'],...activeRows.map(({p})=>[p.id,p.name,p.seg,p.hits.length,p.allow?'Var':'Yok'])].map(a=>a.map(escape).join(';')).join('\r\n'))
 }
}
document.addEventListener('change',async e=>{
 const {id,value}=e.target
 if(id==='role'&&!live&&access[value]){role=value;rfGroup="";groupSkill='Mesleki';rfMode=false;rfChoice=-1;skillRole='';go(0)}
 if(id==='range'&&value!=='custom')dateRange(value)
 if(id==='source'){source=value;cursor=0;render()}
 if(id==='rfGroup'){rfGroup=value;rfChoice=-1;render()}
 if(id==='rfmode'){rfMode=value==='sales';rfChoice=-1;render()}
 if(id==='d0'||id==='d1'){
   const a=stampDay($('d0').value),b=Math.min(clock,stampDay($('d1').value)+DAY-1)
   if(!(a<=b)||a<(startDemo)){notify('Tarih aralığını kontrol edin.');render();return}
   start=a;end=b;periodName='custom';cursor=0;render()
 }
} )
let disposeArt=null
function scene(){
 if(disposeArt)disposeArt()
 const el=$('orb'),T=window.THREE
 if(!el||!T)return
 try{
 const renderer=new T.WebGLRenderer({alpha:true,antialias:true})
 const space=new T.Scene(),camera=new T.PerspectiveCamera(40,1.65,.1,100)
 camera.position.z=6
 const shape=new T.Group(),geo=new T.TorusGeometry(1.55,.024,8,128),materials=[]
 for(let i=0;i<19;i++){
  let material=new T.MeshBasicMaterial({color:new T.Color('#51e7e0').lerp(new T.Color('#91a2ff'),i/18)})
  materials.push(material);let ring=new T.Mesh(geo,material);ring.rotation.x=i*.085;ring.rotation.z=i*.15;ring.scale.y=.56;shape.add(ring)
 }
 space.add(shape);renderer.setSize(560,340,false);el.replaceChildren(renderer.domElement)
 let frame;function draw(ms){shape.rotation.z=ms*.00015;shape.rotation.y=.6;renderer.render(space,camera)
 if(!matchMedia('(prefers-reduced-motion: reduce)').matches)frame=requestAnimationFrame(draw)}
 draw(1000);disposeArt=()=>{cancelAnimationFrame(frame);geo.dispose();materials.forEach(m=>m.dispose());renderer.dispose();disposeArt=null}
 }catch{}
}
function serviceOverview(){
 const replied=m.tickets.filter(t=>t.first),resolved=m.tickets.filter(t=>t.resolved)
 return '<div class="kpis">'+[['Açık',m.open.length],['Hedefi aşan açık',m.open.filter(overdue).length],['Zamanında ilk yanıt',pct(replied.filter(t=>t.first-t.t<=sla(t)[0]*3600000).length,replied.length)],['Zamanında çözüm',pct(resolved.filter(t=>t.resolved-t.t<=sla(t)[1]*3600000).length,resolved.length)]].map(([k,v])=>'<div class="card metric">'+k+'<strong>'+v+'</strong></div>').join('')+'</div>'
}
const normalizeAsk=s=>s.toLocaleLowerCase('tr').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('ı','i').replace(/[^a-z0-9]+/g,' ').trim()
function answer(raw){
 const q=normalizeAsk(raw),months='ocak subat mart nisan mayis haziran temmuz agustos eylul ekim kasim aralik'.split(' ')
 const found=months.map((x,i)=>q.split(' ').some(t=>t===x||t===x+'da'||t===x+'de'||t===x+'ta'||t===x+'te'||t===x+'in'||t===x+'un'||t===x+'i'||t===x+'u')?i:-1).filter(i=>i>=0)
 let a=start,b=end
 const min=startDemo
 const year=Number(q.match(/\b20\d\d\b/)?.[0]||iso(clock).slice(0,4))
 if(/net kar|brut|karlilik|tahmin|en cok satan|en az|hangi aday|adaylarin ad/.test(q))return 'Bu kırılımı hesaplayamıyorum. Aşağıdaki örneklerden birini deneyebilirsin.'
 if(found.length>1||/karsilastir|kiyasla|gecen ay|bu ay|dun|bugun|hafta|son \d+|yillik/.test(q))return 'Tek bir ay yaz veya panelde tarih aralığını seçip sor.'
 if(found.length){
  a=Date.UTC(year,found[0],1)-offset;b=Date.UTC(year,found[0]+1,1)-offset-1
  if(a<min||a>clock)return 'Bu ay için tam veri yok. Kapsam '+iso(min)+' – '+iso(clock)+'.'
  b=Math.min(b,clock)
 }else if(/\b20\d\d\b/.test(q))return 'Yılla birlikte ayı da yazabilirsin.'
 if(/\b\d{1,2}\b/.test(q)||sources.some(s=>q.includes(normalizeAsk(s))))return 'Gün veya kanal bazında sormak için panel filtrelerini ayarla ve soruyu tekrar yaz.'
 const d=sliceData(a,b),tag=iso(a)+' – '+iso(b)+' · '+(source||'Tüm kanallar')+'\n'
 const deny='Bu rapor mevcut rol veya veri modunda kullanılamıyor.'
 if(/satis|ciro|gelir|siparis|kazanc/.test(q)){
  if(!can(10))return deny
  const paid=d.orders.filter(valid)
  return tag+'Hizmet simülasyonu · Net satış '+money(sum(paid,net))+'. '+paid.length+' geçerli sipariş. İptaller hariç, iadeler düşüldü.'
 }
 if(/talep|destek|bilet/.test(q)){
  if(!can(6))return deny
  return tag+d.tickets.length+' talep açıldı. Bunların '+d.open.length+' tanesi mevcut durumda açık.'
 }
 if(/uyum skoru|ortalama uyum|otomatik tarama/.test(q)){
   if(!can(2))return deny
   const scored=d.ok.filter(l=>Number.isFinite(l.score)),ids=new Set(d.users.map(x=>x.id))
   const count=db.scans.filter(x=>ids.has(x.u)&&x.t>=a&&x.t<=b).length
   return tag+'Otomatik tarama '+count+' · Ortalama uyum '+(scored.length?(sum(scored,x=>x.score)/scored.length).toLocaleString('tr-TR',{maximumFractionDigits:1})+' / 100 ('+scored.length+' analiz)':'için puan yok')
 }
 if(/cv taleb|inceleme talep|cv inceleme/.test(q)){
  if(!can(12))return deny
  const rev=d.entries.filter(x=>x.type==='review'&&x.t>=a)
  return tag+rev.length+' CV inceleme talebi, '+rev.filter(x=>x.state==='Bekliyor').length+' bekliyor.'
 }
 if(/is bul|yerles|kariyer/.test(q)){
  if(!can(11))return deny
  const z=careerData(d,b)
  return tag+z.n+' hesapta '+z.known+' güncel beyan var. '+z.hired+' kişi iş bulduğunu bildirdi. Güncel beyanlardaki pay '+pct(z.hired,z.known)+'.'
 }
 if(/beceri|teknoloji|aranan|eksik|eslesme/.test(q)){
  if(!can(4))return deny
  const k=/acik|eksik|eslesme|karsilanma/.test(q)?'missing':'total'
  const job=skillRole
  const g=/soft|aktarilabilir|sosyal/.test(q)?'Aktarılabilir':/\bdil/.test(q)?'Dil':/teknik|mesleki/.test(q)?'Mesleki':groupSkill;const before=groupSkill;groupSkill=g;const top=skillData(a,b,k,job).slice(0,3);groupSkill=before
  return tag+g+' · '+(job||'Tüm pozisyonlar')+' · '+(k==='total'?'En çok aranan':'En çok eşleşmeyen')+' beceriler (analiz sayısı)\n'+(top.map(r=>r.label+' · '+num(r[k])).join('\n')||'Kayıt yok.')
 }
 if(/mulakat/.test(q))return tag+num(d.period.filter(x=>x.k==='interview'&&x.ok).length)+' başarılı mülakat provası.'
 if(/kayit|yeni aday|uye/.test(q))return tag+num(d.recent.length)+' yeni aday kaydoldu.'
 if(/ilk (sonuc|analiz)/.test(q))return tag+num(d.first.length)+' aday ilk başarılı analizini aldı.'
 if(/tekrar/.test(q))return tag+'Tekrar oranı '+pct(d.repeats.length,d.active.length)+' · '+d.active.length+' aktif adaydan '+d.repeats.length+' kişi birden fazla başarılı analiz yaptı.'
 if(/analiz|aktif|basari|kac aday/.test(q))return tag+num(d.active.length)+' aktif aday, '+num(d.ok.length)+' başarılı analiz. '+num(d.attempts.length)+' denemede başarı oranı '+pct(d.ok.length,d.attempts.length)+'.'
 return 'Analiz, aktif aday, yeni kayıt, tekrar oranı veya mülakat sayısını sorabilirsin. Dönem belirtmezsen panel tarihlerini kullanırım.'
}
function botPanel(){
 const prompts=['Kaç aday analiz yaptı?',...(can(12)?['Kaç CV inceleme talebi var?']:[]),...(can(11)?['Kaç kişi iş buldu?']:[]),...(can(4)?['En çok hangi beceri eşleşmedi?']:[]),...(can(10)?['Ekim ayında net satış ne kadar?']:[]),...(can(6)?['Kaç destek talebi açıldı?']:[])]
 return `<details id="bot"><summary>${ic('Sparkles',18)} CRM Asistanı</summary><div class="botBox"><div class="row"><b>Hirelign · CRM Asistanı</b><button type="button" id="botClose" aria-label="Kapat">×</button></div><small>Kural tabanlı · ${live?'Bağlı veri':'Sentetik veri'}</small><div id="turns" role="log" aria-live="polite"><p>Hangi göstergeyi inceleyelim? Ay belirtmezsen seçili dönemi kullanırım. Kanal filtresi geçerlidir.</p></div><div class="suggest">${prompts.map(q=>'<button type="button" data-ask>'+q+'</button>').join('')}</div><form id="botForm"><input id="ask" maxlength="180" required autocomplete="off" aria-label="CRM sorusu" placeholder="Örn. Eylülde kaç analiz yapıldı?"><button class="primary">Sor</button></form></div></details>`
}
function sendAsk(){
 const input=$('ask'),raw=input.value.trim(),log=$('turns')
 if(!raw)return
 for(const [i,msg] of [raw,answer(raw)].entries()){
  const p=document.createElement('p');p.textContent=msg;p.className=i?'reply':'question';log.append(p)
 }
 input.value='';log.scrollTop=log.scrollHeight;input.focus()
}
document.addEventListener('submit',e=>{if(e.target.id==='botForm'){e.preventDefault();sendAsk()}})
document.addEventListener('click',e=>{
 if(e.target.id==='botClose')$('bot').open=false
 if(e.target.closest('[data-ask]')){$('ask').value=e.target.textContent;sendAsk()}
})
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('bot')?.open)$('bot').open=false})

const states=['İş arıyorum','Başvurdum','Mülakattayım','İş buldum','Ara verdim']
const hues=['#4388df','#8274cd','#d68b34','#0a977e','#bc7292','#98a7b3']
const latest=(p,b)=>p.items.find(x=>x.type==='career'&&x.t<=b)
const paused=(p,b)=>p.hold||states.slice(3).includes(latest(p,b)?.state)
function statusAt(p,b){
 const x=latest(p,b)
 return x&&x.t>=midnight(b)-59*DAY&&states.includes(x.state)?x.state:'Bilinmiyor'
}
function careerData(d,b){
 const rows=d.users.filter(p=>!p.archived&&p.active!==false)
 const counts=[...states,'Bilinmiyor'].map(s=>rows.filter(p=>statusAt(p,b)===s).length)
 return {rows,counts,n:rows.length,known:rows.length-counts[5],hired:counts[3]}
}
function distribution(z){
 return '<div class="dist">'+z.counts.map((n,i)=>'<span style="background:'+hues[i]+';width:'+100*n/(z.n||1)+'%"></span>').join('')+'</div><div class="legend">'+z.counts.map((n,i)=>'<div><i style="background:'+hues[i]+'"></i>'+(states[i]||'Bilinmiyor')+'<b>'+num(n)+'</b><small>'+pct(n,z.n)+'</small></div>').join('')+'</div>'
}
function careerTile(){
 const z=careerData(m,end)
 return `<section class="card careerTile">${header('Kariyer durumu',goBtn(11,'Ayrıntılar'),'Dönem sonu · Son 60 günlük beyanlar')}${distribution(z)}<div class="caption">${z.known} / ${z.n} hesapta güncel beyan var.</div></section>`
}
function profileCareer(p){
 if(role!=='admin'||p.pilot)return ''
 const l=latest(p,clock)
 return `<div class="notice"><b>Kariyer durumu · ${statusAt(p,clock)}</b><p>${l?'Son beyan '+iso(l.t)+' · '+esc(l.state):'Henüz beyan yok.'} ${paused(p,clock)?'İş arama kampanyaları durduruldu.':''}</p>${live?'':btn('declare:'+p.id,'Aday beyanını simüle et','Pencil','textlink')}</div>`
}
function declare(id){
 if(live||role!=='admin'||!db.users.some(p=>p.id===id))return
 modal('Kariyer durumu',`<p>Demo adayı · ${iso(clock)} tarihli yeni beyan. Eski beyanlar korunur.</p><p>İş arama süreciniz hangi aşamada?</p><div class="tools">${select('declaration',states,states[0],'Kariyer beyanı')}${btn('confirmCareer:'+id,'Beyanı kaydet','Plus','primary')}</div><p>İş buldum veya Ara verdim seçilirse yeni bir beyana kadar iş arama kampanyaları durur.</p>`)
}
function outcomes(){
 const z=careerData(m,end),unknown=z.n-z.known
 const passive=z.rows.filter(p=>p.seg==='Pasifleşen')
 const unknownPassive=passive.filter(p=>statusAt(p,end)==='Bilinmiyor').length
 const vals=[['Güncel beyan',pct(z.known,z.n),z.known+' / '+z.n+' hesap'],['İş buldum',num(z.hired),'Son durumu bu olanlar'],['Beyanlarda pay',pct(z.hired,z.known),z.hired+' / '+z.known+' güncel yanıt'],['Bilinmiyor',num(unknown),'Beyan yok veya eski']]
 return `<div class="notice"><b>${iso(end)} itibarıyla kariyer durumu</b><p>Son 60 takvim günündeki en yeni beyan kullanılır. Başlangıç tarihi bu anlık dağılımı değiştirmez. Arşiv, pilot ve kapalı hesaplar hariçtir. Yanıt verenler bütün adayları temsil etmeyebilir.</p></div>
 <div class="kpis">${vals.map(([k,n,s])=>'<div class="card metric">'+k+'<strong>'+n+'</strong><small>'+s+'</small></div>').join('')}</div>
 <div class="grid"><section class="card">${header('Beyan dağılımı','','Tüm açık hesaplar')}${distribution(z)}</section>
 <section class="card">${header('Hareketsizlik ne anlatıyor?',goBtn(3,'Yaşam döngüsü'),'Pasifleşen '+passive.length+' hesap')}${bars([...states,'Bilinmiyor'].map(s=>[s,passive.filter(p=>statusAt(p,end)===s).length]),passive.length||1)}<p>${unknownPassive} kişinin güncel durumu bilinmiyor. Bu kişileri kayıp veya işe yerleşmiş saymıyoruz.</p></section></div>
 <section class="card">${header('Kullanım ve kariyer durumu',goBtn(1,'Adaylar'),'Satırlar kullanım davranışını, sütunlar adayın son güncel beyanını gösterir.')}<div class="scroll"><table class="cross"><thead><tr><th>Yaşam döngüsü</th>${[...states,'Bilinmiyor','Toplam'].map(s=>'<th>'+s+'</th>').join('')}</tr></thead><tbody>${segments.map(s=>{
  const a=z.rows.filter(p=>p.seg===s)
  return !a.length?'':'<tr><th>'+s+'</th>'+[...states,'Bilinmiyor'].map(k=>{const n=a.filter(p=>statusAt(p,end)===k).length;return '<td style="background:rgba(16,164,143,'+(.02+.52*n/a.length)+')">'+n+'</td>'}).join('')+'<td><b>'+a.length+'</b></td></tr>'
 }).join('')}</tbody></table></div><p>Renk yoğunluğu satır içindeki payı gösterir. Bu tablo Hirelign’ın işe yerleşmeye neden olduğunu göstermez.</p></section>
 <section class="card">${header('İletişim kararı',goBtn(7,'Kampanyalar'))}<p>Son beyanı “İş buldum” veya “Ara verdim” olan ${z.rows.filter(p=>paused(p,end)).length} hesap için iş arama kampanyaları durur. Beyan eskise bile yeniden arama beyanı olmadan iletişim başlamaz. Kampanya ekranı her zaman güncel izinleri kullanır.</p></section>`
}
function research(){
 return `<section class="card prose">${header('Ölçüm rehberi','','Kaynaklar ve Hirelign’a özgü kararlar')}
 <h3>01 · Kullanım</h3><p><a href="https://amplitude.com/docs/analytics/charts/lifecycle/lifecycle-interpret" target="_blank" rel="noopener">Amplitude Lifecycle</a> davranışa göre ayrım yapar. Biz başarılı doğrudan CV analizini esas alıyoruz. 30 gün, R/F için 90 gün ve haritadaki puanlar proje varsayımıdır. Hareketsizlik, işsizlik veya müşteri kaybı anlamına gelmez.</p>
 <h3>02 · Kariyer sonucu</h3><p><a href="https://www.dol.gov/agencies/eta/performance/performance-indicators" target="_blank" rel="noopener">WIOA performans göstergeleri</a> istihdamı belirli takip dönemlerinde ölçer. Hirelign resmî WIOA oranını hesaplamaz. Son 60 gün için son geçerli öz beyanı kullanır. İş buldum payının paydası güncel beyanlar, kapsamanın paydası açık hesaplardır. <a href="https://aapor.org/wp-content/uploads/2022/11/AAPOR_Reassessing_Survey_Methods_Report_Final.pdf" target="_blank" rel="noopener">AAPOR</a> yanıtlamama kaynaklı yanlılığı açıklar. Yanıtlamayanların sonucu bilinmez.</p>
 <h3>03 · Beceriler</h3><p><a href="https://esco.ec.europa.eu/en/classification/skill" target="_blank" rel="noopener">Avrupa Komisyonu · ESCO</a> aktarılabilir becerileri ve dilleri ayrı ele alır. Üç görünüm yerel bir uyarlamadır. Resmî kod eşlemesi yapılmadı. İlan ve CV metinleri beceri kanıtı değildir.</p>
 <p>${live?'Beceri terimleri başarılı analizlerle ilişkilidir. Test başvuruları kendiliğinden analiz oluşturmaz.':'15 meslek, her birinde iki örnek ilan profili. İlan sıklıkları ve kariyer beyanları senaryodur. Gerçek iş gücü piyasasına genellenemez.'}</p></section>`
}
function executive(){
 const z=role==='admin'?careerData(m,end):null
 const v=values(m),old=values(previous)
 const keys=role==='support'?[6,7,0,5]:[1,0,4,5]
 const series=[m.ok,m.ok,m.first,m.active,m.repeats,m.attempts,m.open,m.done]
 const widgets=keys.map(i=>{
  const data=series[i],n=Math.min(14,days),points=Array(n).fill(0)
  if(i===0||i===1||i===6){
   const sets=points.map(()=>new Set())
   for(const x of data){let j=Math.min(n-1,Math.floor((midnight(x.t)-start)*n/(days*DAY)));if(j>=0){points[j]++;sets[j].add(x.u)}}
   if(i===1)sets.forEach((s,j)=>points[j]=s.size)
  }
  const max=Math.max(1,...points)
  return `<button class="card metric pulse" data-do="formula:${i}"><span class="row">${namesK[i]}${ic(['FileText','Users','Target','Activity','TrendingUp','CircleCheck','Headphones','Clock3'][i],17)}</span><strong>${prettyK(v[i],i)}</strong>${max&&n>1&&points.some(Boolean)?'<span class="spark" title="Dönem içindeki dağılım · '+n+' zaman dilimi">'+points.map(x=>'<i style="height:'+Math.max(4,x*100/max)+'%"></i>').join('')+'</span>':''}<small>${compare&&old[i]!=null?'Önceki dönem  '+prettyK(old[i],i):'Önceki dönem yok'}</small></button>`
 }).join('')
 const lead=role==='support'?supportDonut():role==='admin'?careerTile():feature()
 return `<div class="kpis">${widgets}</div><div class="grid focusGrid"><section class="card">${header('Kullanım eğilimi',select('trend',[['analysis','Analizler'],['users','Adaylar']],trend,'Seri'),'Günlük · Başarılı işlemler')}${line()}</section>${lead}</div>
 <section class="signal"><div><small>${z?'KARİYER TAKİBİ':role==='support'?'DESTEK TAKİBİ':'ADAY HAREKETİ'}</small><h2>${z?z.hired+' kişi iş bulduğunu bildirdi.':role==='support'?m.open.filter(overdue).length+' açık talep hizmet hedefini aştı.':m.repeats.length+' aday tekrar analiz yaptı.'}</h2><p>${z?'Güncel beyanlarda pay '+pct(z.hired,z.known)+' · '+z.known+' yanıt · '+(z.n-z.known)+' hesabın durumu bilinmiyor.':role==='support'?'Önce geciken talepleri kontrol edin.':'Dönem içinde en az iki başarılı analiz.'}</p>${goBtn(z?11:role==='support'?6:3,'Ayrıntıları incele')}</div><div id="orb" aria-hidden="true">${Array.from({length:12},(_,i)=>'<i style="transform:rotate('+i*14+'deg)"></i>').join('')}</div></section>
 <div class="grid">${funnel()}${role==='support'?latency():cloudCard(false)}${newReturning()}${role==='admin'?supportDonut():role==='support'?feature():latency()}</div><details class="card extra"><summary>Tüm performans göstergeleri</summary>${summary()}</details>`
}
login()
if(typeof location!=='undefined'&&location.search==='?art=1'){
 const lib=document.createElement('script');lib.src='https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js';lib.referrerPolicy='no-referrer';lib.onload=scene;document.head.append(lib)
}
