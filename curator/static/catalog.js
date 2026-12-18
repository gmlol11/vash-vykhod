const params = new URLSearchParams(location.search)
for (const select of document.querySelectorAll("select")) {
  if (params.get(select.name)) select.value = params.get(select.name)
}
if ([...params.keys()].some(k=>params.get(k)&&!["q","status","page","sort","theatre"].includes(k))) {
  const panel = document.querySelector('form details')
  if(panel) panel.open = true
}
