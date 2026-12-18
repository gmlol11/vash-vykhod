const menu = document.getElementById("menu-button")
if (menu) {
  function showMenu(open) {
    menu.setAttribute("aria-expanded", String(open))
    menu.textContent = open ? "Закрыть" : "Меню"
  }
  showMenu(false)
  menu.hidden = false
  menu.addEventListener("click", () => showMenu(menu.getAttribute("aria-expanded") !== "true"))
  menu.closest("header").addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.offsetWidth > 0) {
      showMenu(false)
      menu.focus()
    }
  })
}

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
if (matrix) matrix.addEventListener("keydown", event => {
  if (!event.target.classList.contains("cell") || event.altKey || event.metaKey || event.ctrlKey) return
  const offsets = {ArrowUp: [-1,0], ArrowDown: [1,0], ArrowLeft: [0,-1], ArrowRight: [0,1]}
  const move = offsets[event.key]
  if (!move) return
  const cell = event.target.closest("td")
  const row = cell.parentElement
  const next = row.parentElement.rows[row.sectionRowIndex + move[0]]?.cells[cell.cellIndex + move[1]]
  event.preventDefault()
  next?.querySelector("button")?.focus()
})
