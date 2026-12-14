# 项目工作约定（2026-11_MySkills）

## 唯一源码来源

- 本仓库是自研技能（各一级含 `SKILL.md` 的目录）与个人全局规则（`global-config/`）的唯一源码来源。
- 修改自研技能时，一律在本仓库直接编辑，不修改各应用目录（`~/.codex/skills`、`~/.claude/skills`、`~/.gemini/config/skills` 等）下的技能副本。
- 本机 CC Switch 的同步方式为**只用复制**：`~/.cc-switch/skills/<技能名>` 通过目录符号链接指向本仓库自研技能，各应用目录内保存的是实体副本（避免 Antigravity 等工具的路径边界拦截）。各应用的技能启用/停用开关仍由 CC Switch 管理。

## 修改技能后自动同步

- 在本仓库修改、新增或删除任意自研技能文件后，**必须自动执行同步脚本**，将改动同步到所有已启用该技能的应用实体副本目录（无需打开 CC Switch 手动点击同步）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-SkillCopies.ps1
```

- 只改动了单个技能时，可只同步该技能：

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-SkillCopies.ps1 -Skill <技能名>
```

- 仅检查各应用副本与源码是否存在差异（不写入）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-SkillCopies.ps1 -Check
```

- 如需同时把 `~/.cc-switch/skills` 中第三方技能的改动同步到各应用副本，加上 `-All`。

## 新增自研技能流程

1. 在本仓库根目录新建 `<技能名>/SKILL.md` 及配套文件。
2. 以当前用户的管理员 PowerShell 运行中央链接修复脚本，建立 `~/.cc-switch/skills/<技能名>` 到本仓库的符号链接：
   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-CcSwitchSkillLinks.ps1 -Repair
   ```
3. 在 CC Switch 中启用该技能并同步到目标应用（建立初始实体副本）。此后日常内容修改直接由 `Sync-SkillCopies.ps1` 自动同步。

## 新增应用入口

- 后续若接入新的 Agent 工具且采用实体副本方式，只需在 `scripts/Sync-SkillCopies.ps1` 的默认 `$TargetRoots` 列表中追加其 `skills` 目录路径。
