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
  function tab(key){
    try{return JSON.parse(sessionStorage.getItem(key))}catch{return null}
  }
  function keep(key,value){
    try{sessionStorage.setItem(key,JSON.stringify(value))}catch{}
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
  const quick=$("#profile-results"), morePlans=$("#more-plans")
  quick.hidden=!recall("vv-profile-ready")
  const form=$("#profile-form"), fields=all("fieldset")
  const steps=["Трактовка","Впечатления","Уже видели","Жанры","Планы"]
  const genres=all("select[name^=genre-]")
  for(const select of genres){
    for(const [k,v] of Object.entries({"":"Неважно",high:"Хочу посмотреть"}))
      select.add(new Option(v,k))
  }
  let profile=loadProfile(recall(key)), step=0, targetStep=null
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
      p.age!==""&&p.age!=null?"возраст "+p.age+"+":"",p.minutes?"до "+p.minutes+" мин":"",
      p.interests?.length?form.elements.interests.selectedOptions[0]?.textContent:"",
      p.signals?.length?form.elements.signals.selectedOptions[0]?.textContent:"",
      ...selected("depth")]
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
        const title=el("span",w.title)
        if(w.context)title.append(el("small",w.context))
        label.append(input,title)
        box.append(label)
      }
      worksLoaded=true
      filterWorks()
    }catch(error){retry(box,error,loadWorks)}
    finally{worksBusy=false}
  }
  function go(n,record=true){
    if(!Number.isInteger(n)||!fields[n])n=0
    if(record&&step!==n)history.pushState({step:n,previous:step},"","#profile")
    else history.replaceState({...history.state,step:n},"","#profile")
    step=n
    keep("vv-step",step)
    fields.forEach((f,i)=>f.hidden=i!==step)
    if(n===2)loadWorks()
    $("#profile-progress").textContent="Вопрос "+(step+1)+" из "+fields.length
    $("#profile-meter").value=step+1
    $("#profile-back").disabled=!step
    $("#profile-next").textContent=step===4?"Собрать профиль":"Дальше"
    $("#profile-error").textContent=""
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
  morePlans.open=!!(profile.company==="family"||profile.minutes||profile.age||
    profile.interests?.length||profile.signals?.length||profile.depth==="brief")
  window.addEventListener("popstate",e=>{
    if(screen()==="profile"&&!$("#profile").hidden&&Number.isInteger(e.state?.step))go(e.state.step,false)
  })
  $("#seen-search").oninput=filterWorks
  $("#seen-reset").onclick=()=>{
    for(const input of all("#profile-seen input"))input.checked=false
    form.onchange()
  }
  form.onchange=e=>{
    if(worksLoaded&&step===2)filterWorks()
    if(e?.target===form.elements.company&&e.target.value==="family")morePlans.open=true
    updateSteps()
    remember(key,collect())
  }
  const rangeError=$("#range-error")
  form.oninput=e=>{
    if(["start","end"].includes(e.target.name)){
      rangeError.hidden=true
      rangeError.textContent=""
      form.elements.end.removeAttribute("aria-invalid")
    }
    if(e.target.name)remember(key,collect())
  }
  $("#profile-back").onclick=()=>history.state?.previous===step-1?history.back():go(Math.max(0,step-1))
  $("#portrait-edit").onclick=()=>{targetStep=0}
  $("#shortlist-settings").onclick=()=>{targetStep=4}
  $("#skip-profile").onclick=()=>location.hash="afisha"
  form.onsubmit=async e=>{
    e.preventDefault()
    if(step<4&&e.submitter!==quick){go(step+1);return}
    const invalid=form.querySelector("input:invalid, select:invalid")
    if(invalid){
      go(fields.indexOf(invalid.closest("fieldset")))
      if(invalid.closest("details"))morePlans.open=true
    }
    if(!form.reportValidity())return
    const {start,end}=form.elements
    if(start.value&&end.value&&start.value>end.value){
      if(step!==4)go(4)
      rangeError.textContent="Выберите дату окончания не раньше "+start.value.split("-").reverse().join(".")+"."
      rangeError.hidden=false
      end.setAttribute("aria-invalid","true")
      end.focus()
      return
    }
    const submit=$("#profile-next")
    submit.disabled=quick.disabled=true
    try{
      const next=collect()
      await request("/api/profile/",next)
      profile=loadProfile(next)
      remember(key,profile)
      remember("vv-profile-ready",true)
      keep("vv-step",0)
      quick.hidden=false
      latest=readyRun=null
      location.hash=e.submitter===quick?"shortlist":"portrait"
    }catch(error){$("#profile-error").textContent=error.message}
    finally{submit.disabled=quick.disabled=false}
  }
  function portrait(){
    const values=summary(profile)
    $("#answers").replaceChildren(...steps.map((label,i)=>{
      const b=button("",()=>{targetStep=i;keep("vv-step",i);location.hash="profile"},"answer")
      b.append(el("strong",label),el("span",values[i]),el("small","Изменить"))
      return b
    }))
  }
  let catalog, latest, limit=12, viewRows=[], activeSource="shortlist", catalogStale=false
  const staleNotice="Расписание устарело. Спектакли можно посмотреть, даты пока недоступны."
  let focusPid=null, readyRun=null, loadedAt=0
  const selection=new Map()
  const filters=$("#filters"), bar=$("#pick-bar")
  const pickError=$("#pick-bar [role=alert]")
  const list=$("#list-items")
  const day=d=>d.start.slice(0,10)
  const savedFilters=tab("vv-filters")||{}
  function restoreSelection(items){
    if(catalogStale){
      selection.clear()
      readyRun=latest=catalog=null
      return
    }
    const pending=tab("vv-evenings")
    if(!Array.isArray(pending))return
    selection.clear()
    for(const entry of pending.slice(0,2)){
      const item=items.find(i=>i.pid===entry?.pid)
      const date=item?.dates.find(d=>d.id===entry.id&&d.start===entry.start)
      if(date)selection.set(item.pid,{item,date,from:entry.from})
    }
    if(selection.size!==pending.length){
      $("#selection-notice").hidden=false
      changed()
    }
  }
  function changed(){
    readyRun=null
    keep("vv-source",activeSource)
    keep("vv-additions",[])
    keep("vv-evenings",[...selection.values()].map(({item,date,from})=>({
      pid:item.pid,id:date.id,start:date.start,from
    })))
    updateBar()
  }
  function mark(node){
    const select=node.querySelector("select"), b=node.querySelector("button")
    if(!select||!b)return
    const previous=selection.get(node.dataset.pid)?.date
    const selected=previous?.id===select.value
    b.textContent=selected?"Убрать из выбора":previous?"Заменить дату":"Выбрать вечер"
    b.setAttribute("aria-pressed",selected)
    node.classList.toggle("selected",selected)
  }
  function updateBar(){
    bar.hidden=!selection.size||!["shortlist","afisha"].includes(screen())
    $("#shortlist-count").textContent="Выбрано "+selection.size+" из 2"
    $("#picked").replaceChildren(...Array.from(selection,([pid,{item,date}])=>{
      const b=button("",()=>{
        selection.delete(pid)
        changed()
      })
      b.append(el("span",item.title),el("small",dateLabel(date.start)+" ×"))
      b.setAttribute("aria-label","Убрать "+item.title+", "+dateLabel(date.start))
      return b
    }))
    all("#"+activeSource+" article[data-pid]").forEach(mark)
    pickError.textContent=""
  }
  function selectShow(item,date){
    const current=selection.get(item.pid)
    if(current?.date.id===date.id)selection.delete(item.pid)
    else if(!current&&selection.size===2){
      pickError.textContent="Выбраны два вечера. Уберите один, чтобы добавить другой."
      return
    }else if([...selection.values()].some(p=>p.item.pid!==item.pid&&day(p.date)===day(date))){
      pickError.textContent="На этот день уже выбран спектакль. Выберите другую дату."
      return
    }else selection.set(item.pid,{item,date,from:activeSource})
    $("#selection-notice").hidden=true
    changed()
  }
  function readLink(item, date){
    const params=new URLSearchParams({depth:["brief","short"].includes(profile.depth)?"short":"full"})
    if(date?.category)params.set("category",date.category)
    const label=date?.category_label?prepAngle(date):"Читать подготовку"
    const a=link(label+" ↗","/visit/play/"+encodeURIComponent(item.pid)+"/?"+params,"prep-link")
    a.target="_blank"
    a.rel="noopener"
    a.setAttribute("aria-label",label+" · "+item.title+" · в новой вкладке")
    return a
  }
  function poster(item,mode){
    const article=el("article","","live-card")
    article.dataset.pid=item.pid
    const details=el("div","","details")
    const meta=[item.theatre,item.age!=null?item.age+"+":"",item.dates[0]?.minutes?item.dates[0].minutes+" мин":""].filter(Boolean)
    details.append(el("small",meta.join(" / ")),el("h2",item.title))
    if(item.age_note)details.append(el("small",item.age_note))
    article.append(photo(item),details)
    if((mode==="afisha"||item.checks?.length)&&item.preparations?.length){
      details.append(readLink(item,item.preparations.includes(item.category)?item:undefined))
    }
    if(!item.dates.length){
      if(item.checks?.length){
        details.append(el("small","Места могли закончиться. В программу эти даты не входят.","hold"))
        for(const d of item.checks){
          const a=link("Проверить места в Ticketland ↗",d.url,"prep-link")
          a.target="_blank"
          a.rel="noopener noreferrer"
          a.setAttribute("aria-label",item.title+" · "+dateLabel(d.start)+" · проверить в Ticketland в новой вкладке")
          details.append(el("strong",dateLabel(d.start)),el("small","Сверено "+dateLabel(d.checked)+" МСК"),a)
        }
        return article
      }
      details.append(el("p",item.hold||"Сейчас нет доступных показов","hold"))
      return article
    }
    const label=el("label","Дата и цена"), select=el("select")
    const reason=el("p","","reason"), fact=el("p","","fact"), focus=el("small","","prep-angle")
    const current=selection.get(item.pid)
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
        const ready=item.preparations?.length&&(!date().category||item.preparations.includes(date().category))
        focus.replaceChildren(ready?readLink(item,date()):prepAngle(date()))
      }
      select.onchange()
      details.append(reason,focus,fact)
    }
    select.addEventListener("change",()=>{mark(article);pickError.textContent=""})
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
    keep("vv-filters",{...Object.fromEntries(new FormData(filters)),limit})
    const rows=[]
    for(const item of viewRows){
      if(theatre&&item.theatre!==theatre || !short(item.title+" "+item.theatre).includes(q))continue
      const dates=when?item.dates.filter(d=>d.start.startsWith(when)):item.dates
      const checks=when?item.checks?.filter(d=>d.start.startsWith(when)):item.checks
      if(!dates.length&&(available||(when&&!checks?.length)))continue
      rows.push({...item,dates,checks})
    }
    $("#list-info").textContent="Найдено "+rows.length+" из "+viewRows.length+". Время московское."
    if(!quick.hidden)$("#list-info").append(" При выборе проверим ",link("условия анкеты","#portrait"),".")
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
      restoreSelection(viewRows)
      const select=filters.elements.theatre, prev=select.value
      select.replaceChildren(new Option("Все театры",""))
      for(const name of [...new Set(viewRows.map(i=>i.theatre))].sort((a,b)=>a.localeCompare(b,"ru")))select.add(new Option(name,name))
      select.value=prev
      if(!filters.dataset.ready){
        filters.dataset.ready="1"
        const {search,theatre,when,available,limit:page}=savedFilters
        filters.elements.search.value=search||""
        select.value=theatre||""
        if(select.selectedIndex<0)select.value=""
        filters.elements.when.value=when||""
        filters.elements.available.checked=!!available
        if(Number.isInteger(page))limit=Math.max(12,page)
      }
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
      }
      if(tab("vv-evenings")?.length)restoreSelection(await getCatalog())
      if(screen()!=="shortlist")return
      if(!latest)return retry(area,Error(staleNotice+" Ваш выбор сохранён."),offer)
      area.replaceChildren(...latest.items.map(i=>poster(i,"shortlist")))
      $("#shortlist-description").textContent=latest.items.some(i=>i.preview)
        ?"Выберите один или два вечера в разные дни. Подбор основан на предварительных оценках."
        :"Выберите один или два вечера в разные дни."
      if(!latest.items.length){
        const empty=el("div","","empty")
        empty.append(el("h2","Пока нет доступных показов"),el("p",latest.check_items?.length?"Варианты для самостоятельной проверки — ниже.":latest.message),link("Посмотреть афишу","#afisha","primary"))
        area.append(empty)
      }
      if(latest.check_items?.length){
        area.append(el("h2","Ещё варианты на Ticketland","check-title"),...latest.check_items.map(i=>poster(i,"shortlist")))
      }
      updateBar()
    }catch(error){retry(area,error,offer)}
  }
  function prepAngle(d){
    return d.category_label?"Подготовка · "+d.category_label:""
  }
  function summaryCard(item,d){
    const row=el("article","","summary live-card")
    const words=el("div")
    words.append(el("small",item.theatre),el("h3",item.title),el("p",[dateLabel(d.start),price(d)].filter(Boolean).join(" · ")))
    if(d.category_label)words.append(el("small",prepAngle(d),"prep-angle"))
    row.append(photo(item),words)
    return row
  }
  function renderExtras(items){
    const area=$("#curation-items")
    const alert=$("#curation [role=alert]")
    const stored=tab("vv-additions")
    const previous=Array.isArray(stored)?stored:[]
    const rows=items.map(item=>{
      const row=el("div","","extra live-card")
      const label=el("label"), box=el("input"), text=el("span"), dates=el("select")
      box.type="checkbox"
      text.append(el("strong",item.title),el("small",item.theatre),el("small","","prep-angle"))
      label.append(box,text)
      dates.setAttribute("aria-label","Дата и цена · "+item.title)
      for(const d of item.dates)dates.add(new Option([dateLabel(d.start),price(d)].filter(Boolean).join(" · "),d.id))
      const saved=item.dates.find(d=>previous.some(p=>p?.id===d.id&&p.start===d.start))
      if(saved){box.checked=true;dates.value=saved.id}
      row.append(label,dates,el("small","","conflict"))
      box.onchange=dates.onchange=update
      return {row,box,dates,options:item.dates}
    })
    area.replaceChildren(...rows.map(r=>r.row))
    function update(){
      const selected=rows.filter(r=>r.box.checked)
      const chosenDays=new Set(selected.map(r=>day(r.options[r.dates.selectedIndex])))
      for(const {box,dates,options,row} of rows){
        for(const [i,d] of options.entries()){
          dates.options[i].disabled=chosenDays.has(day(d))&&!(box.checked&&i===dates.selectedIndex)
        }
        const free=[...dates.options].findIndex(o=>!o.disabled)
        if(free!==-1&&dates.selectedOptions[0]?.disabled)dates.selectedIndex=free
        dates.disabled=free===-1
        box.disabled=dates.disabled||(!box.checked&&selected.length>=2)
        box.value=dates.value
        row.querySelector(".prep-angle").textContent=prepAngle(options[dates.selectedIndex])
        row.querySelector(".conflict").textContent=dates.disabled?"Дни заняты. Измените дату другого спектакля.":""
      }
      keep("vv-additions",selected.map(r=>({id:r.box.value,start:r.options[r.dates.selectedIndex].start})))
      alert.textContent=""
      $("#curation-empty").textContent=!items.length?"Нет доступных дополнений. Сохраните выбранные вечера.":
        selected.length===2?"Добавлены два показа. Снимите отметку, чтобы заменить один из них.":
        "По желанию добавьте до двух показов в разные дни."
    }
    update()
    if(previous.some(p=>!rows.some(r=>r.box.checked&&r.box.value===p?.id))){
      alert.textContent="Некоторые дополнения стали недоступны. Проверьте даты."
    }
  }
  const proceed=$("#shortlist-next")
  async function preview(reopening=false){
    const chosen=[...selection.values()]
    const source=activeSource
    const here=screen()
    if(!chosen.length){if(reopening)location.replace("#"+source);return}
    proceed.disabled=true
    proceed.textContent="Подбираем…"
    pickError.textContent=""
    try{
      if(chosen.every(s=>s.from==="shortlist")&&!latest){
        latest={...await request("/api/recommendations/",profile),time:Date.now()}
      }
      const matches=chosen.every(s=>s.from==="shortlist"&&latest?.items.some(i=>i.pid===s.item.pid&&i.dates.some(d=>d.id===s.date.id)))
      const run=matches?latest:await request("/api/recommendations/",{
        ...profile,catalog_pids:[...selection.keys()]
      })
      const ids=chosen.map(s=>s.date.id)
      if(!chosen.every(s=>run.items.some(i=>i.pid===s.item.pid&&i.dates.some(d=>d.id===s.date.id&&d.start===s.date.start)))){
        catalog=latest=null
        throw Error("Показ недоступен или не подходит под условия анкеты. Проверьте даты и ответы.")
      }
      const data=await request("/api/program/",{run_id:run.run_id,chosen:ids,preview:true})
      if(screen()!==here||chosen.length!==selection.size||chosen.some(s=>selection.get(s.item.pid)!==s))return
      readyRun={run_id:run.run_id,chosen:ids}
      keep("vv-source",source)
      $("#change-selection").href="#"+source
      $("#replace-warning").hidden=$("#nav-count").hidden
      $("#curation-picks").replaceChildren(...chosen.map(s=>{
        const item=run.items.find(i=>i.pid===s.item.pid)
        return summaryCard(item,item.dates.find(d=>d.id===s.date.id))
      }))
      renderExtras(data.items)
      if(reopening)route()
      else location.hash="curation"
    }catch(e){
      if(reopening)retry($("#curation-picks"),e,reopenProgram)
      else pickError.textContent=e.message
    }finally{proceed.disabled=false;proceed.textContent="Подобрать дополнения"}
  }
  proceed.onclick=()=>preview()
  async function reopenProgram(){
    activeSource=tab("vv-source")==="afisha"?"afisha":"shortlist"
    $("#change-selection").href="#"+activeSource
    $("#curation-save").disabled=true
    loading($("#curation-picks"))
    try{
      const items=await getCatalog()
      if(screen()!=="curation")return
      restoreSelection(items)
      if(catalogStale)throw Error(staleNotice+" Ваш выбор сохранён.")
      await preview(true)
    }catch(e){retry($("#curation-picks"),e,reopenProgram)}
  }
  const save=$("#curation-save")
  save.onclick=async()=>{
    if(!readyRun)return
    save.disabled=true
    const additions=all("#curation-items input:checked").map(i=>i.value)
    try{
      await request("/api/program/",{...readyRun,additions})
      selection.clear()
      changed()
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
      $("#resume-picks").hidden=!tab("vv-evenings")?.length
      $("#program-info").textContent=data.shows.length?"Сохранено в этом браузере. Стоимость и места уточните у продавца.":""
      area.replaceChildren(...data.shows.map(s=>{
        const row=summaryCard(s,s), actions=el("div","","actions")
        const params=new URLSearchParams({depth:s.depth})
        if(s.category)params.set("category",s.category)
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
    if(id==="curation"&&!readyRun&&!tab("vv-evenings")?.length){location.replace("#program");return}
    bar.hidden=true
    for(const s of sections)s.hidden=s.id!==id
    const nav=id==="afisha"?"list":["program","curation"].includes(id)?"saved":id==="welcome"?"":"profile"
    for(const a of all("nav a")){
      if(a.id==="nav-"+nav)a.setAttribute("aria-current","page")
      else a.removeAttribute("aria-current")
    }
    const heading=$("#"+id+" h1")
    document.title=id==="welcome"?"Ваш выход · Афиша":heading.textContent+" | Ваш выход"
    if(id==="profile"){go(targetStep??history.state?.step??tab("vv-step")??0,false);targetStep=null}
    else{
      heading.tabIndex=-1
      heading.focus({preventScroll:true})
    }
    if(id==="curation"){
      $("#curation-items").hidden=!readyRun
      $("#curation-save").disabled=!readyRun
      if(!readyRun)reopenProgram()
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
