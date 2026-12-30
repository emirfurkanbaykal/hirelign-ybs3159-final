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

const sources=['Organik','LinkedIn','Üniversite','Referans'], startDemo=Date.parse('2026-01-01T00:00+03:00'),endDemo=Date.parse('2026-10-31T23:59:00+03:00')
const products=['CV inceleme','Mülakat koçluğu','Kariyer görüşmesi']
function sample(){
 let seed=3159
 const r=()=> (seed=seed*16807%2147483647)/2147483647, pick=a=>a[Math.floor(r()*a.length)]
 const users=[],logs=[],entries=[],words=[],events=[],orders=[],prices=[220,370,480],used=new Set()
 const names='Merve Ayaz Selin Deniz Ece Doruk Onur Burcu Arda İpek Ada Zeynep Emre Efe Melis Eylül Aslı Kerem Duru Sarp Alara Defne Yusuf Elif Yağmur Öykü Tuna Berk İrem Emir Eda Yiğit Naz Aylin Beste Can Buse Enes Özge Sinan Mert Tolga Pınar İdil Derya İlker Orhan Eren Nehir Sude Sıla Nur Simay Mete Batuhan Bahar Rıza Oğuz Sevgi Yasemin İsmail Ali Ayşe Mehmet'.split(' ')
 const last='Arslan Güneş Kaya Özdemir Şen Demir Yalçın Çelik Kılıç Özcan Uçar Ergin Çınar Aydın Kurt Işık Yıldız Koç Ersoy Çetin Deniz Uysal Güler Çağlar Yılmaz Sönmez Sarı Can Aksoy Acar Özkan Gür Korkmaz Arı Avcı Şahin Sezer Güven Aras Bayram Yalın Kaplan Duman Dursun Polat Ekinci Yavuz Öztürk Mutlu Doğan Keskin Akın Baş Gündüz Çalışkan Tunç Yüce'.split(' ')
 const families=[["Veri analisti", "SQL", "Excel", "Power BI", "DAX", "Power Query", "ETL", "Tableau", "Python", "Pandas", "R", "Analitik düşünme", "Sunum", "Problem çözme"], ["Yazılım geliştirici", "Git", "REST API", "SQL", "JavaScript", "React", "TypeScript", "CSS", "Java", "Spring Boot", "Docker", "Problem çözme", "Takım çalışması", "Zaman yönetimi"], ["İş analisti", "BPMN", "Jira", "Excel", "UML", "SQL", "Confluence", "Postman", "ERP", "SAP", "Power BI", "Aktif dinleme", "Analitik düşünme", "Müzakere"], ["Muhasebe uzmanı", "Excel", "Genel muhasebe", "E-fatura", "Beyanname", "Logo", "Mutabakat", "KDV", "Maliyet muhasebesi", "SAP", "Bütçeleme", "Detaylara dikkat", "Zaman yönetimi", "Analitik düşünme"], ["İK uzmanı", "Excel", "İş hukuku", "Raporlama", "İşe alım", "Mülakat teknikleri", "Aday takibi", "Oryantasyon", "Bordro", "Özlük işleri", "Puantaj", "Aktif dinleme", "İletişim", "Empati"], ["Satış temsilcisi", "CRM", "Teklif hazırlama", "Müşteri takibi", "Saha satışı", "Excel", "Portföy yönetimi", "Pazar araştırması", "Tele satış", "Salesforce", "Ürün tanıtımı", "Müzakere", "İkna", "Aktif dinleme"], ["Dijital pazarlama uzmanı", "Google Analytics", "Excel", "Raporlama", "SEO", "İçerik planlama", "WordPress", "Canva", "Google Ads", "Meta Ads", "A/B testi", "Yaratıcılık", "Analitik düşünme", "Sunum"], ["Lojistik uzmanı", "Excel", "ERP", "Stok takibi", "Depo yönetimi", "WMS", "Envanter", "SAP", "Sevkiyat planlama", "Gümrük işlemleri", "Incoterms", "Planlama", "Problem çözme", "Takım çalışması"], ["Hemşire", "Hasta bakımı", "Enfeksiyon kontrolü", "Hasta güvenliği", "Yara bakımı", "İlaç takibi", "HBYS", "Hasta eğitimi", "Triyaj", "İlk yardım", "Vital bulgu takibi", "Empati", "Stres yönetimi", "Takım çalışması"], ["Sınıf öğretmeni", "Ders planlama", "Sınıf yönetimi", "Ölçme ve değerlendirme", "Materyal tasarımı", "Akıllı tahta", "EBA", "Oyunla öğrenme", "Okuryazarlık", "Farklılaştırılmış öğretim", "Rehberlik", "Empati", "İletişim", "Yaratıcılık"], ["Resepsiyon görevlisi", "Rezervasyon", "Misafir ilişkileri", "Ön büro", "Opera PMS", "Oda planlama", "Faturalama", "Kasa işlemleri", "Kanal yönetimi", "Elektra", "Excel", "İletişim", "Problem çözme", "Stres yönetimi"], ["Üretim mühendisi", "Üretim planlama", "Excel", "Kalite kontrol", "Yalın üretim", "5S", "Kaizen", "SAP", "AutoCAD", "SolidWorks", "Teknik resim", "Analitik düşünme", "Planlama", "Takım çalışması"], ["Grafik tasarımcı", "Photoshop", "Illustrator", "Tipografi", "InDesign", "Baskı hazırlığı", "Renk yönetimi", "Mizanpaj", "Figma", "After Effects", "Premiere Pro", "Yaratıcılık", "Detaylara dikkat", "Zaman yönetimi"], ["Aşçı", "Gıda güvenliği", "Mise en place", "Porsiyonlama", "Sıcak mutfak", "HACCP", "Menü planlama", "Stok takibi", "Soğuk mutfak", "Sunum teknikleri", "Pastacılık", "Takım çalışması", "Zaman yönetimi", "Planlama"], ["Müşteri temsilcisi", "CRM", "Talep yönetimi", "Çağrı yönetimi", "Zendesk", "Şikâyet yönetimi", "Ürün desteği", "Raporlama", "Canlı destek", "E-ticaret", "Sipariş takibi", "Aktif dinleme", "Empati", "İletişim"]]
 const job=families.map(x=>x[0]),stacks=families.map(x=>[x.slice(1,8),x.slice(1,4).concat(x.slice(8,11),x[4])])
 let skillSeed=967
 const draw=()=> (skillSeed=skillSeed*16807%2147483647)/2147483647
 function log(u,k,t,ok,extra={}){logs.push({id:'L'+logs.length,u,k,t,ok,ms:Math.round(900+r()**2*11500),tokens:Math.round(500+r()*2700),err:ok?'':pick(['timeout','llm_unavailable','timeout','invalid_input','file_unreadable']),...extra})}
 for(let i=0;i<800;i++){
   let name;do{name=pick(names)+' '+pick(last)}while(used.has(name));used.add(name)
   let id='H'+(1001+i),t=startDemo+Math.floor((r()**.74*303+r()*.8)*DAY),src=pick([...sources,'Organik','LinkedIn']),role=Math.floor(r()*5),type=pick([0,0,0,1,1,2,2,3,4,5])
   const sector=Math.floor(draw()*families.length)
   users.push({id,name,t,src,allow:r()<.71,active:true,job:job[sector]})
   const track=draw()<.56?0:1, pair=stacks[sector], depth=draw()*.38
   const cv=new Set()
   for(const [i,k] of pair[track].entries())if(draw()<[.93,.84,.72,.62,.48,.36,.28][i]+depth-.14)cv.add(k)
   for(const k of pair[1-track])if(draw()<.19)cv.add(k)
   const extras=families[sector].slice(-3).concat(['İngilizce','Almanca','Fransızca'])
   for(const [n,k] of extras.entries())if(draw()<[.58,.52,.5,.57,.16,.09][n])cv.add(k)
   if(r()<.09)continue
   log(id,'cv',t+3000,true)
   let tries=[1,2,4,6,9,3][type],fail=r()<.07,age=(endDemo-t)/DAY
   for(let j=0;j<tries;j++){
     let wait=j===0?r()**3*.8:type===5?j*2+r():j/tries*Math.min(130,age)*(.8+r()*.35),time=t+60000+wait*DAY
     if(time>endDemo)continue
     const ok=!fail&&r()>.045,eligible=ok&&r()>.25
     log(id,'analysis',time,ok,{eligible,rating:ok&&r()<.4?pick([1,2,3,4,4,5,5,5,5,5]):null})
     if(!ok)continue
     if(eligible&&r()<.6&&time+120000<=endDemo)log(id,'opt',time+120000,r()>.045)
     if(r()<.54&&time+620000<=endDemo){log(id,'interview',time+360000,true);if(r()<.6)log(id,'feedback',time+620000,true)}
     // Diğer metrikler v2 ile karşılaştırılabilsin diye eski rastgele sayı akışını koru.
     for(let z=0;z<[11,12,11,9,10][role];z++)if(r()<(z===[0,8,0,-1,-1][role]?.87:z===[8,9,8,6,7][role]?.6:.46))r()
     const analysisID=logs.findLast(x=>x.k==='analysis').id
     const spec=pair[draw()<.82?track:1-track]
     const needed=spec.filter((k,i)=>i===0||draw()<[1,.85,.75,.68,.56,.43,.32][i])
     if(needed.length<3)for(const k of spec)if(!needed.includes(k)&&needed.length<3)needed.push(k)
     for(const [n,k] of extras.entries())if(draw()<[.48,.33,.24,[.53,.62,.45,.12,.23,.28,.48,.48,.06,.08,.86,.35,.25,.09,.22][sector],sector===10?.39:.035,sector===10?.17:.014][n])needed.push(k)
     for(const k of needed)words.push([iso(time),k,1,+!cv.has(k),src,job[sector],id,analysisID])
     if(r()<.34){
       let prod=pick([0,1,1,2]),lines=[[prod,1,prices[prod]]];if(prod!==0&&r()<.23)lines.push([0,1,prices[0]])
       orders.push({id:'S'+(10001+orders.length),u:id,t:time,lines,state:r()<.05?'İptal':'Tamamlandı',refund:0})
     }
   }
 }
 const issues=[['CV dosyası okunamıyor','PDF seçtiğimde dosya hatası alıyorum.'],['Analiz bekliyor','Sonuç ekranına geçemedim.'],['Ön yazı indirilemiyor','Dosya boş görünüyor.'],['Hesap doğrulama','Doğrulama bağlantımın süresi doldu.'],['Mülakat provası','Soru listesi yüklenmiyor.'],['İlan metni','İlanı yapıştırdım ancak devam edemiyorum.']]
 for(let i=0;i<154;i++){
   const p=pick(users),t=i<16?endDemo-r()*Math.min(5*DAY,endDemo-p.t):p.t+r()*(endDemo-p.t),[title,body]=pick(issues)
   let first=t+r()**2*16*3600000,resolved=first+r()*38*3600000
   if(i<9)first=resolved=endDemo+1
   if(i>=9&&i<16)resolved=endDemo+1
   entries.push({id:'T'+(1001+i),type:'ticket',title,body,u:p.id,t,owner:first>endDemo?'':pick(['Bora','Lara','Arda']),priority:i===0?'Acil':pick(['Normal','Normal','Acil','Düşük']),first:first>endDemo?null:first,resolved:resolved>endDemo?null:resolved,state:first>endDemo?'Yeni':resolved>endDemo?'İnceleniyor':r()<.7?'Kapandı':'Çözüldü',resolution:resolved>endDemo?'':'Sorun giderildi, adaya bilgi verildi.'})
 }
 ;['İlk ilanını incele','SQL atölyesi','Yaz stajı hazırlığı','CV yenileme','Mülakat haftası','Yeni mezun buluşması'].forEach((title,i)=>{
   let t=startDemo+[57,115,146,210,263,288][i]*DAY,id='K'+i
   entries.push({id,type:'campaign',title,state:'Simülasyon',t,body:'Etkinlik daveti',target:'İzinli hesaplar'})
   for(let p of users)if(p.allow&&p.t<t&&r()<.55)events.push({u:p.id,c:id,t,click:r()<.42?t+3600000*r()*12:null})
 })
 // İsteğe bağlı durum beyanları; olaylar ve yanıtlar ayrı saklanır.
 for(const u of users){
  const hits=logs.filter(x=>x.u===u.id&&x.k==='analysis'&&x.ok).sort((a,b)=>a.t-b.t)
  if(!hits.length)continue
  let t=hits[0].t+draw()*2*DAY
  while(t<endDemo){
   if(draw()<.62){
    const elapsed=(t-hits[0].t)/DAY, v=draw(), hired=elapsed>35?Math.min(.39,elapsed/410):0
    const state=v<hired?'İş buldum':v<hired+.085?'Ara verdim':v<hired+.22?'Mülakattayım':v<hired+.51?'Başvurdum':'İş arıyorum'
    entries.push({type:'career',id:'B'+entries.length,t,u:u.id,state,title:'Kariyer beyanı'})
    if(state==='İş buldum'||state==='Ara verdim')break
   }
   t+=(22+draw()*25)*DAY
  }
 }
 const eligibleEvents=events.filter(e=>{
   const last=entries.filter(x=>x.type==='career'&&x.u===e.u&&x.t<=e.t).at(-1)
   return !['İş buldum','Ara verdim'].includes(last?.state)
 })
 for(const e of eligibleEvents.filter(x=>x.click).sort((a,b)=>a.click-b.click))
   for(const l of logs)if(l.u===e.u&&l.ok&&l.k==='analysis'&&l.t>=e.click&&l.t<e.click+30*DAY)l.c=e.c
 return {users,logs,entries,words,events:eligibleEvents,orders,prices}
}

const data=sample();delete data.orders;delete data.prices;require('fs').writeFileSync(__dirname+'/seed.json',JSON.stringify(data))