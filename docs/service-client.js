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
  const $=s=>document.querySelector(s), form=$("#profile-form")
  const make=(tag,text,cls)=>{const el=document.createElement(tag);el.textContent=text;if(cls)el.className=cls;return el}
  const link=(title,href)=>{const a=make("a",title);a.href=href;return a}
  const button=(title,click)=>{const b=make("button",title);b.type="button";b.onclick=click;return b}
  let profile={}
  try{profile=loadProfile(JSON.parse(localStorage.getItem('vv-desk-profile')||'{}'))}catch{}
  const fields=[...form.querySelectorAll("fieldset")]
  let step=0
  const opts=document.createElement("section")
  opts.id="exit-options"
  opts.className="visit-options"
  opts.innerHTML=`<h2>Параметры вечера</h2><div class="visit-grid">
  <label>С кем идёте<select name="company"><option value="">Неважно</option><option value="friends">С подругами</option><option value="couple">Вдвоём</option><option value="mother_daughter">Мама и дочь</option><option value="parents">С родителями</option></select></label>
  <label>Сколько зрителей<input type="number" min="1" max="50" name="seats" value="1"></label>
  <label>С даты<input name="start" type="date"></label><label>До даты<input name="end" type="date"></label>
  <label>Бюджет, ₽<input type="number" min="1" name="budget_rub"></label>
  <label>Для кого бюджет<select name="budget_unit"><option value="">Уточните при вводе суммы</option><option value="ticket">На билет</option><option value="party">На всех</option></select></label>
  <label>Возраст младшего<input name="age" type="number" min="0"></label>
  <label>Длительность до, мин<input name="minutes" type="number" min="1"></label>
  <label>Интерес<select name="interests"><option value="">Любой</option><option value="music">Музыка</option><option value="acting">Актёры</option><option value="space">Сценография</option></select></label>
  <label>Ожидание<select name="signals"><option value="">Без предпочтений</option><option value="wow">Удивиться</option><option value="star">Увидеть легенду</option><option value="mask">Спектакль с премией</option><option value="catharsis">Прожить эмоции</option></select></label></div>`
  fields.at(-1).append(opts)
  const alert=make("p","")
  alert.setAttribute("role","alert")
  form.prepend(alert)
  function restore(){
    for(const input of form.elements){
      const v=profile[input.name]
      if(v==null)continue
      if(input.type==="checkbox"||input.type==="radio") input.checked=[v].flat().map(String).includes(input.value)
      else input.value=Array.isArray(v)?v[0]||"":v
    }
  }
  restore()
  const worksReady=fetch("/api/works/").then(r=>r.json()).then(data=>{
    const seen=$("#profile-seen")
    seen.replaceChildren()
    for(const w of data.items){
      const label=make("label",""),box=document.createElement("input")
      box.type="checkbox";box.name="seen_work_ids";box.value=w.id;box.checked=profile.seen_work_ids.map(String).includes(String(w.id))
      label.append(box,document.createTextNode(w.title));seen.append(label)
    }
    if(!data.items.length)seen.textContent="Опубликованных постановок пока нет. Можно пропустить."
  }).catch(()=>alert.textContent="Не удалось загрузить список произведений. Обновите страницу.")
  function collect(){
    const fd=new FormData(form), p=Object.fromEntries(fd)
    for(const k of ["motives","seen_work_ids","signals","interests"])p[k]=fd.getAll(k).filter(Boolean)
    p.genres=["opera","drama","ballet","art","symph"].filter(k=>fd.get("genre-"+k)==="high")
    return p
  }
  form.onchange=()=>localStorage.setItem("vv-desk-profile",JSON.stringify(collect()))
  function go(n){
    step=n; fields.forEach((f,i)=>f.hidden=i!==step)
    $("#profile-progress").textContent="Шаг "+(step+1)+" из 5"
    $("#profile-back").disabled=!step
    $("#profile-next").textContent=step===4?"Собрать профиль":"Дальше"
  }
  $("#profile-back").onclick=()=>go(Math.max(0,step-1))
  $("#skip-profile").onclick=()=>{location.hash="shortlist"}
  form.onsubmit=async e=>{
    e.preventDefault()
    if(step<4){go(step+1);return}
    await worksReady
    try{
      const data=collect()
      await postJSON("/api/profile/",data)
      profile=loadProfile(data)
      localStorage.setItem("vv-desk-profile",JSON.stringify(profile))
      location.hash="portrait"
    }catch(e){alert.textContent=e.message;alert.scrollIntoView()}
  }
  const mainSections=[...document.querySelectorAll("main>section")]
  let run=null,picks=[]
  const next=$("#shortlist-next")
  const feedback=make("p","")
  feedback.setAttribute("role","status")
  next.after(feedback)
  function pickButton(item,select){
    const toggle=button("Выбрать вечер",()=>{
      const key=select.value
      if(picks.includes(key))picks=picks.filter(id=>id!==key)
      else if(picks.length<2)picks.push(key)
      else {feedback.textContent="Выберите до двух вечеров";return}
      select.disabled=picks.includes(key)
      toggle.textContent=select.disabled?"Убрать из выбора":"Выбрать вечер"
      toggle.setAttribute("aria-pressed",String(select.disabled))
      $("#shortlist-count").textContent="Выбрано · "+picks.length
      next.hidden=!picks.length
      next.disabled=false
      feedback.textContent=""
    })
    return toggle
  }
  next.onclick=async()=>{
    try{
      const data=await postJSON("/api/program/",{run_id:run.run_id,chosen:picks,preview:true})
      const extras=$("#curation-items"),selected=$("#curation-picks")
      extras.replaceChildren()
      selected.replaceChildren()
      for(const item of run.items){
        const date=item.dates.find(d=>picks.includes(d.id))
        if(date)selected.append(make("p",item.title+" · "+new Date(date.start).toLocaleString('ru-RU',{timeZone:'Europe/Moscow'})))
      }
      for(const item of data.items){
        const d=item.dates[0]
        const row=make("label","","live-card"),box=document.createElement("input")
        box.type="checkbox";box.value=d.id
        row.append(box,make("strong",item.title),make("p",d.reason+" · "+new Date(d.start).toLocaleString('ru-RU',{timeZone:'Europe/Moscow'})))
        extras.append(row)
      }
      $("#curation-empty").hidden=!!data.items.length
      $("#curation-save").disabled=false
      location.hash="curation"
    }catch(e){feedback.textContent=e.message}
  }
  $("#curation-save").onclick=async()=>{
    const additions=Array.from(document.querySelectorAll("#curation-items input:checked"),i=>i.value)
    try{
      await postJSON("/api/program/",{run_id:run.run_id,chosen:picks,additions})
      location.hash="program"
    }catch(e){$("#curation-empty").hidden=false;$("#curation-empty").textContent=e.message}
  }
  async function program(){
    const area=$("#saved-items")
    area.replaceChildren()
    const result=await fetch("/api/program/")
    $("#empty-program").hidden=result.ok
    if(!result.ok){if(result.status!==404)area.textContent="Не удалось загрузить программу";return}
    const data=await result.json()
    $("#nav-count").textContent=data.shows.length
    $("#program-info").textContent="Сохранено в этом браузере. Стоимость и места уточните у продавца."
    for(const s of data.shows){
      const article=make("article","","live-card")
      const params=new URLSearchParams({depth:s.depth})
      for(const interest of s.interests)params.append("interest",interest)
      article.append(make("small",data.additions.includes(s.id)?"Дополнение куратора":"Ваш выбор"),
        make("h2",s.title),make("p",s.theatre+" · "+new Date(s.start).toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})))
      if(data.unavailable.includes(s.id))article.append(make("strong","Показ недоступен. Выберите замену."),link("Пересобрать программу","#shortlist"))
      else if(s.url) article.append(link("Проверить места на Ticketland ↗",s.url))
      article.append(link("Открыть подготовку","/visit/"+s.id+"/?"+params))
      area.append(article)
    }
  }
  async function offer(){
    const area=$("#shortlist-items")
    area.replaceChildren(make("p","Подбираем вечера…"))
    $("#shortlist-next").hidden=true
    $("#shortlist-settings").href="#profile"
    $("#shortlist-count").textContent=""
    try{
      run=await postJSON("/api/recommendations/",profile)
      picks=[]
      area.replaceChildren()
      if(!run.items.length)area.append(make("p",run.message))
      for(const item of run.items){
        const article=make("article","","live-card"), choose=make("select","")
        choose.setAttribute("aria-label","Дата · "+item.title)
        const reason=make("p",""),fact=make("p","")
        for (const date of item.dates) {
          const label=new Date(date.start).toLocaleString("ru-RU",{dateStyle:"medium",timeStyle:"short",timeZone:"Europe/Moscow"})
          const option=make("option",label+(date.low?" · от "+date.low+" ₽":""))
          option.value=date.id
          choose.append(option)
        }
        choose.onchange=()=>{
          const d=item.dates[choose.selectedIndex]
          reason.textContent=d.reason
          fact.textContent=d.fact
        }
        choose.onchange()
        article.append(make("small",item.theatre),make("h2",item.title),reason,fact,choose)
        article.append(pickButton(item,choose))
        area.append(article)
      }
    }catch{area.replaceChildren(make("p","Не удалось загрузить афишу."),button("Повторить",offer))}
  }
  function route(){
    let id=location.hash.slice(1)||"welcome"
    if(id==="afisha")id="shortlist"
    if(!mainSections.some(s=>s.id===id))id="welcome"
    mainSections.forEach(s=>s.hidden=s.id!==id)
    if(id==="profile")go(0)
    if(id==="portrait"){
      $("#portrait-title").textContent="Ваш культурный профиль"
      const motives={feel:"сильные эмоции",understand:"новые смыслы",discuss:"повод для разговора",beauty:"красота",company:"общий опыт"}
      $("#portrait-description").textContent=[profile.register==="classic"?"Бережная классика":profile.register==="modern"?"Новые трактовки":"Разные трактовки",...(profile.motives||[]).map(k=>motives[k])].join(" · ")
    }
    if(id==="shortlist")offer()
    if(id==="program")program()
    if(id==="curation"&&!run)location.hash="shortlist"
    window.scrollTo(0,0)
  }
  window.addEventListener("hashchange",route)
  route()
}
