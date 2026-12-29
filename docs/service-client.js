async function postJSON(path,payload) {
  const csrf = document.cookie.split('; ').find(x=>x.startsWith('csrftoken='))?.split('=')[1]
  const r=await fetch(path,{method:"POST",headers:{"X-CSRFToken":csrf||"", "Content-Type":"application/json"},body:JSON.stringify(payload)})
  const body=await r.json()
  if(!r.ok)throw Error(body.error||"Проверьте ответы")
  return body
}

function loadProfile(raw){
  const profile=raw&&typeof raw==="object"?{...raw}:{}
  profile.seen_work_ids??=profile.seenWorkIds||[]
  profile.minutes??=profile.duration||""
  return profile
}

if(document.body.dataset.service==="live"){
  const $ = selector => document.querySelector(selector)
  const all = selector => [...document.querySelectorAll(selector)]
  function el(tag, text="", cls=""){
    const node = document.createElement(tag)
    node.textContent = text
    if(cls) node.className = cls
    return node
  }
  function link(label, href, cls){
    const a=el("a",label,cls)
    a.href=href
    return a
  }
  function button(label, fn, cls="text"){
    const b=el("button",label,cls)
    b.type="button"
    b.onclick=fn
    return b
  }
  function remember(key,value){
    try{localStorage.setItem(key,JSON.stringify(value))}catch{}
  }
  function recall(key){
    try{return JSON.parse(localStorage.getItem(key))}catch{return null}
  }
  async function request(url,body){
    try{
      if(body) return await postJSON(url,body)
      const r=await fetch(url)
      if(!r.ok)throw new TypeError()
      return await r.json()
    }catch(error){
      if(error instanceof TypeError || error instanceof SyntaxError) throw Error("Нет связи с сервисом. Попробуйте ещё раз.")
      throw error
    }
  }
  function retry(area,error,fn){
    const block=el("div","","empty")
    block.append(el("p",error.message),button("Повторить",fn,"quiet"))
    area.replaceChildren(block)
  }
  function loading(area){
    const note=el("div","Загружаем спектакли…","loading")
    note.setAttribute("role","status")
    area.replaceChildren(note)
  }
  function dateLabel(iso){
    return new Date(iso).toLocaleString("ru-RU",{day:"numeric",month:"short",weekday:"short",hour:"2-digit",minute:"2-digit",timeZone:"Europe/Moscow"})
  }
  function price(d){
    return d.low == null ? "" : "от "+Number(d.low).toLocaleString("ru-RU")+" ₽"
  }
  function photo(item){
    const img=el("img")
    img.alt=""
    img.width=420
    img.height=270
    img.loading="lazy"
    img.referrerPolicy="no-referrer"
    img.onerror=()=>{img.onerror=null;img.src="/static/curtain.webp"}
    const path=/^https:\/\/media\.ticketland\.ru\/images\/420x270\/([\w/-]+\.(?:png|jpe?g))$/.exec(item.poster)
    img.src=path ? document.body.dataset.posterRoot+path[1] : "/static/curtain.webp"
    return img
  }
  const short = str => str.toLowerCase().replaceAll("ё","е").trim()
  for(const image of all(".choice img")){
    image.onerror=()=>{image.onerror=null;image.src="/static/curtain.webp"}
  }
  const key="vv-desk-profile"
  if(recall("vv-profile-ready"))$("#nav-profile").href="#shortlist"
  const form=$("#profile-form"), fields=all("fieldset")
  const steps=["Трактовка","Впечатления","Уже видели","Жанры","Планы"]
  const genres=all("select[name^=genre-]")
  for(const select of genres){
    for(const [k,v] of Object.entries({"":"Неважно",high:"Хочу посмотреть"}))
      select.add(new Option(v,k))
  }
  let profile=loadProfile(recall(key)), step=0, targetStep=0
  let worksLoaded=false, worksBusy=false
  const screen=()=>location.hash.slice(1)||"welcome"
  function restore(){
    for(const input of form.elements){
      if(!input.name) continue
      const value=profile[input.name]
      if(value==null) continue
      if(["checkbox","radio"].includes(input.type))input.checked=[value].flat().map(String).includes(input.value)
      else if(input.name.startsWith("genre-")&&value==="curious")input.value="high"
      else if(input.tagName!=="SELECT"||Array.from(input.options).some(o=>o.value===String(value)))input.value=String(value)
    }
  }
  function collect(){
    const fd=new FormData(form), p=Object.fromEntries(fd)
    for(const k of ["motives","seen_work_ids","signals","interests"])p[k]=fd.getAll(k).filter(Boolean)
    if(!worksLoaded)p.seen_work_ids=profile.seen_work_ids
    p.genres=genres.filter(s=>["high","curious"].includes(s.value)).map(s=>s.name.slice(6))
    return p
  }
  function summary(p){
    const selected = name => [...form.querySelectorAll('[name="'+name+'"]:checked')].map(i=>i.closest("label").textContent.trim())
    const plans=[p.company?form.elements.company.selectedOptions[0].textContent:"",
      p.seats?(p.seats==="1"?"Один зритель":p.seats+" чел."):"",
      p.start?"с "+p.start.split("-").reverse().join("."):"",
      p.end?"по "+p.end.split("-").reverse().join("."):"",
      p.budget_rub?"до "+p.budget_rub+" ₽ "+(p.budget_unit==="ticket"?"за билет":"на всех"):"",
      p.age!==""&&p.age!=null?"возраст "+p.age+"+":"",p.minutes?"до "+p.minutes+" мин":""]
    return [
      p.register==="classic"?"Ближе к классике":p.register==="modern"?"Новая трактовка":"Любая трактовка",
      selected("motives").join(", ")||"Любые впечатления",
      p.seen_work_ids?.length?"Исключено произведений "+p.seen_work_ids.length:"Без исключений",
      genres.filter(s=>p.genres?.includes(s.name.slice(6))).map(s=>s.parentElement.firstChild.textContent).join(", ")||"Любой жанр",
      plans.filter(Boolean).join(", ")||"Без ограничений"
    ]
  }
  function updateSteps(){
    const values=summary(collect())
    for(const [i,b] of all("#steps button").entries()){
      b.querySelector("small").textContent=values[i]
      if(i===step)b.setAttribute("aria-current","step")
      else b.removeAttribute("aria-current")
    }
  }
  function filterWorks(){
    const q=short($("#seen-search").value)
    let total=0,marked=0
    for(const row of all("#profile-seen label")){
      row.hidden=!short(row.textContent).includes(q)
      if(!row.hidden)total++
      if(row.firstChild.checked)marked++
    }
    $("#seen-count").textContent=(total?"Найдено "+total:"Совпадений нет")+". Отмечено "+marked
    $("#seen-reset").disabled=!marked
  }
  async function loadWorks(){
    if(worksBusy||worksLoaded)return
    worksBusy=true
    const box=$("#profile-seen")
    loading(box)
    try{
      const data=await request("/api/works/")
      const checked=new Set(profile.seen_work_ids.map(String))
      box.replaceChildren()
      for(const w of data.items){
        const label=el("label"), input=el("input")
        input.type="checkbox"
        input.name="seen_work_ids"
        input.value=w.id
        input.checked=checked.has(input.value)
        label.append(input,w.title)
        box.append(label)
      }
      worksLoaded=true
      filterWorks()
    }catch(error){retry(box,error,loadWorks)}
    finally{worksBusy=false}
  }
  function go(n){
    step=n
    fields.forEach((f,i)=>f.hidden=i!==step)
    if(n===2)loadWorks()
    $("#profile-progress").textContent="Вопрос "+(step+1)+" из "+fields.length
    $("#profile-meter").value=step+1
    $("#profile-back").disabled=!step
    $("#profile-next").textContent=step===4?"Собрать профиль":"Дальше"
    $("#profile-form [role=alert]").textContent=""
    updateSteps()
    const title=fields[n].querySelector("legend")
    title.tabIndex=-1
    title.focus({preventScroll:true})
    window.scrollTo(0,0)
  }
  steps.forEach((name,i)=>{
    const b=button(name,()=>go(i),"step")
    b.append(el("small"))
    $("#steps").append(b)
  })
  restore()
  $("#seen-search").oninput=filterWorks
  $("#seen-reset").onclick=()=>{
    for(const input of all("#profile-seen input"))input.checked=false
    form.onchange()
  }
  form.onchange=()=>{
    if(worksLoaded&&step===2)filterWorks()
    updateSteps()
    remember(key,collect())
  }
  $("#profile-back").onclick=()=>go(Math.max(0,step-1))
  $("#shortlist-settings").onclick=()=>{targetStep=4}
  $("#skip-profile").onclick=()=>location.hash="afisha"
  form.onsubmit=async e=>{
    e.preventDefault()
    if(step<4){go(step+1);return}
    if(!form.reportValidity())return
    const submit=$("#profile-next")
    submit.disabled=true
    try{
      const next=collect()
      await request("/api/profile/",next)
      profile=loadProfile(next)
      remember(key,profile)
      remember("vv-profile-ready",true)
      $("#nav-profile").href="#shortlist"
      latest=null
      location.hash="portrait"
    }catch(error){$("#profile-form [role=alert]").textContent=error.message}
    finally{submit.disabled=false}
  }
  function portrait(){
    const values=summary(profile)
    $("#answers").replaceChildren(...steps.map((label,i)=>{
      const b=button("",()=>{targetStep=i;location.hash="profile"},"answer")
      b.append(el("strong",label),el("span",values[i]),el("small","Изменить"))
      return b
    }))
  }
  let catalog, latest, limit=12, viewRows=[], activeSource="shortlist", catalogStale=false
  const staleNotice="Расписание устарело. Спектакли можно посмотреть, даты пока недоступны."
  let focusPid=null, readyRun=null, loadedAt=0
  const selections={afisha:new Map(),shortlist:new Map()}
  const filters=$("#filters"), bar=$("#pick-bar")
  const picks=()=>selections[activeSource]
  const pickError=$("#pick-bar [role=alert]")
  const list=$("#list-items")
  function updateBar(){
    const chosen=picks()
    bar.hidden=!chosen.size||!["shortlist","afisha"].includes(screen())
    $("#shortlist-count").textContent="Выбрано "+chosen.size+" из 2"
    $("#picked").replaceChildren(...Array.from(chosen,([pid,{item,date}])=>{
      const b=button(item.title+" ×",()=>{
        chosen.delete(pid)
        updateBar()
      })
      b.title=dateLabel(date.start)
      b.setAttribute("aria-label","Убрать "+item.title)
      return b
    }))
    for(const node of all("#"+activeSource+" article[data-pid]")){
      const selected=chosen.has(node.dataset.pid)
      const b=node.querySelector("button")
      if(!b)continue
      b.textContent=selected?"Убрать из выбора":"Выбрать вечер"
      b.setAttribute("aria-pressed",selected)
      node.classList.toggle("selected",selected)
      node.querySelector("select").disabled=selected
    }
    pickError.textContent=""
  }
  function selectShow(item,date){
    const chosen=picks()
    if(chosen.has(item.pid)) chosen.delete(item.pid)
    else if(chosen.size===2){pickError.textContent="Выбраны два вечера. Уберите один, чтобы добавить другой.";return}
    else if([...chosen.values()].some(p=>p.date.start.slice(0,10)===date.start.slice(0,10))){
      pickError.textContent="На этот день уже выбран спектакль. Выберите другую дату."
      return
    }else chosen.set(item.pid,{item,date})
    updateBar()
  }
  function poster(item,mode){
    const article=el("article","","live-card")
    article.dataset.pid=item.pid
    const details=el("div","","details")
    const meta=[item.theatre,item.age!=null?item.age+"+":"",item.dates[0]?.minutes?item.dates[0].minutes+" мин":""].filter(Boolean)
    details.append(el("small",meta.join(" / ")),el("h2",item.title))
    article.append(photo(item),details)
    if(!item.dates.length){
      details.append(el("p",item.hold||"Сейчас нет доступных показов","hold"))
      return article
    }
    const label=el("label","Дата и цена"), select=el("select")
    const reason=el("p","","reason"), fact=el("p","","fact")
    const current=picks().get(item.pid)
    for(const d of item.dates){
      select.add(new Option([dateLabel(d.start),price(d)].filter(Boolean).join(" · "),d.id))
    }
    if(current&&item.dates.some(d=>d.id===current.date.id))select.value=current.date.id
    const date=()=>item.dates[select.selectedIndex]
    if(mode==="shortlist"){
      select.onchange=()=>{
        reason.textContent=date().reason.slice(0,1).toUpperCase()+date().reason.slice(1)
        fact.textContent=date().fact||""
        fact.hidden=!fact.textContent
      }
      select.onchange()
      details.append(reason,fact)
    }
    label.append(select)
    details.append(label,button("Выбрать вечер",()=>selectShow(item,date()),"quiet"))
    return article
  }
  async function getCatalog(){
    if(!catalog||Date.now()-loadedAt>(catalogStale?30000:300000)){
      loadedAt=Date.now()
      catalog=request("/api/afisha/").catch(e=>{catalog=null;throw e})
    }
    const data=await catalog
    catalogStale=!!data.stale
    return data.items
  }
  async function welcome(){
    const area=$("#upcoming")
    loading(area)
    try{
      const data=await getCatalog()
      $("#all-count").textContent=data.length?"Вся афиша ("+data.length+")":"Вся афиша"
      const available=data.filter(i=>i.dates.length)
      if(!available.length){
        area.replaceChildren(el("p",catalogStale?staleNotice:"Пока нет доступных дат. Попробуйте позже."))
        return
      }
      area.replaceChildren(...available.slice(0,4).map(item=>{
        const a=link("","#afisha","teaser"),d=item.dates[0]
        a.onclick=()=>{focusPid=item.pid}
        a.append(photo(item),el("small",dateLabel(d.start)),el("h3",item.title),el("p",item.theatre))
        return a
      }))
    }catch(error){retry(area,error,welcome)}
  }
  function showList(){
    const q=short(filters.elements.search.value),theatre=filters.elements.theatre.value,when=filters.elements.when.value
    const available=filters.elements.available.checked
    const rows=[]
    for(const item of viewRows){
      if(theatre&&item.theatre!==theatre || !short(item.title+" "+item.theatre).includes(q))continue
      const dates=when?item.dates.filter(d=>d.start.startsWith(when)):item.dates
      if((available||when)&&!dates.length)continue
      rows.push({...item,dates})
    }
    $("#list-info").textContent="Найдено "+rows.length+" из "+viewRows.length+". Время московское."
    list.replaceChildren(...rows.slice(0,limit).map(item=>poster(item,"afisha")))
    if(catalogStale){
      const notice=el("div","","empty")
      notice.append(el("p",staleNotice))
      if(available||when||q||theatre)notice.append(button("Показать всю афишу",()=>filters.reset()))
      notice.append(button("Проверить обновление",()=>{catalog=null;afisha()}))
      list.prepend(notice)
    }else if(!rows.length)list.append(el("p","Для этих условий спектаклей нет. Измените дату или сбросьте фильтры.","empty"))
    $("#more").hidden=rows.length<=limit
    updateBar()
  }
  filters.onsubmit=e=>e.preventDefault()
  filters.oninput=()=>{limit=12;showList()}
  filters.onreset=()=>setTimeout(()=>{limit=12;showList()},0)
  $("#more").onclick=()=>{
    const old=limit
    limit+=12
    showList()
    list.children[old]?.querySelector("select")?.focus({preventScroll:true})
  }
  async function afisha(){
    activeSource="afisha"
    loading(list)
    try{
      viewRows=await getCatalog()
      if(screen()!=="afisha")return
      const select=filters.elements.theatre, prev=select.value
      select.replaceChildren(new Option("Все театры",""))
      for(const name of [...new Set(viewRows.map(i=>i.theatre))].sort((a,b)=>a.localeCompare(b,"ru")))select.add(new Option(name,name))
      select.value=prev
      if(focusPid){
        filters.elements.search.value=viewRows.find(i=>i.pid===focusPid)?.title||""
        select.value=viewRows.find(i=>i.pid===focusPid)?.theatre||""
        filters.elements.when.value=""
        filters.elements.available.checked=false
        focusPid=null
      }
      showList()
    }catch(error){retry(list,error,afisha)}
  }
  async function offer(){
    activeSource="shortlist"
    const area=$("#shortlist-items")
    loading(area)
    try{
      if(!latest||Date.now()-latest.time>300000){
        const result=await request("/api/recommendations/",profile)
        if(screen()!=="shortlist")return
        latest={...result,time:Date.now()}
        for(const [pid,p] of picks()){
          if(!result.items.some(i=>i.pid===pid&&i.dates.some(d=>d.id===p.date.id)))picks().delete(pid)
        }
      }
      area.replaceChildren(...latest.items.map(i=>poster(i,"shortlist")))
      $("#shortlist-description").textContent=latest.items.some(i=>i.preview)
        ?"Выберите один или два вечера в разные дни. Подбор основан на предварительных оценках."
        :"Выберите один или два вечера в разные дни."
      if(!latest.items.length){
        const empty=el("div","","empty")
        empty.append(el("h2","Пока нет доступных показов"),el("p",latest.message),link("Посмотреть афишу","#afisha","primary"))
        area.append(empty)
      }
      updateBar()
    }catch(error){retry(area,error,offer)}
  }
  function summaryCard(item,d){
    const row=el("article","","summary live-card")
    const words=el("div")
    words.append(el("small",item.theatre),el("h3",item.title),el("p",[dateLabel(d.start),price(d)].filter(Boolean).join(" · ")))
    row.append(photo(item),words)
    return row
  }
  const proceed=$("#shortlist-next")
  proceed.onclick=async()=>{
    const chosen=[...picks().values()]
    if(!chosen.length)return
    const source=activeSource
    proceed.disabled=true
    proceed.textContent="Подбираем…"
    pickError.textContent=""
    try{
      const run=source==="afisha"?await request("/api/recommendations/",{catalog_pids:[...picks().keys()],depth:profile.depth}):latest
      const ids=chosen.map(s=>s.date.id)
      if(!ids.every(id=>run.items.some(i=>i.dates.some(d=>d.id===id))))throw Error("Доступность изменилась. Выберите даты заново.")
      const data=await request("/api/program/",{run_id:run.run_id,chosen:ids,preview:true})
      if(screen()!==source)return
      readyRun={run_id:run.run_id,chosen:ids}
      $("#change-selection").href="#"+source
      $("#replace-warning").hidden=$("#nav-count").hidden
      $("#curation-picks").replaceChildren(...chosen.map(s=>summaryCard(s.item,s.date)))
      $("#curation-items").replaceChildren(...data.items.map(item=>{
        const d=item.dates[0], row=el("label","","extra live-card"),box=el("input")
        box.type="checkbox"
        box.value=d.id
        box.dataset.day=d.start.slice(0,10)
        const text=el("span")
        text.append(el("strong",item.title),el("small",item.theatre),el("small",[dateLabel(d.start),price(d)].filter(Boolean).join(" · ")))
        row.append(box,text)
        box.onchange=()=>{
          const others=all("#curation-items input:checked").filter(b=>b!==box)
          const same=others.some(b=>b.dataset.day===box.dataset.day)
          const invalid=box.checked&&(same||others.length>1)
          if(invalid)box.checked=false
          $("#curation [role=alert]").textContent=invalid?(same?"На эту дату уже выбран показ.":"Можно добавить не более двух показов."):""
        }
        return row
      }))
      $("#curation-empty").textContent=data.items.length?"Можно добавить ещё до двух показов в разные дни.":"Нет доступных дополнений. Сохраните выбранные вечера."
      $("#curation [role=alert]").textContent=""
      location.hash="curation"
    }catch(e){pickError.textContent=e.message}
    finally{proceed.disabled=false;proceed.textContent="Подобрать дополнения"}
  }
  const save=$("#curation-save")
  save.onclick=async()=>{
    if(!readyRun)return
    save.disabled=true
    const additions=all("#curation-items input:checked").map(i=>i.value)
    try{
      await request("/api/program/",{...readyRun,additions})
      selections.afisha.clear()
      selections.shortlist.clear()
      readyRun=null
      location.hash="program"
    }catch(error){$("#curation [role=alert]").textContent=error.message}
    finally{save.disabled=false}
  }
  async function program(){
    const area=$("#saved-items")
    loading(area)
    $("#empty-program").hidden=true
    try{
      const data=await request("/api/program/?optional=1")
      const count=$("#nav-count")
      count.textContent=data.shows.length
      count.hidden=!data.shows.length
      $("#empty-program").hidden=!!data.shows.length
      $("#program-info").textContent=data.shows.length?"Сохранено в этом браузере. Стоимость и места уточните у продавца.":""
      area.replaceChildren(...data.shows.map(s=>{
        const row=summaryCard(s,s), actions=el("div","","actions")
        const params=new URLSearchParams({depth:s.depth})
        for(const interest of s.interests)params.append("interest",interest)
        if(data.unavailable.includes(s.id)){
          actions.append(el("small","Показ недоступен."),link("Выбрать замену","#afisha"))
        }else if(s.url){
          const a=link("Проверить места на Ticketland",s.url,"text")
          a.target="_blank"
          a.rel="noopener noreferrer"
          actions.append(a)
        }
        actions.append(link("Открыть подготовку","/visit/"+s.id+"/?"+params,"primary"))
        row.append(actions)
        return row
      }))
    }catch(error){retry(area,error,program)}
  }
  function route(){
    const sections=all("main>section")
    const id=sections.some(s=>s.id===screen())?screen():"welcome"
    if(id==="curation"&&!readyRun){location.replace("#"+activeSource);return}
    bar.hidden=true
    for(const s of sections)s.hidden=s.id!==id
    const nav=id==="afisha"?"list":id==="program"?"saved":id==="welcome"?"":"profile"
    for(const a of all("nav a")){
      if(a.id==="nav-"+nav)a.setAttribute("aria-current","page")
      else a.removeAttribute("aria-current")
    }
    const heading=$("#"+id+" h1")
    document.title=id==="welcome"?"Ваш выход · Афиша":heading.textContent+" | Ваш выход"
    if(id==="profile"){go(targetStep);targetStep=0}
    else{
      heading.tabIndex=-1
      heading.focus({preventScroll:true})
    }
    if(id==="afisha")afisha()
    if(id==="shortlist")offer()
    if(id==="welcome")welcome()
    if(id==="portrait")portrait()
    if(id==="program")program()
    window.scrollTo(0,0)
  }
  if(screen()!=="program")request("/api/program/?optional=1").then(data=>{
    $("#nav-count").textContent=data.shows.length
    $("#nav-count").hidden=!data.shows.length
  }).catch(()=>{})
  window.addEventListener("hashchange",route)
  route()
}
