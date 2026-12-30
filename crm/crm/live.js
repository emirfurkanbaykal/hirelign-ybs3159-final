// The open screen follows the shared database by itself. Every 1.5 s (only while someone is signed in and the
// tab is seen, never two at a time) the snapshot this role may see is read; the page is drawn again only when
// something other than the clock changed. Focus, caret, scrolls, filters, the open dialog and the assistant stay.
const LIVE_EVERY=1500,LIVE_MAX=20000,LIVE_TIMEOUT=12000
let liveTimer,liveRun=null,liveWait=LIVE_EVERY,liveDown=false,liveMark=null,liveMarkOf=null,pointerDown=false,composing=false,liveHidden=[]
const signature=d=>JSON.stringify({...d,clock:0})
function startLive(){stopLive();liveWait=LIVE_EVERY;liveDown=false;liveTimer=setTimeout(liveTick,LIVE_EVERY)}
function stopLive(){clearTimeout(liveTimer);liveRun?.abort();liveRun=null;liveMark=liveMarkOf=null;liveHidden=[];liveNote('')}
function liveNext(ms){clearTimeout(liveTimer);if(token)liveTimer=setTimeout(liveTick,ms)}
async function liveTick(){
 if(!token||!allDb||document.hidden||liveRun)return
 const session=token,seen=allDb,run=liveRun=new AbortController(),limit=setTimeout(()=>run.abort(),LIVE_TIMEOUT)
 let next=null,status=0
 try{
  const r=await fetch(API+'/insights/snapshot',{headers:{Authorization:'Bearer '+session},cache:'no-store',signal:run.signal})
  status=r.status
  if(r.ok)next=await r.json()
 }catch{}finally{clearTimeout(limit);if(liveRun===run)liveRun=null}
 if(token!==session)return // signed out, or somebody else signed in: this answer is not theirs
 if(status===401){logout();notify('Oturumun süresi doldu. Yeniden giriş yapın.');return}
 if(!next){
  liveDown=true;liveState();liveWait=Math.min(liveWait*2,LIVE_MAX);liveNext(liveWait);return
 }
 liveWait=LIVE_EVERY
 if(liveDown){liveDown=false;liveState()}
 if(allDb!==seen)return liveNext(LIVE_EVERY) // a save or a manual refresh was faster and is newer
 if(liveMarkOf!==allDb){liveMark=signature(allDb);liveMarkOf=allDb}
 const mark=signature(next)
 if(liveHidden.length&&!(liveHidden=liveHidden.filter(isHidden)).length)liveNote('') // the filter was opened
 if(mark===liveMark)return liveNext(LIVE_EVERY)
 if(liveBusy())return liveNext(400) // a press, an open list or half a date: a moment later
 const fresh=freshRows(allDb,next)
 keepPlace(()=>applySnapshot(next))
 liveMark=mark;liveMarkOf=allDb
 liveHidden=[...liveHidden,...fresh].filter(isHidden)
 if(fresh.some(isHidden))liveNote(liveHidden.length+' yeni kayıt geldi. Seçili filtre veya dönem bu ekranda göstermiyor.')
 liveNext(LIVE_EVERY)
}
function liveBusy(){
 if(pointerDown||composing)return true
 const at=document.activeElement
 if(!at||!$('shell').contains(at))return false
 if(at.validity?.badInput)return true
 try{return at.matches('select:open,input:open')}catch{return false}
}
// Rows that were not there before: people, requests and analyses.
function freshRows(old,next){
 const had=new Set([...old.users,...old.entries,...old.logs].map(x=>x.id))
 return [...next.users.map(x=>({x,kind:1})),...next.logs.filter(x=>x.k==='analysis').map(x=>({x,kind:2})),...next.entries.filter(x=>x.type==='ticket').map(x=>({x,kind:6}))].filter(({x})=>!had.has(x.id))
}
function isHidden({x,kind}){
 if([1,2,6].includes(page))return kind===page&&!activeRows.some(row=>row.x.id===x.id)
 const owner=kind===1?x:db.users.find(p=>p.id===x.u)
 if(kind===6&&!can(6))return false
 return !owner||(source&&owner.src!==source)||x.t>end||x.t<start
}
function liveNote(text){
 const box=$('liveNote');if(!box)return
 box.hidden=!text;box.replaceChildren()
 if(!text)return
 const words=document.createElement('span'),close=document.createElement('button')
 words.textContent=text;close.type='button';close.textContent='Tamam';close.onclick=()=>{liveHidden=[];liveNote('')}
 box.append(words,close)
}
function liveState(){
 const tag=$('shell').querySelector('.mode');if(!tag)return
 tag.classList.toggle('down',liveDown)
 tag.lastChild.textContent=liveDown?'Bağlantı koptu, yeniden deneniyor':'Bağlı'
}
const SCROLLS='.scroll,nav,aside,.ranking'
function keepPlace(draw){
 const shell=$('shell'),at=shell.contains(document.activeElement)?document.activeElement:null,y=scrollY,bot=$('bot'),inBot=bot?.contains(at)
 const same=el=>[...shell.querySelectorAll('[data-do]')].filter(b=>b.dataset.do===el.dataset.do)
 const place=at&&!inBot?(at.id?{id:at.id}:at.dataset.do?{act:at.dataset.do,n:same(at).indexOf(at)}:null):null
 let caret=null
 try{if(at&&typeof at.selectionStart==='number')caret=[at.selectionStart,at.selectionEnd]}catch{}
 const tops=[...shell.querySelectorAll(SCROLLS)].map(b=>[b.scrollLeft,b.scrollTop]),log=$('turns')?.scrollTop
 draw()
 if(bot&&$('bot'))$('bot').replaceWith(bot)
 if(log&&$('turns'))$('turns').scrollTop=log
 ;[...shell.querySelectorAll(SCROLLS)].forEach((b,i)=>{if(tops[i])[b.scrollLeft,b.scrollTop]=tops[i]})
 scrollTo(0,y)
 const back=inBot?at:place?.id?$(place.id):place?[...shell.querySelectorAll('[data-do]')].filter(b=>b.dataset.do===place.act)[place.n]:null
 if(back&&!$('modal').open){back.focus({preventScroll:true});if(caret)try{back.setSelectionRange(...caret)}catch{}}
}
document.addEventListener('pointerdown',()=>{pointerDown=true},true)
for(const name of ['pointerup','pointercancel','dragend'])document.addEventListener(name,()=>{setTimeout(()=>{pointerDown=false},0)},true)
document.addEventListener('compositionstart',()=>{composing=true})
document.addEventListener('compositionend',()=>{composing=false})
document.addEventListener('visibilitychange',()=>{pointerDown=false;if(document.hidden)clearTimeout(liveTimer);else if(token){liveWait=LIVE_EVERY;clearTimeout(liveTimer);liveTick()}})
