const dialog=document.querySelector('#edit'), form=dialog.querySelector('form'), pending=new Map()
const save=document.querySelector('#save'), msg=document.querySelector('#msg')
let active
for(const button of document.querySelectorAll('.cell')){
  button.onclick=()=>{
    active=button
    const d=pending.get(button)||button.dataset
    dialog.querySelector('h2').textContent=button.getAttribute('aria-label')
    dialog.querySelector('#live').textContent='Опубликовано · '+(d.public||'нет решения')
    for(const k of ['status','reason','source','artist']) form.elements[k].value=d[k]||''
    for(const k of ['award','sole','publish']) if(form.elements[k]) form.elements[k].checked=d[k]===true||d[k]==='True'
    for(const k of ['artist','sole']) document.getElementById(k).hidden=d.code!=='star'
    document.getElementById('award').hidden=d.code!=='mask'
    dialog.showModal()
  }
}
form.onsubmit=e=>{
  e.preventDefault()
  const d={...active.dataset,...Object.fromEntries(new FormData(form)),revision:Number(active.dataset.revision)}
  delete d.csrfmiddlewaretoken
  for(const k of ['award','sole','publish']) d[k]=!!form.elements[k]?.checked
  pending.set(active,d)
  active.textContent=d.status+' *'
  active.classList.add('changed')
  const note=active.parentNode.querySelector('.criterion-note p')
  if(note)note.textContent=d.reason||'Пока нет обоснования'
  dialog.close()
  save.disabled=false
  save.textContent='Сохранить · '+pending.size
}
document.querySelector('#cancel').onclick=()=>dialog.close()
async function apply(data,label){
  if(!confirm(label))return
  try{
    const r=await fetch(location.href,{method:'POST',headers:{'X-CSRFToken':form.elements.csrfmiddlewaretoken.value,'Content-Type':'application/json'},body:JSON.stringify(data)})
    const body=await r.json()
    if(!r.ok){msg.textContent=body.error;return}
    pending.clear()
    location.reload()
  }catch{msg.textContent='Запись не подтверждена. Проверьте соединение и повторите.'}
}
save.onclick=()=>apply({changes:[...pending.values()]},'Сохранить изменения?\n'+[...pending].map(([b,c])=>b.getAttribute('aria-label')+' → '+c.status+(c.publish?' · публикация':'')).join('\n'))
const undo=document.querySelector('#undo')
if(undo)undo.onclick=()=>apply({undo:Number(undo.dataset.id)},'Отменить последнюю операцию?')
window.addEventListener('beforeunload',event=>{if(pending.size){event.preventDefault();event.returnValue=''}})

const focusCode=new URLSearchParams(location.search).get("focus")
if(focusCode)Array.from(document.querySelectorAll(".cell")).find(el=>el.dataset.code===focusCode)?.focus()
