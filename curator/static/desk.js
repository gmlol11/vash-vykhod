const menu = document.getElementById("menu-button")

function syncArticleTabs(code){
  for(const a of document.querySelectorAll('.tabs a:not([href^="#"])')){
    const url=new URL(a.href)
    if(code)url.searchParams.set("variant",code)
    else url.searchParams.delete("variant")
    if(url.pathname.startsWith("/desk/prep/"))url.hash=code?"article-tools":""
    a.href=url
  }
}
const activeVariant=new URLSearchParams(location.search).get("variant")
if(activeVariant)syncArticleTabs(activeVariant)
if (menu) {
  function showMenu(open) {
    menu.setAttribute("aria-expanded", String(open))
    menu.textContent = open ? "Закрыть" : "Меню"
  }
  menu.addEventListener("click", () => showMenu(menu.getAttribute("aria-expanded") !== "true"))
  menu.closest("header").addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.offsetWidth > 0) {
      showMenu(false)
      menu.focus()
    }
  })
}

document.addEventListener("submit", event => {
  const prompt = event.submitter?.dataset.confirm || event.target.dataset.confirm
  if (prompt && !confirm(prompt)) event.preventDefault()
}, true)

const sync = document.getElementById("sync")
if (sync) sync.addEventListener("submit", () => {
  sync.querySelector("button").disabled = true
  sync.parentNode.querySelector('[role="status"]').textContent = "Загружаем афишу Ticketland. Это займёт несколько минут."
})

const scenario = document.getElementById("scenario")
if (scenario) {
  const conditions = scenario.querySelector("details")
  const profile = scenario.elements.profile
  profile.addEventListener("change", () => { conditions.open = profile.value === "manual" })
  conditions.addEventListener("input", () => { profile.value = "manual" })
}

const matrix = document.querySelector(".matrix")
if (matrix) matrix.addEventListener("focusin", event => {
  if(event.target.matches(".cell:focus-visible")) {
    event.target.scrollIntoView({block:"nearest",inline:"nearest"})
  }
})
if (matrix) matrix.addEventListener("keydown", event => {
  if (!event.target.classList.contains("cell") || event.altKey || event.metaKey || event.ctrlKey) return
  const offsets = {ArrowUp: [-1,0], ArrowDown: [1,0], ArrowLeft: [0,-1], ArrowRight: [0,1]}
  const move = offsets[event.key]
  if (!move) return
  const cell = event.target.closest("td")
  if(matrix.classList.contains("single")&&!matrix.querySelector("thead").offsetHeight&&move[0]){
    const cells=[...matrix.querySelectorAll(".cell")]
    cells[cells.indexOf(event.target)+move[0]]?.focus()
    event.preventDefault()
    return
  }
  const row = cell.parentElement
  const next = row.parentElement.rows[row.sectionRowIndex + move[0]]?.cells[cell.cellIndex + move[1]]
  event.preventDefault()
  next?.querySelector("button")?.focus()
})

for(const panel of document.querySelectorAll("form[data-protect]")){
  const error=document.getElementById("card-error")
  if(panel.dataset.invalid&&error){
    const field=panel.querySelector('[name="'+panel.dataset.invalid+'"]')
    if(field){
      field.setAttribute("aria-invalid","true")
      field.setAttribute("aria-describedby",error.id)
      field.closest("fieldset,label").after(error)
      field.focus()
    }
  }
  let dirty=panel.hasAttribute("data-unsaved")
  panel.addEventListener("input",()=>{dirty=true})
  panel.addEventListener("reset",()=>{dirty=false})
  panel.addEventListener("submit",e=>{if(!e.defaultPrevented)dirty=false})
  window.addEventListener("beforeunload",e=>{
    if(dirty){e.preventDefault();e.returnValue=""}
  })
}
