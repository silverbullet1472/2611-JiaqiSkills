#requires -Version 7.0
[CmdletBinding(SupportsShouldProcess, DefaultParameterSetName='Check')]
param(
    [Parameter(ParameterSetName='Check')][switch]$Check,
    [Parameter(ParameterSetName='Repair', Mandatory)][switch]$Repair,
    [string]$PreviousRepositoryPath,
    [string]$WorkBuddyProfile,
    [string]$AntigravityProfile
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Get-GuardReadErrors.ps1"
$rules = Join-Path (Split-Path -Parent $PSScriptRoot) 'global-config'
if ($PreviousRepositoryPath) {
    if ($PreviousRepositoryPath -notmatch '^[A-Za-z]:[\\/]') { throw '请指定旧仓库的盘符绝对路径。' }
    $oldRules = Join-Path ([IO.Path]::GetFullPath($PreviousRepositoryPath)) 'global-config'
}

$entries = [ordered]@{
    '.codex\AGENTS.md' = 'AGENTS.codex.md'
    'AppData\Local\T3CodeDIY\CodexHome\AGENTS.md' = 'AGENTS.codex.md'
    '.claude\CLAUDE.md' = 'CLAUDE.md'
    '.dsh\AGENTS.md' = 'AGENTS.dsh.md'
    '.gemini\config\AGENTS.md' = 'AGENTS.antigravity.md'
    '.config\opencode\AGENTS.md' = 'AGENTS.opencode.md'
}

function Assert-PlainDirectory([string]$Path) {
    for ($dir = [IO.DirectoryInfo]::new($Path); $dir; $dir = $dir.Parent) {
        if (!$dir.Exists -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "目录缺失或经过重解析点，停止操作 $dir"
        }
    }
}

function Add-ProfileEntry($Base, $Pattern, $Selected, $File, $Source) {
    $root = Join-Path $HOME $Base
    if (!(Test-Path -LiteralPath $root) -and !$Selected) { return }
    Assert-PlainDirectory $root
    $profiles = @(Get-ChildItem -LiteralPath $root -Directory -Force -Filter $Pattern)
    if ($Selected) {
        $profiles = @($profiles | Where-Object Name -EQ $Selected)
        if (!$profiles.Count) { throw "未找到指定的配置目录 $Base\$Selected" }
    }
    if ($profiles.Count -gt 1) {
        throw "$Base 有多个配置目录。请用 -WorkBuddyProfile 或 -AntigravityProfile 指定对应目录名。"
    }
    if ($profiles.Count) { $entries["$Base\$($profiles[0].Name)\$File"] = $Source }
}
Add-ProfileEntry '.workbuddy' 'user-*-personal' $WorkBuddyProfile 'MEMORY.md' 'MEMORY.workbuddy.md'
Add-ProfileEntry 'AppData\Local\T3CodeDIY\Data\userdata\providers\antigravity' '*' $AntigravityProfile 'AGENTS.md' 'AGENTS.t3-antigravity.md'

# 只接受已知的文件符号链接，允许显式指定旧仓库中的同名文件。
Assert-PlainDirectory $rules
$links = @()
$conflicts = 0
foreach ($entry in $entries.GetEnumerator()) {
    $target = Get-Item -LiteralPath (Join-Path $rules $entry.Value) -Force
    if ($target.PSIsContainer -or ($target.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "规则源文件异常 $target"
    }
    $path = Join-Path $HOME $entry.Key
    $parent = Split-Path -Parent $path
    if (!(Test-Path -LiteralPath $parent)) { Write-Host "[未安装] $parent"; continue }
    Assert-PlainDirectory $parent
    $item = Get-Item -LiteralPath $path -Force -ErrorAction Ignore
    if (!$item) { Write-Host "[缺失，未创建] $path"; $conflicts++; continue }
    $current = $item.LinkTarget
    $migrate = $PreviousRepositoryPath -and $current -eq (Join-Path $oldRules $entry.Value)
    if ($item.PSIsContainer -or $item.LinkType -ne 'SymbolicLink' -or
        ($current -ne $target.FullName -and !$migrate)) {
        Write-Host "[保留，非预期入口] $path $current"
        $conflicts++
        continue
    }
    $links += [pscustomobject]@{ Path=$path; Target=$target.FullName; Original=$current }
}
if (!$links.Count) { throw '没有可核对的全局规则链接。' }

# 先确认源文件可读。旧仓库链接可以已悬空，不读取旧位置。
$paths = @($links.ForEach({ if ($_.Original -eq $_.Target) { $_.Path } else { $_.Target } }))
$errors = @(Get-GuardReadErrors -Paths (@($links.Target) + $paths))
$plan = @()
for ($i=0; $i -lt $links.Count; $i++) {
    $link = $links[$i]
    if ($errors[$i]) { throw "规则源文件不可读 $($errors[$i])" }
    if ($link.Original -ne $link.Target) {
        Write-Host "[待迁移] $($link.Path) -> $($link.Target)"
    } elseif ($errors[$i + $links.Count]) {
        Write-Host "[受保护读取失败] $($errors[$i + $links.Count])"
    } else {
        Write-Host "[正常] $($link.Path)"
        continue
    }
    $plan += $link
}
Write-Host "已核对 $($links.Count) 个已知链接，待修复 $($plan.Count)，缺失或冲突 $conflicts。"
if ($conflicts) { throw '存在缺失或冲突的入口，未写入。' }
if (!$plan.Count) { return }
if (!$Repair -and !$WhatIfPreference) { exit 1 }
if (!$WhatIfPreference) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (![Security.Principal.WindowsPrincipal]::new($identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw '请在当前用户的管理员 PowerShell 7 中运行 -Repair。'
    }
}

# 同目录暂存，所有新链接通过受保护读取后才逐个替换。
$staged = @()
try {
    foreach ($link in $plan) {
        if (!$PSCmdlet.ShouldProcess($link.Path, "重建指向 $($link.Target) 的文件符号链接")) { continue }
        $temporary = "$($link.Path).$([guid]::NewGuid()).tmp"
        $null = New-Item -ItemType SymbolicLink -Path $temporary -Target $link.Target
        $staged += [pscustomobject]@{ Link=$link; Temp=$temporary }
    }
    if (!$staged.Count) { return }
    $failures = @(Get-GuardReadErrors -Paths $staged.Temp | Where-Object { $_ })
    if ($failures.Count) { throw ($failures -join [Environment]::NewLine) }
    foreach ($change in $staged) {
        $link = $change.Link
        Assert-PlainDirectory (Split-Path -Parent $link.Path)
        $current = Get-Item -LiteralPath $link.Path -Force
        $new = Get-Item -LiteralPath $change.Temp -Force
        if ($current.PSIsContainer -or $current.LinkType -ne 'SymbolicLink' -or $current.LinkTarget -ne $link.Original -or
            $new.LinkType -ne 'SymbolicLink' -or $new.LinkTarget -ne $link.Target) {
            throw "链接发生变化，停止替换 $($link.Path)"
        }
        [IO.File]::Move($change.Temp, $link.Path, $true)
        Write-Host "[已修复] $($link.Path)"
    }
    $failures = @(Get-GuardReadErrors -Paths $staged.Link.Path | Where-Object { $_ })
    if ($failures.Count) { throw ($failures -join [Environment]::NewLine) }
} finally {
    foreach ($change in $staged) {
        $item = Get-Item -LiteralPath $change.Temp -Force -ErrorAction Ignore
        if ($item.LinkType -eq 'SymbolicLink' -and $item.LinkTarget -eq $change.Link.Target) {
            Remove-Item -LiteralPath $change.Temp
        }
    }
}
