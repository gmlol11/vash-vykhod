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
  let save
  await p.route('**/api/afisha/',r=>r.fulfill({json:{items:[one,two]}}))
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
  const first=p.locator('#list-items article').first()
  await first.locator('button').click()
  await p.fill('[name="when"]','2027-01-17')
  assert.match(await p.innerText('#picked'),/11 янв/)
  assert.equal(await first.locator('button').getAttribute('aria-pressed'),'false')
  await first.locator('button').click()
  assert.match(await p.innerText('#picked'),/17 янв/)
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
  await p.click('#shortlist-next')
  const options=p.locator('#curation-items input')
  await options.first().check()
  assert.equal(await p.locator('#curation-items select').last().inputValue(),'423')
  await options.last().check()
  await p.reload()
  await p.locator('#curation-save:visible').waitFor()
  assert.equal(await p.locator('#curation-items input:checked').count(),2)
  await p.click('#curation-save')
  await p.waitForURL('**/#program')
  assert.deepEqual(save,{run_id:'42',chosen:['117','219'],additions:['320','423']})
  await p.goto('/#afisha')
  assert.equal(await p.locator('#picked button').count(),0)
  assert.deepEqual(errors,[])
  console.log('Выбор дат, сводка и возврат проверены')
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1})
