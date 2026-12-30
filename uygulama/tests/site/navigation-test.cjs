const fs=require('fs'),vm=require('vm'),assert=require('node:assert');
let elements={},noop=()=>{},listener={},clock=0;
const g=new Proxy({createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)})},{get:(o,k)=>o[k]||(()=>g)});
const make=(id='')=>({selectedIndex:0,dataset:{},hidden:['nav','#panel'].includes(id),style:{setProperty:noop},setAttribute:noop,hasAttribute:()=>false,prepend:noop,addEventListener:noop,getContext:()=>g,querySelector:s=>get(id+s),querySelectorAll:()=>[],focus:noop,replaceWith:noop,replaceChildren:noop,append:noop,animate:noop,toDataURL:()=>'',setPointerCapture:noop,removeAttribute:noop,close:noop});
function get(id){return elements[id]??=make(id)}
const location=new URL('http://localhost:8032/tanitim/');
function historyFn(state,_,url){this.state=state;location.href=new URL(url,location).href}
let sandbox={URL,console,assert,location,history:{pushState:historyFn,replaceState:historyFn},navigator:{hardwareConcurrency:8},performance:{now:()=>clock},innerWidth:1440,innerHeight:900,devicePixelRatio:1,matchMedia:()=>({matches:false}),document:{baseURI:location.href,body:make(),head:make(),querySelector:get,querySelectorAll:()=>[],addEventListener:noop,createElement:()=>make()},requestAnimationFrame:()=>1,clearTimeout:noop,setTimeout:noop,addEventListener:(name,cb)=>listener[name]=cb,listener,advanceClock:()=>clock+=300};
sandbox.window=sandbox.self=sandbox;
vm.createContext(sandbox);
function run(code){return vm.runInContext(code,sandbox)}
for(const n of ['pages','interface','three','models','environment','navigation']){
 let s=fs.readFileSync('site/'+n+'.js','utf8');
 if(n==='environment')s=s.replace(/new T.WebGLRenderer\(.*?\),scene=/,'{setPixelRatio(){},setSize(){},render(s,c){s.updateMatrixWorld(true)}},scene=');
 run(s.replace('sky();restore();','restore();'));
}
run(`
function simulate(n=100){for(let j=0;j<n;j++)advance(.06)}
function wheel(y){listener.wheel({deltaY:y,deltaX:0,preventDefault(){}})}
for(let width of [320,390,768,1024,1440,1920]){
 innerWidth=width;innerHeight=width<400?780:900;resize();reset();increment(1);simulate();
 assert.equal(index,0);assert(resting());
 for(let j=0;j<names.length;j++){
  if(j){advanceClock();wheel(180);wheel(400);simulate()}
  assert.equal(index,j);assert(resting());draw(.4);assert(point(W*.5,H*.5),'center '+width+' '+j);
  openDoor();simulate();assert.equal(current,j);assert.equal(getPage(),j);
  returnTo(j);simulate();assert.equal(index,j);assert.equal(doors[j].root.visible,true);assert(resting())
 }
 increment(1);assert.equal(index,names.length-1);
 for(let j=names.length-2;j>=0;j--){increment(-1);simulate();assert.equal(index,j)}
 increment(-1);simulate();assert.equal(state,'INTRO');
 select(4);simulate();assert.equal(current,4);select(2);simulate();assert.equal(current,2);
 assert.equal(names.length,5);assert(!routes.includes('platformumuz'));
 home();assert.equal(current,-1);console.log(width,'passed')
}
`)

