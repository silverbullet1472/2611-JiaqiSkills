#requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()][string[]]$Skill,
    [switch]$All,
    [switch]$Check,
    [ValidateNotNullOrEmpty()][string[]]$TargetRoots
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

function Assert-PhysicalPath([string]$Path) {
    for ($dir = [IO.DirectoryInfo]::new($Path); $dir; $dir = $dir.Parent) {
        if (!$dir.Exists -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "目录缺失或经过重解析点，停止同步：$dir"
        }
    }
}

$excluded = @('.git', '__pycache__')
function Get-SkillManifest([string]$Path) {
    # 逐层检查，避免 Windows PowerShell 5.1 递归进入目录链接。
    $manifest = @{}
    $pending = [Collections.Generic.Stack[string]]::new()
    $pending.Push($Path)
    while ($pending.Count) {
        foreach ($item in Get-ChildItem -LiteralPath $pending.Pop() -Force) {
            if ($item.Name -in $excluded) { continue }
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.LinkType -eq 'HardLink') {
                throw "技能内存在链接，停止同步：$($item.FullName)"
            }
            $relative = $item.FullName.Substring($Path.Length + 1)
            if ($item.PSIsContainer) {
                $manifest[$relative] = 'Directory'
                $pending.Push($item.FullName)
            } else {
                $manifest[$relative] = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
                if (!$manifest[$relative]) { throw "无法校验文件：$($item.FullName)" }
            }
        }
    }
    if (!$manifest['SKILL.md'] -or $manifest['SKILL.md'] -eq 'Directory') {
        throw "缺少普通文件 SKILL.md，不镜像此目录：$Path"
    }
    return $manifest
}

function Test-SameManifest($Expected, $Actual) {
    if ($Expected.Count -ne $Actual.Count) { return $false }
    foreach ($key in $Expected.Keys) {
        if ($Expected[$key] -ne $Actual[$key]) { return $false }
    }
    return $true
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
    if ($name -match '[\\/:*?"<>|]|[. ]$' -or [string]::IsNullOrWhiteSpace($name)) {
        throw "技能名必须是单个目录名：$name"
    }
    $source = [IO.Path]::GetFullPath((Resolve-SkillSource -Name $name))
    Assert-PhysicalPath $source
    $sources[$name] = [pscustomobject]@{ Path=$source; Manifest=Get-SkillManifest $source }
}

$updatedCount = 0
$upToDateCount = 0
$skippedLinkCount = 0
$diffCount = 0
$checkedTargets = 0

foreach ($root in $TargetRoots) {
    if (!(Test-Path -LiteralPath $root -PathType Container)) { continue }
    $fullRoot = (Get-Item -LiteralPath $root -Force).FullName
    Assert-PhysicalPath $fullRoot
    foreach ($name in $sources.Keys) {
        $source = $sources[$name].Path
        $dest = Join-Path $fullRoot $name
        if (!(Test-Path -LiteralPath $dest)) { continue }
        $destItem = Get-Item -LiteralPath $dest -Force
        if ($destItem.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            $skippedLinkCount++
            Write-Host "[跳过-软链] $dest"
            continue
        }
        if (!$destItem.PSIsContainer) { throw "目标不是目录：$dest" }
        $dest = $destItem.FullName
        foreach ($base in @($repository, $central)) {
            if ("$dest\".StartsWith("$base\", [StringComparison]::OrdinalIgnoreCase) -or
                "$base\".StartsWith("$dest\", [StringComparison]::OrdinalIgnoreCase)) {
                throw "目标与源码目录重叠，已中止：$dest"
            }
        }

        $expected = $sources[$name].Manifest
        $checkedTargets++
        if (Test-SameManifest $expected (Get-SkillManifest $dest)) {
            $upToDateCount++
            continue
        }
        if ($Check) {
            $diffCount++
            Write-Host "[有差异] $name -> $dest"
            continue
        }

        # 仅镜像有差异的副本。覆盖同大小同写入时间时的 Same、Modified 和 Tweaked 三种分类。
        $options = @('/E', '/PURGE', '/IS', '/IM', '/IT', '/XJ', '/R:1', '/W:1',
            '/NDL', '/NJH', '/NJS', '/NC', '/NS', '/NP', '/XD') + $excluded + '/XF' + $excluded
        $output = & robocopy.exe $source $dest @options
        $code = $LASTEXITCODE
        if ($code -ge 8) {
            throw "robocopy 同步失败（退出码 $code）：$source -> $dest $output"
        }
        if (!(Test-SameManifest $expected (Get-SkillManifest $dest))) {
            throw "同步后内容校验失败：$source -> $dest"
        }
        $updatedCount++
        Write-Host "[已同步] $name -> $dest"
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
