#requires -Version 7.0
[CmdletBinding()]
param(
    [string]$PluginRoot = "$HOME/.codex/plugins/cache/openai-curated-remote/visualize/1.1.0"
)

# 将已安装插件中的参考资料和配套版本的模块放入个人本地目录。
$ErrorActionPreference = 'Stop'
$plugin = Get-Content -Raw -LiteralPath "$PluginRoot/.codex-plugin/plugin.json" | ConvertFrom-Json
if ($plugin.name -ne 'visualize' -or $plugin.version -ne '1.1.0') {
    throw '仅适配 Visualize 1.1.0。升级前请核对模块版本和指纹。'
}
$src = "$PluginRoot/skills/visualize"
$manifest = Get-Content -Raw -LiteralPath "$src/assets/manifest.json" | ConvertFrom-Json
$dest = Join-Path (Split-Path $PSScriptRoot) 'inline-visual-explain/local/visualize'
$widgets = '10fdc1db6858d60067d0af8f93712b0f725e61c2abc681b7a9e16afd7cae5861'
$hashes = [ordered]@{
    'plot' = $manifest.release
    'controls' = $manifest.files.'controls.js'
    'calendar' = '595540de81934d3d91b79ec0fc3b4276c1289f373e8ce3622606341b4b356a96'
    'waterfall' = '54d4ea01c6b1b8d86a565d4ee6185e92bca0a93451b9d9ba7c38a0a38eb320eb'
    'flame-chart' = '00bdc2b384412999e235fc9b434993130eb90e04e7888cdb643c0a03465cf5dc'
    'stack-trace' = 'd0e0c77468aa90749026780e9f851aca1ea483752dc96e45e8729e5385bd4104'
}
$modules = [ordered]@{}
$pending = @{}
foreach ($name in $hashes.Keys) {
    $folder = if ($name -in 'plot','controls') { "charts/$($manifest.chartVersion)" } else { "widgets/$widgets" }
    $url = "https://persistent.oaistatic.com/plugins/visualize/$folder/$name.js"
    $modules[$name] = @{ url=$url; sha256=$hashes[$name] }
    $file = "$dest/assets/$name.js"
    if ((Test-Path -LiteralPath $file) -and (Get-FileHash -LiteralPath $file).Hash -eq $hashes[$name]) { continue }
    $bytes = (Invoke-WebRequest -Uri $url -TimeoutSec 30).RawContentStream.ToArray()
    $fingerprint = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
    if ($fingerprint -ne $hashes[$name]) { throw "官方模块校验失败：$name" }
    $pending[$file] = $bytes
}

foreach ($folder in 'assets','components','widgets','scripts') {
    New-Item -ItemType Directory -Path "$dest/$folder" -Force | Out-Null
}
foreach ($file in $pending.Keys) { [IO.File]::WriteAllBytes($file, $pending[$file]) }
$modules | ConvertTo-Json | Set-Content -LiteralPath "$dest/modules.json"
$plugin | Select-Object -Property * -ExcludeProperty license | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath "$dest/plugin.json"
foreach ($name in 'advanced-charts','chart-examples','comparisons','controls','technical-illustrations','maps') {
    Copy-Item -LiteralPath "$src/$name.md" -Destination $dest
}
foreach ($folder in 'components','widgets') {
    Copy-Item -Path "$src/$folder/*.md" -Destination "$dest/$folder"
}
# 仅提取通用设计和 Plot 用法，防止发现第二个技能入口。
$guide = (Get-Content -Raw -LiteralPath "$src/SKILL.md").Replace("`r`n","`n")
$sections = foreach ($heading in 'Color','Typography','Interactive explainer or simulation','Dense categorical grid','Part-to-whole or time allocation','Author and edit','Authoring defaults','Chart widgets','Shared controls') {
    $part = [regex]::Match($guide, "(?ms)^### $heading\n.*?(?=^##? |^### |\z)")
    if (!$part.Success) { throw "缺少参考章节：$heading" }
    $part.Value.Trim()
}
$sections -join "`n`n" | Set-Content -LiteralPath "$dest/guide.md"
foreach ($doc in Get-ChildItem -LiteralPath $dest -Recurse -Filter '*.md') {
    $text = Get-Content -Raw -LiteralPath $doc.FullName
    $text = $text.Replace('SKILL.md#','guide.md#')
    $text = $text -replace '(?m)^.*(?:scripts/render\.py|usual inline reference|in-app browser|Dashboard Pages|usual wide-mode guidance).*\n?', ''
    $text = $text -replace '(?ms)^## Editable numbers\b.*\z',''
    # 技术组件保留原例和 API，移除 Codex 独有的宽屏引用协议。
    $text = $text -replace '(?ms)^(Request wide mode|For `view="week"`).*?(?=^```html|^## Day, week, and month)',''
    $text.TrimEnd() | Set-Content -LiteralPath $doc.FullName
}
foreach ($name in 'acorn.LICENSE.txt','acorn.mjs','check.mjs') {
    Copy-Item -LiteralPath "$src/scripts/$name" -Destination "$dest/scripts"
}
Copy-Item -LiteralPath "$src/assets/visualize.css" -Destination "$dest/assets"
Write-Output "已导入 OpenAI Visualize $($plugin.version)，校验 $($modules.Count) 个模块。"
& powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "$PSScriptRoot/Sync-SkillCopies.ps1" -Skill inline-visual-explain
if ($LASTEXITCODE) { throw '同步技能副本失败' }
