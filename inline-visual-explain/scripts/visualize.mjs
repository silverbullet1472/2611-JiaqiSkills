// 仅供本机个人对话使用。输入为自己编写的可信 HTML 片段，不执行片段中的代码。
import {readFileSync, writeFileSync, existsSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {resolve} from 'node:path'
import {fileURLToPath} from 'node:url'

const [source, output] = process.argv.slice(2)
if (!source || !output?.endsWith('.html')) throw Error('用法：node scripts/visualize.mjs 片段.html 新文档.html')
const local = new URL('../local/visualize/',import.meta.url)
const resource = path => new URL(path,local)
if (!existsSync(resource('modules.json'))) throw Error('未安装本机 Visualize 资源，请改用通用组件。')
const fragment = readFileSync(source,'utf8')
if (/<(?:!doctype|html|head|body)\b|<script\b[^>]*\b(?:src\s*=|importmap\b)/i.test(fragment))
  throw Error('请提供仅含内联样式、标记和脚本的片段，不含完整文档或 importmap。')

// 使用官方检查器检查原始代码，保留行号和数据字段诊断。
const scripts = []
for (const [,attrs,code] of fragment.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
  const type = attrs.match(/\btype\s*=\s*["']?([^\s"']+)/i)?.[1] ?? 'text/javascript'
  if (['module','text/javascript','application/javascript'].includes(type))
    scripts.push({source:code, type:type==='module'?'module':'script'})
}
if (scripts.length) {
  const check = spawnSync(process.execPath,[fileURLToPath(resource('scripts/check.mjs'))],
    {input:JSON.stringify(scripts),encoding:'utf8'})
  if (check.status !== 0) throw check.error ?? Error(check.stderr)
  const diagnostics = JSON.parse(check.stdout)
  for (const d of diagnostics) console.error(d.severity, d.message)
  if (diagnostics.some(d=>d.severity==='error')) process.exit(1)
}

// 只打包实际引用的模块。控件会从模块 URL 读取固定版本目录，内嵌时保留校验过的来源地址。
const modules = JSON.parse(readFileSync(resource('modules.json'),'utf8'))
const {parse} = await import(resource('scripts/acorn.mjs'))
const imports = {}
for (const {source:code,type} of scripts) {
  if (type !== 'module') continue
  for (const statement of parse(code,{sourceType:type,ecmaVersion:'latest'}).body) {
    if (statement.type !== 'ImportDeclaration') continue
    const id = statement.source.value
    if (Object.hasOwn(imports,id)) continue
    const name = Object.keys(modules).find(key=>id==='visualize:'+key || id===modules[key].url)
    if (!name) throw Error('不支持的模块：'+id)
    const bytes = readFileSync(resource('assets/'+name+'.js'))
    if (createHash('sha256').update(bytes).digest('hex') !== modules[name].sha256)
      throw Error('模块指纹不匹配：'+name)
    const code = bytes.toString('utf8').replaceAll('import.meta.url',JSON.stringify(modules[name].url))
    imports[id] = 'data:text/javascript;base64,'+Buffer.from(code).toString('base64')
  }
}

// 用低优先级样式层保留控件、排版和后备色，去除强制画布底色，让宿主提供主题。
const css = readFileSync(resource('assets/visualize.css'),'utf8')
  .replace(/background-color:\s*var\([\s\S]*?\)\s*!important;/,'')
  // T3 的预检也会检查浮层样式。为提示框保留固定的高度上限。
  .replaceAll('calc(100vh - 10px)','320px')
  .replace('position-visibility: anchors-visible','position-visibility: anchor-visible')
const document = `<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>对话图示</title>
<!-- OpenAI Visualize 1.1.0 · Proprietary · 个人本机使用 -->
<style>
@layer visualize {
` + css + `
}
:root {--font-size-base:14px;--font-size-small:12px}
body {margin:0;padding:0;background:transparent;overflow-wrap:anywhere}
viz-waterfall {margin-inline:2px}
</style>
<script type="importmap">` + JSON.stringify({imports}) + `</script>
</head><body>
` + fragment + `
</body></html>`
writeFileSync(output,document,{flag:'wx'})
console.log(resolve(output))
