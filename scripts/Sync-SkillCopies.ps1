#requires -Version 5.1
[CmdletBinding()]
param(
    [string[]]$Skill,
    [switch]$All,
    [switch]$Check,
    [string[]]$TargetRoots
)

$ErrorActionPreference = 'Stop'
$repository = Split-Path -Parent $PSScriptRoot
$central = Join-Path (Join-Path $env:USERPROFILE '.cc-switch') 'skills'

if (-not $TargetRoots -or $TargetRoots.Count -eq 0) {
    # 新增需要实体副本的 Agent 时，直接在此列表追加其 skills 目录即可。
    $TargetRoots = @(
        (Join-Path $env:USERPROFILE '.codex\skills'),
        (Join-Path $env:USERPROFILE '.claude\skills'),
        (Join-Path $env:USERPROFILE '.dsh\skills'),
        (Join-Path $env:USERPROFILE '.config\opencode\skills'),
        (Join-Path $env:USERPROFILE '.gemini\config\skills'),
        (Join-Path $env:USERPROFILE '.workbuddy\skills')
    )
}

function Resolve-SkillSource([string]$Name) {
    $repoDir = Join-Path $repository $Name
    if (Test-Path -LiteralPath (Join-Path $repoDir 'SKILL.md') -PathType Leaf) {
        return $repoDir
    }
    $centralDir = Join-Path $central $Name
    if (Test-Path -LiteralPath (Join-Path $centralDir 'SKILL.md') -PathType Leaf) {
        return $centralDir
    }
    throw "找不到技能源码目录（仓库与 CC Switch 中均缺少 SKILL.md）：$Name"
}

$skillNames = @()
if ($Skill -and $Skill.Count -gt 0) {
    $skillNames = @($Skill | Select-Object -Unique)
} elseif ($All) {
    if (-not (Test-Path -LiteralPath $central -PathType Container)) {
        throw "找不到 CC Switch 技能目录：$central"
    }
    $skillNames = @(Get-ChildItem -LiteralPath $central -Directory | Where-Object {
        Test-Path -LiteralPath (Join-Path $_.FullName 'SKILL.md') -PathType Leaf
    } | Select-Object -ExpandProperty Name | Sort-Object)
} else {
    $skillNames = @(Get-ChildItem -LiteralPath $repository -Directory | Where-Object {
        Test-Path -LiteralPath (Join-Path $_.FullName 'SKILL.md') -PathType Leaf
    } | Select-Object -ExpandProperty Name | Sort-Object)
}

if (-not $skillNames.Count) {
    throw '没有找到可同步的技能目录。'
}

$sources = [ordered]@{}
foreach ($name in $skillNames) {
    $sources[$name] = [IO.Path]::GetFullPath((Resolve-SkillSource -Name $name))
}

$updatedCount = 0
$upToDateCount = 0
$skippedLinkCount = 0
$diffCount = 0
$checkedTargets = 0

foreach ($root in $TargetRoots) {
    if (-not (Test-Path -LiteralPath $root -PathType Container)) {
        continue
    }
    $fullRoot = [IO.Path]::GetFullPath($root)

    foreach ($name in $sources.Keys) {
        $source = $sources[$name]
        $dest = Join-Path $fullRoot $name
        if (-not (Test-Path -LiteralPath $dest)) {
            continue
        }

        $destItem = Get-Item -LiteralPath $dest -Force
        if (-not $destItem.PSIsContainer) {
            throw "目标不是目录：$dest"
        }
        if ($destItem.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            $skippedLinkCount++
            Write-Host "[跳过-软链] $dest"
            continue
        }

        $fullDest = [IO.Path]::GetFullPath($dest)
        if ($fullDest -eq $source) {
            throw "源目录与目标目录相同，已中止：$fullDest"
        }

        $checkedTargets++
        $args = @(
            $source,
            $fullDest,
            '/MIR',
            '/NDL', '/NJH', '/NJS', '/NC', '/NS', '/NP',
            '/XD', '.git', '__pycache__'
        )
        if ($Check) {
            $args += '/L'
        }

        $null = & robocopy.exe @args
        $code = $LASTEXITCODE
        if ($code -ge 8) {
            throw "robocopy 同步失败（退出码 $code）：$source -> $fullDest"
        }

        if ($code -eq 0) {
            $upToDateCount++
        } elseif ($Check) {
            $diffCount++
            Write-Host "[有差异] $name -> $fullDest"
        } else {
            $updatedCount++
            Write-Host "[已同步] $name -> $fullDest"
        }
    }
}

if ($Check) {
    Write-Host "检查完成：共检查 $checkedTargets 个实体副本，最新 $upToDateCount，有差异 $diffCount，跳过软链 $skippedLinkCount。"
    if ($diffCount -gt 0) {
        exit 1
    }
} else {
    Write-Host "同步完成：共检查 $checkedTargets 个实体副本，已更新 $updatedCount，已是最新 $upToDateCount，跳过软链 $skippedLinkCount。"
}
