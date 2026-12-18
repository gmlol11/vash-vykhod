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
  form.elements.watch.value=b.parentNode.querySelector('p').textContent
  form.elements.src_watch.value=b.dataset.src
  b.parentNode.remove()
  draw()
}
for (const b of document.querySelectorAll('.discard')) b.onclick=()=>b.parentNode.remove()
draw()
