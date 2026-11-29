# /steam

[English](README.md) | **简体中文**

在 Claude Code Desktop 打开本地项目的 **Code** 会话，手动输入 `/steam 任务`。你在这个聊天提需求和拍板，Claude 负责拆解、派工、验收和反馈。你可以随时在原聊天补充要求、停止工作或继续上次的任务。

## 安装与首次使用

1. 将整个仓库复制或链接为个人技能目录下的 `steam` 文件夹。Windows 路径为 `%USERPROFILE%\.claude\skills\steam\`，macOS 和 Linux 为 `~/.claude/skills/steam/`。保留 `SKILL.md`、`config.json`、`bin/`、`scripts/` 和 `references/` 的相对位置。若复制或解压时丢失执行位，在 macOS 或 Linux 的 Bash 中运行 `chmod +x ~/.claude/skills/steam/bin/{agy-ask,codex-worker,codex-browser}`。
2. 在 Desktop 能访问的同一环境配置 Python 3.10+、Codex CLI 和 Antigravity 的 `agy`，按需要登录自己的账号。三个脚本会查找可用的 Python；解释器装在自定义位置时，可在启动环境中将 `STEAM_PYTHON` 设为其完整路径。要派浏览器任务时，打开本机 Google Chrome 与目标网页，并按下一节接通实际执行任务的 Codex CLI。
3. 在项目的本地 Code 聊天输入 `/steam --check` 查看 CLI、可核实的登录状态和模型配置。模型账户权限与实际浏览器连接要在对应任务里验证。输入 `/steam --plan 为现有应用增加离线记账` 即可试用双方案规划。看完后在原聊天说“按这个方案开始”。

### 接通本机 Chrome

如果外部 Codex 能通过已授权的 Chrome 扩展读取目标页面，直接使用该连接。Desktop 能操控 Chrome 的电脑上，独立 CLI 仍可能报告 `Local browser access is unavailable for this chat`。此时可以用 Google 官方的 Chrome DevTools MCP 连接正在运行的 Chrome。

1. 在本机 Chrome 144 或更新版打开 `chrome://inspect/#remote-debugging`，由本人启用远程调试。打开希望委派的实际页面。
2. 如果 Codex CLI 已有 `chrome-devtools` 或 `chrome_devtools` 连接，确认它连接到正在使用的 Chrome。否则可用 Node.js 和 npm 将 Google 的 `chrome-devtools-mcp` 安装到本机技能缓存。在 Windows PowerShell 运行下列命令，macOS 或 Linux 将 `npm.cmd` 换为 `npm`。脚本可从这个目录或 PATH 找到已安装的包，用 `--autoConnect` 连接。配置仅传给本次浏览器子进程，省去修改全局 Codex 配置的步骤。[Chrome DevTools 的客户端配置](https://github.com/ChromeDevTools/chrome-devtools-mcp/blob/main/docs/client-configurations.md#codex)

   ```powershell
   npm.cmd install --prefix "$HOME/.cache/steam/chrome-devtools" --no-audit --no-fund chrome-devtools-mcp
   ```

3. 在主聊天输入 `/steam 用 codex-browser 读取我在本机 Chrome 已打开的目标页面，带回页面标题和网址`，补充实际网址。Chrome 弹出连接请求时，由本人核对请求并决定是否点 **Allow**。明确拒绝时任务随即停止。Claude 从本轮页面快照核对页面自身的实际网址和内容，符合任务要求后才报告成功。要求交付截图时，还会打开截图文件，与同页快照分别核实。[Google 官方连接说明](https://developer.chrome.com/docs/devtools/agents/use-cases/auto-connect)

### 常用请求

| 你可以输入 | 主聊天里会得到什么 |
| --- | --- |
| `/steam --plan 选一种适合离线记账的存储方式` | Claude 和 Gemini 各拟一份。Claude 核实依据后给一份合并方案，说明共识、建议、理由和待选项。本轮止于方案。 |
| `/steam 重新设计结算页，让玩家看清本次奖励` | 换主视觉时，先看两到三份样稿再选方向。Claude 起草文案与交互，Gemini 按受众和任务提意见，Claude 对照产品实际功能定稿。 |
| `/steam 按既定导入接口实现流水批处理并审查` | Codex 在指定工作树实现模块。Claude 亲自看差异、重跑测试，在进入 CI 前交给 Codex 审查。 |
| `/steam 用已登录的 Chrome 核对后台导出流程，带回截图` | Codex 在本机 Chrome 检查流程并返回证据。需要本人验证或连接缺失时直接在主聊天说明。 |
| `/steam 生成一枚透明金币，保存到 assets/coin.png` | Codex 用内置生图工具生成 PNG，Claude 结合实际画面和执行器取得的证据验收。 |

## 怎么分工

- **Claude 对交付负责。** 小任务直接做。涉及架构、存储或长期服务选择等大决策，或你明确点名双方案时，Claude 将你的原话与必要背景发给 Gemini，同时自己拟案。两份独立完成后，Claude 对照代码、实测或线上事实裁定分歧。在已授权的范围内能确定做法就继续执行，尚有影响结果的取舍才请你拍板。`--plan` 遇到小而明确的事项只给简明方案，大需求照样调用 Gemini；交付方案后均等你的执行指令。如果 Gemini 调用失败，Claude 会标明现有方案的实际来源。
- **Gemini 做独立规划、文案和交互顾问。** 独立规划只接收现状和目标。做顾问时需要先看到草案、面向谁、用户要做成什么。对于几字微调，Claude 可以直接处理。你还可请 Gemini 试读文稿、做对照原型、验证一个技术假设或跑单变量实验。
- **Codex 实现独立模块，或执行复杂浏览任务。** 接口明确、和页面解耦的成块后端、算法、数据或性能工作交给 `codex-worker`，默认 GPT-6.2 Astra / xhigh。Claude 处理前端、视觉动效、小修及需要来回对接页面的功能。简单网页核实由 Claude 完成；登录后台、跨站多步任务、多来源调研交给 `codex-browser`，默认 GPT-6.2 Sol / high。
- **每个经手的代码合并请求在进入 CI 前审查。** 常规审查用 GPT-6.2 Sol / high，金额、登录和权限、外发消息、外部协作平台写入等敏感改动用 xhigh。严重且有具体触发条件的问题会阻断，其余列为建议。Claude 修复、复验并复查同类问题。两轮后仍有阻断，Claude 在当前聊天列出理由，由你决定放行或续审。这是 `/steam` 会话中的交付流程，仓库的 CI 及分支保护由项目维护。

Claude 按你的实际授权合并、推送和发布。只有验证到线上结果才汇报已上线。模型支持的档位在 `config.json` 中维护，你也可在任务里点名执行器、型号或推理档位。缺少权限或模型时，Claude 会说明影响，等你决定是否替换。

## 三个脚本怎么用

通常只需使用聊天中的 `/steam`。三个脚本也能从目标项目的 Bash 中独立运行。以下示例把个人技能目录下的 `bin` 加入**当前 shell** 的 PATH；也可以直接用脚本的完整路径。在 Windows Desktop 的 Bash 里使用同样的语法。

```bash
export PATH="$HOME/.claude/skills/steam/bin:$PATH"
agy-ask "." '为离线账本比较可行的存储方案，给出依据与待核实项。'
agy-ask --copy "." '目标用户首次记账。对照结算页草案和操作路径，指出歧义并给修改建议。'
codex-worker "../ledger-worktree" '按已定导入接口处理空金额行，补上回归测试。'
codex-worker --resume "<上次返回的会话ID>" "../ledger-worktree" '检查同类批量导入入口。'
codex-browser '在本机 Chrome 核对已授权后台的导出入口，带回网址和页面观察。'
codex-browser --resume "<上次返回的会话ID>" --access write '在同一后台核对空列表，将截图保存为工作区的 empty-list.png。'
```

示例里的工作树、目标网页与任务简报换成自己的。浏览器任务从目标项目目录启动，每轮对本地文件默认只读。查网页或在聊天交付调研结论直接调用；要把截图或长报告保存到项目中，当轮传 `--access write`，续问也一样。网页操作始终按你授予的权限执行。

如果要核对多个网址，Claude 会逐个检查目标页快照；发生跳转时还会核对跳转记录和落地页。简报里混有背景或禁止访问的链接时，可为每个真正需要核对的地址传一次 `--target-url URL`。开放式调研只需给问题和范围，可以在调研过程中发现来源。

三个入口都接受 `--model` 和 `--level`，例如 `agy-ask --copy --model gemini-4-neon --level high "." '核对确认按钮的文案。'`。省略两项时，新任务走路由默认值，Codex 续问沿用上次实际使用的组合；单传新型号按该型号默认档，单传档位沿用当前型号。收到任务补充时可凭实际会话 ID 续问。

运行较久的外部命令在 Desktop 的 **Background tasks** 查看或停止。安装依赖、测试结果、截图或修改的文件由主管核对。Windows 解释器用法、全部专用路由、声明 PNG 等产物、性能复测，以及旧运行恢复，见[执行参考](references/execution.md)。

## 方法来源

多模型分工、独立出方案、文案顾问、操作浏览器和分级审查来自数字生命卡兹克（@Khazix0918）的分享。文章给出了三个自定义命令的职责和调用方式。本仓库提供可安装的独立实现，并适配 Desktop 手动入口、本机 Chrome 和主聊天通知。作者团队使用的远程 Mac、飞书通知、权限约定和交付署名按各自项目的实际配置处理。[原帖](https://x.com/Khazix0918/status/2124680457623425334) · [可读全文](https://threadnavigator.com/thread/2124680457623425334/)
