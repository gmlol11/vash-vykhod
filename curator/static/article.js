// The proposal is deliberately separate from the form until the editor accepts it.
;(()=>{
  const byId=id=>document.getElementById(id)
  const form=byId('draft'), article=form.elements.article, meta=form.elements.article_meta
  const picker=byId('article-category'), range=byId('article-range'), hint=range.textContent
  const generate=byId('generate-article'), status=byId('generation-status')
  const result=byId('article-result'), accept=byId('use-article'), dismiss=byId('dismiss-article')
  const basis=byId('article-basis')
  async function refreshCosts(){
    const bill=byId("article-charges")
    try{
      const response=await fetch(location.href,{mode:"same-origin",cache:"no-store"})
      if(!response.ok||response.redirected)throw Error()
      const page=new DOMParser().parseFromString(await response.text(),"text/html")
      const updated=page.getElementById("article-charges")
      updated.open=bill.open
      bill.replaceWith(updated)
      document.querySelector(".article-limit").replaceWith(page.querySelector(".article-limit"))
    }catch{
      document.querySelector(".article-limit").textContent="Баланс не обновился. Проверьте расходы в разделе «Статьи»."
    }
  }
  const saved=JSON.parse(byId("saved-variants")?.textContent||"{}")
  const variants=byId("variant-buttons")
  let pending=false, suggestion=null
  const guide=byId("guide"), message=byId("guide-message")
  const tips=Array.from(guide?.querySelectorAll("[data-tip]")||[])
  const dirty=()=>!!guide&&!guide.hidden&&!!suggestion?.saved&&tips.some(t=>t.value!==(suggestion.guide[t.dataset.tip]||""))
  function showGuide(data,code){
    if(!guide)return
    guide.hidden=!data.saved
    if(guide.hidden)return
    message.textContent=""
    const view=byId("guide-view")
    view.hidden=!data.published
    view.search="?category="+encodeURIComponent(code)
    for(const t of tips)t.value=data.guide[t.dataset.tip]||""
    guide.querySelector('[data-guide="create"]').textContent=data.guide.watch?"Обновить с ИИ":"Создать подсказки с ИИ"
  }
  function guideControls(){
    if(!guide||guide.hidden||!suggestion?.saved)return
    const blocked=pending||guide.hasAttribute("data-readonly")||suggestion.category!==picker.value
    const review=suggestion.review_required
    byId("guide-review").hidden=!review
    guide.querySelector('[data-guide="save"]').textContent=review&&!dirty()?"Подтвердить подсказки":"Сохранить подсказки"
    for(const t of tips)t.readOnly=blocked
    for(const b of guide.querySelectorAll("button")){
      b.disabled=blocked||(b.dataset.guide==="save"?!dirty()&&!review:dirty())
        ||b.hasAttribute("data-blocked")
        ||(b.dataset.guide==="publish"&&(suggestion.live||review||!suggestion.guide.watch))
    }
    byId("guide-state").textContent=dirty()?"Есть несохранённые правки":review?"Сверьте подсказки":suggestion.live?"Опубликовано":
      suggestion.published?"Есть неопубликованные изменения":"Черновик"
  }
  guide?.addEventListener("input",()=>{message.textContent="";selectFormat()})
  guide?.addEventListener("click",async e=>{
    const action=e.target.dataset.guide
    if(!action||pending||e.target.disabled)return
    const code=suggestion.category
    if(action==="create"&&!confirm("Отправить сохранённую статью в OpenAI? Запрос платный. Новые подсказки заменят черновик только этой категории. Публикация не изменится."))return
    if(action==="publish"&&!confirm("Открыть зрителям статью и подсказки для категории «"+suggestion.label+"» на тестовом стенде?"))return
    const body=new URLSearchParams({action,category:code,stamp:suggestion.stamp})
    if(action==="save")for(const t of tips)body.set(t.dataset.tip,t.value)
    pending=true
    selectFormat()
    message.setAttribute("role","status")
    message.textContent=action==="create"?"Готовим подсказки…":"Сохраняем…"
    try{
      const response=await fetch("guide/",{method:"POST",mode:"same-origin",
        headers:{"X-CSRFToken":form.elements.csrfmiddlewaretoken.value},body})
      if(response.redirected||response.status===403)throw Error()
      const data=await response.json()
      if(!response.ok){
        message.setAttribute("role","alert")
        message.textContent=data.error
        return
      }
      saved[code]=data
      suggestion={...data,category:code}
      byId("publication-total").textContent="Опубликовано по категориям · "+Object.values(saved).filter(v=>v.published).length
      showGuide(data,code)
      message.textContent=action==="publish"?"Подготовка опубликована.":action==="create"?
        "Черновик готов. Расход за запрос · "+data.cost+". Проверьте подсказки перед публикацией.":"Правки сохранены в черновике."
    }catch{
      message.setAttribute("role","alert")
      message.textContent="Не удалось подтвердить результат. Проверьте вход и журнал расходов перед повтором."
    }finally{
      if(action==="create")await refreshCosts()
      pending=false
      selectFormat()
    }
  })
  function selectFormat(){
    const chosen=picker.selectedOptions[0]
    const {low,high,reason,url,basis:label}=chosen.dataset
    range.textContent=chosen.value?(label||"Выбор вручную")+" · от "+low+" до "+high+" знаков с пробелами":hint
    basis.hidden=!reason&&!url
    basis.querySelector("p").textContent=reason||""
    const link=basis.querySelector("a")
    link.hidden=!url
    if(url)link.href=url
    guideControls()
    byId("jump-to-result").hidden=result.hidden
    generate.disabled=pending||dirty()||!chosen.value||generate.hasAttribute("data-blocked")
    accept.disabled=pending||dirty()||chosen.value!==suggestion?.category
    dismiss.disabled=pending
    picker.disabled=pending||dirty()
    byId("edit-variant").disabled=accept.disabled
    byId("write-variant").hidden=!chosen.value||!!saved[chosen.value]||pending||suggestion?.category===chosen.value
    for(const button of variants.querySelectorAll("[data-variant]")){
      button.disabled=pending||dirty()
      button.setAttribute("aria-pressed",String(!!suggestion?.saved&&button.dataset.variant===suggestion.category))
    }
  }
  function count(target,value,category){
    const option=Array.from(picker.options).find(o=>o.value===category)
    const length=Array.from(value.trim()).length
    const text=length.toLocaleString("ru-RU")+" зн."
    const {low,high}=option?.dataset||{}
    const warn=!!low&&(length<Number(low)||length>Number(high))
    target.textContent=low?option.textContent+" · "+text+" из "+low+"–"+high+
      (warn?(length<Number(low)?" · добавьте "+(low-length):" · сократите на "+(length-high)):" · в норме"):text
    target.classList.toggle("length-warning",warn)
    return warn
  }
  function measure(){
    const warn=count(byId("article-count"),article.value,meta.dataset.category)
    article.toggleAttribute("data-wrong-length",warn)
  }
  function linkTo(url,title,label){
    const link=document.createElement('a')
    link.href=url
    link.target="_blank"
    link.rel="noopener noreferrer"
    link.title=title
    link.textContent=label
    return link
  }
  function show(data,option,move=true){
    const output=byId('result-text'), sources=byId('result-sources')
    suggestion={...data,category:option.value}
    showGuide(data,option.value)
    byId("result-heading").textContent=(data.saved?"Сохранённая статья · ":"Предложение · ")+option.textContent
    byId("result-cost").textContent=data.saved?(data.candidate?"Сверьте категорию в матрице.":"Просмотр без расходов"):"Расход за запрос · "+data.cost
    dismiss.textContent=data.saved?"Закрыть":"Отклонить"
    byId("edit-variant").textContent=data.saved?"Редактировать статью":"Проверить и сохранить статью"
    count(byId("result-count"),data.text,option.value)
    output.replaceChildren()
    sources.replaceChildren()
    const letters=Array.from(data.text), links=new Map()
    let last=0
    for(const {url,title,offset} of data.citations){
      if(!links.has(url)){
        links.set(url,links.size+1)
        sources.append(linkTo(url,title,links.size+". "+title+" ↗"))
      }
      if(!Number.isInteger(offset))continue
      const pos=Math.max(last,Math.min(offset,letters.length))
      output.append(letters.slice(last,pos).join(""),linkTo(url,title," ["+links.get(url)+"]"))
      last=pos
    }
    output.append(letters.slice(last).join(""))
    if(!links.size)sources.textContent="В ответе нет ссылок. Сверьте факты самостоятельно."
    result.hidden=false
    status.hidden=true
    if(move)byId("result-heading").focus()
  }
  picker.onchange=()=>openVariant(picker.value,false)
  generate.onclick=async()=>{
    if(pending||generate.disabled)return
    const option=picker.selectedOptions[0]
    const notice=saved[option.value]?"Сохранённая версия останется до записи нового черновика.":"Будет создано предложение для редактирования."
    if(!confirm("Сгенерировать статью для категории «"+option.textContent.trim()+"»? Запрос в OpenAI платный. "+notice))return
    if(suggestion&&!suggestion.saved&&!confirm("После успешной генерации предыдущее предложение будет заменено. Продолжить?"))return
    pending=true
    selectFormat()
    generate.textContent="Готовим статью…"
    status.hidden=false
    status.textContent="OpenAI ищет материалы и пишет текст. Обычно это занимает до двух минут."
    try{
      const response=await fetch("generate/",{
        method:"POST",mode:"same-origin",headers:{"X-CSRFToken":form.elements.csrfmiddlewaretoken.value},
        body:new URLSearchParams({category:option.value})
      })
      if(response.redirected||response.status===403){
        status.textContent="Проверьте вход в кабинет и право на редактирование."
        return
      }
      const data=await response.json()
      if(!response.ok){status.textContent=data.error||"Не удалось получить текст.";return}
      if(option.value===picker.value)show(data,option)
    }catch{
      status.textContent="Ответ не получен. Перед повтором проверьте соединение. Введённый текст на месте."
    }finally{
      await refreshCosts()
      pending=false
      generate.textContent="Сгенерировать статью"
      selectFormat()
    }
  }
  dismiss.onclick=()=>{
    if(dirty()&&!confirm("Закрыть без сохранения подсказок?"))return
    result.hidden=status.hidden=true
    suggestion=null
    setVariantUrl("")
    byId("generation-panel").open=true
    selectFormat()
    picker.focus()
  }
  accept.onclick=()=>{
    if(!suggestion||suggestion.category!==picker.value||pending)return
    if((article.value.trim()||form.elements.src_article.value)&&
       !confirm("Заменить статью в форме и снять её прежний источник? Остальные блоки сохранятся."))return
    article.value=suggestion.text
    meta.value=suggestion.meta
    meta.dataset.category=suggestion.category
    form.elements.src_article.value=suggestion.source||""
    byId("saved-sources").replaceChildren(...byId("result-sources").querySelectorAll('a'))
    result.hidden=status.hidden=true
    suggestion=null
    selectFormat()
    article.dispatchEvent(new Event('input',{bubbles:true}))
    article.focus()
    article.scrollIntoView({block:"center"})
  }
  article.addEventListener("input",measure)
  window.addEventListener("beforeunload",e=>{
    if(pending||dirty()||(suggestion&&!suggestion.saved)||(dialog.open&&variantChanged())){e.preventDefault();e.returnValue=""}
  })
  function setVariantUrl(code){
    const url=new URL(location.href)
    if(code)url.searchParams.set("variant",code)
    else url.searchParams.delete("variant")
    history.replaceState(null,"",url)
    window.syncArticleTabs?.(code)
  }
  function openVariant(code,move=true){
    if(pending||dirty()||!Array.from(picker.options).some(o=>o.value===code&&!o.disabled))return
    if(suggestion&&!suggestion.saved&&!confirm("Закрыть несохранённое предложение?")){
      picker.value=suggestion.category
      return
    }
    picker.value=code
    setVariantUrl(code)
    suggestion=null
    result.hidden=status.hidden=true
    if(saved[code])show(saved[code],picker.selectedOptions[0],move)
    else byId("generation-panel").open=true
    selectFormat()
  }
  const dialog=byId("variant-dialog"), field=byId("variant-text")
  const source=byId("variant-source")
  const variantChanged=()=>field.value!==field.defaultValue||source.value!==source.dataset.initial
  const submit=byId("save-variant"), failure=byId("variant-error")
  function editVariant(item){
    const option=picker.selectedOptions[0]
    if(pending||!option.value)return
    if(!item&&suggestion&&!suggestion.saved&&!confirm("Закрыть несохранённое предложение?"))return
    const code=option.value
    byId("variant-heading").textContent="Статья · "+option.textContent
    field.value=field.defaultValue=item?.text||""
    source.value=String(item?.source||"")
    source.dataset.initial=source.value
    const shorten=byId("shorten-variant"), undo=byId("undo-shorten"), state=byId("shorten-status")
    let original
    undo.hidden=true
    state.textContent=""
    field.oninput=()=>{
      count(byId("variant-count"),field.value,code)
      shorten.hidden=shorten.hasAttribute("data-blocked")||Array.from(field.value.trim()).length<=Number(option.dataset.high)
    }
    undo.onclick=()=>{
      if(!confirm("Вернуть текст до сокращения? Более поздние правки будут потеряны."))return
      field.value=original
      undo.hidden=true
      state.textContent=""
      field.oninput()
    }
    shorten.onclick=async()=>{
      if(submit.disabled||!confirm("Отправить текст из поля в OpenAI для сокращения? Запрос платный, без веб-поиска. Статья сохранится только по вашей команде."))return
      field.readOnly=submit.disabled=shorten.disabled=undo.disabled=true
      failure.hidden=true
      state.textContent="Сокращаем…"
      try{
        const response=await fetch("generate/",{method:"POST",mode:"same-origin",
          headers:{"X-CSRFToken":form.elements.csrfmiddlewaretoken.value},
          body:new URLSearchParams({action:"shorten",category:code,text:field.value})})
        const data=await response.json()
        if(!response.ok){state.textContent=data.error;return}
        original=field.value
        field.value=data.text
        field.oninput()
        undo.hidden=false
        state.textContent="Проверьте сокращённый текст · "+data.cost
        field.focus()
      }catch{
        state.textContent="Исходный текст остался в форме. Проверьте вход и журнал расходов."
      }finally{
        await refreshCosts()
        field.readOnly=submit.disabled=shorten.disabled=undo.disabled=false
      }
    }
    field.oninput()
    failure.hidden=true
    dialog.showModal()
    byId("variant-form").onsubmit=async e=>{
      e.preventDefault()
      if(submit.disabled)return
      field.readOnly=submit.disabled=shorten.disabled=undo.disabled=true
      failure.hidden=true
      try{
        const response=await fetch("save-article/",{
          method:"POST",mode:"same-origin",headers:{"X-CSRFToken":form.elements.csrfmiddlewaretoken.value},
          body:new URLSearchParams({category:code,meta:item?.meta||"",text:field.value,source:source.value})
        })
        if(response.redirected||response.status===403)throw Error()
        const data=await response.json()
        if(!response.ok){
          failure.textContent=data.error
          failure.hidden=false
          return
        }
        if(!saved[code]){
          const button=document.createElement("button")
          button.type="button";button.className="light";button.dataset.variant=code
          button.textContent=data.label
          variants.append(button)
          variants.parentElement.hidden=false
        }
        saved[code]=data
        byId("variant-total").textContent=Object.keys(saved).length
        dialog.close()
        suggestion=null
        openVariant(code)
        byId("result-cost").textContent=data.review_required?"Статья сохранена. Проверьте прежние подсказки выше.":"Статья сохранена. Общий черновик не изменился."
      }catch{
        failure.textContent="Не удалось подтвердить сохранение. Проверьте соединение и вход в кабинет. Ваш текст остался в форме."
        failure.hidden=false
      }finally{
        field.readOnly=submit.disabled=shorten.disabled=undo.disabled=false
      }
    }
  }
  dialog.oncancel=e=>{
    if(submit.disabled||(variantChanged()&&!confirm("Закрыть без сохранения правок?")))e.preventDefault()
  }
  byId("cancel-variant").onclick=()=>dialog.requestClose()
  byId("edit-variant").onclick=()=>editVariant(suggestion)
  byId("write-variant").onclick=()=>editVariant(null)
  variants.onclick=e=>{
    const button=e.target.closest("[data-variant]")
    if(button)openVariant(button.dataset.variant)
  }
  selectFormat()
  measure()
  const keys=Object.keys(saved)
  const requested=new URLSearchParams(location.search).get("variant")||(keys.length===1?keys[0]:"")
  if(requested&&!form.hasAttribute("data-unsaved"))openVariant(requested,false)
})()
