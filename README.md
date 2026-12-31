# Jiaqi Skills

本仓库维护个人自研技能和各客户端的全局规则。技能可按使用场景独立安装。

| Skill | 用途 |
|---|---|
| [ai-native-project](ai-native-project/SKILL.md) | 初始化或维护AI项目目录、工作约定与状态记录 |
| [browser-research](browser-research/SKILL.md) | 默认用于淘宝、天猫、京东、小红书的一般信息查询，点名时也适用于其他网站。只读、串行浏览，遇到验证或访问限制时暂停，引用小红书笔记时保留完整链接 |
| [finalize-project](finalize-project/SKILL.md) | 整理验证成果、归档，并处理范围内的Git提交 |
| [handoff-session](handoff-session/SKILL.md) | 保存工作进度，准备新会话交接 |
| [human-presentation](human-presentation/SKILL.md) | 优化汇报页面的文案、信息层级与图文关系 |
| [inline-visual-explain](inline-visual-explain/SKILL.md) | 主动用内联图示和轻量交互解释结构、流程、趋势和方案取舍，复用当前宿主的展示能力 |
| [model-check](model-check/SKILL.md) | 在 Windows 上用最新版 Dubias 检测 Codex 模型指纹，支持单轮和多轮采样 |
| [siyuan](siyuan/SKILL.md) | 通过思源 MCP 查找和编辑笔记，按日期维护资产负债快照 |
| [wangxin-presentation](wangxin-presentation/SKILL.md) | 网信中心固定外壳，输出离线演示台、可编辑和全图 PPTX、Word 逐页讲稿 |
| [work-reports](work-reports/SKILL.md) | 根据项目记录写周报，或根据周报文字汇总月报 |
| [xhs-preflight](xhs-preflight/SKILL.md) | 只检查小红书图文和视频的合规与限流风险，按需对照账号历史数据排查低曝光 |
| [xhs-research](xhs-research/SKILL.md) | 默认对照 60 篇可计分的同题笔记，分析内容、周几与时段，建议创作切口、初稿修改和试发窗口。报告与样本合在一份离线 HTML 中 |
| [xhs-topic-judge](xhs-topic-judge/SKILL.md) | 判断小红书选题是否值得发，根据现有素材建议打磨、换角度或合并 |

## 安装与调用

手动安装 Codex 技能时，按系统和配置选择目标目录，复制整个技能文件夹。

- Windows：`%USERPROFILE%\.codex\skills\`
- macOS / Linux：`~/.codex/skills/`
- 设置了`CODEX_HOME`时，使用`$CODEX_HOME/skills/`。

目录结构应为`skills/<技能名>/SKILL.md`。保留该技能文件夹里的`assets`、`references`、`scripts`和`agents`等配套文件，不要只复制`SKILL.md`。避免覆盖已经修改过的同名技能。

安装后，在消息中用 `$技能名` 调用。

```text
使用 $work-reports，根据当前项目工作记录写上周周报。
```

```text
使用 $wangxin-presentation，根据提供的材料制作网信中心汇报和配套讲稿。
```

## 本机技能共享目录

本机由 CC Switch 管理技能的启用状态与初始分发，同步方式为**只用复制**。各应用目录保存实体副本，兼容 Antigravity 等限制跨目录链接的工具。

自研技能只在本仓库根目录下修改。`~/.cc-switch/skills/<技能名>` 通过同名目录符号链接指向源码。第三方或仅本机维护的技能直接安装到 CC Switch 中央目录。新增自研技能先[建立中央链接](#检查与修复中央链接)，再在 CC Switch 中启用并分发初始副本。

| 入口 | 技能目录 |
| --- | --- |
| CC Switch | `C:\Users\jiaqi\.cc-switch\skills\` |
| Codex | `C:\Users\jiaqi\.codex\skills\` |
| Claude Code | `C:\Users\jiaqi\.claude\skills\` |
| DSH | `C:\Users\jiaqi\.dsh\skills\` |
| OpenCode | `C:\Users\jiaqi\.config\opencode\skills\` |
| Gemini 配置目录 | `C:\Users\jiaqi\.gemini\config\skills\` |
| WorkBuddy | `C:\Users\jiaqi\.workbuddy\skills\` |

### 同步技能副本到各应用

在仓库根目录运行[同步脚本](scripts/Sync-SkillCopies.ps1)。只改了个别技能时，按技能分别同步和复查，避免分发其他进行中的改动。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-SkillCopies.ps1 -Skill xhs-preflight
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Sync-SkillCopies.ps1 -Skill xhs-preflight -Check
```

省略 `-Skill` 时默认处理全部自研技能，加 `-All` 按 CC Switch 中央目录处理，包含第三方技能。`-Check` 只读比较相对路径、目录和文件 SHA-256，发现差异时退出码为 1。同步后自动复验内容。接入新应用时，在脚本的 `$TargetRoots` 中追加技能目录。

脚本以已存在且含普通文件 `SKILL.md` 的同名实体目录识别副本，不读写 CC Switch 开关，不补建缺失目录，跳过技能目录链接。目标根路径经过链接、技能内部含链接或缺少标记时会停止。**镜像会覆盖副本内的本地修改并移除多余文件**，排除 `.git` 和 `__pycache__`。需要保留的定制先合入源码。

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

## 对话图示

全局偏好决定何时画图。简单关系可直接用文字、层级、表格或箭头表达。图示能明显帮助理解时，即使问题很短也主动展示。[内联图示技能](inline-visual-explain/SKILL.md)只用于直接嵌在会话回复中的图示。独立网页、报告和看板按实际阅读环境设计。可从[组件速查](inline-visual-explain/references/components.md)生成离线示例，也可直接打开[依赖方向示例](inline-visual-explain/assets/dependencies.html)。

- Codex Desktop 优先官方 Visualize。L4 Code 与 Codex Desktop 共用 `~/.codex` 时，保持 CC Switch 的 Codex 分发开启，由全局规则按宿主选择图示工具。在共享的 `config.toml` 中停用内联图示技能会同时影响两个客户端。使用独立配置时，按各自的 `CODEX_HOME` 核对技能和规则入口。
- T3 Code 按当前工具选择 `html_preview` 和 `html_render`，见[官方说明](https://t3.codes/docs/html-renders)。Antigravity 应用遵循内置 generative_ui。T3 的 Antigravity 提供商复用技能目录，但本机版本只从 Gemini 根目录同步全局规则，当前独立配置的根目录另链接一份包含七条思维原则和 T3 图示偏好的规则。更换提供商配置目录时核对链接。
- 仅供个人使用。本项目复用 [OpenAI Visualize 1.1.0](inline-visual-explain/references/visualize.md) 的图表与交互模块、样式和代码检查器，节选其组件文档，并借鉴图表示例和技术插图的设计。
- 从私有仓库检出后即可离线使用。需要重建资源时，在装有对应版本插件的环境用 PowerShell 7 运行 [Import-Visualize.ps1](scripts/Import-Visualize.ps1)。脚本读取已安装插件，下载并校验缺少的固定版本模块，然后同步技能。

## 网信中心汇报说明

[wangxin-presentation](wangxin-presentation/SKILL.md) v1.0.4 派生自 linping-uni-ppt v2.9.4，独立维护。新建或整稿翻新时，先选择「Max 高质量制作（推荐）」或「按当前档位制作」。同稿续作沿用选择。新稿运行 `cli.py`，使用随包的网信中心外壳和思源字体，正文自由设计。保留逐页稿确认、讲稿、过渡语、离线双屏演示和四件套导出。制作接口见[页面编码](wangxin-presentation/references/04_canvas_coding.md)。

旧项目继续调用 [scripts/render_deck.py](wangxin-presentation/scripts/render_deck.py) 重建单文件 HTML。[旧版接口](wangxin-presentation/references/legacy/authoring.md)和[本地试运行说明](wangxin-presentation/references/legacy/example.md)保留在 `references/legacy/`。旧版模板仍从 `assets/` 原路径读取，现行版固定外壳使用 `assets/shell/`。

## 个人全局工作约定

[共用规则参考稿](global-config/AGENTS.reference.md) 仅供维护时查阅，避免以项目指令加载。各工具通过文件符号链接读取各自的专用文件。修改共用偏好时，分别更新受影响的版本，保留各客户端的展示方式和专用约定。链接修复脚本只维护入口，技能同步脚本只分发技能副本，两者都不会根据模型改写规则。Codex 的工程、验证、交付和子代理协作约定只在 Codex 版本维护。

| 仓库中的版本 | 默认目标 | 内容 |
| --- | --- | --- |
| [AGENTS.codex.md](global-config/AGENTS.codex.md) | `~/.codex/AGENTS.md` | 共用规则、Codex 专用规则和子代理路由 |
| [AGENTS.codex.md](global-config/AGENTS.codex.md) | `~/AppData/Local/L4 Code/CodexHome/AGENTS.md` | 仅 L4 Code 使用该独立配置目录时检查 |
| [CLAUDE.md](global-config/CLAUDE.md) | `~/.claude/CLAUDE.md` | 共用规则和项目 `AGENTS.md` 读写偏好 |
| [AGENTS.dsh.md](global-config/AGENTS.dsh.md) | `~/.dsh/AGENTS.md` | 共用规则 |
| [AGENTS.antigravity.md](global-config/AGENTS.antigravity.md) | `~/.gemini/config/AGENTS.md` | 思维框架、客观立场与反迎合、语言与表达、提交标识、模式协作与升级提醒 |
| [MEMORY.workbuddy.md](global-config/MEMORY.workbuddy.md) | `~/.workbuddy/user-<用户ID>-personal/MEMORY.md` | 共用规则和 WorkBuddy 提交标识 |
| [AGENTS.opencode.md](global-config/AGENTS.opencode.md) | `~/.config/opencode/AGENTS.md` | 语言和项目规则偏好、思维框架、对话图示 |
| [AGENTS.t3-antigravity.md](global-config/AGENTS.t3-antigravity.md) | `~/AppData/Local/L4 Code/Data/userdata/providers/antigravity/<配置ID>/AGENTS.md` | 思维框架和 T3 专用图示偏好 |

在仓库根目录用 PowerShell 7 运行[全局链接脚本](scripts/Repair-GlobalRuleLinks.ps1)。默认只读检查上述入口的目标和 RedirectionGuard 下的可读性。修复时使用当前用户的管理员 PowerShell 7。

```powershell
./scripts/Repair-GlobalRuleLinks.ps1 -Check
./scripts/Repair-GlobalRuleLinks.ps1 -Repair -WhatIf
./scripts/Repair-GlobalRuleLinks.ps1 -Repair
```

脚本只重建指向本仓库且受保护读取失败的文件链接。迁移时另加 `-PreviousRepositoryPath 'D:\旧仓库绝对路径'`，仅匹配旧仓库 `global-config` 下对应的同名文件。遇到普通文件、未知目标或已安装目录中缺失的入口会停止，不自动覆盖或创建。WorkBuddy 或 T3 Antigravity 有多个配置时，分别用 `-WorkBuddyProfile 'user-<用户ID>-personal'`、`-AntigravityProfile '<配置ID>'` 指定目录名。

各工具创建提交时，在提交说明首行使用 `codex-`、`claude-`、`dsh-`、`antigravity-` 或 `workbuddy-` 标识。项目有明确的提交格式要求时，保留该格式并在首行中注明工具名称。

Codex、Claude、DSH、Antigravity 和 WorkBuddy 的规则已登记为 CC Switch 中启用的提示词。日常在本仓库修改专用文件，各工具通过链接读取同一份内容。重新打开或刷新 CC Switch 提示词页时，启用的预置会读入最新内容。在 CC Switch 中切换或停用预置会写入对应目标文件。

Antigravity App 支持 `~/.gemini/AGENTS.md` 和 `~/.gemini/config/AGENTS.md` 等全局位置，本机采用后者与 CC Switch 对齐，仅保留该处链接。WorkBuddy 的 `MEMORY.md` 保存用户级记忆，本机也用它加载通用全局规则。当前账号的完整路径可在 CC Switch 的 WorkBuddy 提示词页查看。重建这个链接时使用管理员权限，以便启用了 Windows RedirectionGuard 的 CC Switch 能够读取。切换 WorkBuddy 账号后，按新账号目录设置链接。

Windows 默认路径中的 `~` 为 `C:\Users\jiaqi`。如果设置了 `CODEX_HOME`、`CLAUDE_CONFIG_DIR` 或 `DSH_HOME`，需在对应目录创建链接。创建文件符号链接需要相应 Windows 权限。移动仓库后需重建链接，保存规则文件时应保留链接关系。Claude Code 的项目规则加载选项由其用户设置管理。
