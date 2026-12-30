"use strict";
const $=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)];
const data=JSON.parse($("#data").textContent), {records:R,kinds:K,spec:S}=data;
const ids=Object.keys(R), group=k=>ids.filter(i=>K[i]===k);
const esc=s=>String(s??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const labels={purpose:"Предназначение",story:"История",content:"Содержание",capability:"Способность",asset:"Актив",process:"Процесс",task:"Задача",channel:"Канал",journey:"Путь",brand:"Бренд",product:"Продукт",organisation:"Организация",outcome:"Результат",activity:"Действие",people:"Люди",object:"Объект",relations:"Связь",claims:"Утверждение",sources:"Источник",evidence:"Свидетельство",experiments:"Эксперимент",questions:"Вопрос",options:"Вариант",decisions:"Решение",views:"Представление",proposed:"Предложено",observed:"Наблюдение",reported:"Со слов",hypothesis:"Гипотеза",unknown:"Неизвестно",accepted:"Принято",rejected:"Отклонено",running:"Идёт проверка",planned:"Запланировано",completed:"Завершено",stopped:"Остановлено",unrated:"Не оценена",low:"Низкая",medium:"Средняя",high:"Высокая",supports:"Поддерживает",contradicts:"Противоречит"};
const kind=i=>labels[R[i].type||K[i]],verb=o=>data.verbs[o.verb]||o.verb;
function title(i){let o=R[i];if(K[i]==="relations")return R[o.source].name+" · "+verb(o)+" · "+R[o.target].name;
return o.name||o.title||o.statement||o.excerpt||o.plan||o.rationale||o.question||i}
function links(i){
 const fields=["source","target","claim","subject","subjects","claims","option","evidence","elements","relations"];
 if(["options","decisions"].includes(K[i]))fields.push("question");
 return [...new Set(fields.flatMap(k=>R[i][k]||[]).filter(x=>Object.hasOwn(R,x)))]
}
const adj=Object.fromEntries(ids.map(i=>[i,new Set()]));
ids.forEach(i=>links(i).forEach(j=>{adj[i].add(j);adj[j].add(i)}));
function jump(i,caption=title(i)){return '<button class="jump" data-go="'+i+'"><span class="code">'+i+'</span><span>'+esc(caption)+'</span></button>'}
function card(i,body="",heading=title(i)){return '<button class="card" data-go="'+i+'"><span class="eyebrow">'+esc(kind(i))+' · '+i+'</span><strong>'+esc(heading)+'</strong><span class="copy">'+esc(body)+'</span></button>'}
const empty=t=>'<p class="empty">'+esc(t)+'</p>';
const tabNames={map:data.name,overview:"Модель целиком",evidence:"Проверка утверждений",decision:"Выбор владельца"};
let tab=S.start,selected=S.focus||data.ids[0],zoom=1,back=[];
$("#meta").innerHTML='<b>'+(data.state==="current"?"Текущее состояние":"Целевое состояние")+'</b> / '+esc(S.subtitle||(S.audience==="team"?"Для команды":"Для основателя"));
$("#title").textContent=data.title;$("#question").textContent=data.question;
const svg=new DOMParser().parseFromString(data.svg,"image/svg+xml").documentElement;
$("#map").append(svg);
svg.querySelectorAll(':scope > rect,[data-role=legend]').forEach(e=>e.remove());
svg.removeAttribute("width");svg.removeAttribute("height");
svg.querySelector("title").textContent=data.name;
const palette=new Map();
for(const el of svg.querySelectorAll("[data-id]")){
 const i=el.dataset.id;
 el.setAttribute("tabindex","0");el.setAttribute("role","button");el.setAttribute("aria-label",kind(i)+": "+title(i));
 if(el.classList.contains("el"))palette.set(kind(i),el.firstElementChild.getAttribute("fill"));
 else {const p=el.querySelector("path");if(p){const hit=p.cloneNode();hit.classList.add("hit");hit.removeAttribute("marker-end");el.prepend(hit)}}
 el.addEventListener("keydown",e=>{if(["Enter"," "].includes(e.key)){e.preventDefault();select(i)}});
}
const bbox=svg.getBBox();svg.setAttribute("viewBox",[bbox.x-20,bbox.y-20,bbox.width+40,bbox.height+40].join(" "));
function detail(){
 let i=selected,o=R[i],k=K[i],status=o.status||o.stance||(k==="claims"?o.kind:o.claim?R[o.claim].kind:"");
 let out='<div class="row"><span class="eyebrow">'+esc(kind(i))+'</span><span class="code">'+i+'</span></div><h2>'+esc(title(i))+'</h2>';
 if(status)out+='<span class="badge">'+esc(labels[status]||status)+'</span>';
 if(data.omitted.includes(i))out+='<p>За пределами карты</p>';
 if(o.claim)out+='<p style="margin-top:12px">'+esc(R[o.claim].statement)+'</p>';
 if(k==="decisions")out+='<p>'+esc(R[o.option].name)+'</p>';
 const info={basis:"Основание",confidenceReason:"Почему",locator:"Где найти",date:"Дата",tradeoff:"Цена выбора",success:"Успех",failure:"Отказ",stop:"Остановка",result:"Итог",revisit:"Пересмотр"};
 for(const [key,name] of Object.entries(info))if(o[key])out+='<div class="block"><h3>'+name+'</h3><p>'+esc(o[key])+'</p></div>';
 const props=Object.entries(o.properties||{});
 if(o.confidence)props.push(["Уверенность",labels[o.confidence]]);
 if(o.tags)props.push(["Метки",o.tags.join(", ")]);
 for(const m of o.metrics||[])props.push([m.name,m.value+" "+m.unit+" · "+m.period]);
 if(o.confirmation)props.push(["Подтверждение",Object.values(o.confirmation).join(" · ")]);
 if(props.length)out+='<div class="props">'+props.map(([a,b])=>'<span>'+esc(a)+'</span><span>'+esc(b)+'</span>').join("")+'</div>';
 for(const [id,issue] of data.flags)if(id===i)out+='<p class="warn">'+esc(issue)+'</p>';
 const related=[...adj[i]].sort((a,b)=>Number(K[a]==="views")-Number(K[b]==="views"));
 if(related.length)out+='<div class="block"><h3>Связанные записи · '+related.length+'</h3>'+related.map(j=>{
 const r=R[j];return jump(j,K[j]!=="relations"?title(j):r.source===i?verb(r)+" → "+R[r.target].name:r.target===i?R[r.source].name+" → "+verb(r):title(j))}).join("")+'</div>';
 if(back.length)out+='<button class="more" id="back">← Назад</button>';
 $("#detail").innerHTML=out;$("#detail").scrollTop=0;
 if($("#back"))$("#back").onclick=()=>select(back.pop(),false);
 all("[data-id]").forEach(n=>n.classList.toggle("selected",n.dataset.id===i));
 all(".card").forEach(n=>n.classList.toggle("chosen",n.dataset.go===i));
}
function select(i,remember=true){
 if(!Object.hasOwn(R,i))return;
 if(remember&&i!==selected)back.push(selected);
 selected=i;detail();
 if(innerWidth<=860)$("#detail").scrollIntoView({block:"start"});
}
let page=0;
function overview(){
 let cards=group("elements").map(i=>card(i,R[R[i].claim].statement)).join("");
 const edges=group("relations"),pages=Math.ceil(edges.length/4);
 const chains=edges.slice(4*page,4*page+4).map(i=>{
 const r=R[i],node=j=>'<button class="card" data-go="'+j+'"><span class="eyebrow">'+esc(kind(j))+(S.audience==="team"?" · "+j:"")+'</span><strong>'+esc(title(j))+'</strong></button>';
 return '<div class="chain">'+node(r.source)+'<button class="arrow" data-go="'+i+'">'+esc(verb(r))+'<span></span></button>'+node(r.target)+'</div>'
 }).join("");
 const paging=pages>1?'<div class="row pages"><button id="prevPage" '+(!page?'disabled':'')+'>← Назад</button><span>'+(page+1)+' / '+pages+'</span><button id="nextPage" '+(page+1===pages?'disabled':'')+'>Далее →</button></div>':"";
 return '<div class="eyebrow">Предприятие · '+group("elements").length+' элементов</div><h2>Что обеспечивает результат</h2>'+chains+paging+(edges.length?'<details><summary>Все элементы</summary><div class="grid">'+cards+'</div></details>':'<div class="grid">'+cards+'</div>');
}
function evidence(){
 const keys=group("claims").filter(i=>R[i].kind==="hypothesis"||group("evidence").some(j=>R[j].claim===i));
 const other=group("claims").filter(i=>!keys.includes(i));
 return (keys.map(i=>{
 const ev=group("evidence").filter(j=>R[j].claim===i);
 const sides=["supports","contradicts"].map(s=>'<div><div class="sectionLabel">'+(s==="supports"?"За":"Против")+'</div>'+(ev.filter(j=>R[j].stance===s).map(j=>card(j,R[R[j].source].title)).join("")||empty("Свидетельств нет"))+'</div>').join("");
 return '<div class="storyGroup"><div class="eyebrow">Основание · '+i+'</div><h2>'+esc(title(i))+'</h2>'+jump(i,"Уверенность: "+labels[R[i].confidence])+'<div class="split">'+sides+'</div><div class="block">'+[...adj[i]].filter(j=>["experiments","decisions"].includes(K[j])).map(j=>jump(j)).join("")+'</div></div>'}).join("")||empty("Гипотез и свидетельств пока нет."))+
 (other.length?'<details><summary>Другие утверждения · '+other.length+'</summary>'+other.map(i=>jump(i)).join("")+'</details>':"");
}
function decisions(){
 return group("questions").map(i=>{
 const opts=group("options").filter(j=>R[j].question===i),ds=group("decisions").filter(j=>R[j].question===i);
 return '<div class="storyGroup"><div class="eyebrow">Управленческий вопрос · '+i+'</div><h2>'+esc(title(i))+'</h2><div class="grid">'+opts.map(j=>card(j,R[j].tradeoff)).join("")+'</div>'+
 (ds.map(j=>'<div class="block"><div class="sectionLabel">'+esc(labels[R[j].status])+'</div>'+card(j,R[j].rationale,R[R[j].option].name)+'<div class="connector">Пересмотр: '+esc(R[j].revisit)+'</div>'+[...new Set([...R[j].claims,...R[R[j].option].claims])].map(c=>jump(c)).join("")+'</div>').join("")||empty("Решение ещё не предложено."))+'</div>'}).join("")||empty("В этой модели нет управленческих вопросов.");
}
function show(next){
 tab=next;
 all("[data-tab]").forEach(n=>n.setAttribute("aria-pressed",n.dataset.tab===tab));
 $("#caption").textContent=tabNames[tab];
 const map=tab==="map";$("#viewport").hidden=$("#zoom").hidden=!map;$("#story").hidden=map;
 $("#story").innerHTML=map?"":({overview,evidence,decision:decisions})[tab]();$("#story").scrollTop=0;
 if($("#nextPage")){
   $("#nextPage").onclick=()=>{page++;show("overview")};
   $("#prevPage").onclick=()=>{page--;show("overview")};
 }
 if(!map){
  const first=$("#story [data-go]");
  if(first&&!$("#story [data-go='"+selected+"']"))selected=first.dataset.go;
 }
 $("#legend").innerHTML=map?[...palette].map(([n,c])=>'<span class="legendItem"><i class="dot" style="background:'+(/^#[0-9a-f]+$/i.test(c)?c:"#aaa")+'"></i>'+esc(n)+'</span>').join("")+
 (data.omitted.length?'<button class="more" id="outside">Вне карты: '+data.omitted.length+'</button>':""):"Управленческое представление · не нотация EDGY";
 if($("#outside"))$("#outside").onclick=()=>modal("За пределами карты",data.omitted.map(i=>jump(i)).join(""));
 if(map&&!data.ids.includes(selected))selected=data.ids[0];
 detail();
}
const flags=data.flags.filter(f=>f[1].includes("противоречивые")||f[1].includes("опровержение"));
const issues=flags.length?flags:data.flags;
if(issues.length){const [key,msg]=issues[0];$("#issues").innerHTML='<button class="notice"><b>'+esc(msg[0].toUpperCase()+msg.slice(1))+'</b><span>'+esc(title(key))+'</span><span>Проверить'+(issues.length>1?" ("+issues.length+")":"")+' →</span></button>';$(".notice").onclick=()=>{show("evidence");select(key);if(issues.length>1)modal("Требует проверки",issues.map(([i,m])=>jump(i,m+": "+title(i))).join(""))}}
function modal(t,body){$("#modalTitle").textContent=t;$("#inside").innerHTML=body;$("#modal").showModal();$("#inside").scrollTop=0}
$("#close").onclick=()=>$("#modal").close();
document.addEventListener("click",e=>{
 const el=e.target.closest("[data-go],[data-id],[data-tab]");if(!el)return;
 if(el.dataset.tab){show(el.dataset.tab);return}
 if($("#modal").open)$("#modal").close();
 select(el.dataset.go||el.dataset.id)
});
function resize(n){zoom=Math.max(.6,Math.min(3,Math.round(n*10)/10));$("#map").style.width=Math.round(100*zoom)+"%";$("#fit").textContent=Math.round(zoom*100)+"%";$("#minus").disabled=zoom<=.6;$("#plus").disabled=zoom>=3}
$("#minus").onclick=()=>resize(zoom-.2);$("#plus").onclick=()=>resize(zoom+.2);$("#fit").onclick=()=>resize(1);
$("#search").onclick=()=>{
 modal("Поиск по всей модели",'<input type="search" id="query" placeholder="Название, фраза или ID" aria-label="Поиск по модели"><div id="matches"></div>');
 const q=$("#query");q.focus();q.oninput=()=>{const v=q.value.trim().toLowerCase();$("#matches").innerHTML=ids.filter(i=>(kind(i)+" "+title(i)+" "+JSON.stringify(R[i])).toLowerCase().includes(v)).map(i=>jump(i)).join("")||empty("Ничего не найдено.")};q.oninput()
};
document.addEventListener("keydown",e=>{if(!$("#modal").open&&(e.key==="/"||((e.metaKey||e.ctrlKey)&&e.key==="k"))){e.preventDefault();$("#search").click()}});
$("#download").onclick=()=>{
 modal("Экспорт",'<button class="action" id="svgfile">Карта EDGY · SVG</button><button class="action" id="drawfile">Карта EDGY · Draw.io</button><button class="action" id="paper">Печать текущего экрана / PDF</button><p class="copy">SVG и Draw.io содержат только элементы выбранной карты. Полный HTML включает также знания и решения.</p>');
 function save(name,mime,body){const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([body],{type:mime}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)}
 $("#svgfile").onclick=()=>save("edgy.ru.svg","image/svg+xml",data.svg);
 $("#drawfile").onclick=()=>save("edgy.drawio","application/xml",data.drawio);
 $("#paper").onclick=()=>{$("#modal").close();window.print()}
};
$("#credits").onclick=()=>{modal("EDGY Explorer",'<p>Оформление: Diagram Design, Cathryn Lavery (MIT). Нотация: EDGY 23, Intersection Group и Milan Guenther (CC BY-SA 4.0). Генератор: Roope Ahola. Русская адаптация и интерактивная навигация.</p><pre><span id="licenses"></span></pre>');
$("#licenses").textContent=$("#lic").textContent;}
show(tab);
