"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const el = (tag, text, cls) => {
    const node=document.createElement(tag);
    if (text!==null && text!==undefined) node.textContent=text;
    if (cls) node.className=cls;
    return node;
  };
  const model=JSON.parse($("model").textContent);
  const {shots,cut,fps,frames,assets}=model;
  const player=$("player");
  const notes=new Map();
  const suggestions=new Map();
  const language=$("language");
  const primary=cut?.subtitle_lang||"original";
  const languages=new Set([primary]);
  for(const s of shots)for(const lang of Object.keys(s.lines||{}))languages.add(lang);
  for(const lang of languages){
    const option=el("option",(lang==="original"?"原文":lang)+(lang===primary?" · 主字幕":""));
    option.value=lang;language.append(option);
  }
  language.value=primary;
  const pending=key=>notes.has(key)||suggestions.has(key);
  const chips=[],rows=[];
  let active=-1;
  const tc=f => {
    const v=Math.max(0,Math.floor(f));
    const time=[Math.floor(v/fps/60)%60,Math.floor(v/fps)%60,v%fps];
    if(frames>=fps*3600)time.unshift(Math.floor(v/fps/3600));
    return time.map(n=>String(n).padStart(2,"0")).join(":");
  };
  const selected=s=>s.takes.find(t=>t.selected);
  if(model.screening){
    $("compare").hidden=true;
    $("tabs").querySelectorAll("button").forEach(b=>{if(b.dataset.page==="cast") b.hidden=true;});
  }
  const meta={sim:"离线模拟",loop:"回环模拟",local:"本地导入",h3:"H3 回执"};
  $("mode").textContent=meta[model.backend];
  $("title").textContent=model.title;
  document.title=model.title+" · H3 Studio";
  $("info").textContent=[model.chapters+" 章",shots.length+" 镜",(frames/fps).toFixed(2)+" 秒",fps+" fps"].join("　/　");
  $("cut").textContent=cut?({SIMULATION:"模拟预演",HOLD:"待核查",REVIEW:"待审片"})[cut.state]:"分镜草案";
  $("foot").textContent="H3 Studio "+model.version+"  /  "+model.revision.slice(0,9);
  if(cut) player.src=cut.media;
  else {player.hidden=true;$("empty").hidden=false;}
  const wave=cut?.qc?.waveform, slider=$("scrub");
  if(wave?.peaks.length){
    $("wave").hidden=false;
    slider.max=String(frames-1);
    for(const h of wave.peaks){
      const bar=el("i");bar.style.height=Math.max(3,h)+"%";
      $("peaks").append(bar);
    }
    slider.oninput=()=>{
      const f=Number(slider.value);
      player.pause();player.currentTime=f/fps;
      choose(shots.findLastIndex(s=>s.start<=f));
      updateTime(f);
    };
  }
  const captions=(!cut?.burned && cut?.captions)||[];
  function updateTime(frame){
    const now=Math.max(0,Math.min(frames-1,frame));
    $("timer").textContent=tc(frame)+" / "+tc(frames);
    if(wave){
      slider.value=String(now);
      slider.setAttribute("aria-valuetext",tc(now));
      $("needle").style.left=100*now/Math.max(1,frames-1)+"%";
    }
    if(captions.length){
      let lo=0,hi=captions.length;
      while(lo<hi){
        const mid=(lo+hi)>>1;
        if(captions[mid].end<=frame)lo=mid+1;else hi=mid;
      }
      const c=captions[lo];
      $("sub").hidden=false;
      $("sub").textContent=c && c.start<=frame?c.text:"";
    }
  }
  function showLine(){
    const shot=shots[active];
    const value=shot.lines?.[language.value]||shot.line||"";
    $("reader").hidden=!value;
    const replacement=suggestions.get(shot.id)?.get(language.value);
    $("line").textContent=replacement?"建议　"+replacement:"“"+value+"”";
    $("replacement").value=replacement||"";
    $("replacement").placeholder=value;
    $("editor").hidden=true;
    $("suggest").textContent=replacement?"修改建议":"改字幕";
  }
  language.onchange=showLine;
  $("suggest").onclick=()=>{
    player.pause();
    $("editor").hidden=!$("editor").hidden;
    if(!$("editor").hidden)$("replacement").focus();
  };
  function reveal(node,parent,axis){
    const n=node.getBoundingClientRect(),p=parent.getBoundingClientRect();
    if(axis==="x" && (n.left<p.left || n.right>p.right)) parent.scrollLeft+=n.left-p.left-20;
    if(axis==="y" && (n.top<p.top || n.bottom>p.bottom)) parent.scrollTop+=n.top-p.top-16;
  }
  function choose(i,seek=false){
    if(i<0||i>=shots.length)return;
    const s=shots[i];
    if(seek && cut) player.currentTime=s.start/fps;
    if(i===active)return;
    active=i;
    [chips,rows].forEach(group=>group.forEach((r,j)=>{
      r.classList.toggle("now",i===j);
      r.setAttribute("aria-current",i===j?"true":"false");
    }));
    reveal(rows[i],$("shots"),"y");reveal(chips[i],$("timeline"),"x");
    $("chapter").textContent="第 "+s.chapter+" 章 · "+s.title;
    $("current").textContent=s.id+"　"+s.beat;
    showLine();
    $("compare").textContent="查看候选 ("+s.takes.length+")";
    $("compare").disabled=!s.takes.length;
    $("note").value=notes.get(s.id)||"";
    updateTime(s.start);
    $("prev").disabled=i===0;$("next").disabled=i===shots.length-1;
  }
  function mark(i){
    const s=shots[i],label=rows[i].querySelector(".state");
    const state={CURRENT:"已就绪",MISSING:"待生成",MISSING_INPUT:"缺少输入素材",CHANGED:"输入有变",UPSTREAM:"上游有变",CORRUPT:"文件损坏"};
    label.textContent=pending(s.id)?"已记录意见":state[s.state]+(s.takes.length?" · "+s.takes.length+" 个候选":"");
    label.classList.toggle("queued",pending(s.id)||s.state!=="CURRENT");
  }
  shots.forEach((s,i)=>{
    const btn=el("button"),img=el("span",null,"thumb"),body=el("span");
    const thumb=selected(s)?.sheet;
    if(thumb)img.style.backgroundImage='url("'+thumb+'")';else img.textContent=s.id;
    const h=el("span",null,"meta");
    h.append(el("span",s.id,"ordinal"),el("span",tc(s.start)+"　"+((s.end-s.start)/fps).toFixed(1)+"s"));
    body.append(h,el("span",s.beat,"desc"),el("span","","state"));
    btn.append(img,body);btn.onclick=()=>choose(i,true);rows.push(btn);$("shots").append(btn);
    const chip=el("button",s.id);
    chip.style.flexGrow=String(s.end-s.start);chip.style.flexBasis="0px";
    chip.onclick=btn.onclick;chip.title=s.beat;chips.push(chip);$("timeline").append(chip);
    mark(i);
  });
  player.ontimeupdate=()=>{
    const frame=Math.round(player.currentTime*fps);
    if(!player.paused && ![$("note"),$("replacement")].includes(document.activeElement))choose(shots.findLastIndex(s=>s.start<=frame));
    updateTime(frame);
  };
  player.onseeked=()=>{
    const frame=Math.round(player.currentTime*fps);
    choose(shots.findLastIndex(s=>s.start<=frame));
    updateTime(frame);
  };
  $("prev").onclick=()=>choose(active-1,true);
  $("next").onclick=()=>choose(active+1,true);
  $("note").onfocus=()=>player.pause();
  const countEdits=()=>{
    const count=new Set([...notes.keys(),...suggestions.keys()]).size;
    $("nnotes").textContent=count;$("export").disabled=!count;mark(active);
  };
  $("replacement").onfocus=()=>player.pause();
  $("replacement").oninput=e=>{
    const shot=shots[active],lang=language.value,text=e.target.value.trim();
    const changes=suggestions.get(shot.id)||new Map();
    const before=shot.lines?.[lang]||shot.line;
    if(text && text!==before)changes.set(lang,text);else changes.delete(lang);
    if(changes.size)suggestions.set(shot.id,changes);else suggestions.delete(shot.id);
    $("line").textContent=changes.has(lang)?"建议　"+text:"“"+before+"”";
    countEdits();
  };
  $("note").oninput=e=>{
    const key=shots[active].id;
    if(e.target.value.trim())notes.set(key,e.target.value);else notes.delete(key);
    countEdits();
  };
  $("export").disabled=true;
  $("export").onclick=()=>{
    const items=shots.filter(s=>pending(s.id)).map(s=>({
      shot:s.id,take:selected(s)?.id||s.selection||null,note:notes.get(s.id)||"",
      ...(suggestions.has(s.id)?{captions:Object.fromEntries(suggestions.get(s.id))}:{})
    }));
    const data={format:"h3-review-1",project:model.id,backend:model.backend,revision:model.revision,cut:cut?.id||null,items};
    const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    const link=el("a");link.href=url;link.download=model.id+"-notes.json";link.click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
    $("hint").textContent="请将导出的 JSON 交给导演 Agent。尚未修改工程。";
  };
  $("compare").onclick=()=>{
    player.pause();
    $("takes").replaceChildren();
    const s=shots[active];$("dialog-title").textContent=s.id+" · 原始候选";
    s.takes.forEach(t=>{
      const box=el("article"),v=el("video");
      v.preload="metadata";v.controls=true;v.playsInline=true;v.src=t.file;
      box.append(el("strong","Take "+String(t.number).padStart(2,"0")+(t.selected?"　已选用":"")),v,el("code",t.id),
        el("p","Seed "+t.seed+" · 生成耗时 "+(t.seconds??"—")+" s"));
      $("takes").append(box);
    });
    $("modal").showModal();
  };
  $("close").onclick=()=>$("modal").close();
  $("modal").onclose=()=>$("takes").querySelectorAll("video").forEach(v=>v.pause());
  document.addEventListener("keydown",e=>{
    if(e.target.matches("textarea, button, video, select, input")||$("modal").open||e.altKey||e.ctrlKey||e.metaKey)return;
    if(e.key==="ArrowLeft")choose(active-1,true);
    if(e.key==="ArrowRight")choose(active+1,true);
    if(e.code==="Space" && cut){e.preventDefault(); if(player.paused)player.play();else player.pause();}
  });
  $("tabs").querySelectorAll("button").forEach(b=>b.onclick=()=>{
    $("tabs").querySelectorAll("button").forEach(other=>{
      other.classList.toggle("active",other===b);$(other.dataset.page).hidden=other!==b;
    });
    if(b.dataset.page==="shots")reveal(rows[active],$("shots"),"y");
  });
  assets.forEach(a=>{
    const art=el("article");
    art.append(el("strong",a.name),el("span","　"+a.id,"meta"));
    if(a.src){const im=el("img");im.alt=a.name;im.loading="lazy";im.src=a.src;art.append(im);}
    art.append(el("p",a.desc));$("cast").append(art);
  });
  if(!assets.length)$("cast").append(el("article","这个项目没有独立的角色或场景参考图。"));
  function metric(head,text,container=$("checks")){
    const block=el("article");
    block.append(el("strong",head),el("p",text));container.append(block);
    return block;
  }
  if(cut){
    const q=cut.qc;
    metric("技术验收 · "+q.verdict,q.issues.length?q.issues.join(" / "):"仍需看完全片，检查人物、台词和情绪。");
    metric("画面 · "+q.media.width+" × "+q.media.height,q.media.frames+" 帧　"+q.media.fps+" fps");
    metric("声音 · "+q.media.hz/1000+" kHz",(q.levels.lufs??"—")+" LUFS　真峰值 "+(q.levels.peak??"—")+" dBTP");
    const events=q.picture?.events||[];
    if(q.picture)metric("画面扫描 · "+events.length+" 处提示","在压字幕前扫描。黑场、画面近乎不变和镜内突变建议复查。");
    const observations=q.picture?.observations||[];
    if(observations.length){
      const info=metric("局部微动 · "+observations.length+" 段","画面仍有变化，已与疑似停帧分开。");
      let focus=0;
      const go=el("button","查看微动段");
      go.onclick=()=>{
        const item=observations[focus];
        player.pause();player.currentTime=item.frame/fps;
        choose(shots.findIndex(s=>s.id===item.shot));
        $("timer").textContent=tc(item.frame)+" / "+tc(frames);
        focus=(focus+1)%observations.length;
        go.textContent="查看微动段 "+(focus+1)+" / "+observations.length;
      };
      info.append(go);
    }
    const kindName={voice:"对白窗静音或缺证据",black:"黑场",cut:"镜内突变",freeze:"疑似停帧"};
    const issues=events.map(x=>({...x}));
    for(const row of q.voice_windows||[]){
      if(!row.detected_energy)issues.push({...row,kind:"voice"});
    }
    if(issues.length){
      issues.sort((a,b)=>a.frame-b.frame);
      const list=el("div",null,"alert-list"),size=12;
      let filtered=issues,page=0;
      const prev=el("button","上一页"),next=el("button","下一页"),last=el("button","末页");
      const where=el("output"),toNow=el("button","当前镜附近");
      const render=()=>{
        const pages=Math.ceil(filtered.length/size);
        page=Math.max(0,Math.min(pages-1,page));
        prev.disabled=page===0;
        last.disabled=next.disabled=page+1===pages;
        where.textContent=(page+1)+" / "+pages;
        list.replaceChildren();
        for(const issue of filtered.slice(page*size,page*size+size)){
          const block=metric(issue.shot+" · "+kindName[issue.kind],tc(issue.frame)+"  –  "+tc(issue.end),list);
          const jump=el("button","跳到此处");
          jump.onclick=()=>{
            player.pause();
            player.currentTime=issue.frame/fps;
            choose(shots.findIndex(s=>s.id===issue.shot));
            $("timer").textContent=tc(issue.frame)+" / "+tc(frames);
          };
          block.append(jump);
        }
      };
      if(issues.length>size){
        const filters=el("div",null,"qc-pager"),nav=el("div",null,"qc-pager");
        const tabs=[];
        for(const [kind,label] of Object.entries({all:"全部",...kindName})){
          const group=kind==="all"?issues:issues.filter(item=>item.kind===kind);
          if(!group.length)continue;
          const button=el("button",label+" "+group.length);
          button.dataset.kind=kind;
          button.setAttribute("aria-pressed",kind==="all"?"true":"false");
          button.onclick=()=>{
            tabs.forEach(t=>t.setAttribute("aria-pressed",t===button?"true":"false"));
            filtered=group;page=0;render();
          };
          filters.append(button);tabs.push(button);
        }
        prev.onclick=()=>{page--;render();};
        next.onclick=()=>{page++;render();};
        last.onclick=()=>{page=Math.ceil(filtered.length/size)-1;render();};
        toNow.onclick=()=>{
          const index=filtered.findIndex(i=>i.end>=(shots[active]?.start||0));
          page=index<0?Math.ceil(filtered.length/size)-1:Math.floor(index/size);
          render();
        };
        where.setAttribute("aria-live","polite");
        nav.append(prev,where,next,last,toNow);
        $("checks").append(filters,nav);
      }
      $("checks").append(list);
      render();
    }
    const card=metric("剪辑文件",cut.id);
    const files={"timeline.json":"时间轴","qc.json":"检查报告","captions.srt":"主字幕 SRT","captions.vtt":"主字幕 VTT","film.mp4":"视频"};
    for(const name of Object.keys(cut.files)){
      if(/^stem-[a-z]+\.flac$/.test(name))files[name]="分轨 "+name.slice(5,-5);
      if(/^captions\.[A-Za-z0-9-]+\.(srt|vtt)$/.test(name))files[name]=name.slice(9);
    }
    for(const [name,label] of Object.entries(files)){
      if(!(name in cut.files)) continue;
      const link=el("a",label);link.href=model.screening?name:"../"+cut.folder+"/"+name;link.download=name;card.append(link);
    }
  }else metric("等待合成","请核对当前镜头状态，完成剪辑后重新生成审片页。");
  model.warnings.forEach(t=>metric("试拍提示",t));
  choose(0);
})();
