const T=THREE,V=T.Vector3,PI=Math.PI,group=(p,x=0,y=0,z=0)=>{let g=new T.Group();p?.add(g);g.position.set(x,y,z);return g};
function mesh(p,geo,mat,x=0,y=0,z=0){let m=new T.Mesh(geo,mat);p.add(m);m.position.set(x,y,z);return m}
const paint=new T.MeshPhongMaterial({vertexColors:true,shininess:33,specular:0x597ca4}),gold=new T.MeshStandardMaterial({color:0xffbf3b,metalness:.94,roughness:.19,envMapIntensity:1.7});
paint.onBeforeCompile=s=>{s.fragmentShader=s.fragmentShader.replace('#include <color_fragment>','#include <color_fragment>\n diffuseColor.rgb *= .965 + .07*fract(sin(dot(floor(gl_FragCoord.xy),vec2(15.13,71.7)))*3278.2);')};
// Bake the rigid ornamentation into one draw call per moving part.
function bake(p,mat=paint){
 let pos=[],norm=[],col=[],ix=[],m=new T.Matrix3(),v=new V();
 for(let child of [...p.children]){
  let {attributes:a,index}=child.geometry,b=pos.length/3,c=new T.Color(child.userData.tint);
  child.updateMatrix();m.getNormalMatrix(child.matrix);
  for(let j=0;j<a.position.count;j++){
   v.fromBufferAttribute(a.position,j).applyMatrix4(child.matrix);pos.push(v.x,v.y,v.z);
   v.fromBufferAttribute(a.normal,j).applyMatrix3(m).normalize();norm.push(v.x,v.y,v.z);col.push(c.r,c.g,c.b)
  }
  for(let j=0;j<(index?index.count:a.position.count);j++)ix.push(b+(index?index.getX(j):j));
  p.remove(child)
 }
 let geo=new T.BufferGeometry();for(let [k,arr] of Object.entries({position:pos,normal:norm,color:col}))geo.setAttribute(k,new T.Float32BufferAttribute(arr,3));geo.setIndex(ix);return mesh(p,geo,mat)
}
let cube=new T.BoxGeometry(),ball=new T.SphereGeometry(1,12,9);
function piece(p,geo,c,x,y,z,w=1,h=1,d=1){let o=mesh(p,geo,paint,x,y,z);o.userData.tint=c;o.scale.set(w,h,d);return o}
function box(p,c,x,y,z,w,h,d){return piece(p,cube,c,x,y,z,w,h,d)}
function bead(p,c,x,y,z,r,d=r){return piece(p,ball,c,x,y,z,r,r,d)}
function ring(p,c,x,y,z,r,t,s=1){return piece(p,new T.TorusGeometry(r,t,8,40),c,x,y,z,1,s)}
function line(p,c,x,y,u,v,z,w,d=w){box(p,c,(x+u)/2,(y+v)/2,z,Math.hypot(u-x,v-y)+w*.4,w,d).rotation.z=Math.atan2(v-y,u-x)}
function slab(p,c,pts,z,d,b=.012){
 let shape=new T.Shape(pts.map(([x,y])=>new T.Vector2(x,y)));
 return piece(p,new T.ExtrudeGeometry(shape,{depth:d,bevelThickness:b,bevelSize:b,bevelSegments:1}),c,0,0,z)
}
function door(i){
 let root=group(),frame=group(root),hinge=group(root,-.497,0,.11),leaf=group(hinge,.497,0,-.11),handle=group(leaf,.37,-.02,.18);
 const base=[0x195395,0x0b2858,0x347fc3,0x144075,0x568fc6,0x102c5b][i],mid=new T.Color(base).multiplyScalar(1.68),dark=new T.Color(base).multiplyScalar(.26),silver=0x97c6ef,edge=0x639bda;
 let arch=[.5,.67,0,.18,.5,0][i],top=1-arch;
 function outline(r,b=-1,dy=0){
  let a=[[-r,b], [r,b]];
  if(!arch)return [...a,[r,top+dy],[-r,top+dy]];
  if(i===3)return [...a,[r,top+dy],[r-.18,1+dy],[-r+.18,1+dy],[-r,top+dy]];
  for(let j=0;j<=24;j++){let t=PI*j/24,x=Math.cos(t);a.push([x*r,top+Math.sin(t)*arch*(1+(r-.5)*1.6)*(i===1?1-.37*Math.abs(x):1)+dy])}return a
 }
 for(let [r,z,c] of [[.628,-.14,dark],[.61,.01,mid],[.597,.045,edge],[.58,.059,base],[.537,.076,mid],[.522,.092,edge],[.507,.1,0x010818]]){
  let a=outline(r,-1.02);
  for(let j=1;j<a.length;j++)line(frame,c,...a[j-1],...a[j],z,r>.62?.067:.027,r>.62?.28:.045)
 }
 // solid frame backing and luminous reveal
 let portal=mesh(root,new T.ShapeGeometry(new T.Shape(outline(.52).map(a=>new T.Vector2(...a)))),new T.MeshBasicMaterial({color:0xd9fbff}),0,0,-.07);portal.visible=false;
 slab(leaf,base,outline(.482,-.984,-.01),-.065,.15);
 for(let s of [-1,1]){
  box(frame,base,s*.58,(top-1)/2,0,.145,top+1,.19);
  for(let k=-2;k<=2;k++)box(frame,k%2?dark:mid,s*(.58+k*.021),(top-1)/2,.11,.012,top+1,.034);
  for(let y of [-.94,top-.05])for(let k=0;k<3;k++)box(frame,k===1?edge:mid,s*.58,y+k*.042,.094,.18+.025*Math.abs(1-k),.04,.13);
  for(let y of [-.72,.62])box(leaf,s<0?silver:mid,s*.477,y,.125,.026,.1,.04)
 }
 for(let k=0;k<3;k++)box(frame,k===1?mid:dark,0,-1.015-k*.032,.02,1.32+k*.05,.034,.34+k*.06);
 if(!arch){for(let k=0;k<4;k++)box(frame,[dark,mid,base,edge][k],0,1.02+k*.037,0,1.3+.04*k,.045,.35)}
 function panel(x,y,w,h){
  for(let [inset,c,z] of [[0,dark,.095],[.019,mid,.105],[.034,base,.124],[.055,dark,.116],[.071,mid,.12],[.078,base,.133]]){
   if(w>2*inset&&h>2*inset)box(leaf,c,x,y,z,w-2*inset,h-2*inset,.027)
  }
 }
 let n=i===2?3:i===3?1:2;
 for(let j=0;j<n;j++){
  let x=(j-(n-1)/2)*.82/n,w=.82/n-.035;
  panel(x,-.57,w,.68);panel(x,(top-.18)/2,w,top+.04);
  if(i===1||i===5)for(let y of [-.56,(top-.18)/2]){
   let h=y<0?.22:(top-.19)*.42;
   for(let a of [-1,1])for(let b of [-1,1])line(leaf,edge,x+a*.105,y,x,y+b*h,.154,.012)
   bead(leaf,silver,x,y,.159,.023)
  }
 }
 if(arch&&i!==3){
  box(leaf,mid,0,top,.124,.91,.048,.045);
  for(let j=0;j<13;j++){
   let t=j*PI/12,x=Math.cos(t),y=Math.sin(t)*arch*.85*(i===1?1-.37*Math.abs(x):1);
   line(leaf,j%2?mid:edge,0,top,x*.415,y+top,.115,.012,.024)
  }
  for(let r of [.075,.14,.21])ring(leaf,mid,0,top,.125,r,.013)
  bead(leaf,silver,0,top,.15,.046)
 }else if(i===3){for(let x of [-.31,-.26,.31])box(leaf,edge,x,.13,.15,.013,1.29,.02)}
 if(i===5||i===4){ring(leaf,silver,0,.24,.172,.082,.015,1.34);bead(leaf,edge,0,.345,.17,.046)}
 box(leaf,dark,.37,-.082,.158,.084,.24,.028);
 for(let y of [-.145,-.02]){bead(leaf,silver,.37,y,.176,.042,.018);ring(leaf,edge,.37,y,.183,.043,.005)}
 bead(leaf,0x010613,.37,-.14,.197,.015,.003);box(leaf,0x010613,.37,-.156,.2,.014,.026,.003);
 bead(handle,silver,0,0,.037,.038,.055);box(handle,silver,-.07,0,.084,.15,.029,.028);bead(handle,edge,-.15,0,.084,.023);
 let lock=group(leaf,.37,-.144,.206),parts=[];
 for(let p of [frame,leaf,handle]){let sub=p.children.filter(o=>o.isGroup);sub.forEach(g=>p.remove(g));parts.push(bake(p));sub.forEach(g=>p.add(g))}
 return {root,hinge,handle,lock,portal,parts}
}
function skeleton(){
 let k=group(),white=0xffffff;
 function rod(x,end,r,r2=r){piece(k,new T.CylinderGeometry(r2,r,end-x,32),white,(end+x)/2,0,0).rotation.z=-PI/2}
 rod(-.49,.96,.047,.04);
 for(let x of [-.48,-.39,-.32,.48,.55,.89,.96]){rod(x-.024,x+.024,.066);ring(k,white,x,0,0,.068,.01).rotation.y=PI/2}
 for(let [x,y,r] of [[-.735,0,.232],[-.92,0,.151],[-.734,.155,.135],[-.734,-.155,.135],[-.735,0,.095]]){
  ring(k,white,x,y,0,r,.031);ring(k,white,x,y,.023,r,.009)
 }
 for(let j=0;j<8;j++){let t=PI*j/4;bead(k,white,-.735+.157*Math.cos(t),.157*Math.sin(t),0,.038)}
 bead(k,white,-.735,0,0,.058);bead(k,white,-.428,0,0,.085);
 slab(k,white,[[.62,0],[.62,-.204],[.69,-.204],[.69,-.13],[.766,-.13],[.766,-.2],[.86,-.2],[.86,-.105],[.806,-.105],[.806,-.066],[.86,-.066],[.86,0]],-.028,.056,.009);
 bake(k,gold);return k
}