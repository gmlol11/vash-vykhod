const params = new URLSearchParams(location.search)
if (document.getElementById("create-error")) document.getElementById("new-play").showModal()
for (const select of document.querySelectorAll("select")) {
  if (params.get(select.name)) select.value = params.get(select.name)
}
if ([...params.keys()].some(k=>params.get(k)&&!["q","status","page","sort","theatre"].includes(k))) {
  const panel = document.querySelector('form details')
  if(panel) panel.open = true
}
const quick=document.querySelector(".quick-menu")
if (quick) {
  const narrow=matchMedia("(max-width:767px)")
  const resize=()=>{quick.open=!narrow.matches}
  narrow.addEventListener("change",resize)
  resize()
  const current=quick.querySelector("[aria-current]")
  if (current) quick.querySelector("summary").textContent+=" · "+current.textContent
}
