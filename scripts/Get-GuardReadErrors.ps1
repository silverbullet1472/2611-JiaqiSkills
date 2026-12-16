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
        Remove-Job -Job $job -Force -WhatIf:$false -Confirm:$false
    }
    if ($results.Count -ne $Paths.Count) {
        throw 'RedirectionGuard 检查结果数量不符。'
    }
    $results.ErrorMessage
}
