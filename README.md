# /steam 多 Agent 协作

在 Claude Code Desktop 输入 `/steam 任务` 即可。Claude 在主聊天分工，把每个外部步骤交给一个内置子 Agent，由它运行本机已登录的 Codex 或 Antigravity CLI。你可以点开每个子 Agent 看它在做什么。主管等所有必需步骤交回结果后，在主聊天里统一答复。

Steam 默认只接受手动调用。Claude Code 使用 `/steam`，Codex 使用 `$steam`。Codex 可以检查环境、预览计划、查询结果，以及执行仅含 Codex 和 Antigravity 步骤的任务。包含 Claude 步骤的计划可以在 Claude Code 中执行或继续。

## 技能与运行环境

准备 Python 3.10 或更新版，以及准备使用的官方 CLI。面向特定读者的写作、体验评审和 UI 动画默认在 Claude Code 会话中执行。需要脚本派发的固定型号 Claude 任务还需本机已登录的 Claude Code CLI（`claude`）。Codex 通过 `codex login` 选择 ChatGPT 账号，Antigravity 使用有相应权益的 Google 个人账号登录 `agy`。首次登录和项目授权在对应客户端完成。各 CLI 可通过当前会话的 PATH 或配置中的可执行文件绝对路径定位。Python 只用标准库。

解压后把整个 `steam` 文件夹放在以下位置。确认 `SKILL.md`、`config.json`、`scripts` 和 `agents` 是同级，避免多套一层 `steam`。Claude Code 从 `SKILL.md` 的文件头读取手动调用设置，Codex 从 `agents/openai.yaml` 读取。

| 环境 | 安装后的技能目录 |
| --- | --- |
| Windows 原生本地会话 | `%USERPROFILE%\.claude\skills\steam\` |
| macOS / Linux 本地会话 | `~/.claude/skills/steam/` |
| Windows 上的 WSL 会话 | 对应 Linux 发行版中的 `~/.claude/skills/steam/`，Python 和 CLI 也从该环境启动 |
| Codex | Windows 的 `%USERPROFILE%\.agents\skills\steam\`，macOS / Linux / WSL 的 `~/.agents/skills/steam/` |

个人技能目录可以直接链接到这份仓库，各项目共用同一个 `/steam`。新技能首次未出现在菜单中时，可新开本地 Code 会话。

## 使用

```text
/steam --check
/steam --plan 帮我做结算金币特效，并接入领奖按钮
/steam 分析并修复这个 Bug：连续点击领取两次会发两份奖励。复现日志在 logs/reward.txt
/steam 帮我给结算界面设计动画和体验，包含入场、可点击时刻和快速跳过
/steam 为结算界面生成一枚透明金币，输出到 assets/reward/coin.png
/steam review 当前 diff，重点看重复发奖风险，按严重度列出问题和验证建议
/steam 分析从领取按钮到发奖服务的调用链，标出关键文件和函数
/steam 根据接口说明给第一次接入的开发者写一份领奖指南，让他们能独立跑通第一个示例
/steam 按既定格式统一 docs/rewards.md 中的标题和参数表，保留正文
```

| 输入 | 结果 |
| --- | --- |
| `/steam --check` | 检查本地 CLI、可确认的登录状态及配置的模型和推理等级。目录缺少组合时返回 `attention`，在 `missing_models` 中列出差项。无法读取目录时也会提示。Claude 主管会运行一次。真实任务的权限和订阅剩余额度仍由各产品判定。 |
| `/steam --plan 任务` | 主管拆解，脚本校验步骤、依赖、额度和模型配置，在项目的 `.workbench/<task_id>/` 保存已校验的计划并展示将要派给谁。无需运行外部模型；稍后可用返回的 `/steam --resume` 命令直接执行同一计划。 |
| `/steam 任务` | 按路由分工。单步直接显示任务名和执行器，多步先列分工与依赖。展开任务可以看执行过程，结束后在当前聊天收到结论。 |
| `/steam --result 运行目录` | 查看各步骤的执行器、状态、最近的执行活动、已记录的起止时间及完成回执摘要。 |
| `/steam --resume 运行目录` | 执行已预览的计划，或从检查点继续。同一聊天可以直接说“继续刚才的任务”。已派给 Claude 的原生步骤等待原会话提交回执。外部步骤失去启动器后可找回已保存的结果，缺少回执的步骤会记录为中断。 |

也可以直接在项目目录的终端做环境检查，全程由本机脚本执行，不启动 Claude 主管。Windows PowerShell 示例：

```powershell
py -3 "$env:USERPROFILE\.claude\skills\steam\scripts\flow.py" check --workspace .
```

macOS、Linux 或 WSL 示例：

```bash
python3 ~/.claude/skills/steam/scripts/flow.py check --workspace .
```

### 在 Desktop 看子任务怎么执行

例如输入 `/steam 分析当前项目`，右栏可以出现「分析项目结构 · Codex」。这是普通的 Claude 子 Agent，标题标明实际执行工作的 CLI。在 **Background tasks** 点开条目，可以看到子 Agent 的简报、Bash 调用和工具输出。CLI 通过命令报告公开进展，显示时机会随 Desktop 的工具视图而异。[Claude Desktop 任务面板](https://code.claude.com/docs/en/desktop#watch-background-tasks)

一个只读分析任务通常只有一次分工说明和一份结论。工具活动可在任务卡内展开，主聊天报告影响任务的发现、阻塞或需要你决定的事项。启动器交回步骤状态和回执位置，主管按你的要求验收一次。需要查看记录时可以直接问运行目录。

Claude 主管和调用 CLI 的原生子 Agent 都会使用 Claude 额度。子 Agent 只启动指定步骤、等待并交回简短结果。业务推理使用该步骤选定的 Codex 或 Antigravity 模型，计入对应账号。

可以沿用聊天里的约束、截图和文档。主管把相关要求写入步骤简报，项目内附件通过路径传给执行器。若只有主聊天能看到附件，主管会传递其中与任务相关的内容。工作依赖原件时会核实执行器能否打开它。中途补充会用于后续工作。需要改变正在执行的外部步骤时，主管先停止受影响的工作，再按新要求接续。

你可以在主聊天说“停止”，也可以在 **Background tasks** 停止具体条目。主管确认外部命令退出后再报告停止。若宿主被强制关闭，步骤锁只能反映启动器是否在运行。重新打开后会保留中断记录，重试前还需确认原 CLI 已退出。

### 一项交付怎样选人

主管优先遵循你点名的执行器和模型，再按每项成果的主要验收条件选一名负责人。简单任务保留一个步骤和一份回执。多项成果可独立验收时，先约定接口和文件负责人，再并行制作。需要读取上游产物或先后修改同一文件时，后一步等前一步完成再开始。

| 你要验收的结果 | 默认路由和执行者 |
| --- | --- |
| 落实已定方案、接入业务、修复一般 Bug，或把已定位的优化做完并复测 | Codex Sol 分别走 `implementation`、`integration`、`bug_fix`、`perf_fix`。按既定格式排版文稿、整理数据、依据真实数值制图也用 `implementation`。 |
| 查清状态、时序或兼容性错误，判断架构或变更影响，独立审查正确性风险 | Codex Astra 使用 `complex_bug`、`project_analysis` 或 `review`。需要判断多个来源的证据或指标口径时，`project_analysis` 主责结论。 |
| 新绘或改绘一张可使用的位图 | `image` 由配置指定的 Codex 模型调用内置 `$imagegen`，交付约定路径的 PNG。 |
| 评审操作反馈、设计或调校 UI 动画，或让目标读者看懂并完成操作 | Claude Opus 使用 `motion_ux` 做体验评审、动画或交互原型，使用 `documentation` 为目标受众组织信息和撰写文稿。 |
| 制作可触发的粒子特效，或验证指定技术、组件或接口能否跑通 | Antigravity Neon 使用 `vfx` 制作效果，使用 `tech_validation` 交付最小可运行验证及观察结果。方案确定后需要正式接入时可交 Sol。 |
| 采集约定指标，诊断局部性能，或解释跨组件、跨环境的瓶颈 | 采样方法和指标已定，用 Sol 的 `perf_capture`。需要建立基线或做单因素对照，用 Neon 的 `perf_analysis`。已有可比基线和跨组件关联或环境差异证据，仍需多轮对照时，可直接用 Carbon 的 `perf_attribution`。 |
| 六个专项均未覆盖的独立成果，例如原创音效或 3D 网格 | `generalist` 由 Codex Sol 承接，先核对工具、输入和权限，再按约定的文件和使用入口验收。 |

例如做结算表演，按钮何时可点、到账动画怎样跳过由 `motion_ux` 负责，金币粒子由 `vfx` 负责，需要新绘币面时才派 `image`。主管先约定触发事件、完成回调和资源路径，再由 `integration` 将需要接入的部分连到领奖流程。若追查到重复发奖涉及状态竞态，`complex_bug` 可以在授权范围内完成修复和回归验证。

专项执行器暂时不可用时，主管会说明受影响的交付。纯工程或文字步骤可以由能力相当的 Codex 接续。若需要替换你点名的执行器或模型、改变专属生图流程或降低执行能力，由你决定是否改派。

## 可选的路由与模型配置

默认分工可以直接使用。要定制路由、模型或步数上限时，编辑技能目录中的 **`config.json`**，所有项目共用这份配置。

| 配置项 | 管什么 |
| --- | --- |
| `agents.<名称>.enabled` | 该执行器是否参与派工。例如暂时停用 Antigravity 可改成 `false`。指向该执行器的任务需改派或重新启用。 |
| `agents.<名称>.models.<模型 ID>` | `levels` 列出该模型的全部可选档位，`default` 标注模型在对应 CLI 中的默认档。旧版数组仍可读取，省略的默认档显示为未知。 |
| `agents.<名称>.executable` | 本机 CLI 的命令名或原生可执行文件的绝对路径。Claude 的固定版本专项任务使用此项，主管由 Desktop 会话启动。 |
| `routes.<任务类型>` | 每类交付物的默认执行器、模型和等级。主管可为单项工作一起指定目录内的 `agent`、`model`、`level`，并解释原因。 |
| `limits.max_calls` / `max_steps` | 每项任务允许的派工步数。预检一次性检查整张计划。每个步骤内部可有多轮工具操作。这两项限制步数，订阅消耗取决于各产品的计量方式。 |
| `supervisor` | `agent` 指向 Claude。`model` 和 `level` 默认均为 `inherit`，随 Desktop 当前会话，也可分别固定其中一项。固定模型取自 Claude 执行器的模型清单，固定等级须受实际模型支持。 |

### 模型档位与默认值

以下是随仓库配置保存的本机 CLI 目录快照。`default` 指模型未指定档位时的默认选择。Steam 执行步骤时采用路由的 `level` 或该步骤显式选择的档位。

| 执行器 | 模型 ID | 全部可选档位（`levels`） | 模型默认档（`default`） |
| --- | --- | --- | --- |
| Claude | `sonnet`（本机 Sonnet 5） | `low`、`medium`、`high`、`xhigh`、`max` | `high` |
| Claude | `opus`（本机 Opus 5.5） | `low`、`medium`、`high`、`xhigh`、`max` | `medium` |
| Codex | `gpt-6.2-sol` | `low`、`medium`、`high`、`xhigh`、`max`、`ultra` | `low` |
| Codex | `gpt-6.2-astra` | `low`、`medium`、`high`、`xhigh`、`max`、`ultra` | `low` |
| Antigravity | `gemini-4-hydrogen` | `low`、`medium`、`high`、`xhigh` | `medium` |
| Antigravity | `gemini-4-neon` | `low`、`medium`、`high`、`xhigh` | `high` |
| Antigravity | `gemini-4-carbon` | `low`、`medium`、`high` | `medium` |
| Antigravity | `gemini-pro-orchestrator`（Carbon） | `default` | `default` |
| Antigravity | `gemini-pro-orchestrator-neon`（Neon） | `default` | `default` |

`catalog --short` 的 `model_catalog` 展示配置快照。`/steam --check` 直接读取 Codex 目录中的档位和默认值。Antigravity 的可选档位来自本机目录，默认值取自配置中已核对的记录。原生 Claude 显示配置快照。换机器、更新 CLI 或更换账号时，可用以下方式复核。

- **Claude Code** 在 `/model` 核对别名指向的版本，在 `/effort` 查看该模型可选档位。在采用 Anthropic 默认别名的环境中，当前 Sonnet 5.5 和 Opus 5.5 的模型默认档均为 `medium`。Sonnet 5 的默认档为 `high`。个人设置和组织策略可改变会话实际采用的档位。[Claude Code 别名](https://code.claude.com/docs/en/model-config#model-aliases) · [Claude Code 推理档位](https://code.claude.com/docs/en/model-config#adjust-effort-level)
- **Codex** 运行 `codex debug models -c 'model_provider="openai"'`，按模型 ID 查看 `supported_reasoning_levels` 和 `default_reasoning_level`。交互界面的 `/model` 也可查看当前账号支持的档位。[Codex 模型与推理档位](https://learn.chatgpt.com/docs/models#pick-a-reasoning-effort)
- **Antigravity** 用 `agy models` 核对可选型号。在 AGY 1.5.19 中，运行 `agy -p /effort --model gemini-4-neon --output-format json`，用返回的 `command.data.available` 和 `current` 核对 Neon 的档位与默认选择。换为表中的 Hydrogen 或 Carbon 模型 ID 可分别查询。两个 Orchestrator 返回 `adjustable: false`，Steam 用字面值 `default` 选择该预设。[Antigravity CLI 档位查询](https://antigravity.google/docs/cli/commands/effort#inspect-or-override-effort-in-headless-mode)

例如，下面两段配置摘自同一个文件。Astra 的模型默认档为 `low`，代码审查路由在 `routes.review` 中选择 `high`。

```json
{
  "agents": {
    "codex": {
      "models": {
        "gpt-6.2-astra": { "levels": ["low", "medium", "high", "xhigh", "max", "ultra"], "default": "low" }
      }
    }
  },
  "routes": {
    "review": { "description": "代码审查，按严重度报告问题、位置和验证建议", "agent": "codex", "model": "gpt-6.2-astra", "level": "high" }
  }
}
```

任务路由、模型清单和派工上限在下次新任务生效。默认整项最多 8 步，每个计划的 Codex、Antigravity、Claude 分别最多 5、2、2 步。这些上限不计量实际订阅余额。主管的派工和汇总另计。

继续旧计划时，脚本会核对保存的配置。升级默认路由后，旧步骤的实际执行器、模型、档位和派发方式均保持一致时可以续跑。若旧 `documentation` 绑定 Sonnet、新默认绑定 Opus，恢复时会提示重新预览。用 `/steam --result 运行目录` 核对已交付成果，再用 `/steam --plan 剩余任务` 预览待办步骤。其他配置变更仍按脚本提示处理。

**仅当更改主管模型或等级时**，在安装好的 `steam` 目录运行一次同步。Claude Code 在加载技能正文前从文件头读取这两个字段；脚本只同步这两个值。若忘记同步，执行器会提示。其他配置直接编辑 JSON 即可。

```powershell
py -3 scripts/sync_supervisor.py
```

```bash
python3 scripts/sync_supervisor.py
```

例如，想固定主管为 `opus / high`，将 `supervisor.model` 和 `supervisor.level` 分别设为 `opus`、`high` 后运行同步脚本。设回 `inherit` 并同步即可跟随会话。

主管设置与步骤路由可以分别选择。默认 `documentation` 和 `motion_ux` 均交给 `opus / medium` 原生子 Agent。具体模型由 Claude Code 解析家族别名。缺少子 Agent 工具时，主管可直接处理已确认与当前会话模型和档位相同的原生步骤。需要固定其他完整型号的步骤通过本机 Claude Code CLI 执行。

图片生成和编辑使用 `routes.image` 指定的 Codex 模型与等级。请在任务里写明用途、尺寸、风格和透明背景要求。

## 产物、记录与成本

工程改动和指定的交付文件写在本次项目目录。预览或直接执行时会创建项目内的 `.workbench/<task_id>/`，其中 `task_id` 使用唯一的 `steam-run-*` 名称。命令返回该路径，续跑沿用同一个目录。运行记录保存在本地，目录结构如下。

```text
.workbench/<task_id>/
├── run-state.json             # 计划、配置快照和步骤状态
├── run.lock                   # 保护计划和共享状态更新
└── steps/<步骤ID>/
    ├── step-input.json        # 步骤简报、执行器配置和上游依赖
    ├── step-result.json       # 完整结果和已验证的产物路径
    ├── progress.json          # 外部步骤最近的执行活动，运行中可读
    ├── progress.jsonl         # 外部步骤的按时间排列的近期事件
    ├── stdout.log             # 外部执行器标准输出
    ├── stderr.log             # 外部执行器标准错误
    └── claude-receipt.json    # Claude 原生步骤的原始 JSON 回执
```

保存计划时创建运行状态和步骤目录。每步单独领取，同一 ID 的并发调用跟踪已有工作。终端用 `continue --one-step --step "<ID>" --stream --run-dir "<目录>"` 可查看实时活动，stderr 输出进度，stdout 保留结果 JSON。Desktop 优先使用原生完成通知。需要自行等待时，`result --run-dir "<目录>" --wait 60 --wait-for state` 等待外部步骤状态变化，省略 `--wait-for state` 时普通工具活动也会唤醒等待。`revise --run-dir "<目录>" --spec "<计划文件>"` 可替换尚未开始的分工，显式重试时在文件的 `retry` 中列出 ID，保留先前回执。旧运行继续使用保存的执行方式。

Claude Code 会将计划和回执的输入 JSON 写到项目的 `.workbench/steam-inputs/`。每份输入使用独立文件名，Shell 命令只传文件路径。使用 Git 的项目可在自己的 `.gitignore` 中加入 `/.workbench/steam-run-*/` 和 `/.workbench/steam-inputs/`。任务结束后可按需归档或删除这些记录。

如果领取 Claude 步骤的会话已经结束，可核对工程改动、产物或原会话记录。核实结果后，从 `run-state.json`（旧版运行使用 `state.json`）中取出该步骤的 `claim`，用 `flow.py complete --run-dir <目录> --step <ID> --claim <领取码> --reply <回执文件>` 补交 JSON 回执。回执包含 `status`（`success` 或 `failed`）及非空的 `summary`。领取码引入前已经发出的步骤沿用原命令，省略 `--claim`。仍无法判定结果时，保留待核实状态。

声明的目标文件会在调用前后计算 SHA-256；已有文件只有在内容更新后才计为本次产物。PNG 还会做格式和数据完整性检查。没有预先声明目标路径的代码修复，以执行器报告的改动和测试为准。图片观感、交互手感、真机性能仍需对应预览或实测。脚本记录工具状态和已获得的证据。对于 Codex 生图，记录中区分原生工具事件、本次原图匹配，以及只有有效产物与执行器自述的情况。

减少模型开销的地方是派工命令、依赖传递、结果归档与大段日志。继续使用各执行器自己的账号与配额。若只想使用套餐内含量，应在产品账号中核对是否已开启超额消费。

官方说明：[Claude Code 技能](https://code.claude.com/docs/en/skills) · [Claude 子 Agent](https://code.claude.com/docs/en/sub-agents) · [Codex 非交互模式](https://learn.chatgpt.com/docs/non-interactive-mode) · [Codex 内置生图](https://learn.chatgpt.com/docs/image-generation) · [Antigravity 非交互模式](https://antigravity.google/docs/cli/headless/)
