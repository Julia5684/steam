# /steam

**English** | [简体中文](README.zh-CN.md)

In Claude Code Desktop, open a local project in a **Code** session and enter `/steam <task>`. Use that chat to describe the task and make decisions. Claude breaks down the work, delegates, verifies the results, and reports back. You can add requirements, stop work, or resume a task in the same chat.

## Installation and first use

1. Copy or link the entire repository into your personal skills directory as `steam`. On Windows, use `%USERPROFILE%\.claude\skills\steam\`. On macOS and Linux, use `~/.claude/skills/steam/`. Keep `SKILL.md`, `config.json`, `bin/`, `scripts/`, and `references/` in their original relative locations. If a copy or archive loses the executable bits, run `chmod +x ~/.claude/skills/steam/bin/{agy-ask,codex-worker,codex-browser}` in Bash on macOS or Linux.
2. Make Python 3.10+, Codex CLI, and Antigravity's `agy` available in the environment that Desktop uses. Sign in as needed. The three commands look for an available Python interpreter. For a custom installation, set `STEAM_PYTHON` to the interpreter's full path. For browser tasks, open the target page in local Google Chrome and connect the Codex CLI that will run the task.
3. Enter `/steam --check` in your project's local Code chat to check the CLIs, available sign-in information, and model configuration. Account access to a model and browser connectivity are verified during the relevant task. Try `/steam --plan Add offline bookkeeping to the existing app` to see the two-plan workflow. Once you've reviewed the plan, say “Start with this plan” in the same chat.

### Connect local Chrome

If the external Codex CLI can read the target page through an authorized Chrome extension, use that connection. A standalone CLI may report `Local browser access is unavailable for this chat` even when Desktop can control Chrome. Google's Chrome DevTools MCP can connect the CLI to a running Chrome instance.

1. In Chrome 144 or later, open `chrome://inspect/#remote-debugging` and enable remote debugging yourself. Open the page you want Codex to work with.
2. If the Codex CLI already has a `chrome-devtools` or `chrome_devtools` connection, check that it points to the Chrome instance you're using. You can also install Google's `chrome-devtools-mcp` in the local skill cache with Node.js and npm. Run the following in Windows PowerShell. On macOS or Linux, use `npm` in place of `npm.cmd`. The script looks for the package in this directory or on PATH and connects with `--autoConnect`. It passes this configuration to the browser subprocess for that run. [Chrome DevTools client configuration](https://github.com/ChromeDevTools/chrome-devtools-mcp/blob/main/docs/client-configurations.md#codex)

   ```powershell
   npm.cmd install --prefix "$HOME/.cache/steam/chrome-devtools" --no-audit --no-fund chrome-devtools-mcp
   ```

3. In the main chat, ask `/steam Use codex-browser to read the page I have open in local Chrome and return its title and URL`. Include the actual URL. When Chrome prompts for a connection, check the request and decide whether to select **Allow**. An explicit denial stops the task. Claude checks the actual URL and content from the current run's page snapshot before reporting success. For a screenshot deliverable, Claude also opens the saved file and verifies it alongside the snapshot of the same page. [Google's auto-connect guide](https://developer.chrome.com/docs/devtools/agents/use-cases/auto-connect)

### Example requests

| What you can enter | What to expect in the main chat |
| --- | --- |
| `/steam --plan Choose a storage approach for offline bookkeeping` | Claude and Gemini draft separate plans. Claude checks the evidence and presents a combined proposal with points of agreement, recommendations, rationale, and open decisions. This run ends at the proposal. |
| `/steam Redesign the results screen so players can see what they earned` | For a new visual direction, Claude shows two or three drafts to choose from. Claude drafts the copy and interaction, Gemini gives feedback based on the audience and task, and Claude checks the final design against the actual product behavior. |
| `/steam Implement batch transaction processing against the agreed import interface and review it` | Codex implements the module in the designated worktree. Claude inspects the diff and reruns tests, then requests a Codex review before CI. |
| `/steam Check the admin export flow in my signed-in Chrome session and bring back a screenshot` | Codex checks the flow in local Chrome and returns evidence. Claude reports any missing connection or verification you need to perform in the main chat. |
| `/steam Generate a transparent coin image and save it to assets/coin.png` | Codex generates a PNG with its built-in image tool. Claude checks the image and the evidence returned by Codex. |

## How the work is divided

- **Claude owns delivery.** It handles small tasks directly. For major decisions about architecture, storage, or long-term service dependencies, or whenever you ask for two plans, Claude sends Gemini your wording and the necessary context while drafting its own plan. Once both plans are ready, Claude resolves differences using code, test results, or production evidence. It proceeds when the evidence supports a choice within the scope you've authorized and asks you to decide when an open trade-off would affect the outcome. With `--plan`, Claude gives a short plan for small, clear tasks and calls Gemini for major decisions. It waits for your go-ahead after presenting any plan. If Gemini fails, Claude identifies which plan it was able to produce.
- **Gemini drafts independent plans and advises on copy and interaction.** For independent planning, Gemini receives the current situation and the goal. For feedback, it receives the draft, its audience, and what users need to accomplish. Claude can handle minor wording edits directly. You can also ask Gemini to preview a draft from the reader's perspective, build prototypes for comparison, test a technical hypothesis, or run a single-variable experiment.
- **Codex implements standalone modules and handles complex browser work.** `codex-worker` defaults to GPT-6.2 Astra / xhigh for substantial backend, algorithm, data, or performance work with a defined interface and no UI dependencies. Claude handles frontend work, visual effects, small fixes, and features that require back-and-forth with the UI. Claude also handles simple page checks. Signed-in admin work, multi-step tasks across sites, and multi-source research go to `codex-browser`, which defaults to GPT-6.2 Sol / high.
- **Pull requests handled by `/steam` are reviewed before CI.** Routine review uses GPT-6.2 Sol / high. Changes involving money, sign-in, permissions, outgoing messages, or writes to external collaboration platforms use xhigh. A finding blocks delivery when it has a concrete trigger and serious consequences. Other findings are suggestions. Claude fixes and retests confirmed problems, then checks similar cases. If blockers remain after two rounds, Claude explains them in the current chat and asks whether to proceed or continue reviewing. Each project manages its own CI and branch protection.

Claude merges, pushes, and releases within the scope you authorize. It reports a release as live after verifying it in production. Supported reasoning levels are defined in `config.json`. You can name an executor, model, or level in your task. If access or a model is unavailable, Claude explains the impact and lets you decide whether to use a substitute.

## Using the three commands

For most tasks, enter `/steam` in the chat. You can also run the commands from Bash in the target project. To use the command names directly, add the skill's `bin` directory to PATH in the **current shell**. You can also invoke the scripts by their full paths. The same Bash syntax works in Windows Desktop.

```bash
export PATH="$HOME/.claude/skills/steam/bin:$PATH"
agy-ask "." 'Compare storage options for offline bookkeeping. Cite project evidence and flag open questions.'
agy-ask --copy "." 'Review the draft results screen and its flow for first-time users. Flag ambiguous wording and suggest replacements.'
codex-worker "../ledger-worktree" 'Handle rows with empty amounts using the agreed import interface and add a regression test.'
codex-worker --resume "<session-id>" "../ledger-worktree" 'Check the other bulk import entry points for the same issue.'
codex-browser 'In local Chrome, check the export entry point in the authorized admin console and return its URL and your observations.'
codex-browser --resume "<session-id>" --access write 'Check the empty list in the same console and save a screenshot as empty-list.png in the workspace.'
```

Replace the example worktree, pages, task briefs, and session IDs with your own. Start browser tasks from the target project directory. Local file access is read-only by default for each turn. To save a screenshot or a long report in the project, pass `--access write` for that turn, including when resuming. Website actions follow the permissions you grant.

For multiple URLs, Claude checks the snapshot for each target. For redirects, it checks the redirect record and the destination page. If the brief also contains background links or URLs the agent should avoid, pass `--target-url URL` once for each page that actually needs verification. For open-ended research, give the question and scope. Sources can be found during the research.

All three commands accept `--model` and `--level`, for example `agy-ask --copy --model gemini-4-neon --level high "." 'Review the confirmation button label.'`. When you omit both, new tasks use the route defaults and resumed Codex tasks use the last model and level actually used. Specifying only a new model uses that model's default level. Specifying only a level retains the current model. Use the returned session ID when resuming.

View or stop longer-running commands under **Background tasks** in Desktop. Claude checks dependency installation, test results, screenshots, and changed files. The execution reference covers Windows Python selection, specialized routes, declaring PNG and other deliverables, performance retesting, and resuming older runs. [Execution reference (Chinese)](references/execution.md)

## Workflow credits

The model roles, independent planning, copy feedback, browser delegation, and tiered review are based on a workflow shared by 数字生命卡兹克 (@Khazix0918). The article describes the purpose and invocation of three custom commands. This repository provides its own installable implementation for manual Desktop invocation, local Chrome, and notifications in the main chat. The author's team uses a remote Mac and Feishu notifications. Adapt that setup, permissions, and attribution conventions to your own project. [Original post](https://x.com/Khazix0918/status/2124680457623425334) · [Readable copy](https://threadnavigator.com/thread/2124680457623425334/)
