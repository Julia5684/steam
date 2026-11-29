# 外部调用与恢复

## 在 Desktop 中启动一项工作

在目标项目或指定工作树启动 Bash。三个简化入口均接收一个完整的任务字符串，供主管直接执行。以下示例适用于 Windows Desktop 的 Bash，也适用于 macOS、Linux。任务简报已有文件时，可像第三个示例一样将内容作为一个参数传入。避免将用户原话拼接进一段待解释的 shell 代码。

```text
agy-ask [--copy] [--model MODEL] [--level LEVEL] <目录> "任务"
codex-worker [--resume ID] [--model MODEL] [--level LEVEL] <工作树> "任务"
codex-browser [--resume ID] [--model MODEL] [--level LEVEL] [--access read|write] [--target-url URL]... "任务"
```

省略型号与档位时，新调用按路由配置，Codex 续问沿用上次实际使用的型号与档位。只传新型号时按该型号的配置默认档，只传档位时沿用路由或原会话型号。早期的 Codex 会话如果只保存了角色与工作目录，在首次续问按提示补传原型号和所需档位。

```bash
"${CLAUDE_SKILL_DIR}/bin/agy-ask" "." '为离线记账选择存储方案。目标是离线记账，多设备同步列为后续需求。'
"${CLAUDE_SKILL_DIR}/bin/agy-ask" --copy "." '首次使用者要完成首次记账。阅读现稿及界面流程，指出误读位置并给替代文案。'
"${CLAUDE_SKILL_DIR}/bin/codex-worker" "../ledger-worktree" "$(cat -- briefs/import.txt)"
"${CLAUDE_SKILL_DIR}/bin/codex-browser" '从本机 Chrome 打开简报中指定的网址，核对登录后的导航，带回可复核的观察记录。'
```

用 Desktop Bash 工具的后台选项和可辨识的任务标题，如“验收登录流程 · Codex”。保存 Desktop 任务句柄以便看输出或停止，也保存 CLI 返回的 `conversation_id` 用于追加简报。两者用途不同。不要在命令末尾另加 `&`。三个脚本可通过环境变量 `STEAM_PYTHON` 指定 Python 3.10+ 解释器的完整路径。[Desktop 后台任务](https://code.claude.com/docs/en/desktop#watch-background-tasks)

追加前应先等上一轮结束。Codex 实现继续使用原工作树，Codex 浏览器回到原项目目录再续问。浏览器的本地文件权限每轮默认只读。要将截图或长报告写入工作区，该次调用显式传 `--access write`，续问写文件时同样要传。网页操作按用户对该任务的授权执行，遇到明确的授权拒绝立即停止并在主聊天报告。

独立 CLI 无法使用 Desktop 的 Chrome 连接时，命令可沿用 Codex 已配置的 `chrome-devtools` 或 `chrome_devtools` 连接。也可从 `~/.cache/steam/chrome-devtools/` 或 PATH 找到官方包，自动用 `--autoConnect` 在本次浏览器子进程中配置连接。验收网页工作需要本轮成功的页面快照。原生 Chrome 连接的回执须含本标签的实际 URL 与 DOM 内容，Chrome DevTools 的 `take_snapshot` 须含根页面的实际 URL 与页面节点。主管据此核对网页、目标账户和结论。任务还要求截图时，保留同页快照，并打开已保存的截图文件核对画面。[本机 Chrome 安装说明](../README.zh-CN.md#接通本机-chrome)

多网址任务需逐个取得目标页的本轮快照。遇到跳转，要有本轮浏览器记录的请求地址与落地地址对应关系，以及落地页快照。简报混有目标、背景或禁止访问的链接时，重复传 `--target-url` 列出要核对的全部地址。此时只有显式列出的目标需要页面证据。开放式调查可直接给问题与范围，来源由执行器在调查中确定。

```bash
"${CLAUDE_SKILL_DIR}/bin/codex-worker" --resume "<上次返回的会话ID>" "../ledger-worktree" '补上空金额行的回归测试。'
"${CLAUDE_SKILL_DIR}/bin/codex-browser" --resume "<上次返回的会话ID>" --access write '在同一页面核实移动端入口，将截图保存为工作区的 mobile-entry.png，带回网址和文件路径。'
"${CLAUDE_SKILL_DIR}/bin/codex-browser" --target-url 'https://example.org/start' --target-url 'https://example.org/help' '对照入门页和帮助页的引导文案。背景资料提到 https://example.org/archive，请勿访问该归档页。'
```

## 通用执行器

`scripts/flow.py` 提供 `run`、`catalog` 和 `check`。Windows Desktop Bash 通过 `py -3 "${CLAUDE_SKILL_DIR}/scripts/flow.py"` 执行，macOS、Linux 或 WSL 使用 `python3`。也可按 Desktop 正常权限选已验证可用的 Python 3.10+ 解释器。原生 Claude 任务直接用当前会话或 Desktop Agent，传入宿主支持的模型与 effort、任务边界和验收要求。

```text
run <route> --workspace <项目目录> [--brief-file <UTF-8文件> | --brief <简报>] [--ref <参考文件>] [--output <产物>] [--access read|write] [--agent <执行器> --model <模型> --level <档位>] [--conversation <会话ID>]
catalog --workspace <项目目录>
check --workspace <项目目录>
```

普通步骤默认只读，制作或修改文件时传 `--access write`，已知目标用 `--output` 逐个声明。简报可通过项目里的 UTF-8 文件、妥善引用的 `--brief` 或 UTF-8 标准输入传递。参考文件用 `--ref` 逐个指定，项目内路径以 `/` 分隔。只有主聊天看得到的附件，主管应提炼委派所需内容，任务需查原件时核实执行器能打开。展示模型目录时用 `catalog`，区分模型支持的档位、模型默认档位、实际路由档位。通用 `run` 如需覆盖执行器，须同时传 `--agent`、`--model`、`--level`。命名入口可直接使用上方的独立覆盖参数。

在目标工作树根目录运行以下示例，Windows 将 `python3` 换为 `py -3`。审查简报应指明要读的完整差异（如基准提交和当前工作树），审查发现附具体位置、触发条件与后果。

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run review --workspace "." --brief '对照 main 审查当前改动，检查重复领奖，区分阻断问题和建议。'
python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run review_deep --workspace "." --brief '对照 main 深审本次金额结算与权限改动，核实能触发的严重后果。'
python3 "${CLAUDE_SKILL_DIR}/scripts/flow.py" run image --workspace "." --brief-file "briefs/coin.txt" --output "assets/coin.png"
```

| 路由 | 产物和核实方法 |
| --- | --- |
| `motion_ux`、`vfx`、`documentation` | Claude 设计视觉、动效或交互小样，按读者的实际任务撰稿。 |
| `implementation`、`integration`、`bug_fix`、`complex_bug` | 按已定规格制作独立模块、资源、真实数值图表或接入既有成果；按常规或复杂故障核对复现与回归。涉及 UI 反复对接、小修和审查修复时由主管亲自完成。 |
| `project_analysis`、`review`、`review_deep`、`browser` | 架构与调用链给代码证据，审查给触发路径，网页操作和调研交回实际页面、来源或产物路径。 |
| `image` | Codex 使用内置 `$imagegen` 新绘或改绘位图，写入至少一个已声明的 PNG。检查图像和执行器返回的来源证据，并按用途、尺寸、透明区域和构图看图验收。 |
| `alternatives`、`reader_feedback`、`prototype_compare`、`tech_validation` | Gemini 独立拟案、从目标读者角度审阅、用同一场景制作对照小样、验证单一技术假设。技术结论交回环境、复跑入口和实际观测。 |
| `perf_capture`、`perf_analysis`、`perf_attribution`、`perf_fix`、`perf_experiment` | Codex 采基线、定位、归因和复测，Gemini 可独立做单变量实验。结论附测量方法、基线和实验数据。 |
| `generalist` | 音频、3D 网格等其他独立成果，先核实工具和输入，将验收条件写入简报。 |

声明的产物应存在、非空且内容有实际变化。脚本检查 PNG 格式与数据完整性，报告本次可取得的工具事件、原图匹配或仅有的执行器自述。代码修改由主管读 diff、跑测试。权限拒绝、未完成终态或缺少证据的步骤，在主聊天说明实际状态。

## 补充、停止和继续

在主聊天接收新要求，更新受影响的任务和简报。对原生 Claude 任务用宿主支持的方式转达。已发出的外部工作只收到启动时的简报。可继续沿用其结果时，等完成后再追加。需要替换进行中的工作时，先停对应句柄，确认命令退出并检查已写内容，再重派，避免重复写同一产物。Antigravity 返回有效会话 ID 时，可在同项目、同模型用 `run … --conversation <ID>` 继续。[Antigravity 会话续问](https://antigravity.google/docs/cli/headless/#continue-a-conversation)

用户说“停止”就停止派新任务，在 Desktop 中停止本轮在途句柄。说明已退出的工作和仍待核实的进程。用户说“继续”或重新打开原聊天时，核对原句柄、外部会话和实际产物，仅补剩余工作。用户如果提供 0.3.x 旧运行目录 `.workbench/steam-run-*/`，可只读检查 `run-state.json`（更早版本为 `state.json`）与各步 `step-result.json` 或 `result.json`，按当前项目证据核实交付。
