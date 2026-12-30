'use strict';
const rootURL=new URL('./',document.baseURI),fileMode=location.protocol==='file:';
const baseTag=document.querySelector('base')||document.createElement('base');baseTag.href=rootURL.href;document.head.prepend(baseTag);
const flatFile=document.body.hasAttribute('data-single');
const loginURL=fileMode||['8031','8032'].includes(location.port)?'http://localhost:8000/panel/':'/panel/';
const compact=matchMedia('(prefers-reduced-motion: reduce)');
let current=-1,standard=false,priorFocus=null,controller=null;
const navBox=$('nav'),sheet=$('#panel'),stage=$('#scene'),menuBtn=$('#menu'),authBox=$('#auth');
// The 3D scene ignores input and stops drawing while the menu or a login screen is open.
function paused(){return !navBox.hidden||authBox.open||document.querySelector('#kvkk')?.open}
const heading=$('#hero h1')||Object.assign(document.createElement('h1'),{textContent:'HIRELIGN'});
function urlFor(i){
 if(flatFile||fileMode)return location.href.split('#')[0]+(i<0?'#ana-sayfa':'#'+routes[i]);
 return new URL(i<0?'./':routes[i]+'/',rootURL).href;
}
function getPage(){return routes.indexOf(location.hash.slice(1)||location.pathname.replace(/\/index\.html$|\/$/,'').split('/').pop())}
function setLinks(){
 document.querySelectorAll('.login').forEach(a=>a.href=loginURL);
 document.querySelectorAll('a.route').forEach(a=>{
  a.href=urlFor(+a.dataset.i);if(+a.dataset.i===current)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')
 });
}
function showPage(i,push=true){
 current=i;
 if(push)history.pushState({page:i},'',urlFor(i));
 const reading=i>=0;
 document.title='HIRELIGN · '+(reading?names[i]:'Doğru kapıya doğru anahtarla');
 $('meta[name=description]').content=reading?descriptions[i]:'CV’ni iş ilanıyla karşılaştır, eşleşen yetkinliklerini ve gelişim alanlarını keşfet.';
 stage.hidden=reading||standard;sheet.hidden=!reading;
 if($('#standard'))$('#standard').hidden=reading;
 if(reading){
  heading.replaceWith(Object.assign(document.createElement('span'),{className:'word',textContent:'HIRELIGN'}));
  if(!sheet.querySelector('article')||sheet.querySelector('h1')?.textContent!==names[i])sheet.innerHTML=pages[i];sheet.scrollTop=0;
  sheet.querySelector('h1').focus({preventScroll:true});
 }else{
  if($('#hero .word'))$('#hero .word').replaceWith(heading);
  sheet.replaceChildren()
 }
 setLinks()
}
function menu(open){
 if(open===!navBox.hidden)return;
 navBox.hidden=!open;navBox.inert=!open;stage.inert=sheet.inert=open;
 if($('#standard'))$('#standard').inert=open;
 $('.brand').inert=$('#sound').inert=open;
 menuBtn.setAttribute('aria-expanded',String(open));
 menuBtn.setAttribute('aria-label',open?'Menüyü Kapat':'Menüyü Aç');
 $('#menu span').textContent=open?'Kapat':'Menü';
 $('#menu path').setAttribute('d',open?'M6 2L24 20M24 2L6 20':'M1 7H29M1 15H29');
 if(open){priorFocus=document.activeElement;navBox.querySelector('a').focus()}else (priorFocus?.isConnected?priorFocus:menuBtn).focus({preventScroll:true});
 controller?.resume()
}
menuBtn.onclick=()=>menu(navBox.hidden);
navBox.onclick=e=>{if(e.target===navBox)menu(false)};
function fallback(){
 if(standard)return;
 standard=true;controller=null;$('#loading').hidden=true;$('#flash').style.opacity=0;$('#sound').hidden=true;
 const alt=document.createElement('div');alt.id='standard';
 alt.innerHTML='<h1>HIRELIGN</h1><p>Doğru kapıya doğru anahtarla</p><p>3B deneyim kullanılamıyor. Aşağıdan bir bölüm seçebilirsin.</p>'+navBox.firstElementChild.innerHTML;
 document.body.append(alt);showPage(getPage(),false)
}
$('.brand').onclick=()=>{menu(false);if(standard)showPage(-1);else controller?.home()};
document.addEventListener('click',e=>{
 const a=e.target.closest('a.route,a.back');if(!a||e.metaKey||e.ctrlKey||e.shiftKey)return;
 e.preventDefault();menu(false);
 const i=+a.dataset.i;
 if(standard)showPage(a.classList.contains('back')?-1:i);
 else if(a.classList.contains('back'))controller.returnTo(current);
 else controller.select(i)
});
window.addEventListener('popstate',()=>{menu(false);kvkkBox.close();authBox.close();if(standard)showPage(getPage(),false);else controller?.restore()});
window.addEventListener('keydown',e=>{
 if(authBox.open||kvkkBox.open)return;
 if(!navBox.hidden){
 if(e.key==='Escape'){menu(false);return}
 if(e.key==='Tab'){
 const nodes=[...document.querySelectorAll('[data-open]'),menuBtn,...navBox.querySelectorAll('a')],i=nodes.indexOf(document.activeElement);
 e.preventDefault();nodes[(i+(e.shiftKey?-1:1)+nodes.length)%nodes.length].focus()
 }return}
 if(current>=0&&e.key==='Escape'&&!e.target.closest('form,select'))$('.back').click();
});
// Login and registration: the accounts of the candidate app, on the same server. The token goes to this
// tab's sessionStorage, where the app (/panel/) reads it; it is never put in an address or kept for good.
const authAPI={login:'/api/v1/auth/login',register:'/api/v1/auth/signup',forgot:'/api/v1/auth/forgot',resend:'/api/v1/auth/resend'};
const tokenKey='hirelign.token';
async function authCall(endpoint,body){
 const response=await fetch(endpoint,{method:'POST',credentials:'omit',cache:'no-store',headers:body instanceof URLSearchParams?{}:{'Content-Type':'application/json'},body:body instanceof URLSearchParams?body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
 return {status:response.status,ok:response.ok,data:await response.json().catch(()=>({}))}
}
function authProblem({status,data},login){
 if(data.code==='too_many_attempts'||status===429)return 'Çok fazla deneme yapıldı. Biraz sonra tekrar deneyin.';
 if(data.code==='signup_closed')return 'Bu sunucuda e-posta ile kayıt kapalı. Hesap oluşturulmadı.';
 if(login&&status===401)return 'E-posta adresi, kullanıcı adı veya şifre hatalı.';
 if(status===422)return login?'Bilgilerini kontrol edip tekrar deneyin.':'E-posta adresini ve en az 12 karakterlik şifreni kontrol edin.';
 return 'İşlem tamamlanamadı. Lütfen bağlantınızı kontrol edip tekrar deneyin.'
}
const emailPattern=/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/;
const authChecks={
 email:(v,f)=>!v?'Lütfen e-posta adresinizi girin.':f.dataset.auth==='register'&&!emailPattern.test(v)?'Lütfen geçerli bir e-posta adresi girin.':'',
 password:(v,f)=>!v?'Lütfen şifrenizi girin.':f.dataset.auth==='register'&&v.length<12?'Şifreniz en az 12 karakter olmalıdır.':'',
 confirm:(v,f)=>!v?'Lütfen şifrenizi tekrar girin.':v!==f.elements.password.value?'Şifreler eşleşmiyor.':'',
 kvkk:v=>v?'':'Kaydolmak için KVKK Aydınlatma Metni’ni okuduğunu onaylaman gerekiyor.'
};
// v1.2: KVKK Aydınlatma Metni. Sürüm, aday uygulamasının privacy_policy_version ayarıyla aynı tutulur.
const kvkkBox=$('#kvkk'),kvkkVersion=kvkkBox.dataset.version,kvkkCheck=$('#register-kvkk');
function openKvkk(){kvkkBox.showModal();kvkkBox.querySelector('.body').scrollTop=0;kvkkBox.querySelector('.body').focus()}
authBox.querySelectorAll('[data-kvkk]').forEach(b=>b.onclick=openKvkk);
kvkkBox.querySelectorAll('.close,[data-close-kvkk]').forEach(b=>b.onclick=()=>kvkkBox.close());
kvkkBox.addEventListener('click',e=>{if(e.target===kvkkBox)kvkkBox.close()});
// Metin onaylanmadan kapanırsa odak onay kutusuna gider; böylece ekran okuyucu hatayı okur.
kvkkBox.addEventListener('close',()=>{if(authBox.open&&kvkkCheck.getAttribute('aria-invalid')==='true'&&!kvkkCheck.checked)kvkkCheck.focus()});
authBox.querySelectorAll('form input[name]').forEach(i=>i.setAttribute('aria-invalid','false'));
$('#kvkk-accept').onclick=()=>{kvkkCheck.checked=true;fieldError(kvkkCheck,'');kvkkBox.close();authBox.querySelector('[data-auth=register] .submit').focus()};
function openAuth(screen){
 if(!navBox.hidden)menu(false);
 authBox.querySelectorAll('[data-screen]').forEach(s=>s.hidden=s.dataset.screen!==screen);
 authBox.setAttribute('aria-labelledby',screen+'-title');
 authBox.querySelectorAll('output').forEach(o=>o.replaceChildren());
 if(!authBox.open)authBox.showModal();
 authBox.querySelector('[data-screen="'+screen+'"] input').focus()
}
function fieldError(input,text){
 const note=$('#'+input.id+'-error');
 note.textContent=text;input.setAttribute('aria-invalid',String(!!text))
}
function notConnected(out,text){
 out.replaceChildren(text+' ',Object.assign(document.createElement('a'),{href:loginURL,className:'login',textContent:'Aday uygulamasını aç ↗'}))
}
document.querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>openAuth(b.dataset.open));
authBox.querySelector('.close').onclick=()=>authBox.close();
authBox.addEventListener('click',e=>{if(e.target===authBox)authBox.close()});
authBox.addEventListener('close',()=>{
 authBox.querySelectorAll('input[type=password],input[data-secret]').forEach(i=>{i.value='';i.type='password'});
 authBox.querySelectorAll('.reveal').forEach(b=>{b.setAttribute('aria-pressed','false');b.setAttribute('aria-label','Şifreyi göster');b.textContent='Göster'});
 authBox.querySelectorAll('[aria-invalid]').forEach(i=>fieldError(i,''));kvkkBox.close();
 controller?.resume()
});
authBox.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>openAuth(b.dataset.go));
authBox.querySelectorAll('.reveal').forEach(b=>b.onclick=()=>{
 const input=$('#'+b.getAttribute('aria-controls')),show=input.type==='password';
 input.type=show?'text':'password';input.dataset.secret='';
 b.setAttribute('aria-pressed',String(show));b.setAttribute('aria-label',show?'Şifreyi gizle':'Şifreyi göster');b.textContent=show?'Gizle':'Göster'
});
authBox.querySelectorAll('form input').forEach(i=>i.addEventListener('input',()=>{if(i.getAttribute('aria-invalid')==='true')fieldError(i,'')}));
// The answer is the same whether or not the address has an account.
async function mailLink(endpoint,done){
 const out=$('#login-status'),input=$('#login-email'),email=input.value.trim();
 if(fileMode){notConnected(out,'Bu dosya önizlemesinde istek gönderilemiyor.');return}
 if(!emailPattern.test(email)){fieldError(input,'Önce hesabının e-posta adresini yaz.');input.focus();return}
 out.textContent='İstek gönderiliyor…';
 try{const answer=await authCall(endpoint,{email});out.textContent=answer.ok?done:authProblem(answer,false)}
 catch{out.textContent=authProblem({status:0,data:{}},false)}
}
$('#forgot').onclick=()=>mailLink(authAPI.forgot,'Bu adresle bir hesap varsa şifre sıfırlama bağlantısı gönderildi. E-postanı kontrol et.');
authBox.querySelectorAll('form').forEach(f=>f.onsubmit=async e=>{
 e.preventDefault();const out=f.querySelector('output'),b=f.querySelector('button[type=submit]');
 if(b.disabled)return;
 let first=null;
 for(const input of f.querySelectorAll('input[name]')){
  const name=input.name,value=input.type==='checkbox'?input.checked:name==='password'||name==='confirm'?input.value:input.value.trim(),text=authChecks[name](value,f);
  fieldError(input,text);if(text&&!first)first=input
 }
 out.replaceChildren();
 if(first){if(first===kvkkCheck&&first===f.querySelector('[aria-invalid=true]'))openKvkk();else first.focus();return}
 const login=f.dataset.auth==='login',endpoint=authAPI[f.dataset.auth];
 if(!endpoint||fileMode){notConnected(out,login?'Hesap sistemi bu tanıtım sitesine henüz bağlanmadı. Bilgilerin gönderilmedi ve giriş yapılmadı.':'Hesap sistemi bu tanıtım sitesine henüz bağlanmadı. Bilgilerin gönderilmedi ve hesap oluşturulmadı.');return}
 const email=f.elements.email.value.trim(),password=f.elements.password.value;
 b.disabled=true;out.textContent=login?'Giriş yapılıyor…':'Hesabın oluşturuluyor…';
 try{
  const answer=await authCall(endpoint,login?new URLSearchParams({username:email,password}):{email,password});
  if(login&&answer.data.code==='email_not_verified'){
   const again=Object.assign(document.createElement('button'),{type:'button',className:'link',textContent:'Doğrulama bağlantısını yeniden gönder'});
   again.onclick=()=>mailLink(authAPI.resend,'Doğrulama bağlantısı yeniden gönderildi. E-postanı kontrol et.');
   out.replaceChildren('E-posta adresin henüz doğrulanmadı. ',again);return
  }
  if(!answer.ok){out.textContent=authProblem(answer,login);return}
  // An account opens only with the link in the e-mail: there is no session yet, and none is pretended.
  if(!login){f.elements.password.value=f.elements.confirm.value='';out.textContent='E-posta adresini doğrulaman gerekiyor. Gönderilen bağlantıyı aç, sonra buradan giriş yap.';return}
  if(typeof answer.data.access_token!=='string')throw Error();
  sessionStorage.setItem(tokenKey,answer.data.access_token);
  out.textContent='Giriş yapıldı. Yönlendiriliyorsun…';
  location.href=loginURL
 }catch{out.textContent=authProblem({status:0,data:{}},login)}
 finally{b.disabled=false}
});
document.addEventListener('submit',async e=>{
 if(e.target.closest('#auth'))return;
 e.preventDefault();const f=e.target,b=f.querySelector('button'),out=f.querySelector('output');
 if(b.disabled)return;
 const data=Object.fromEntries(new FormData(f));data.privacy=!!data.privacy;data.allow=!!data.allow;
 for(const name of ['name','email','title','body','privacy']){
  const input=f.elements[name];if(name!=='privacy')data[name]=data[name].trim();
  if(!input.checkValidity()||name!=='privacy'&&data[name].length<input.minLength||name==='email'&&!/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(data.email)){
    out.textContent={name:'Lütfen adınızı ve soyadınızı girin.',email:'Lütfen geçerli bir e-posta adresi girin.',title:'Lütfen en az iki karakter girin.',body:'Lütfen en az beş karakterlik bir mesaj yazın.',privacy:'Lütfen kayıt onayını işaretleyin.'}[name];
    input.focus();return
  }
 }
 if(fileMode){out.textContent='Bu dosya önizlemesinde kayıt yapılamıyor. Formu kullanmak için sunucu sürümünü açın.';return}
 b.disabled=true;out.textContent='Mesajınız gönderiliyor…';
 try{
  const response=await fetch(f.action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),signal:AbortSignal.timeout(15000)});
  if(response.status===429){out.textContent='Çok fazla istek gönderildi. Biraz sonra tekrar deneyin.';return}
  if(response.status===503){out.textContent='Mesajınız kaydedilemedi: iletişim hizmetine şu anda ulaşılamıyor. Lütfen daha sonra yeniden gönderin.';return}
  if(!response.ok)throw Error();
  const result=await response.json();if(!result.receipt)throw Error();
  out.textContent=(f.dataset.mode==='contact'?'Mesajınız':'Talebiniz')+' kaydedildi. Takip numaranız: '+result.receipt;
  f.reset()
 }catch{out.textContent='Kayıt doğrulanamadı. Lütfen bağlantınızı kontrol edip tekrar deneyin.'}
 finally{b.disabled=false}
});
setLinks();
if(!$('#world').getContext('webgl2',{alpha:true,antialias:true,powerPreference:'high-performance'}))fallback();
$('#world').addEventListener('webglcontextlost',fallback);
window.addEventListener('error',()=>{if(!controller)fallback()});
