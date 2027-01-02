const dialog=document.querySelector('#edit'), form=dialog.querySelector('form'), pending=new Map()
const save=document.querySelector('#save'), msg=document.querySelector('#msg')
let active
const revert=document.querySelector('#revert')
const undo=document.querySelector('#undo'), discard=document.querySelector('#discard')
function validateDecision(){
  const yes=form.elements.status.value==='Да'
  form.elements.reason.required=form.elements.status.value!=='Н/д'
  form.elements.source.required=yes
  for(const name of ['artist','sole','award']){
    const field=form.elements[name]
    field.required=yes&&!field.closest('label').hidden
  }
}
form.elements.status.onchange=validateDecision
function updateCell(){
  const change=pending.get(active)
  const values=change||active.dataset
  active.textContent=values.status+(change?' *':'')
  active.classList.toggle('changed',!!change)
  active.title=values.reason
  active.setAttribute('aria-label',active.dataset.label+' · '+active.textContent)
  const note=active.parentNode.querySelector('.criterion-note p')
  if(note)note.textContent=values.reason||'Пока нет обоснования'
  dialog.close()
  save.disabled=!pending.size
  save.textContent=pending.size?'Сохранить · '+pending.size:'Сохранить'
  if(undo)undo.disabled=!!pending.size
}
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
    discard.hidden=!pending.has(button)
    revert.hidden=!!pending.size||!button.dataset.revert
    validateDecision()
    dialog.showModal()
  }
}
form.onsubmit=e=>{
  e.preventDefault()
  const d={...active.dataset,...Object.fromEntries(new FormData(form)),revision:Number(active.dataset.revision)}
  delete d.csrfmiddlewaretoken
  for(const k of ['award','sole','publish']) d[k]=!!form.elements[k]?.checked
  pending.set(active,d)
  updateCell()
}
discard.onclick=()=>{pending.delete(active);updateCell()}
document.querySelector('#cancel').onclick=()=>dialog.close()
async function apply(data,label){
  if(!confirm(label))return
  if(data.undo)document.querySelector('#undo-review').close()
  save.disabled=true
  if(undo)undo.disabled=true
  msg.textContent='Сохраняем изменения…'
  try{
    const r=await fetch(location.href,{method:'POST',headers:{'X-CSRFToken':form.elements.csrfmiddlewaretoken.value,'Content-Type':'application/json'},body:JSON.stringify(data)})
    if(r.redirected)throw 'Войдите в кабинет в другой вкладке и повторите сохранение.'
    const body=await r.json()
    if(!r.ok)throw body.error
    pending.clear()
    location.reload()
  }catch(error){
    msg.textContent=typeof error==='string'?error:'Запись не подтверждена. Проверьте соединение и повторите.'
    msg.setAttribute('role','alert')
    msg.scrollIntoView({block:'nearest'})
    save.disabled=!pending.size
    if(undo)undo.disabled=!!pending.size
  }
}
save.onclick=()=>apply({changes:[...pending.values()]},'Сохранить изменения?\n'+[...pending].map(([b,c])=>b.dataset.label+' · '+b.dataset.status+' → '+c.status+(c.publish?' · публикация':'')).join('\n'))
if(undo){
  const review=document.querySelector('#undo-review'), groups=review.querySelectorAll('form')
  function choose(key){
    for(const group of groups){
      group.reset()
      const inputs=group.querySelectorAll('input')
      for(const field of inputs){
        field.closest('label').hidden=!!key && field.value!==key
        field.checked=field.value===key
      }
      group.hidden=!!key && !group.querySelector(':checked')
      group.onchange()
    }
    review.showModal()
    review.scrollTop=0
  }
  undo.onclick=()=>choose()
  revert.onclick=()=>{dialog.close();choose(active.dataset.revert)}
  document.querySelector('#undo-close').onclick=()=>review.close()
  for(const group of groups){
    group.onchange=()=>{
      const count=group.querySelectorAll(':checked').length
      const submit=group.querySelector('button')
      submit.disabled=!count
      submit.textContent=count?'Восстановить · '+count:'Восстановить выбранные'
    }
    group.onsubmit=event=>{
      event.preventDefault()
      const choices=[...group.querySelectorAll(':checked')]
      if(!choices.length)return
      const label=choices.map(field=>field.closest('label').innerText).join('\n\n')
      apply({undo:Number(group.dataset.op),cells:choices.map(c=>c.value)},'Восстановить оценки · '+choices.length+'?\n\n'+label)
    }
  }
}
window.addEventListener('beforeunload',event=>{if(pending.size){event.preventDefault();event.returnValue=''}})

const focusSelect=document.querySelector('.matrix-filters [name="focus"]')
if(focusSelect && matchMedia('(max-width:767px)').matches){
  const url=new URL(location.href)
  if(!url.searchParams.has('focus') && !url.searchParams.get('mark') && !url.searchParams.get('view')){
    url.searchParams.set('focus',focusSelect.options[1].value)
    location.replace(url)
  }
}
