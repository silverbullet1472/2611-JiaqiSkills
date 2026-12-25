#requires -Version 7.0
param(
    [ValidateSet('check','deep')][string]$Mode = 'check',
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9._-]*$')][string]$Model,
    [ValidatePattern('^[a-zA-Z0-9]+$')][string]$Effort
)
$ErrorActionPreference = 'Stop'
$originalExe = $env:MODEL_CHECK_CODEX
if (!$Model -or !$Effort) { throw '在线检测需要 -Model 和 -Effort。' }
$repeat = if ($Mode -eq 'deep') { 3 } else { 1 }
$temp = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString('N')))
$probe = Join-Path $temp.FullName 'Probe.exe'
try {
    $env:MODEL_CHECK_CODEX = (Get-Command codex.exe | Select-Object -First 1).Source
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe "/out:$probe" "$PSScriptRoot\Probe.cs"
    if ($LASTEXITCODE) { throw '无法编译 Codex 启动程序。' }
    & $env:MODEL_CHECK_CODEX login status *> $null
    if ($LASTEXITCODE) { throw '请检查当前 Codex 登录状态。' }
    $raw = & npx.cmd --yes --package=node@22 --package=lmfpd@latest -- fpd detect --codex-cli-path $probe -m $Model -e $Effort --count 3 -p 1 -n $repeat -r 0 --timeout 150 --no-update-check --json
    $code = $LASTEXITCODE
    if (!$raw) { throw "Dubias 没有返回报告，退出码 $code。" }
    $report = ($raw -join "`n") | ConvertFrom-Json
    if ($report.schema -ne 'fpd-detection-v1' -or $report.request.model -ne $Model -or
        $report.request.transport -ne 'codex-cli' -or !$report.rounds) { throw 'Dubias 报告格式或请求信息不符。' }
    [ordered]@{
        model=$Model; effort=$Effort
        exitCode=$code; cancelled=$report.cancelled
        rounds=@(foreach ($round in $report.rounds) {
            $a = $round.analysis
            [ordered]@{
                round=$round.index; valid=$a.used_outputs; prediction=$a.prediction
                confidence=$a.probability; status=$a.probability_status
                errors=@($round.samples.error | Where-Object { $_ } | Select-Object -Unique)
            }
        })
    } | ConvertTo-Json -Depth 6
    if ($code -or $report.cancelled -or $report.scored_rounds -ne $repeat) { exit 1 }
} finally {
    $env:MODEL_CHECK_CODEX = $originalExe
    if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe }
    Remove-Item -LiteralPath $temp.FullName
}
