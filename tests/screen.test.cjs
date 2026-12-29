// Offline unit tests with an in-memory fixture. No actual browser, network or user media.
const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const src=fs.readFileSync(path.join(__dirname,"../h3studio/resources/screen.js"),"utf8");
class N {
  constructor(tag){
    this.tag=tag;this.children=[];this.style={};this.dataset={};this.classList={toggle:()=>{}};
    this.currentTime=0;this.paused=true;this.open=false;
  }
  append(...nodes){this.children.push(...nodes)}
  setAttribute(k,v){this[k]=v}
  replaceChildren(){this.children=[]}
  querySelector(key){return this.querySelectorAll(key)[0]}
  querySelectorAll(key){return this.children.flatMap(c=>[(key==="."+c.className || key===c.tag)?c:null,...c.querySelectorAll(key)]).filter(Boolean)}
  getBoundingClientRect(){return {left:0,right:2,top:0,bottom:2}}
  showModal(){this.open=true}
  close(){this.open=false;this.onclose?.()}
  pause(){this.paused=true}
  focus(){this.focused=true}
  click(){this.onclick?.()}
}
function bind(withCut=true,extra={},screening=false,change=()=>{}){
  const records={};
  const get=k=>(records[k]??=new N(k));
  const shots=[1,2,3].map(i=>({chapter:1,title:"A",beat:"第"+i+"镜",id:"S0"+i,takes:[{id:"t"+i,selected:true,number:i}],state:"CURRENT",start:(i-1)*24,end:i*24}));
  const cut=withCut?{id:"c1",media:"film.mp4",state:"SIMULATION",qc:{verdict:"PASS",issues:[],media:{},levels:{}},files:{}}:null;
  if(cut)Object.assign(cut.qc,extra);
  change(shots,cut);
  if(screening) for(const shot of shots){shot.selection=shot.takes[0].id;shot.takes=[];}
  get("model").textContent=JSON.stringify({id:"p",revision:"abc",version:"2",title:"test",backend:"sim",fps:24,frames:72,assets:[],shots,cut,warnings:[],chapters:1,screening});
  for(const page of ["shots","cast","checks"]){
    const b=new N("button");b.dataset.page=page;get("tabs").append(b);
  }
  const document={getElementById:get,createElement:k=>new N(k),addEventListener(){}};
  const URL={createObjectURL(obj){records.download=obj;return "blob:mock"},revokeObjectURL(){}};
  vm.runInNewContext(src,{document,URL,Blob,setTimeout:()=>{}});
  return records;
}
test("select and seek, review candidate and keep note attached to the original shot",async()=>{
  const n=bind();
  n.next.click();
  assert.equal(n.player.currentTime,1);
  n.note.oninput({target:{value:"改这里"}});
  n.timeline.children[2].click();
  assert.equal(n.note.value,"");
  n.compare.click();
  assert.equal(n.modal.open,true);
  n.close.click();
  assert.equal(n.modal.open,false);
  n.shots.children[1].click();
  assert.equal(n.note.value,"改这里");
  n.export.click();
  const output=JSON.parse(await n.download.text());
  assert.deepEqual(output.items,[{shot:"S02",take:"t2",note:"改这里"}]);
  assert.equal(output.cut,"c1");
  n.tabs.children[2].click();
  assert.equal(n.checks.hidden,false);
  assert.equal(n.shots.hidden,true);
});
test("story-only projects have no phantom player",()=>{
  const n=bind(false);
  assert.equal(n.player.hidden,true);
  assert.equal(n.empty.hidden,false);
  n.shots.children[2].click();
  assert.equal(n.next.disabled,true);
});
test("jump to an exact visual alert and an unvoiced dialogue window",()=>{
  const n=bind(true,{picture:{events:[{shot:"S02",frame:31,end:44,kind:"black"}]},
    voice_windows:[{shot:"S01",frame:5,end:17,detected_energy:false}]});
  const buttons=n.checks.querySelectorAll("button");
  assert.equal(buttons.length,2);
  buttons[0].click();assert.equal(n.player.currentTime,5/24);
  buttons[1].click();assert.equal(n.player.currentTime,31/24);
  assert.equal(n.player.paused,true);
});
test("portable notes preserve the selected take even without raw media",async()=>{
  const n=bind(true,{},true);
  assert.equal(n.compare.hidden,true);
  assert.equal(n.tabs.children[1].hidden,true);
  n.note.oninput({target:{value:"还可以更短"}});
  n.export.click();
  const output=JSON.parse(await n.download.text());
  assert.deepEqual(output.items,[{shot:"S01",take:"t1",note:"还可以更短"}]);
});
test("a late blackout remains reachable after hundreds of stillness flags",()=>{
  const events=Array.from({length:599},()=>({shot:"S01",kind:"freeze",frame:0,end:22}));
  events.push({shot:"S03",kind:"black",frame:60,end:71});
  const n=bind(true,{picture:{events}});
  const button=name=>n.checks.querySelectorAll("button").find(b=>b.textContent===name);
  const jumps=()=>n.checks.querySelectorAll("button").filter(b=>b.textContent==="跳到此处");
  assert.equal(jumps().length,12);
  button("末页").click();
  jumps().at(-1).click();
  assert.equal(n.player.currentTime,60/24);
  button("上一页").click();button("当前镜附近").click();
  assert.equal(n.checks.querySelector("output").textContent,"50 / 50");
  button("黑场 1").click();
  assert.equal(jumps().length,1);
  assert.equal(button("下一页").disabled,true);
  button("全部 600").click();button("下一页").click();
  assert.equal(n.checks.querySelector("output").textContent,"2 / 50");
});
test("subtle motion stays accessible without becoming a freeze warning",()=>{
  const n=bind(true,{picture:{events:[],observations:[{shot:"S03",kind:"motion",frame:60,end:71}]}});
  const jumps=n.checks.querySelectorAll("button");
  assert.equal(jumps.length,1);
  assert.equal(jumps[0].textContent,"查看微动段");
  jumps[0].click();
  assert.equal(n.player.currentTime,2.5);
});
test("the waveform seeks by frame, updates the needle and tracks sidecar cues",()=>{
  const n=bind(true,{waveform:{peaks:[0,90,26,0]}},false,(_,cut)=>{
    cut.burned=false;
    cut.captions=[{start:2,end:12,text:"First"},{start:24,end:42,text:"Second"}];
  });
  assert.equal(n.peaks.children.length,4);
  assert.equal(n.peaks.children[1].style.height,"90%");
  n.scrub.value="31";n.scrub.oninput();
  assert.equal(n.player.currentTime,31/24);
  assert.equal(n.scrub["aria-valuetext"],"00:01:07");
  assert.equal(n.current.textContent,"S02　第2镜");
  assert.equal(n.sub.textContent,"Second");
  n.player.currentTime=42/24;n.player.onseeked();
  assert.equal(n.sub.textContent,"");
  n.player.currentTime=3;n.player.ontimeupdate();
  assert.equal(n.needle.style.left,"100%");
  assert.equal(n.scrub.value,"71");
});
test("text and two caption suggestions share a shot, revisions survive switching",async()=>{
  const n=bind(true,{},false,(shots,cut)=>{
    shots[0].lines={original:"回家。",en:"Go back."};
    cut.subtitle_lang="en";cut.files={"captions.en.vtt":"1","stem-room.flac":"2"};
  });
  assert.equal(n.line.textContent,"“Go back.”");
  n.suggest.click();assert.equal(n.replacement.focused,true);
  n.replacement.oninput({target:{value:"Come home."}});
  n.language.value="original";n.language.onchange();
  n.replacement.oninput({target:{value:"回家吧。"}});
  n.note.oninput({target:{value:"再慢些"}});
  assert.equal(n.nnotes.textContent,1);
  n.next.click();assert.equal(n.reader.hidden,true);
  n.prev.click();assert.equal(n.replacement.value,"回家吧。");
  n.export.click();
  assert.deepEqual(JSON.parse(await n.download.text()).items,[
    {shot:"S01",take:"t1",note:"再慢些",captions:{en:"Come home.",original:"回家吧。"}}
  ]);
  n.replacement.oninput({target:{value:""}});
  n.language.value="en";n.language.onchange();
  assert.equal(n.replacement.value,"Come home.");
  n.replacement.oninput({target:{value:"Go back."}});
  n.note.oninput({target:{value:""}});
  assert.equal(n.export.disabled,true);
  assert.deepEqual(n.checks.querySelectorAll("a").map(a=>a.download),["captions.en.vtt","stem-room.flac"]);
});
