const fs = require('node:fs')
const path = require('node:path')
const cards = ['prep-content', 'auto-prep'].flatMap(name => {
  const text = fs.readFileSync(path.join(__dirname,'..','docs',name+'.js'),'utf8')
  return JSON.parse(text.slice(text.indexOf('['),text.lastIndexOf(']')+1))
})
process.stdout.write(JSON.stringify(cards))
