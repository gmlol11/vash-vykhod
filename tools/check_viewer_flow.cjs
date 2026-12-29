// Run against Django's local viewer. Keep selection and tickets in the browser fixture.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const baseURL='http://127.0.0.1:8791'
const fixture=(pid,days)=>({pid,title:"Спектакль "+pid,theatre:"Театр",dates:days.map(day=>({
  id:pid+day,start:"2027-01-"+day+"T19:00:00+03:00",low:1000,minutes:120,reason:"близко к классике"
}))})
const one=fixture('1',[11,17]),two=fixture('2',[17,19])
const extras=[fixture('3',[20,21]),fixture('4',[20,23])]
;(async()=>{
 const b=await chromium.launch({channel:'chrome'})
 try{
  const p=await b.newPage({baseURL,viewport:{width:375,height:812}})
  const errors=[]
  p.setDefaultTimeout(4000)
  p.on('pageerror',err=>errors.push(err.message))
  let save, stale=false
  await p.route('**/api/afisha/',r=>r.fulfill({json:{
    stale,items:[one,two].map(i=>stale?{...i,dates:[]}:i)
  }}))
  await p.route('**/api/recommendations/',r=>r.fulfill({json:{
    items:r.request().postDataJSON().catalog_pids?[one,two]:[two],run_id:"42"
  }}))
  await p.route('**/api/program/**',r=>{
    if(r.request().method()==="POST"){
      const data=r.request().postDataJSON()
      if(data.preview)return r.fulfill({json:{items:extras}})
      save=data
    }
    return r.fulfill({json:{shows:[],unavailable:[]}})
  })
  await p.goto('/#afisha')
  const conditions={age:"9",seats:"2",budget_rub:"5000",start:"2027-01-15",interests:["acting"]}
  await p.evaluate(profile=>localStorage.setItem("vv-desk-profile",JSON.stringify(profile)),conditions)
  await p.reload()
  const first=p.locator('#list-items article').first()
  await first.locator('button').click()
  await p.fill('[name="when"]','2027-01-17')
  assert.match(await p.innerText('#picked'),/11 янв/)
  assert.equal(await first.locator('button').getAttribute('aria-pressed'),'false')
  await first.locator('button').click()
  assert.match(await p.innerText('#picked'),/17 янв/)
  stale=true
  await p.reload()
  await p.getByText('Проверить обновление').waitFor()
  assert.equal(await p.evaluate(()=>JSON.parse(sessionStorage.getItem('vv-evenings')).length),1)
  stale=false
  await p.getByText('Проверить обновление').click()
  await p.locator('#picked button').waitFor()
  await p.reload()
  await p.locator('#picked button').waitFor()
  assert.equal(await p.inputValue('[name="when"]'),'2027-01-17')
  await p.goto('/#shortlist')
  const other=p.locator('#shortlist-items article')
  await other.locator('button').click()
  assert.match(await p.innerText('#pick-bar'),/уже выбран/)
  await other.locator('select').selectOption('219')
  await other.locator('button').click()
  assert.equal(await p.locator('#picked button').count(),2)
  const mixed=p.waitForRequest(r=>r.url().endsWith('/api/recommendations/')&&r.method()==='POST')
  await p.click('#shortlist-next')
  const submitted=(await mixed).postDataJSON()
  for(const key in conditions)assert.deepEqual(submitted[key],conditions[key],key)
  const options=p.locator('#curation-items input')
  await options.first().check()
  assert.equal(await p.locator('#curation-items select').last().inputValue(),'423')
  await options.last().check()
  stale=true
  await p.reload()
  await p.locator('#curation-picks button').waitFor()
  assert.equal(await p.evaluate(()=>JSON.parse(sessionStorage.getItem('vv-additions')).length),2)
  assert.ok(await p.isDisabled('#curation-save'))
  stale=false
  await p.locator('#curation-picks button').click()
  await p.locator('#curation-save:visible:enabled').waitFor()
  assert.equal(await p.locator('#curation-items input:checked').count(),2)
  await p.click('#curation-save')
  await p.waitForURL('**/#program')
  assert.deepEqual(save,{run_id:'42',chosen:['117','219'],additions:['320','423']})
  await p.evaluate(()=>localStorage.removeItem("vv-desk-profile"))
  await p.goto('/#afisha')
  assert.equal(await p.locator('#picked button').count(),0)
  await p.route('**/api/works/',r=>r.fulfill({json:{items:[
    {id:1,title:"Чайка",context:"МХТ"},{id:2,title:"Чайка",context:"Мастерская"}
  ]}}))
  await p.goto('/')
  await p.click("#nav-profile")
  await p.click("#profile-next")
  await p.check("[name=motives][value=feel]")
  await p.click("#profile-next")
  await p.goBack()
  await p.locator('[data-profile-step="1"]:visible').waitFor()
  assert.equal(await p.isChecked('[name=motives][value=feel]'),true)
  await p.goForward()
  await p.getByText('Мастерская',{exact:true}).waitFor()
  await p.locator('#steps button').last().click()
  await p.fill("input[name=start]","2027-01-19")
  await p.fill("input[name=end]","2027-01-17")
  await p.click("#profile-next")
  assert.equal(await p.locator(':focus').getAttribute("name"),'end')
  await p.fill("input[name=end]","2027-01-21")
  await p.selectOption("select[name=company]","family")
  await p.fill("[name=age]","9")
  await p.selectOption("[name=signals]","wow")
  await p.selectOption("[name=interests]","acting")
  await p.click('#profile-next')
  await p.waitForURL('**/#portrait')
  const result=await p.innerText('#answers')
  for(const name of ["Удивление","Актёры","Подсказки и статья","С ребёнком"])assert.ok(result.includes(name))
  assert.equal(await p.getAttribute('#nav-profile','href'),'#profile')
  await p.getByRole('button',{name:/Планы/}).click()
  await p.locator('[data-profile-step="4"]:visible').waitFor()
  await p.reload()
  await p.locator('[data-profile-step="4"]:visible').waitFor()
  assert.equal(await p.inputValue("[name=age]"),"9")
  assert.deepEqual(errors,[])
  console.log('Выбор дат, сводка и возврат проверены')
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
