const form=document.querySelector('#draft'), preview=document.querySelector('#preview')
function draw(){
  preview.replaceChildren()
  for (const block of form.querySelectorAll('textarea')){
    if(!block.value.trim()) continue
    if(['acting','music','space'].includes(block.name)&&block.name!==document.querySelector('#interest').value)continue
    if(document.querySelector('#depth').value==='short'&&!['intro','watch'].includes(block.name))continue
    const title=document.createElement('h3'), text=document.createElement('p')
    title.textContent=block.dataset.label
    text.textContent=block.value
    preview.append(title,text)
  }
}
document.addEventListener('input',draw)
for (const b of document.querySelectorAll('.accept')) b.onclick=()=>{
  if((form.elements.watch.value.trim()||form.elements.src_watch.value)&&
      !confirm("Заменить наблюдение и выбранный источник?"))return
  form.elements.watch.value=b.parentNode.querySelector('p').textContent
  form.elements.src_watch.value=b.dataset.src
  b.parentNode.remove()
  form.elements.watch.dispatchEvent(new Event('input',{bubbles:true}))
}
for (const b of document.querySelectorAll('.discard')) b.onclick=()=>b.parentNode.remove()
draw()

const search=document.querySelector('#source-search')
const add=document.querySelector('#source-add')
const sourceStatus=document.querySelector('#source-status')
const draftStatus=document.querySelector('#draft-status')
const publish=document.querySelector('#publish-prep')
let edited=form.hasAttribute('data-unsaved')
function draftChanged(){
  edited=true
  draftStatus.textContent="Есть несохранённые изменения"
}
if(edited)draftChanged()
form.addEventListener("input",draftChanged)
publish?.addEventListener("submit",e=>{
  if(edited){
    e.preventDefault()
    draftStatus.textContent="Перед публикацией сохраните изменения"
    draftStatus.scrollIntoView({block:"center"})
  }
})
async function updateSources(e){
  e.preventDefault()
  const create=e.currentTarget===add
  const status=create?document.querySelector("#add-status"):sourceStatus
  const url=new URL(location.href)
  if(create||!search.elements.q.value)url.searchParams.delete('q')
  else url.searchParams.set('q',search.elements.q.value)
  const options={mode:"same-origin"}
  if(create){
    options.method="POST"
    options.body=new FormData(add)
    options.body.set("action","source")
  }
  search.querySelector("button").disabled=add.querySelector("button").disabled=true
  status.hidden=false
  status.textContent=create?"Сохраняем источник…":"Ищем…"
  try{
    const response=await fetch(url,options)
    if(!response.ok)throw Error()
    const page=new DOMParser().parseFromString(await response.text(),"text/html")
    const results=page.querySelector('#source-results')
    if(!results)throw Error()
    document.querySelector('#source-results').replaceWith(results)
    if(create){
      for(const select of form.querySelectorAll('select[name^=src_]')){
        const value=select.value
        select.replaceChildren(...page.getElementById('draft').elements[select.name].options)
        select.value=value
      }
      add.reset()
      search.elements.q.value=""
      sourceStatus.hidden=true
    }
    history.replaceState(null,"",url)
    status.textContent=create?"Источник добавлен. Выберите его под текстом.":"Найдено материалов · "+results.querySelectorAll('a').length
  }catch{
    status.textContent=create?"Не удалось подтвердить добавление. Проверьте адрес и список источников.":"Поиск недоступен. Повторите попытку."
  }finally{
    search.querySelector("button").disabled=add.querySelector("button").disabled=false
  }
}
search.addEventListener("submit",updateSources)
add.addEventListener("submit",updateSources)
