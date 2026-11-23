#requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$Repair,
    [string]$PreviousRepositoryPath
)

$ErrorActionPreference = 'Stop'
$repository = Split-Path -Parent $PSScriptRoot
$store = Join-Path $env:USERPROFILE '.cc-switch'
$central = Join-Path $store 'skills'

if ($PreviousRepositoryPath) {
    if ($PreviousRepositoryPath -notmatch '^[A-Za-z]:[\\/]') {
        throw '旧仓库路径必须是带盘符的绝对路径。'
    }
    $PreviousRepositoryPath = [IO.Path]::GetFullPath($PreviousRepositoryPath)
}
if ($Repair) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw '请用当前用户的管理员 PowerShell 运行 -Repair。'
    }
}

function Get-GuardReadErrors([string[]]$Paths) {
    # 将 RedirectionGuard 限于一次性进程，避免改变调用者的文件访问行为。
    $job = Start-Job -ArgumentList (,$Paths) -ScriptBlock {
        param([string[]]$Paths)
        $ErrorActionPreference = 'Stop'
        $ProgressPreference = 'SilentlyContinue'
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class RedirectionGuard {
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool SetProcessMitigationPolicy(int policy, ref uint flags, UIntPtr length);
}
'@
        # Windows SDK PROCESS_MITIGATION_POLICY.ProcessRedirectionTrustPolicy = 16。
        [uint32]$enforce = 1
        if (-not [RedirectionGuard]::SetProcessMitigationPolicy(16, [ref]$enforce, [UIntPtr]::new(4))) {
            throw [ComponentModel.Win32Exception]::new([Runtime.InteropServices.Marshal]::GetLastWin32Error())
        }
        foreach ($path in $Paths) {
            $message = ''
            try {
                [IO.File]::OpenRead($path).Dispose()
            } catch {
                $message = $_.Exception.GetBaseException().Message.Trim()
            }
            [pscustomobject]@{ ErrorMessage = $message }
        }
    }
    try {
        $results = @(Receive-Job -Job $job -Wait)
    } finally {
        Remove-Job -Job $job -Force
    }
    if ($results.Count -ne $Paths.Count) {
        throw 'RedirectionGuard 检查结果数量不符。'
    }
    $results.ErrorMessage
}

# 拒绝将中央目录写到意外的重解析目标。
foreach ($folder in @($store, $central)) {
    $parent = Split-Path -Parent $folder
    $leaf = Split-Path -Leaf $folder
    $entry = Get-ChildItem -LiteralPath $parent -Force | Where-Object Name -EQ $leaf
    if (-not $entry -or -not $entry.PSIsContainer -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "CC Switch 目录缺失或不是普通目录：$folder"
    }
}

$skills = @(Get-ChildItem -LiteralPath $repository -Directory | Where-Object {
    Test-Path -LiteralPath (Join-Path $_.FullName 'SKILL.md') -PathType Leaf
})
if (!$skills.Count) {
    throw "仓库中找不到一级 Skill 目录：$repository"
}

$entries = @{}
Get-ChildItem -LiteralPath $central -Force | ForEach-Object { $entries[$_.Name] = $_ }
$readable = @()
$plan = @()
$conflicts = @()
foreach ($skill in $skills) {
    $name = $skill.Name
    $link = Join-Path $central $name
    $entry = $entries[$name]
    $item = [pscustomobject]@{
        Name = $name
        Source = $skill.FullName
        Link = $link
        LinkFile = Join-Path $link 'SKILL.md'
        Entry = $entry
    }
    if (-not $entry) {
        $plan += $item
        Write-Host "[缺失] $name -> $($item.Source)"
        continue
    }
    if (-not $entry.PSIsContainer -or $entry.LinkType -ne 'SymbolicLink') {
        $conflicts += "$name 不是目录符号链接：$link"
        continue
    }
    $target = [string]($entry.Target | Select-Object -First 1)
    if ($target -notmatch '^[A-Za-z]:[\\/]') {
        $conflicts += "$name 链接目标不是带盘符的绝对路径：$target"
        continue
    }
    $target = [IO.Path]::GetFullPath($target)
    if ($target -eq $item.Source) {
        $readable += $item
        continue
    }
    if ($PreviousRepositoryPath -and $target -eq (Join-Path $PreviousRepositoryPath $name)) {
        $plan += $item
        Write-Host "[迁移] $name -> $($item.Source)，原路径 $target"
        continue
    }
    $conflicts += "$name 指向其他目录：$target。仓库迁移时可指定 -PreviousRepositoryPath。"
}

$sourceErrors = @(Get-GuardReadErrors -Paths $skills.ForEach({ Join-Path $_.FullName 'SKILL.md' }))
for ($index = 0; $index -lt $skills.Count; $index++) {
    if ($sourceErrors[$index]) {
        $conflicts += "$($skills[$index].FullName) 的 SKILL.md 无法读取：$($sourceErrors[$index])"
    }
}
if ($readable.Count) {
    $linkErrors = @(Get-GuardReadErrors -Paths $readable.LinkFile)
    for ($index = 0; $index -lt $readable.Count; $index++) {
        $item = $readable[$index]
        if ($linkErrors[$index]) {
            Write-Host "[不可读] $($item.Name) -> $($item.Source)：$($linkErrors[$index])"
            $plan += $item
        } else {
            Write-Host "[正常] $($item.Name) -> $($item.Source)"
        }
    }
}
if ($conflicts.Count) {
    throw ($conflicts -join [Environment]::NewLine)
}
if (-not $plan.Count) {
    Write-Host '所有仓库技能的中央链接均可读取。'
    return
}
if (-not $Repair) {
    Write-Host '上述中央链接需要修复。请在管理员 PowerShell 中加 -Repair 运行。'
    exit 1
}

# 暂存目录位于技能目录外，CC Switch 不会把新旧链接识别成额外技能。
$staging = Join-Path $store ('skill-link-repair-' + [guid]::NewGuid().ToString('N'))
$null = [IO.Directory]::CreateDirectory($staging)
try {
    foreach ($item in $plan) {
        $newLink = Join-Path $staging 'new'
        $oldLink = Join-Path $staging 'old'
        $movedOld = $false
        $installedNew = $false
        try {
            $null = New-Item -Path $newLink -ItemType SymbolicLink -Target $item.Source
            $errorMessage = Get-GuardReadErrors -Paths (Join-Path $newLink 'SKILL.md')
            if ($errorMessage) {
                throw "新链接无法读取：$errorMessage"
            }

            # 再次核对原链接，避免覆盖检查后出现的文件或改向其他目录的链接。
            $current = Get-ChildItem -LiteralPath $central -Force | Where-Object Name -EQ $item.Name
            if ($item.Entry) {
                if (-not $current -or -not $current.PSIsContainer -or $current.LinkType -ne 'SymbolicLink' -or
                    [string]$current.Target -ne [string]$item.Entry.Target) {
                    throw "中央目录条目已变化：$($item.Link)"
                }
                [IO.Directory]::Move($item.Link, $oldLink)
                $movedOld = $true
            } elseif ($current) {
                throw "中央目录出现同名条目：$($item.Link)"
            }
            [IO.Directory]::Move($newLink, $item.Link)
            $installedNew = $true
            $errorMessage = Get-GuardReadErrors -Paths $item.LinkFile
            if ($errorMessage) {
                throw "修复后的中央链接无法读取：$errorMessage"
            }
        } catch {
            $failure = $_
            try {
                if ($installedNew) { [IO.Directory]::Move($item.Link, $newLink) }
                if ($movedOld) { [IO.Directory]::Move($oldLink, $item.Link) }
            } catch {
                throw "修复 $($item.Name) 失败，原链接暂存在 $staging。修复错误：$failure。恢复错误：$_"
            }
            throw $failure
        } finally {
            if ([IO.Directory]::Exists($newLink)) { [IO.Directory]::Delete($newLink) }
        }
        if ($movedOld) { [IO.Directory]::Delete($oldLink) }
        Write-Host "[已修复] $($item.Name) -> $($item.Source)"
    }
} finally {
    if (-not (Get-ChildItem -LiteralPath $staging -Force)) { [IO.Directory]::Delete($staging) }
}
