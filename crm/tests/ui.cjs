const fs=require('fs'),assert=require('node:assert/strict')
const src=['icons','metrics','app','dashboard','live'].map(n=>fs.readFileSync('crm/'+n+'.js','utf8')).join('\n')
let reg={}
const document={addEventListener(){},getElementById(id){
 if(id==='orb')return null
 return reg[id]??={classList:{toggle(){}},replaceChildren(){this.items=[]},append(x){this.items.push(x)},showModal(){this.open=true},clientHeight:220,clientWidth:445}
},createElement(){return {dataset:{},style:{},remove(){},get offsetWidth(){return 50},get offsetHeight(){return 20}}}}
const check=src+`
allDb=data;now=clock=end=data.clock;start=midnight(clock)-29*DAY;startDemo=midnight(clock)-365*DAY
for(originMode of ['all','test','seed']){
 subset();assert.equal(db.users.length,{all:803,test:3,seed:800}[originMode])
 for(role of ['admin','support','marketing'])for(page of access[role].filter(can)){
  render();assert(!$('shell').innerHTML.includes('NaN'))
 }
}
role='admin';page=12;originMode='test';subset();render()
assert($('shell').innerHTML.includes('Tamamlandı'))
assert(answer('Kaç CV inceleme talebi var?').includes('1 CV'))
assert(answer('kaç kişi iş buldu').includes('1 kişi'))
assert.equal(values(m)[0],1)
assert.equal(db.scans.length,1)
assert.equal(db.words.length,2)
page=2;render()
assert($('shell').innerHTML.includes('82,5'))
assert($('results').innerHTML.includes('Satış'))
console.log('PASS UI, chatbot, filters')
// Live refresh: the clock alone is no change, a new row is found once, a filter that hides it says so.
assert.equal(signature(data),signature({...data,clock:data.clock+5000}))
const more=structuredClone(data),owner=more.users.find(p=>!p.is_synthetic)
more.clock+=5000;more.entries.push({id:'live-1',type:'ticket',u:owner.id,t:more.clock,title:'Canlı deneme',body:'x',state:'Yeni',priority:'Normal',v:1})
assert.notEqual(signature(data),signature(more))
const fresh=freshRows(data,more);assert.equal(fresh.length,1);assert.equal(freshRows(more,more).length,0)
originMode='all';periodName='30';source='';page=6;resetFilters();applySnapshot(more)
assert.equal(end,more.clock);assert(activeRows.some(r=>r.x.id==='live-1'));assert(!isHidden(fresh[0]))
filter='Kapandı';render();assert(isHidden(fresh[0]));filter=''
periodName='custom';start=midnight(clock);end=clock;applySnapshot({...more,clock:more.clock+9000})
assert.equal(end,more.clock+9000) // a range that ends today moves with the clock
end=start-1;start=end-DAY;const kept=end;applySnapshot(more);assert.equal(end,kept) // a past one does not
page=0;assert(isHidden(fresh[0]));originMode='seed';periodName='30';applySnapshot(more);assert(isHidden(fresh[0]))
console.log('PASS live refresh')
`
try{new Function('document','ResizeObserver','assert','window','data',check)(document,class{observe(){}disconnect(){}},assert,{},JSON.parse(fs.readFileSync(process.argv[2])))}catch(e){console.log(e.stack.split('\n').filter(l=>l.length<200).slice(0,5));process.exit(1)}