# /steam

在 Claude Code Desktop 打开本地项目的 **Code** 会话，输入 `/steam 任务`。你始终在同一个聊天里提要求、看结果和补充意见。Claude 负责澄清、分工和验收。它可以自己完成任务、派原生 Claude 子代理，或通过 Desktop 的后台 shell 调用本机 Codex 和 Antigravity。

## 使用

| 输入 | 行为 |
| --- | --- |
| `/steam 对比两种领奖反馈，让我看得出哪个更适合连点` | Claude 按需请 Gemini 交两份可比较的小样，在主聊天展示差异。 |
| `/steam 为什么领奖动画掉帧？查明原因，修完用同一场景复测` | GPT 负责采样、定位与复测。若两个假设会导向不同修复，可让 Gemini 独立运行一个对照实验。 |
| `/steam 生成一枚透明金币，保存到 assets/coin.png` | Codex 调用内置生图工具，脚本核对目标文件和可获得的来源证据，Claude 看图验收。 |
| `/steam --plan 为结算页加奖励反馈` | Claude 在主聊天给出分工、依赖和交付标准。你可以在原聊天说“按这个计划做”。 |
| `/steam --check` | 查看本机外部 CLI、可核实的登录状态和配置的模型档位。模型目录可用，仍需在实际运行时确认账户权限。 |

独立任务可以并行。要读对方的输出、修改同一文件或依赖你尚未决定的事项时，Claude 先等上游结果。短任务直接交付；运行较久的命令在 **Background tasks** 中可查看输出或停止。若你修改了要求，Claude 会判断哪些工作仍然有效。对于已经发出的外部调用，它可在完成后追加一轮，或先确认原任务退出再重做。Gemini 的后续调用使用该项任务返回的会话 ID。[Desktop 后台任务](https://code.claude.com/docs/en/desktop#watch-background-tasks) · [Antigravity 会话续问](https://antigravity.google/docs/cli/headless/#continue-a-conversation)

## 按交付物分工

| 主责 | 常见交付 |
| --- | --- |
| Claude | 与你确定目标和取舍，设计视觉层级、特效表现和交互节奏，完成面向读者的文稿。需要原型时可直接交可运行的设计。 |
| Gemini（Antigravity） | 提供不同的方案、从读者角度指出一个具体障碍、制作可比较的小样、验证一个受限的技术问题，或独立运行单变量实验。技术结论附环境、复跑方法及实际输出。 |
| GPT（Codex） | 按已定方向制作与接入、修复缺陷、审查代码、核对数据和工程证据。常规性能调查从基线跟到复测，复杂性能归因附可验证的因果依据。位图生成和编辑走专用生图调用，真实数值图表按数据验收。 |

例如，按钮的反馈时机和金币运动的节奏交 Claude 设计，已经定稿的粒子效果由 GPT 实现并接入。只有需要比较两种游戏内表现时才派 Gemini 试作。主管用步骤简报传递必要的聊天内容，并确认执行器能打开所需的参考文件。

`config.json` 声明各步骤默认使用的执行器、型号和推理档位，以及 CLI 可执行路径。主管继承 Desktop 当前会话。原生 Claude 工作在 Desktop 内完成，外部任务只启动选定的一项。可按需通过 `scripts/flow.py catalog` 查看完整路由和档位。

## 安装

把本仓库放置或链接到 Claude Code 的个人技能目录，并保证 `SKILL.md`、`config.json` 和 `scripts/` 位于同一层。Windows 本地会话使用 `%USERPROFILE%\.claude\skills\steam\`，macOS 和 Linux 使用 `~/.claude/skills/steam/`。在同一环境安装并登录你要委派的 CLI。Codex 使用 ChatGPT 账户，Antigravity 使用已登录的 `agy`。调用外部 CLI 和检查产物需要 Python 3.10 或更新版本，仅用标准库；Windows 可用 `py -3` 或现成的 Python 解释器路径。

## 外部调用与验收

普通使用只需输入 `/steam`。脚本每次运行一个外部步骤，从标准输入读取 UTF-8 简报，也可用 `--brief-file` 读取项目内已有文件。用 `--ref` 传项目内参考文件。普通写入任务声明 `--access write`，已知目标用 `--output` 指定。在下面的命令中，工作目录是目标项目，示例解释器和技能路径适用于 macOS/Linux。

```sh
python3 ~/.claude/skills/steam/scripts/flow.py run tech_validation --workspace . --brief-file briefs/compatibility.txt
python3 ~/.claude/skills/steam/scripts/flow.py run image --workspace . --brief-file briefs/coin.txt --output assets/coin.png
```

外部 CLI 的权限拒绝、失败或不完整终态会报告给 Claude。声明的文件要存在、非空且相对调用前有内容变化。生图步骤必须指定 PNG，另查格式和数据完整性；返回中标明取得了原生工具事件、匹配到本轮原图，还是仅取得文件和执行器自述。尺寸、透明区域、构图和实际显示效果按任务简报另行验收。没有预定输出路径的代码改动由 Claude 核对 diff 和测试结果。

## 中断与旧运行

重新打开原 Desktop 聊天后，说“继续刚才的任务”。Claude 核对原生任务、已知的外部会话 ID、项目文件和测试结果。确认原命令已经退出后，再补剩余工作。

0.3.x 留下的 `.workbench/steam-run-*/` 仍可作为证据。在原聊天指出目录，Claude 可读取 `run-state.json`（更早版本为 `state.json`）和各步的 `step-result.json` 或 `result.json`，核对已经交付的文件。0.4 起的新任务由 Desktop 调度，省去了磁盘计划、步骤领取码和逐步重放。
