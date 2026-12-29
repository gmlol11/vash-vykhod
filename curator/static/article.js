// The proposal is deliberately separate from the form until the editor accepts it.
;(()=>{
  const byId=id=>document.getElementById(id)
  const form=byId('draft'), article=form.elements.article, meta=form.elements.article_meta
  const picker=byId('article-category'), range=byId('article-range'), hint=range.textContent
  const generate=byId('generate-article'), status=byId('generation-status')
  const result=byId('article-result'), accept=byId('use-article'), dismiss=byId('dismiss-article')
  const basis=byId('article-basis')
  let pending=false, suggestion=null
  function selectFormat(){
    const chosen=picker.selectedOptions[0]
    const {low,high,reason,url,basis:label}=chosen.dataset
    range.textContent=chosen.value?(label||"Выбор вручную")+" · от "+low+" до "+high+" знаков с пробелами":hint
    basis.hidden=!reason&&!url
    basis.querySelector("p").textContent=reason||""
    const link=basis.querySelector("a")
    link.hidden=!url
    if(url)link.href=url
    generate.disabled=pending||!chosen.value||generate.hasAttribute("data-blocked")
    accept.disabled=pending||chosen.value!==suggestion?.category
    dismiss.disabled=pending
    picker.disabled=pending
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
    byId("article-warning").hidden=!article.value.trim()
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
  function show(data,option){
    const output=byId('result-text'), sources=byId('result-sources')
    suggestion={...data,category:option.value}
    byId("result-heading").textContent="Предложение · "+option.textContent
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
      const pos=Math.max(last,Math.min(offset,letters.length))
      output.append(letters.slice(last,pos).join(""),linkTo(url,title," ["+links.get(url)+"]"))
      last=pos
    }
    output.append(letters.slice(last).join(""))
    if(!links.size)sources.textContent="В ответе нет ссылок. Сверьте факты самостоятельно."
    result.hidden=false
    status.hidden=true
    byId("result-heading").focus()
  }
  picker.onchange=()=>{
    selectFormat()
    status.hidden=true
    if(suggestion&&suggestion.category!==picker.value){
      status.textContent="Предложение ниже относится к другой категории. Верните её для вставки или создайте новый текст."
      status.hidden=false
    }
  }
  generate.onclick=async()=>{
    if(pending||generate.disabled)return
    const option=picker.selectedOptions[0]
    if(suggestion&&!confirm("После успешной генерации предыдущее предложение будет заменено. Продолжить?"))return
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
      pending=false
      generate.textContent="Сгенерировать статью"
      selectFormat()
    }
  }
  dismiss.onclick=()=>{
    result.hidden=status.hidden=true
    suggestion=null
    generate.focus()
  }
  accept.onclick=()=>{
    if(!suggestion||suggestion.category!==picker.value||pending)return
    if((article.value.trim()||form.elements.src_article.value)&&
       !confirm("Заменить статью в форме и снять её прежний источник? Остальные блоки сохранятся."))return
    article.value=suggestion.text
    meta.value=suggestion.meta
    meta.dataset.category=suggestion.category
    form.elements.src_article.value=""
    byId("saved-sources").replaceChildren(...byId("result-sources").querySelectorAll('a'))
    result.hidden=status.hidden=true
    suggestion=null
    article.dispatchEvent(new Event('input',{bubbles:true}))
    article.focus()
    article.scrollIntoView({block:"center"})
  }
  article.addEventListener("input",()=>{
    if(!article.value.trim()){
      meta.value=meta.dataset.category=""
      byId("saved-sources").replaceChildren()
      form.elements.src_article.value=""
    }
    measure()
  })
  window.addEventListener("beforeunload",e=>{
    if(pending||suggestion){e.preventDefault();e.returnValue=""}
  })
  selectFormat()
  measure()
})()
