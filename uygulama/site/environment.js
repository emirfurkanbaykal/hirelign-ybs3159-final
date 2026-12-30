const cv=$('#world'),loading=$('#loading'),nav=$('nav'),panel=$('#panel'),hero=$('#hero'),labels=$('#labels'),tips=$('#tips'),scrollBtn=$('#scroll');
let seed=75;function rand(){seed=(1664525*seed+1013904223)>>>0;return seed/4294967296}
const clamp=x=>Math.min(1,Math.max(x,0)),mix=(a,b,t)=>a+(b-a)*t,smooth=x=>(x=clamp(x),x*x*(3-2*x)),step=(t,a,b)=>smooth((t-a)/(b-a));
function texture(w,h,draw){
 let c=document.createElement('canvas');c.width=w;c.height=h;draw(c.getContext('2d'),w,h);let t=new T.CanvasTexture(c);t.colorSpace=T.SRGBColorSpace;return t
}
function sky(){
 let n=Float32Array.from({length:65536},rand);
 function noise(x,y){let i=Math.floor(x),j=Math.floor(y),u=smooth(x-i),v=smooth(y-j),k=i+j*256;return mix(mix(n[k&65535],n[k+1&65535],u),mix(n[k+256&65535],n[k+257&65535],u),v)}
 let t=texture(1024,768,(ctx,w,h)=>{
 let im=ctx.createImageData(w,h),a=im.data;
 for(let y=0,k=0;y<h;y++)for(let x=0;x<w;x++){
  let u=x/w-.5,v=y/h-.5,r=Math.hypot(u*1.07,v),f=0;
  for(let j=3,g=.54;j<620;j*=2,g*=.552)f+=g*noise(80+j*(u+f*.23),50+j*(v+f*.17));
  let cloud=Math.pow(f,3)*Math.exp(-Math.pow((r-.39)/.19,2))*2.5,
  l=(.12+cloud)*(.65+Math.max(0,1-Math.abs(v)*1.6))+Math.exp(-Math.pow((r-.377)/.128,2))*.19;
  a[k++]=3+l*l*63;a[k++]=10+l*106;a[k++]=31+Math.sqrt(l)*161;a[k++]=255
 }
 ctx.putImageData(im,0,0);
 for(let j=0;j<1700;j++){let x=rand()*w,y=rand()*h,r=rand()**6*1.24+.15;ctx.fillStyle='rgba(206,239,255,'+rand()+')';ctx.beginPath();ctx.arc(x,y,r,0,PI*2);ctx.fill();if(j%64===0){ctx.fillRect(x-.3,y-4,.6,8);ctx.fillRect(x-3,y-.3,6,.6)}}
 });$('#sky').style.background='url('+t.image.toDataURL()+') center/100% 100%';t.dispose()
}
const renderer=standard?null:new T.WebGLRenderer({canvas:cv,alpha:true,antialias:true,powerPreference:'high-performance'}),scene=new T.Scene(),cam=new T.PerspectiveCamera(46,1,.018,110),Z=5/Math.tan(23*PI/180);
scene.fog=new T.FogExp2(0x3075b9,.029);
const env=texture(512,256,(c,w,h)=>{
 let g=c.createLinearGradient(0,0,0,h);['#fff','#a0c6ff','#fff','#172443','#fff','#f4dcb4','#10182c','#fff'].forEach((v,i)=>g.addColorStop(i/7,v));c.fillStyle=g;c.fillRect(0,0,w,h);
 for(let i=0;i<14;i++){c.fillStyle=i%2?'#ffffff':'#0b1935';c.fillRect(rand()*512,32,rand()*42,192)}
});env.mapping=T.EquirectangularReflectionMapping;gold.envMap=env;gold.fog=false;
scene.add(new T.HemisphereLight(0xb4dfff,0x435eae,1.12));
function light(c,int,...pos){let l=new T.DirectionalLight(c,int);l.position.set(...pos);scene.add(l)}
light(0xf6fcff,2.15,-4,7,3);light(0x77cfff,3,3,1,-3);light(0xaffaff,1.2,-4,-3,-2);
let shine=new T.PointLight(0xc7edff,0,6);scene.add(shine);
const glow=texture(128,128,c=>{let g=c.createRadialGradient(64,64,0,64,64,64);g.addColorStop(0,'white');g.addColorStop(.28,'#ffffff77');g.addColorStop(1,'#ffffff00');c.fillStyle=g;c.fillRect(0,0,128,128)});
function halo(parent,c,o){let s=new T.Sprite(new T.SpriteMaterial({map:glow,transparent:true,opacity:o,color:c,depthWrite:false,blending:T.AdditiveBlending}));parent.add(s);return s}
const key=skeleton();scene.add(key);let aura=halo(key,0xffca64,.32);aura.position.set(-.6,0,-.12);aura.scale.set(1.5,1.35,1);
let dustGeo=new T.BufferGeometry();dustGeo.setAttribute('position',new T.Float32BufferAttribute(Array.from({length:2400},()=>rand()*36-18),3));let dust=new T.Points(dustGeo,new T.PointsMaterial({map:glow,color:0xdcfaff,size:.062,transparent:true,opacity:.86,depthWrite:false,blending:T.AdditiveBlending}));scene.add(dust);
// Six door designs. Design 4 (the former Platformumuz door) now appears only among the background doors.
const designs=Array.from({length:6},(_,k)=>door(k)),doorDesign=[0,1,2,3,5],mid=(names.length-1)/2;
let doors=names.map((n,i)=>{
 let d=designs[doorDesign[i]];scene.add(d.root);d.halo=halo(d.root,0x68cbff,.66);d.halo.position.z=-.36;d.halo.scale.set(3.3,3.9,1);
 return d
});
const field=[];
// Distant frames retain their silhouettes, with simpler relief geometry.
const lod=designs.map(({parts})=>parts.slice(0,2).map(m=>{
 let a=m.geometry.attributes,idx=m.geometry.index;
 let dst=[],normal=[],color=[];
 for(let i=0;i<idx.count;i+=3){
  let b=idx.getX(i),c=idx.getX(i+1),d=idx.getX(i+2);
  let u=new V().fromBufferAttribute(a.position,b),v=new V().fromBufferAttribute(a.position,c).sub(u),w=new V().fromBufferAttribute(a.position,d).sub(u);
  if(v.cross(w).lengthSq()<.0000017)continue;
  for(let k of [b,c,d]){
   dst.push(...new V().fromBufferAttribute(a.position,k).toArray());
   normal.push(...new V().fromBufferAttribute(a.normal,k).toArray());
   color.push(...new V().fromBufferAttribute(a.color,k).toArray())
  }
 }
 let g=new T.BufferGeometry();for(let [key,value] of Object.entries({position:dst,normal,color}))g.setAttribute(key,new T.Float32BufferAttribute(value,3));
 return new T.Mesh(g,paint)
}));
// A faint helix joins the landings behind the door frames.
const strands=Array.from({length:3},(_,i)=>{
 const geometry=new T.BufferGeometry();
 geometry.setAttribute('position',new T.Float32BufferAttribute(new Float32Array(3*241),3));
 const filament=new T.Line(geometry,new T.LineBasicMaterial({transparent:true,color:0x99dfff,opacity:0,depthWrite:false,blending:T.AdditiveBlending}));
 filament.frustumCulled=false;scene.add(filament);return filament
});
function trace(){
 strands.forEach((line,index)=>{
  let a=line.geometry.attributes.position;
  for(let j=0;j<=240;j++){
   let i=j/240*names.length-.49,angle=i*PI/3+PI/6,depth=1.56*Math.cos(angle)-.42,k=(Z-depth)/Z;
   let x=Math.sin(angle)*(portrait?A*3.48:Math.min(A*3.6,4.65)),y=(mid-i)*(portrait?1.29:1.21)+.27;
   a.setXYZ(j,x*k,(y-.36+index*.056)*k,depth);
  }a.needsUpdate=true
 })
}
// k: door design (0-5). main: the door's place in the spiral, -1 for background doors.
function floating(k,x,y,z,h,rz,ry,rx,main=-1){
 let root=main>=0?doors[main].root:group(scene);
 if(main<0){
  for(let part of (z < -9 ? lod[k] : designs[k].parts.slice(0,2)))root.add(part.clone());
 }
 field.push({root,x,y,z,h,rz,ry,rx,main:main>=0,i:main,speed:.91+rand()*.42,phase:rand()*6})
}
// Coordinates as fractions of the camera frustum, from center.
// The opening composition is unchanged: design 4 keeps its place as a background door and falls away with the rest.
[[.28,.32,-1,.385,-.21,-.43],[-.32,.15,1,.48,.23,.54],[.447,.014,2,.61,-.22,-.68],[-.18,-.392,-2,.32,-.32,-.48],[-.422,-.289,2,.54,.25,.64],[.306,-.27,.4,.474,-.31,-.41]].forEach(([x,y,z,h,a,b],k)=>floating(k,x,y,z,h,a,b,.1,doorDesign.indexOf(k)));
for(let j=0;j<204;j++){
 let layer=j<18?0:j<62?1:2,t=(j+.38)*2.39996,r=.29+rand()*.39,
 x=Math.cos(t)*r,y=Math.sin(t)*r;
 if(Math.abs(y)<.122&&Math.abs(x)<.39)y=(y<0?-1:1)*(.14+rand()*.15);
 let h=[.24,.144,.069][layer]*(.63+rand()*.74);
 floating(j%6,x,y,-[3,9,19][layer]-rand()*[5,10,25][layer],h,(rand()-.5)*1.23,(rand()-.5)*1.66,(rand()-.5)*.8)
}
for(let [x,y,z,h,rz,ry,i] of [[-.526,.01,3,.87,-.21,1.03,5],[.491,.414,3,.53,.27,-.52,3],[-.085,.48,0,.395,-.22,.44,0],[.055,-.51,1,.327,.28,-.25,1],[.492,-.436,3,.527,.29,-.68,0],[-.29,-.405,0,.28,.21,-.35,3]])floating(i,x,y,z,h,rz,ry,.16)
let W,H,A,portrait;
function resize(){W=innerWidth;H=innerHeight;A=W/H;portrait=A<.93;cam.aspect=A;cam.updateProjectionMatrix();if(!renderer)return;renderer.setPixelRatio(Math.min(devicePixelRatio,quality,Math.sqrt(2200000/(W*H))));renderer.setSize(W,H,false);trace()}
let quality=navigator.hardwareConcurrency<=4?1:1.45;
resize();window.addEventListener('resize',resize);
function screen(point){let v=point.clone().project(cam);return [(1+v.x)*W/2,(1-v.y)*H/2]}
function at(x,y,z){let v=new V(x/W*2-1,1-y/H*2,.5).unproject(cam).sub(cam.position);return v.multiplyScalar((z-cam.position.z)/v.z).add(cam.position)}
function place(o,seconds){
 let {root,x,y,z,h,rz,ry,rx,main,i,speed,phase}=o,f=(Z-z)/Z,t=progress;
 root.visible=main||t<.965;if(!root.visible)return;
 let px=x*10*A*f,py=y*10*f,scale=h*4.65*f*(portrait?.68:1);
 if(portrait&&Math.abs(y)<.18)px*=1.24;
 let drift=reduce?0:Math.sin(seconds*.39+phase)*.052;
 if(!main){
  let drop=Math.pow(t,1.72)*speed;
  root.position.set(px+drop*f*Math.sin(phase),py+drift-drop*14*f,z-2*drop);
  root.rotation.set(rx+drop*.3,ry+drop*.34,rz+drift*.24+drop*.32);root.scale.setScalar(scale);return
 }
 let u=step(t,.06,.985),theta=i*PI/3+PI/6,depth=1.56*Math.cos(theta),k=(Z-depth)/Z;
 let sx=Math.sin(theta)*Math.min(A*3.6,4.65),sy=(mid-i)*1.21+.27;
 if(portrait){sx=Math.sin(theta)*A*3.48;sy=(mid-i)*1.29+.29}
 let selected=i===active,a=selected?step(elapsed,0,1.16):0;
 let size=Math.min(1.01,A*1.13)*(1+Math.cos(theta)*.092);
 root.position.set(mix(px,sx*k,u),mix(py,sy*k,u)+drift*(1-a)-Math.sin(u*PI)*1.04,mix(z,depth,u));
 root.scale.setScalar(mix(scale,size*k,u));
 root.rotation.set(mix(rx,-.12,u)*(1-a),mix(ry,-Math.sin(theta)*.44,u)*(1-a),mix(rz,.034*Math.cos(theta),u)*(1-a));
 let d=doors[i];d.halo.material.opacity=(main?.32:0)+u*(hit===i?.68:(i===index?.42:.19))+a*.37;
 d.hinge.rotation.y=-1.79*step(selected?elapsed:0,2.06,3.55);d.handle.rotation.z=.5*step(selected?elapsed:0,1.76,2.09)*(1-step(elapsed,2.2,2.75));d.portal.visible=selected&&elapsed>2.04;
}
function tone(freq,gain,len,delay=0){
 if(!sound)return;
 let osc=ctx.createOscillator(),g=ctx.createGain(),start=ctx.currentTime+delay;
 osc.frequency.value=freq;g.gain.setValueAtTime(0,start);g.gain.linearRampToValueAtTime(gain,start+.06);g.gain.exponentialRampToValueAtTime(.0001,start+len);osc.connect(g).connect(ctx.destination);osc.start(start);osc.stop(start+len)
}
$('#sound').onclick=()=>{
 if(!ctx){ctx=new AudioContext();for(let f of [73.42,110,146.83,220.4,293.66]){let a=ctx.createOscillator(),v=ctx.createGain();a.frequency.value=f;v.gain.value=1.7/f;a.connect(v).connect(ctx.destination);a.start()}}
 sound=!sound;if(sound)ctx.resume();else ctx.suspend();$('#sound span').textContent=sound?'Sesi Kapat':'Sesi Aç';$('#sound').setAttribute('aria-label',sound?'Sesi Kapat':'Sesi Aç');$('#sound').style.color=sound?'#78cdff':''
}
