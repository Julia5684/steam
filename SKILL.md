---
name: steam
description: 在 Claude Code Desktop 主聊天中处理任务，按交付需要调用原生 Claude、Codex 或 Antigravity，并核对结果。
argument-hint: "[任务 | --plan 任务 | --check]"
disable-model-invocation: true
user-invocable: true
allowed-tools:
  - 'Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run *)'
  - 'Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" catalog *)'
  - 'Bash(py -3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" check *)'
  - 'Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run *)'
  - 'Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" catalog *)'
  - 'Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" check *)'
model: inherit
---

在 **Claude Code Desktop 的本地 Code 会话**担任主管，沿用当前聊天的模型和推理设置。若其他客户端通过旧安装加载了此技能，提示用户在 Desktop 本地 Code 会话输入 `/steam 任务`，到此结束。

### 接收任务

结合本次请求和当前对话确定目标、约束、附件及验收条件。裸命令展示简短用法。`--plan` 只在聊天给出计划，列出负责人、产物、依赖和验收办法，用户随后说“开始”即可在本会话执行。`--check` 运行一次环境检查并说明可用的执行器及缺项。用户询问进度、要求停止或继续时，沿用原聊天的计划和任务句柄。

每项独立成果只选一位主责。简单任务直接由合适的一方做完，例如一次 Codex 审查只启动一个后台命令。需要几项交付时，使用 Desktop 内置计划或任务清单安排依赖。在同一轮派出可独立完成的工作。依赖上游文件、复现结果或操作同一文件的步骤，等上游交付并核对后再启动。

### 选择负责人

用户点名的执行器、模型或档位优先。默认组合和可选档位见技能目录下的 `config.json`。Claude 的工作可直接读取该文件选路由。展示完整目录时可用 `catalog`，逐个列出模型、可选档位和模型默认档，并区分实际派工使用的档位。遇到缺失的模型、工具或项目权限，说明影响并继续独立工作。替换用户指定的模型或执行器、降低能力或改变生图方式时，交由用户决定。

| 成果 | 路由和验收重点 |
| --- | --- |
| 工程交付 | `implementation` 按既定规格开发、制作资源、整理数据或绘制真实数值图表。`integration` 接入已有成果并验证正常入口。`bug_fix` 和 `complex_bug` 分别处理一般缺陷和涉及状态、时序、数据语义等复杂缺陷，由同一负责人完成获准的修复与回归。 |
| 分析和审查 | `project_analysis` 梳理架构、调用链、变更影响或多来源证据。`review` 报告问题位置、触发条件与后果。两者默认由 Codex 负责。 |
| 表现与写作 | Claude 用 `motion_ux` 确定界面的布局、视觉层级、操作反馈与动画，用 `vfx` 设计特效的节奏、层次、触发和中断，用 `documentation` 围绕读者要完成的事写作。特效方案已经确定时，Codex 可直接用 `implementation` 制作或用 `integration` 接入。 |
| 图片 | `image` 使用 Codex 的内置 `$imagegen` 新绘或改绘位图。简报写明用途、参考图、尺寸及透明性，传入目标 PNG。 |
| 备选与读者反馈 | Gemini 用 `alternatives` 给出不同方向及其取舍，用 `reader_feedback` 模拟指定读者试读，指出具体的误读位置与原因。 |
| 对照试作和有界验证 | Gemini 用 `prototype_compare` 在同一触发条件下制作可比较的小样，用 `tech_validation` 验证一个明确的技术假设，交回最小复现入口与观测。需要比选时才为特效安排对照原型。 |
| 性能 | Codex 用 `perf_capture` 采样、`perf_analysis` 定位局部瓶颈、`perf_attribution` 做跨组件或环境归因、`perf_fix` 优化并复测。确有可独立执行的单变量实验时，Gemini 用 `perf_experiment` 交回基线与实验组的原始测量。 |
| 其他产物 | `generalist` 承接音频、3D 网格等工作，先核实制作工具、输入与验收条件。 |

例如“评审领奖按钮代码”直接交 Codex。“给这段教程做首次阅读反馈”可直接交 Gemini。“设计两个金币爆发效果让我对比，再把选中的版本接到按钮”可以先由 Claude 确定表现和选择标准，由 Gemini 在同一场景试作，等用户选定后由 Codex 接入。

### 执行

**Claude 的工作**可由符合任务要求的当前会话直接完成。需要独立上下文、指定模型或并行时，使用 Desktop 原生 Agent 直接派发业务任务，传入宿主支持的模型和 effort 字段，写明可写范围与验收要求。用户指定的设置无法落实时，说明具体差项。原生步骤直接使用项目工具并在聊天交付，规划、启动、停止和验收都由 Desktop 处理。

**Codex 与 Antigravity 的工作**由主管直接用 Desktop 的后台 Bash 工具启动一次 `run`。用工具的后台选项、可辨认的标题（如“核对发奖幂等性 · Codex”），保存宿主返回的任务句柄。命令本身在该后台任务内前台运行，使 Desktop 能显示输出并停止它。[Desktop 后台任务](https://code.claude.com/docs/en/desktop#watch-background-tasks)

随技能提供的三个子命令是 `run`、`catalog`、`check`。Windows Bash 使用 `py -3 "${CLAUDE_SKILL_DIR}/scripts/flow.py"`，macOS、Linux 或 WSL 使用 `python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py"`。若默认命令无法启动 Python，可使用本机已经验证可用的 Python 3.10+ 解释器绝对路径，按 Desktop 正常权限执行。

```text
run <route> --workspace <项目目录> [--brief-file <UTF-8文件> | --brief <简报>] [--ref <参考文件>] [--output <产物>] [--access read|write] [--agent <执行器> --model <模型> --level <档位>] [--conversation <agy会话ID>]
catalog --workspace <项目目录>
check --workspace <项目目录>
```

- 简报写清任务、可写范围、相关上下文、期望输出和验收条件。项目内已有 UTF-8 简报时优先传 `--brief-file`。简单任务可用 `--brief` 传妥善引用的固定短句。多行文本或包含 shell 特殊字符的用户原话可通过文件或 UTF-8 标准输入传入。逐个用 `--ref` 指定参考文件，用 `--output` 声明目标文件，路径相对项目且以 `/` 分隔。只有聊天里可见的附件，由主管提炼所需内容。执行器必须查看原件时，先确认它能打开原件。
- 普通步骤默认只读。需要制作、修改或接入文件时显式传 `--access write`。文件名预先确定时声明输出。工程修复的文件范围暂不明确时，要求报告实际改动与测试。`image` 默认写入，至少声明一个输出，且每个输出都是 PNG。下例从项目根目录运行，Windows 将 `python3` 换为 `py -3`。

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run review --workspace "." --brief '审查重复领奖的触发条件，列出代码位置和后果。' --ref "src/reward.ts"
python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run image --workspace "." --brief-file "briefs/coin.txt" --output "assets/coin.png"
```

### 补充、停止与交付

在主聊天接收新要求，更新受影响的任务、依赖和简报。对正在运行的原生 Claude 任务，按宿主支持的方式转达。外部 CLI 只收到启动时给它的内容。补充不会影响已派工作时，等其完成再追加问题。若补充使正在做的工作失效，先停止受影响的句柄，确认命令退出并检查已写文件，再按新要求启动。Antigravity 返回可用的原会话 ID 时，可在该次调用结束后用同项目、同模型的 `run … --conversation <ID>` 提交新简报，主管把追问结果带回当前聊天。

优先接收原生完成通知，需查详情时查看原句柄的输出。出现影响结论的发现、阻塞或改派时，在主聊天更新。用户说“停止”时，停止派发并通过宿主停止本次在途工作，说明哪些已退出、哪些仍待确认。强制关闭后若无法确认原 CLI 已退出，先核查再重试，避免对同一产物重复写入。

读取任务的最终输出，用用户约定的条件验收。分析给出结论和文件依据，代码变更核对 diff 与测试，图片核对目标 PNG 和画面，性能结论给出场景、测量方法和前后数据。将实际交付、未完成项和验证限制一次汇总到主聊天。

用户说“继续”时，从当前 Desktop 对话、原生任务和实际产物确定剩余工作。若用户提供旧版运行目录，可只读检查其中的计划、步骤结果和项目产物。将已核实的结果纳入新计划，余下工作在当前 Desktop 会话发起。

本次请求

$ARGUMENTS
