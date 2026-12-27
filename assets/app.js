"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
$("template-note")?.remove();
const colors = {not_started:"#798b87", learning:"#346cab", practiced:"#795bad", mastered:"#15735d", needs_review:"#bd5b23"};
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};
function svg(tag, attrs, parent, text){
  const s = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k,v] of Object.entries(attrs)) s.setAttribute(k,v);
  if (text != null) s.textContent = text;
  parent.append(s);
  return s;
}
function dot(status){
  const d=el("i",null,"dot");
  d.style.background=colors[status];
  return d;
}
let p, selected, limit, monthly=false;
const get = id => p.nodes.find(n=>n.id===id);
function card(item,i){
  const b=el("button",null,"card");
  const theme=[["#15695b","#dbf2e7"],["#51599b","#ececfc"],["#a75b30","#fcebd9"],["#2e6896","#e7f1ff"]][i%4];
  b.style.setProperty("--tone",theme[0]);
  b.style.setProperty("--tint",theme[1]);
  const row=el("div",null,"row");
  const icon=/python/i.test(item.name)?"</>":/代数|数学/.test(item.name)?"∑":/英|语/.test(item.name)?"Aa":"✧";
  row.append(el("span",icon,"icon"),el("strong",item.name),el("small",item.paused?"已暂停":item.stage));
  b.append(row);
  function bar(label,ratio,value,secondary=false){
    const r=el("div",null,"row metric"),track=el("div",null,"track"),fill=el("div");
    r.append(el("span",label),el("small",ratio),el("b",value));
    if(secondary)fill.style.background="#936139";
    fill.style.width=(secondary?item.percent:item.learning.percent)+"%";
    track.append(fill);b.append(r,track);
  }
  const c=item.learning;
  bar(c.provisional?"暂定进度":"学习进度",c.done+" / "+c.total+" "+c.unit,c.percent+"%");
  bar("已验证掌握",item.done+" / "+item.total+" 个知识点",item.assessed?item.percent+"%":"待测",true);
  b.onclick=()=>selectProject(i);
  return b;
}
function selectProject(i){
  p=data.projects[i];
  [...$("cards").children].forEach((b,j)=>b.setAttribute("aria-pressed",String(i===j)));
  selected=p.focus || p.nodes[0].id;
  $("eyebrow").textContent=(p.paused?"已暂停":p.focus?"下一步":"已完成")+"　/　"+p.name;
  $("focus").textContent=p.current && p.learning.by==="stage" ? p.stage+" · 继续学习" : get(p.focus)?.title || "当前路线已掌握";
  $("task").textContent=p.next;
  $("goal").textContent=[p.goal,p.course?.basis,p.course?.scope,p.learning.provisional?"暂定路线":""].filter(Boolean).join(" · ");
  $("copy").textContent="复制续学简报";
  $("stages").replaceChildren();
  [...new Set(p.nodes.map(n=>n.stage))].forEach((name,i)=>{
    const list=p.nodes.filter(n=>n.stage===name), done=list.filter(n=>n.status==="mastered").length;
    const complete=list.every(n=>n.studied);
    const b=el("button",null,"stage"+(complete?" complete":name===p.stage?" current":""));
    const title=el("span",name);
    title.append(el("small",(complete?"已学完":name===p.stage?"进行中":"已学 "+list.filter(n=>n.studied).length+"/"+list.length)+" · 验证 "+done+"/"+list.length));
    b.append(el("span",complete?"✓":String(i+1).padStart(2,"0"),"step"),title);
    b.onclick=()=>inspect((list.find(n=>n.status!=="mastered")||list[0]).id,true);
    $("stages").append(b);
  });
  $("filter").value="";limit=5;
  $("weak").textContent="薄弱点 · "+p.weak.length;
  draw();inspect(selected);timeline();reports();
}
function draw(){
  const g=$("graph");g.replaceChildren();
  const layers=[],depth=new Map(),coords=new Map();
  for(const n of p.nodes){
    const col=Math.max(0,...n.requires.map(k=>depth.get(k)+1));
    depth.set(n.id,col);(layers[col]??=[]).push(n);
  }
  const gap=202,rows=Math.max(...layers.map(l=>l.length)),height=rows*96+34;
  const width=layers.length*gap-10;
  g.setAttribute("viewBox","0 0 "+width+" "+height);
  g.setAttribute("width",width);
  g.style.maxWidth=width<=1450 && $("scroll").clientWidth>=width*.77?"100%":"none";
  layers.forEach((layer,i)=>layer.forEach((n,j)=>{
    coords.set(n.id,[16+i*gap,17+(rows-layer.length)*48+j*96]);
  }));
  const marker=svg("marker",{id:"arr",markerWidth:7,markerHeight:7,refX:6,refY:3.5,orient:"auto"},svg("defs",{},g));
  svg("path",{d:"M0 0 7 3.5 0 7Z",fill:"#91a99f"},marker);
  for(const n of p.nodes){
    const [x,y]=coords.get(n.id);
    for(const key of n.requires){
      const [sx,sy]=coords.get(key),a=sx+156,b=sy+36,z=y+36;
      const lane=6+(depth.get(key)%3)*4;
      const d=x-a>gap?"M"+a+" "+b+"h14V"+lane+"H"+(x-17)+"V"+z+"H"+(x-3):
        "M"+a+" "+b+"C"+(a+26)+" "+b+" "+(x-26)+" "+z+" "+(x-3)+" "+z;
      svg("path",{d,stroke:"#91a99f","stroke-width":1.7,fill:"none","marker-end":"url(#arr)"},g);
    }
  }
  for(const n of p.nodes){
    const [x,y]=coords.get(n.id),color=colors[n.status];
    const node=svg("g",{class:"node",tabindex:0,role:"button","aria-label":n.title+" "+data.states[n.status],
      "data-key":n.id,transform:"translate("+x+" "+y+")"},g);
    svg("title",{},node,n.title);
    svg("rect",{width:156,height:72,rx:12,fill:"white",stroke:color},node);
    svg("circle",{cx:15,cy:20,r:4,fill:color},node);
    svg("text",{x:25,y:24,fill:color,"font-size":12},node,(n.studied&&n.status==="learning"?"已学 · 待验证":data.states[n.status])+(n.blocked.length?" · 待前置":""));
    const title=svg("text",{x:12,y:51,fill:"#203c35","font-size":14,"font-weight":600},node,n.title);
    let str=Array.from(n.title);
    while(title.getComputedTextLength()>132 && str.length) {str.pop();title.textContent=str.join("")+"…";}
    node.onclick=()=>inspect(n.id);
    node.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();inspect(n.id);}};
  }
}
function inspect(id,jump=false){
  selected=id;
  const n=get(id),d=$("detail");
  for(const node of $("graph").querySelectorAll(".node")){
    const chosen=node.dataset.key===id;
    node.classList.toggle("selected",chosen);
    node.setAttribute("aria-pressed",String(chosen));
    if(chosen){
      const box=node.getBoundingClientRect(),sc=$("scroll"),bounds=sc.getBoundingClientRect();
      sc.scrollLeft+=box.left-bounds.left-(sc.clientWidth-box.width)/2;
      sc.scrollTop+=box.top-bounds.top-(sc.clientHeight-box.height)/2;
    }
  }
  const h=el("h3");h.append(dot(n.status),n.title+" · "+(n.studied?"已学完 · ":"")+(n.studied&&n.status==="learning"?"待验证":data.states[n.status]));
  d.replaceChildren(h,el("small",n.stage+" / "+n.module+"　·　独立通过 "+n.passes.length+" 次　·　最近得分 "+(n.score??"暂无")));
  if(n.requires.length)d.append(el("p","前置："+n.requires.map(k=>get(k).title).join("、")));
  if(n.blocked.length)d.append(el("p","先补习："+n.blocked.join("、"),"warn"));
  if(n.weak)d.append(el("p","复习原因："+n.weak,"warn"));
  d.append(el("p","任务："+n.task));
  const last=p.history.filter(e=>e.node===id).at(-1);
  if(last&&last.note!==n.weak)d.append(el("p","最近记录："+last.note));
  if(jump){$("map").scrollIntoView({block:"start"});d.focus({preventScroll:true});}
}
function timeline(){
  const filter=$("filter").value;
  const rows=p.history.filter(e=>!filter||(filter==="test"?["quiz","verify"].includes(e.kind):e.kind===filter)).reverse();
  $("timeline").replaceChildren();
  for(const e of rows.slice(0,limit)){
    const row=el("div",null,"event");
    row.append(el("small",e.date+"　·　"+e.label),el("strong",(e.title||p.name)+(e.score!=null?"　"+e.score+" 分":"")),
      el("p",e.note+(e.blocked?.length?"（前置未通过，未计入掌握）":"")));
    $("timeline").append(row);
  }
  if(!rows.length)$("timeline").append(el("p","暂无此类记录"));
  $("more").hidden=rows.length<=limit;
}
function reports(){
  $("switch").textContent=monthly?"返回本周":"月度对比";
  $("period").replaceChildren();
  for(const k of monthly?["上月","本月"]:["本周"]){
    $("period").append(el("strong",k),el("p",p.report[k]));
  }
  $("gaps").replaceChildren(el("h3","待复习 · "+p.weak.length));
  for(const key of p.weak){
    const n=get(key),b=el("button",n.title+" ↗");
    b.onclick=()=>inspect(key,true);
    $("gaps").append(b,el("p",n.weak));
  }
  if(!p.weak.length)$("gaps").append(el("p","暂无已知薄弱点"));
  $("gaps").append(el("p","最近学习 · "+(p.last||"尚无确切日期")));
}
$("copy").onclick=async()=>{
  const text=["# "+p.name+" · 续学简报",p.goal,"项目 "+p.id+" · "+p.stage+(p.learning.provisional?" · 暂定路线":"")+" · 已学完 "+p.learning.done+"/"+p.learning.total+p.learning.unit+" · 已验证掌握 "+p.done+"/"+p.total,
    "当前："+(p.focus?get(p.focus).title+" ("+p.focus+")":"已完成")+"　"+p.next,...p.weak.map(k=>get(k).title+"："+get(k).weak),
    ...p.history.slice(-6).map(e=>e.date+" "+e.label+" "+(e.title||"")+" "+(e.score!=null?e.score+" 分 ":"")+e.note+(e.blocked?.length?"（前置未通过，未计入掌握）":"")),
    "请用中文辅导，一次只出一道新题，等我作答后再评分和解释。"].join("\n");
  try{await navigator.clipboard.writeText(text);$("copy").textContent="已复制 ✓";}
  catch{const t=document.querySelector("textarea");t.value=text;document.querySelector("dialog").showModal();t.select();}
};
$("inspect").onclick=()=>inspect(p.focus||selected,true);
$("filter").onchange=()=>{limit=5;timeline();};
$("more").onclick=()=>{limit+=10;timeline();};
$("switch").onclick=()=>{monthly=!monthly;reports();};
$("weak").onclick=()=>$("gaps").scrollIntoView({block:"center"});
$("stamp").textContent="离线快照 · "+data.today;
$("count").textContent=data.projects.length;
for(const [status,name] of Object.entries(data.states)){
  const span=el("span");span.append(dot(status),name);$("legend").append(span);
}
data.projects.forEach((p,i)=>$("cards").append(card(p,i)));
if(data.projects.length)selectProject(0);
else{$("workspace").hidden=true;$("cards").append(el("p","还没有项目。请告诉学习助手你想学什么，建项后再生成仪表盘。"));}
function active(){
  const sections=["home","map","history","report"];
  let id=sections.filter(k=>$(k).getBoundingClientRect().top<100).at(-1)||"home";
  if(location.hash==="#history" && id==="report")id="history";
  for(const a of document.querySelectorAll("nav a"))a.classList.toggle("active",a.hash==="#"+id);
}
window.addEventListener("resize",()=>{if(p){draw();inspect(selected);}});
window.addEventListener("scroll",active,{passive:true});active();
