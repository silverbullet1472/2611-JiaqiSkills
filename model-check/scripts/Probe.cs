using System;
using System.Diagnostics;
using System.Text.RegularExpressions;

// Dubias 在 Windows 上要求原生 exe。给每次 codex exec 加上隔离参数，
// 保留原始命令行的引号、标准流和退出码，不复制登录文件。
class Probe
{
    static int Main()
    {
        var command = Regex.Match(Environment.CommandLine, @"^\s*(?:""[^""]+""|\S+)\s+exec\s+(.+)$");
        if (!command.Success) return 2;
        var start = new ProcessStartInfo {
            FileName = Environment.GetEnvironmentVariable("MODEL_CHECK_CODEX"),
            Arguments = "exec --ignore-user-config --ignore-rules --ephemeral " + command.Groups[1].Value,
            UseShellExecute = false
        };
        using (var child = Process.Start(start)) {
            child.WaitForExit();
            return child.ExitCode;
        }
    }
}
