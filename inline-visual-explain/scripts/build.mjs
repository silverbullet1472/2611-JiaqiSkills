// 用可信的内置模板生成独立 HTML，数据只作为 JSON 传入。
import {readFileSync, writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {Script} from 'node:vm'

const [kind, dest, input] = process.argv.slice(2)
if (!['flow','sequence','trend','parallel','compare'].includes(kind) || !dest?.endsWith('.html'))
  throw Error('用法：node build.mjs flow|sequence|trend|parallel|compare 输出.html [数据.json]')
const asset = name => readFileSync(new URL('../assets/' + name, import.meta.url), 'utf8')
const template = asset(kind + '.html')
const source = input ? readFileSync(input,'utf8') : asset(kind + '.json')
const data = JSON.parse(source.replace(/^\uFEFF/, ''))
const label = x => typeof x === 'string' && x.trim().length > 0
const array = (x,min,max) => Array.isArray(x) && x.length >= min && x.length <= max
const count = (n,max) => Number.isInteger(n) && n >= 1 && n <= max
const checks = {
  compare: d => array(d.options,2,2) && d.options.every(row => array(row,3,3) &&
    label(row[0]) && (row[1] === 0 || count(row[1],1000000)) && count(row[2],1000000)) &&
    d.options[0][0] !== d.options[1][0] && count(d.limit,10000) && count(d.initial,d.limit),
  flow: d => array(d,2,4) && d.every(row => array(row,3,3) &&
    ['client','service','queue','worker','store'].includes(row[0]) && row.every(label)),
  sequence: d => array(d.actors,2,4) && d.actors.every(label) &&
    new Set(d.actors).size === d.actors.length && array(d.events,1,10) &&
    d.events.every(row => array(row,3,4) && row.slice(0,2).every(i => count(i,d.actors.length)) &&
      row[0] !== row[1] && label(row[2]) && (row.length === 3 || row[3] === 'reply')),
  trend: d => label(d.title) && label(d.unit) && array(d.points,2,1000) &&
    d.points.every(row => array(row,2,2) && label(row[0]) &&
      (row[1] === null || Number.isFinite(row[1]))) &&
    d.points.some(row => row[1] !== null),
  parallel: d => count(d.tasks,24) && count(d.ms,60000) && count(d.workers,Math.min(8,d.tasks))
}
if (!data || !checks[kind](data)) throw Error('数据不符合 '+kind+' 约定，参见 references/components.md')
const json = JSON.stringify(data).replaceAll('<','\\u003c')
const html = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>对话图示</title>
<style>
${asset('base.css')}
</style>
</head>
<body>
<script>
if (!getComputedStyle(document.documentElement).getPropertyValue('--foreground'))
  document.documentElement.style.colorScheme='light dark'
</script>
<script type="application/json" id="source">${json}</script>
${template}
</body>
</html>`
for (const m of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) new Script(m[1])
writeFileSync(dest, html, {flag:'wx'})
console.log(resolve(dest))
