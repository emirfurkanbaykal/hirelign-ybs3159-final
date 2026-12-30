'use strict';
let progress=0,goal=0,active=-1,elapsed=0,mouse=new V(),par=new V(),time=0,hit=-1,ctx,sound=false;
let index=0,focusAmount=0,travel=0,queued=-1,reduce=compact.matches;
const lastDoor=names.length-1;
let state='INTRO',last=performance.now(),frameId=0,slow=0,transition=null,wait=0;
let wheelSum=0,lastWheel=0,locked=false,finger=null,snapTimer;
const enter=$('#enter'),prev=$('#prev'),next=$('#next'),controls=$('#controls'),flash=$('#flash');
const ray=new T.Raycaster(),pointer=new T.Vector2();
function resting(){return state==='DOOR_EXPLORATION'&&active<0&&!paused()}
function wake(){if(!frameId&&!paused()&&current<0&&!standard&&!document.hidden){last=performance.now();frameId=requestAnimationFrame(frame)}}
function stationary(){return ['INTRO','DOOR_EXPLORATION','CONTENT_PAGE'].includes(state)}
function refresh(){
 let ready=state==='DOOR_EXPLORATION',intro=state==='INTRO'||state==='FALLING_DOORS'&&goal===0;
 labels.hidden=tips.hidden=controls.hidden=!ready;scrollBtn.hidden=!intro;
 $('#count').textContent=ready?'0'+(index+1):'01';$('#total').textContent=ready?'0'+names.length:'02';
 $('#progress').style.width=(ready?(index+1)/names.length*100:50+50*progress)+'%';
 enter.querySelector('strong').textContent=names[index];enter.querySelector('small').textContent='KAPI 0'+(index+1)+' / 0'+names.length;
 enter.setAttribute('aria-label',names[index]+' · Kapıyı Aç');
 tips.textContent=matchMedia('(pointer:coarse)').matches?'Girmek için dokun':'Girmek için tıkla';
 next.disabled=index===lastDoor;prev.setAttribute('aria-label',index?'Önceki Kapı':'Ana Sayfaya Dön');
 hit=-1;cv.style.cursor='default';if(state!=='FALLING_DOORS')finger=null
}
function settle(i){
 index=i;focusAmount=progress=goal=1;travel=i;transition=null;state='DOOR_EXPLORATION';active=-1;elapsed=0;
 refresh();
 if(queued>=0){if(i===queued){queued=-1;openDoor()}else move(queued)}
 else enter.focus({preventScroll:true,focusVisible:false})
}
function move(i){
 if(i<0){state='CAMERA_TRANSITION';transition={from:travel,to:0,amount:focusAmount,target:0,t:0,duration:.76};refresh();wake();return}
 if(i>lastDoor)return;
 index=i;state='CAMERA_TRANSITION';transition={from:travel,to:i,amount:focusAmount,target:1,t:0,duration:focusAmount<1?1.02:.87};
 refresh();wake()
}
function openDoor(){
 if(!resting())return;
 active=index;elapsed=0;state='DOOR_OPENING';refresh();tone(587,.048,.7);tone(880,.03,.45,.94);tone(1175,.033,1.35,1.28);wake()
}
function fallTo(t){
 clearTimeout(snapTimer);goal=clamp(t);state='FALLING_DOORS';refresh();wake()
}
function increment(dir){
 if(paused()||current>=0||standard||queued>=0)return;
 if(state==='INTRO'&&dir>0)fallTo(1);
 else if(state==='FALLING_DOORS')fallTo(dir>0?1:0);
 else if(resting())move(index+dir)
}
function select(i){
 if(current===i)return;
 clearTimeout(snapTimer);locked=false;
 if(current>=0){returnTo(current,i);return}
 if(active>=0){
  if(active===i&&state==='DOOR_OPENING')return;
  queued=i;state='RETURN_TRANSITION';wake();return
 }
 queued=i;
 if(progress<1)fallTo(1);
 else if(resting()&&index===i){queued=-1;openDoor()}
 else move(i)
}
function returnTo(i,dest=-1){
 if(current<0)return;
 showPage(-1);queued=dest;index=travel=active=i;transition=null;
 progress=goal=focusAmount=1;elapsed=4.32;state='RETURN_TRANSITION';flash.style.opacity=1;refresh();wake()
}
function reset(){
 clearTimeout(snapTimer);transition=null;elapsed=0;queued=active=-1;locked=false;flash.style.opacity=0;
 progress=goal=focusAmount=travel=index=0;state='INTRO';refresh()
}
function home(){
 if(current>=0)showPage(-1);else if(history.state?.door!=null)history.replaceState({},'',urlFor(-1));
 reset();wake()
}
function restore(){
 const i=getPage(),door=history.state?.door??(location.hash.startsWith('#kapi-')?Number(location.hash.slice(-1))-1:null);
 const former=current;
 reset();showPage(i,false);
 if(i>=0)state='CONTENT_PAGE';
 else if(door!=null||former>=0)settle(Math.min(lastDoor,Math.max(0,door??former)));
 wake()
}
function advance(dt){
 if(state==='FALLING_DOORS'){
  progress=reduce?goal:mix(progress,goal,1-Math.exp(-dt*5.9));
  if(Math.abs(progress-goal)<.004)progress=goal;
  if(progress===1){state='SPIRAL_FORMATION';wait=reduce?0:queued>=0?.12:.78}
  if(progress===0&&goal===0){state='INTRO';refresh()}
 }else if(state==='SPIRAL_FORMATION'){
  wait-=dt;if(wait<=0)move(queued>=0?queued:0)
 }else if(transition){
  let a=transition;a.t+=dt;
  let u=reduce?1:smooth(a.t/a.duration);
  travel=mix(a.from,a.to,u);focusAmount=mix(a.amount,a.target,u);
  if(u===1){transition=null;if(a.target===0)fallTo(0);else settle(a.to)}
 }else if(active>=0){
  let forward=state==='DOOR_OPENING';
  elapsed+=dt*(forward?1.72:-2.75)*(reduce?1000:1);
  if(!forward&&elapsed<=0)settle(index);
  else if(forward&&elapsed>=4.33){
   if(reduce)flash.style.opacity=0;
   history.replaceState({door:index},'',urlFor(-1));
   state='CONTENT_PAGE';showPage(index);
   if(!reduce)flash.animate([{opacity:1},{opacity:0}],{duration:480});
   flash.style.opacity=0;
  }
 }
}
// Reuse the source meshes, batching identical background parts into GPU instances.
const batches=new Map();
for(const o of field)if(!o.main){
 scene.remove(o.root);o.root.updateMatrixWorld(true);
 for(const part of o.root.children){
  let batch=batches.get(part.geometry);
  if(!batch)batches.set(part.geometry,batch={material:part.material,parts:[]});
  batch.parts.push(part)
 }
}
for(const [geo,b] of batches){
 const mesh=b.mesh=new T.InstancedMesh(geo,b.material,b.parts.length);
 mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);mesh.frustumCulled=false;scene.add(mesh)
}
function draw(now){
 const p=progress,q=focusAmount,e=elapsed;
 par.lerp(mouse,.056);cam.position.set(par.x*.16*(1-p),par.y*.1*(1-p),Z-p*(1-p)*2);
 for(const o of field){
  place(o,now);
  if(!o.main&&o.root.visible)o.root.updateMatrixWorld(true)
 }
 for(const b of batches.values()){
  b.mesh.visible=p<.965;
  if(b.mesh.visible){
   b.parts.forEach((m,i)=>b.mesh.setMatrixAt(i,m.matrixWorld));b.mesh.instanceMatrix.needsUpdate=true
  }
 }
 // Interpolate the original landing coordinates on a continuous helix.
 const theta=travel*PI/3+PI/6,depth=1.56*Math.cos(theta),k=(Z-depth)/Z;
 const sx=Math.sin(theta)*(portrait?A*3.48:Math.min(A*3.6,4.65));
 const sy=(mid-travel)*(portrait?1.29:1.21)+(portrait?.29:.27);
 const size=Math.min(1.01,A*1.13)*(1+Math.cos(theta)*.092)*k;
 const distance=Math.max(4.64,2.8/A);
 cam.position.lerp(new V(sx*k,sy*k,depth+distance*size),q);
 if(transition)cam.position.z+=Math.sin(PI*clamp(transition.t/transition.duration))*.85;
 const d=doors[active],zoom=step(e,0,1.44),pass=step(e,2.66,4.33);
 if(d){
  const pos=d.root.position,r=d.root.scale.x;
  cam.position.lerp(new V(pos.x,pos.y,pos.z+r*Math.max(3.32,1.91/A)),zoom);
  cam.position.z=mix(cam.position.z,pos.z-.18*r,pass);
  shine.position.copy(pos);shine.position.z+=.32*r;shine.intensity=step(e,2.08,3.33)*4
 }else shine.intensity=0;
 cam.updateMatrixWorld();
 const u=step(p,.03,.98),floating=reduce?0:Math.sin(now*1.26);
 const dz=mix(Z-5.1,Math.min(cam.position.z-depth-.45*size,2.9*size),q);
 key.visible=e<1.15;
 if(key.visible){
  const z=cam.position.z-dz;
  const y=mix(mix(portrait?.566:.637,.497,u),portrait?.735:.5,q);
  key.position.copy(at(W*(.5+q*(portrait?.335:Math.min(.36,.36/A))),H*y+floating*3,z));
  key.scale.setScalar(dz/Z*mix(mix(Math.min(A*(portrait?1.43:.89),1.55),Math.min(A*.82,.84),u),Math.min(.69,A*.93),q)*(1-step(e,0,1.15)));
  key.rotation.set(.16+floating*.17,.05+floating*.12+(reduce?0:now*.24*u),mix(.09,.74,u)+floating*.028,'ZYX')
 }
 strands.forEach((l,i)=>l.material.opacity=step(p,.5,1)*(1-zoom)*(i===1?.36:.12));
 dust.rotation.z=now*.005;dust.position.y=Math.sin(now*.1)*.45;
 hero.style.opacity=1-step(p,0,.38);hero.style.transform='translate(-50%,-50%) scale('+(1+p*.14)+')';
 flash.style.opacity=reduce?0:step(e,3.34,4.25);
 renderer.render(scene,cam);
}
function frame(now){
 frameId=0;if(current>=0||standard||paused()||document.hidden)return;
 const dt=Math.max(.001,Math.min(.08,(now-last)/1000));last=now;
 if(dt>.041&&quality>.88&&++slow>16){quality=.86;resize()}
 if(!reduce)time+=dt;
 advance(dt);if(current<0)draw(time);
 loading.hidden=true;
 if(current<0&&(!reduce||!stationary()))frameId=requestAnimationFrame(frame)
}
function point(x,y){
 if(!resting())return false;
 pointer.set(x/W*2-1,1-y/H*2);ray.setFromCamera(pointer,cam);
 return ray.intersectObjects(doors[index].parts,false).length>0
}
function scrub(delta){
 if(queued>=0||paused()||current>=0)return;
 if(state==='INTRO'||state==='FALLING_DOORS'){
  fallTo(reduce?(delta>0?1:0):goal+delta);
  snapTimer=setTimeout(()=>{if(state==='FALLING_DOORS')fallTo(delta>0?1:0)},145)
 }
}
window.addEventListener('wheel',e=>{
 if(current>=0||paused()||standard||e.ctrlKey||Math.abs(e.deltaY)<=Math.abs(e.deltaX))return;
 e.preventDefault();
 if(queued>=0)return;const now=performance.now(),dy=e.deltaY*(e.deltaMode===1?18:e.deltaMode===2?H:1);
 if(now-lastWheel>185){wheelSum=0;locked=false}lastWheel=now;
 if(locked)return;
 if(state==='INTRO'||state==='FALLING_DOORS'){scrub(dy/Math.min(640,H*.78));return}
 if(state==='SPIRAL_FORMATION'&&dy<0){fallTo(0);locked=true;return}
 if(!resting()){locked=true;return}
 wheelSum+=dy;
 if(Math.abs(wheelSum)>=28){locked=true;increment(Math.sign(wheelSum))}
},{passive:false});
cv.onpointerdown=e=>{
 if(finger||!e.isPrimary||e.button!==0)return;
 finger={x:e.clientX,y:e.clientY,id:e.pointerId,last:e.clientY,swipe:false,from:state};cv.setPointerCapture(e.pointerId)
};
cv.onpointermove=e=>{
 const x=e.clientX,y=e.clientY;
 if(!reduce)mouse.set(x/W*2-1,1-2*y/H,0);
 if(!finger){hit=point(x,y)?index:-1;cv.style.cursor=hit<0?'default':'pointer';wake();return}
 if(e.pointerId!==finger.id)return;
 if(Math.hypot(x-finger.x,y-finger.y)>9)finger.swipe=true;
 if(finger.swipe&&['INTRO','FALLING_DOORS'].includes(finger.from))scrub((finger.last-y)*1.72/H);
 finger.last=y
};
cv.onpointerup=e=>{
 if(!finger||e.pointerId!==finger.id)return;
 const f=finger;finger=null;const dy=f.y-e.clientY;
 if(f.swipe||Math.abs(dy)>10){
  if(f.from==='DOOR_EXPLORATION'&&Math.abs(dy)>30&&Math.abs(dy)>Math.abs(f.x-e.clientX))increment(Math.sign(dy));
 }else if(f.from==='DOOR_EXPLORATION'&&point(e.clientX,e.clientY))openDoor()
};
cv.onpointercancel=()=>{finger=null;hit=-1};
cv.onpointerleave=()=>{hit=-1;mouse.set(0,0,0)};
enter.onclick=openDoor;prev.onclick=()=>increment(-1);next.onclick=()=>increment(1);scrollBtn.onclick=()=>fallTo(1);
enter.onpointerenter=()=>{hit=index;wake()};enter.onpointerleave=()=>{hit=-1;wake()};
window.addEventListener('keydown',e=>{
 if(current>=0||paused()||standard||e.repeat||e.defaultPrevented||e.altKey||e.metaKey||e.ctrlKey)return;
 if(['ArrowDown','PageDown','ArrowRight','ArrowUp','PageUp','ArrowLeft'].includes(e.key)){
 e.preventDefault();increment(['ArrowDown','PageDown','ArrowRight'].includes(e.key)?1:-1)
 }else if((e.key==='Enter'||e.code==='Space')&&e.target===document.body){e.preventDefault();if(resting())openDoor();else if(state==='INTRO')fallTo(1)}
 else if(e.key==='Escape'&&resting())home()
});
if(!document.fullscreenEnabled)$('#full').hidden=true;
$('#full').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen();
document.onfullscreenchange=()=>$('#full').setAttribute('aria-label',document.fullscreenElement?'Tam Ekrandan Çık':'Tam Ekran');
window.addEventListener('resize',wake);document.addEventListener('visibilitychange',wake);compact.onchange=()=>{reduce=compact.matches;wake()};
if(!standard){
 sky();restore();loading.hidden=current>=0;
 controller={resume:wake,select,returnTo,home,restore}
}

