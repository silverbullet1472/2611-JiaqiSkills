# Jiaqi Skills

个人维护的 Codex Skills，按使用场景独立安装。

| Skill | 用途 |
|---|---|
| [ai-native-project](ai-native-project/SKILL.md) | 初始化或维护AI项目目录、工作约定与状态记录 |
| [finalize-project](finalize-project/SKILL.md) | 整理验证成果、归档，并处理范围内的Git提交 |
| [handoff-session](handoff-session/SKILL.md) | 保存工作进度，准备新会话交接 |
| [human-presentation](human-presentation/SKILL.md) | 优化汇报页面的文案、信息层级与图文关系 |
| [inline-visual-explain](inline-visual-explain/SKILL.md) | 解释复杂概念、架构、链路与对比时生成内联 SVG/HTML 图解（适配 Antigravity、DSH、Codex、Claude 等桌面端） |
| [wangxin-presentation](wangxin-presentation/SKILL.md) | 制作网信中心风格的HTML汇报，包含模板、素材与播放器 |
| [work-reports](work-reports/SKILL.md) | 根据项目记录写周报，或根据周报文字汇总月报 |
| [xhs-preflight](xhs-preflight/SKILL.md) | 发布前联合检查小红书文案、配图和视频，定位导流、隐私与事实风险，按需对照账号历史数据 |
| [xhs-topic-judge](xhs-topic-judge/SKILL.md) | 评估单点话题发小红书的传播潜力、诊断硬伤，并基于同一素材替用户多想更高潜力的关联切口 |

## 安装与调用

将需要的整个Skill文件夹复制到个人技能目录：

- Windows：`%USERPROFILE%\.codex\skills\`
- macOS / Linux：`~/.codex/skills/`
- 设置了`CODEX_HOME`时，使用`$CODEX_HOME/skills/`。

目录结构应为`skills/<技能名>/SKILL.md`。保留该技能文件夹里的`assets`、`references`、`scripts`和`agents`等配套文件，不要只复制`SKILL.md`。避免覆盖已经修改过的同名技能。

安装后在后续消息中使用`$技能名`，例如：

```text
使用 $work-reports，根据当前项目工作记录写上周周报。
```

```text
使用 $wangxin-presentation，根据提供的材料制作网信中心风格HTML汇报。
```

## 本机技能共享目录

本机由 CC Switch 统一管理技能的启用状态与初始分发，同步方式为**只用复制**（各应用目录保存实体副本，兼容 Antigravity 等禁止读取工作区与配置目录外软链接的工具）。

技能按归属分两类存放：

- **自研且可公开共享的技能**：放在本仓库根目录，通过 Git 维护并上传 GitHub，再由 `C:\Users\jiaqi\.cc-switch\skills\<技能名>` 的同名目录符号链接指向本仓库实际文件。
- **第三方（非本人编写）或仅本机私用的技能**：直接安装到 `C:\Users\jiaqi\.cc-switch\skills\<技能名>`，不纳入本仓库；安装后在 CC Switch 中启用并同步到所需应用入口。

日常修改自研技能一律在本仓库进行，不直接编辑各应用目录下的副本；改完后运行 `scripts/Sync-SkillCopies.ps1` 将最新内容镜像同步到各应用已启用的实体副本目录（不再依赖 CC Switch 界面手动点击同步）。

| 入口 | 技能目录 |
| --- | --- |
| CC Switch | `C:\Users\jiaqi\.cc-switch\skills\` |
| Codex | `C:\Users\jiaqi\.codex\skills\` |
| Claude Code | `C:\Users\jiaqi\.claude\skills\` |
| DSH | `C:\Users\jiaqi\.dsh\skills\` |
| OpenCode | `C:\Users\jiaqi\.config\opencode\skills\` |
| Gemini 配置目录 | `C:\Users\jiaqi\.gemini\config\skills\` |
| WorkBuddy | `C:\Users\jiaqi\.workbuddy\skills\` |

2026-11-22 统一前按文件修改时间采用最新内容，旧副本保存在 `C:\Users\jiaqi\.cc-switch\skill-backups\myskills-before-links-20261122-002109\`。本机已开启 Windows 开发者模式，后续为兼容 Antigravity 的路径边界保护，CC Switch 应用分发方式已调整为“只用复制”，中央链接（`~/.cc-switch/skills` → 本仓库）保持软链接不变。Antigravity 对 ai-native-project 的日志规则修改已合回仓库，本次恢复前的文件保存在 `C:\Users\jiaqi\.cc-switch\skill-backups\repair-shared-links-20261122-142547\`。

### 同步技能副本到各应用

在本仓库修改自研技能后，运行以下命令将最新内容同步到各应用已启用的实体副本目录（只更新目标目录中已存在的实体技能，不影响未启用技能、本地独有技能及软链接）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-SkillCopies.ps1
```

只同步指定技能可传 `-Skill <技能名>`；只检查差异不写入可加 `-Check`；同时同步 `~/.cc-switch/skills` 中的第三方技能可加 `-All`。后续接入新 Agent 时，在 `scripts/Sync-SkillCopies.ps1` 的 `$TargetRoots` 中追加其技能目录即可。

已统一 16 个启用技能的 76 个应用入口，沿用 CC Switch 中各应用的启用状态。maintain-my-servers 在 Codex 中的两处较新修改已合入 CC Switch。原应用副本与受影响的旧主副本保存在 `~/.cc-switch/skill-backups/centralize-app-links-20261122-145230/`，清单见其中的 `manifest.json`。后续技能通过 CC Switch 启用或重新同步以建立应用链接，本仓库新增技能还需建立 CC Switch 到仓库的链接。在线仓库的远程更新可能覆盖本地修改，更新前保存备份或将定制维护到自己的 fork。

### 检查与修复中央链接

CC Switch 启用 Windows RedirectionGuard 后，开发者模式下由非管理员创建的符号链接可能仍能在资源管理器中打开，却会被 CC Switch 拒绝读取。此时，应用启用操作可能报“Skill 不存在于 SSOT”。在本仓库根目录用以下命令检查，脚本会用独立进程开启 RedirectionGuard，并通过各中央链接打开对应的 `SKILL.md`。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-CcSwitchSkillLinks.ps1
```

新装或新增仓库技能时，先确保 CC Switch 的技能目录 `~/.cc-switch/skills` 已存在，再以当前 Windows 用户的管理员 PowerShell 在仓库根目录运行以下命令。修复后回到 CC Switch 启用所需技能。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-CcSwitchSkillLinks.ps1 -Repair
```

仓库移动或改名后，从新仓库根目录运行同一命令，并加上 `-PreviousRepositoryPath 'D:\旧仓库绝对路径'`。脚本只创建缺失的中央链接、替换指向当前仓库但无法读取的链接，或迁移指向指定旧仓库的同名目录符号链接。遇到普通文件、普通目录或其他目标会停止，正常链接可重复检查。应用入口和启用状态仍由 CC Switch 管理。

## 网信中心汇报说明

默认采用电脑端16∶9分页HTML，图片和播放器内嵌，支持目录跳转、翻页、图片放大、全屏及打印PDF。MiSans通过小米官方服务在线加载，失败时回退微软雅黑等系统字体；断网仍可演示，字形可能不同。技能提供演示外框、页标题和常规正文字体，正文的构图、组件与图示由当前任务设计。

字体使用说明、原始视觉素材出处及制作接口见该技能的`references/`。本仓库未包含原业务汇报的输入数据或试用HTML。

## 个人全局工作约定

[AGENTS.md](global-config/AGENTS.md) 是共用规则的参考稿。各工具分别维护自己的完整规则文件，共用规则调整后，手动更新受影响的专用文件。任务理解与协作、实现复杂度与错误处理、测试范围与验证、交付条件以及子代理路由仅用于 Codex。下表中五个工具的全局规则入口都通过文件符号链接指向各自的仓库文件。

| 仓库中的版本 | 默认目标 | 内容 |
| --- | --- | --- |
| [AGENTS.codex.md](global-config/AGENTS.codex.md) | `~/.codex/AGENTS.md` | 共用规则、Codex 专用规则和子代理路由 |
| [CLAUDE.md](global-config/CLAUDE.md) | `~/.claude/CLAUDE.md` | 共用规则和项目 `AGENTS.md` 读写偏好 |
| [AGENTS.dsh.md](global-config/AGENTS.dsh.md) | `~/.dsh/AGENTS.md` | 共用规则 |
| [AGENTS.antigravity.md](global-config/AGENTS.antigravity.md) | `~/.gemini/config/AGENTS.md` | 思维框架、客观立场与反迎合、语言与表达、每次回复称呼、提交标识、模式协作与升级提醒 |
| [MEMORY.workbuddy.md](global-config/MEMORY.workbuddy.md) | `~/.workbuddy/user-<用户ID>-personal/MEMORY.md` | 共用规则和 WorkBuddy 提交标识 |

各工具创建提交时，在提交说明首行使用 `codex-`、`claude-`、`dsh-`、`antigravity-` 或 `workbuddy-` 标识。项目有明确的提交格式要求时，保留该格式并在首行中注明工具名称。

五个工具的现行规则已登记为 CC Switch 中启用的提示词。日常在本仓库修改专用文件，各工具通过链接读取同一份内容。重新打开或刷新 CC Switch 提示词页时，启用的预置会读入最新内容。在 CC Switch 中切换或停用预置会写入对应目标文件。

Antigravity App 支持 `~/.gemini/AGENTS.md` 和 `~/.gemini/config/AGENTS.md` 等全局位置，本机采用后者与 CC Switch 对齐，仅保留该处链接。WorkBuddy 的 `MEMORY.md` 保存用户级记忆，本机也用它加载通用全局规则。当前账号的完整路径可在 CC Switch 的 WorkBuddy 提示词页查看。重建这个链接时使用管理员权限，以便启用了 Windows RedirectionGuard 的 CC Switch 能够读取。切换 WorkBuddy 账号后，按新账号目录设置链接。

Windows 默认路径中的 `~` 为 `C:\Users\jiaqi`。如果设置了 `CODEX_HOME`、`CLAUDE_CONFIG_DIR` 或 `DSH_HOME`，需在对应目录创建链接。创建文件符号链接需要相应 Windows 权限。移动仓库后需重建链接，保存规则文件时应保留链接关系。Claude Code 的项目规则加载选项由其用户设置管理。
