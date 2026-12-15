# RelayProof

[简体中文](README.zh-CN.md) · Windows · Linux · MIT

RelayProof runs a four-stage code change with direct API connections or the optional Codex CLI. A reviewer gets the handoffs only after a change is detected and your verification command exits successfully. A local HTML timeline shows each role's public response, changed paths, a content fingerprint and the test exit code.

[![Cross-platform checks](https://github.com/ljp20260803-web/RelayProof/actions/workflows/checks.yml/badge.svg)](https://github.com/ljp20260803-web/RelayProof/actions/workflows/checks.yml)

## Windows 1.0.1 · Linux 1.0.0 · x86-64

[Download Windows x64 executable](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.1/RelayProof-Windows-1.0.1-x64.exe) · [Windows SHA-256](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.1/SHA256SUMS-Windows.txt)

Double-click `RelayProof-Windows-1.0.1-x64.exe` to launch the app. Python and Qt are bundled. Add your own keys under **API 平台连接**. Saved keys are protected with Windows DPAPI for the current user.

Windows automatic approval now checks script extensions, PATHEXT and interpreter lines. Small ordinary text edits can proceed automatically. Creating, deleting, renaming, changing build configuration or making large edits still prompts. Manual approval remains the default.

[Download Linux installer](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.0/RelayProof-Linux-1.0.0-x86_64.run) · [Linux SHA-256](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.0/SHA256SUMS.txt)

Run `sh ./RelayProof-Linux-1.0.0-x86_64.run` as your desktop user. This build includes Python and Qt and targets Ubuntu 22.04 or compatible systems with X11 or XWayland. Add your own API credentials under **API 平台连接**. To run from source with Python 3.11+ and Tk, use `python -m pip install '.[qt,portable]'` followed by `relayproof gui`.

Open a recent chat in the sidebar or preview up to 12 recent turns from a local Codex or Antigravity task. Review the context being sent separately from the history you see. Enable **保存到本机** to keep a chat across restarts.

### Classic Tk interface (set `RELAYPROOF_UI=tk`)

Desktop users can look up local Codex titles and saved RelayProof tasks with **按名称选任务**. This copies a title and directory only. Add the actual instructions. No Codex chat transcript is read. Use **＋** to add another model to any stage and **－** to remove an extra row. The count button opens a separate directory search. **保存组合** saves the selected providers and model IDs locally for next launch.

### Project access in the 0.7.0 desktop

Starting a task shares the task, a partial path index, matching text excerpts and public handoffs with the chosen providers. The default scope is the project. Models can search and request up to four excerpts per lookup by path and line. Each follow-up costs another model call, with a shared limit of two by default (configurable from zero to five). Automatic indexing skips common secrets, links, generated folders and files over 2 MB. Local snapshots are limited to 12 MB. Filters can miss secrets. Use **限定文件** for a narrower scope.

By default the app shows a combined diff before any project edit. Rejection stops the run before verification and review. Smart mode auto-approves only small, low-risk documentation and style edits. Full mode applies validated edits within scope for one run. Undo restores the latest write in the current window if files are unchanged. Custom commands run with local permissions and can have effects outside this scope that undo cannot reverse.

### Planning rounds

The desktop defaults to two rounds. Economy (1) uses sequential handoffs. Standard (2) starts with independent proposals and then cross-review. Deep (3) adds a final consensus round. Custom allows 1–99 rounds. Each planner makes one request per round. Every other model row runs once. Three planners, two rounds and three other rows allow at most nine calls. The confirmation and estimated budget use this maximum.

Later rounds share the same snapshot of the preceding proposals. Only unanimous explicit votes with reasons for one complete proposal skip remaining planning calls. A solo planner self-checks. Unresolved proposals go to refinement at the limit. Execution, verification and review still run. **保存组合** also saves the mode. **离线体验** demonstrates the selected round limit with two scripted planners.

Handoffs use up to 1,200 characters total, plus the task and selected files. Planning shares this allowance across participants. Later stages normally use up to four recent excerpts. Explicitly reused summaries have a separate 1,200-character limit. Editors work on an in-memory draft before one write and verification phase. Each reviewer sees the task, changed files before and after, and local evidence independently. All must approve. The bundled live report predates this feature.

### Cross-provider preset

The **三平台 · 阿里云复审** preset uses a third credential for the final review via Kimi K3.1 Pro. Set ALIYUN_API_KEY for the Qianwen Token Plan China endpoint (aliyun: model prefix), or configure **阿里云** in the desktop. Any role can use its catalog.

Connect OpenAI and STA1N and select **跨平台协作** to fill all four roles. **仅 OpenAI** switches back. The timeline distinguishes model replies, local file changes and command results. Expand **预算与估价** for per-call estimates and token limits. A zero estimate does not mean free usage. An enabled token guard stops on missing or zero output counts.

[Download the real run](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.7.0/three-models.html) · [Repository copy](examples/three-models.html). Gemini proposed a change and Claude challenged an unverified testing claim via STA1N. OpenAI GPT-4.1 mini proposed the exact replacement. The host applied it and ran seven assertions before GPT-4o mini reviewed it. Replies are unedited and can contain errors. Each call counts as one unit here. The gateway shortened the Gemini ID and reported zero output tokens for Claude. Neither billing nor backend identity can be verified from this transcript.

The desktop accepts an optional encrypted `RelayProof.rpk` beside the executable. Three existing credentials take precedence. Otherwise a separate unlock code loads the profile for this session. Keep these files and codes private and separate from each other.

### First run

1. Double-click the Windows executable or start the extracted Linux executable. Try **离线体验** for a scripted run which edits and checks a temporary JSON file. It needs no account or external tools.
2. Use **API 连接** to select a provider and enter your key locally. The default OpenAI connection calls the [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create) with `store: false`. Usage can be billed separately from ChatGPT. Check model availability and estimates before starting.
3. Choose a folder. Explicit file selection is required in 0.6.0 and optional in 0.7.0. Manually selected UTF-8 files are shared in full, up to 48,000 bytes total. Each executor can propose up to 16 exact replacements. RelayProof validates every edit before writing.
4. The built-in check parses Python, JSON and TOML. In 0.7.0 other formats get a nonempty text check only. To run functional tests, replace it with your own trusted verification command. See **公开发言与执行结果** to inspect what each role returned.

The desktop defaults to session-only keys. Optional storage uses per-user Windows DPAPI or Linux Secret Service via `secret-tool`. On Linux install your distribution's libsecret tools and unlock a keyring for persistence. The Qt workspace automatically loads saved keys at startup and preserves existing environment variables. Use **读取已保存** to retry after unlocking. If unavailable, use session-only mode. Provider keys can also be supplied through environment variables. No keys ship with these builds.

**在本机保存本次协作** opts into saving a report and summary under the user profile. Reports may contain source and prompts. Without this option the report stays in a temporary directory until cleaned up. **上次协作** previews the latest saved summary for the same directory. Review and edit it before choosing to send it with the next task. No automatic history upload.

### CLI

With the Python package installed, `--folder --file path` enables selected-file checks without Git. The CLI still requires an explicit verification command. Specify `openai:MODEL_ID` for direct API calls. Unprefixed CLI model IDs retain Codex CLI semantics. A live API-only run using GPT-4.1 mini and GPT-4o mini successfully repaired the public clamp example and passed its seven local checks with an empty executable search path and an explicitly provided Python interpreter for those tests.

## Earlier releases · 0.3.0

Install the wheel from [Releases](https://github.com/ljp20260803-web/RelayProof/releases/tag/v0.3.0) with `python -m pip install ./relayproof-0.3.0-py3-none-any.whl` or run `python -m pip install .` from a checkout. Launch **`relayproof gui`**. Python with Tk is required for the optional desktop app. The CLI works without Tk. The desktop labels are currently in Chinese.

1. Choose a clean Git repository and one tracked UTF-8 file. Enter a task and a trusted verification command as a JSON array, for example `["python", "-B", "check.py"]`.
2. Choose a provider and model for each role. Type part of an ID and open the dropdown to filter. Model catalog visibility does not guarantee access. The desktop uses API providers for execution. Codex is available as a local conversation source. Model lists use each provider’s authenticated account endpoint. Qt keeps a private local cache for up to seven days, retries transient list failures once and discards cached results on authorization errors. Manual IDs are supported.
3. Enter an estimated flat rate for each call, in **one consistent unit**, plus the run ceiling. Confirm the files and command. Watch the public replies and verification result in the same window. Stop blocks later requests after the current step finishes. It does not roll back edits.

### A real cross-provider run

[Download the HTML report](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.3.0/cross-provider.html) or open [the repository copy](examples/cross-provider.html) locally. STA1N served Gemini 4 Carbon High for Plan and Claude Sonnet 5.5 for Refine. Claude flagged mixed line endings. Codex CLI requested GPT-6.3 Astra for the replacement and GPT-6.2 Astra for review. The host applied the replacement and all seven clamp checks passed.

The gateway returned a shortened Gemini identifier and reported zero Claude output tokens despite a nonempty reply. The captured figures are incomplete. No provider identity or final bill is independently attested.

### Limits in selected-file mode

Add `--budget 0.53 --rates 0.38 0.15 0 0 --token-limit 60000` **before** `--verify`. These are example estimates in Plan, Refine, Execute, Review order. Replace them with your own. Zero can represent a subscription with no incremental price in your accounting.

- The four-call estimate must fit before the first request. No live balance or invoice is read. This cannot enforce a monetary limit for variable-rate billing.
- The optional token threshold uses reported input plus output after each reply. A single request may exceed it. Missing or suspect usage stops guarded runs. Set it to zero to disable the token guard.
- The sample report used a flat estimate only. Enabling the token guard would have stopped at the Claude reply.

## Follow a real run

[Download the live run report](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.2.0/clamp-run.html) or open [examples/clamp-run.html](examples/clamp-run.html) locally. Four Codex CLI calls requested four model IDs. The example started with a failing clamp function. The executor submitted a literal edit, all seven checks passed and the reviewer compared both versions. The report includes each public reply, the previous roles supplied to it, the change fingerprint and CLI-reported token usage.

To reproduce, install with `python -m pip install .` and copy only [clamp.py](examples/clamp.py) and [check.py](examples/check.py) into a new temporary directory. Initialize Git there, commit the two files and run `python -B check.py` to see the failure. Sign in to Codex CLI and replace IDs as needed. This live command consumes quota.

```sh
relayproof run "Fix clamp in clamp.py for an inclusive range with low <= high. Only change its return expression." --model gpt-6.2-sol --refine-model gpt-6.1-terra --execute-model gpt-6.3-astra --review-model gpt-6.2-astra --team --file clamp.py --apply --open --verify python -B check.py
```

`--open` opens a standalone local HTML dashboard. It refreshes every three seconds while running. Replies appear after each role finishes. Add `--zh` for Chinese labels. The CLI also prints the report path. Requested IDs and provider-reported metadata cannot independently establish which backend served a request. Token totals cover only roles reporting usage and may include cached input.

### Select providers per role

With `--file`, supply a model ID or `provider:ID` for each role. For example, use `--refine-model sta1n:YOUR_ID --review-model aliyun:YOUR_ID`. Use only IDs your provider enables. `--team` requires two or more distinct requested IDs. Keys come from environment variables. Never put them in the task or a tracked file.

| Prefix | Credential | Protocol |
| --- | --- | --- |
| `codex:` or no prefix | Codex CLI login | Ephemeral, read-only CLI in a temporary directory |
| `deepseek:` | `DEEPSEEK_API_KEY` | [Chat Completions](https://api-docs.deepseek.com/) |
| `openai:` | `OPENAI_API_KEY` | Responses API |
| `sta1n:` | `STA1N_API_KEY` | Streaming Chat Completions with a stop event and DONE marker |

The published run used Codex only. Direct API routes are experimental and require compatible model parameters. RelayProof does not retry failed requests or fall back to another model. The CLI or provider may handle its own retries and billing.

Repeat `--file` to select tracked UTF-8 files by exact Git path, up to 48,000 bytes combined. **Every selected file, the task and earlier replies go to the chosen providers.** Only select public or approved content. One exact substring replacement in one selected file is allowed. Review receives original and updated files plus the test exit code. Generated code can be unsafe. Run checks in an isolated environment without secrets. The verifier executes with your own permissions.

![Offline demo showing a failing check stopping review and a passing run reaching review](demo.gif)

## Try it in 30 seconds

From the repository root, run these two commands separately. Both create a temporary Git repository. The roles are scripted, the edits and Python checks are real. No login or model calls are involved.

```sh
python -m relayproof demo --open
python -m relayproof demo --fail
```

The first run exits 0. The second deliberately exits 1 before review. Open the printed report path to inspect the handoffs. The animation replays these examples in reverse order with shortened timing.

## Full checkout mode with Codex CLI

Install from this directory with `python -m pip install .`. For a live run, install [Codex CLI](https://developers.openai.com/codex/cli/), sign in and choose model IDs available on your account. From a clean, trusted Git project root, replace both example IDs and supply your own check.

```sh
relayproof run "Fix the parser's empty-input bug and add a regression test" --model MODEL_ID --review-model SECOND_MODEL_ID --apply --verify python -B -m unittest discover -s tests
```

Put `--verify` last. The remaining arguments form one local command. The command runs directly under **your OS permissions**, outside Codex's sandbox, against the edited checkout. Use a disposable checkout and a trusted test command. Tests should leave Git-visible files unchanged. To see the test output, run the same check manually.

| Role | Access requested | Handoff |
| --- | --- | --- |
| Plan | Read only | Proposed changes and acceptance criteria |
| Refine | Read only | Critique, reasoning for the choice and final plan |
| Execute | Workspace write | Edits and public summary |
| Review | Read only | Inspect the tested files and issue a verdict with evidence |

One model can cover all four roles. Use `--plan-model`, `--refine-model`, `--execute-model` and `--review-model` to select them individually. Each stage uses a fresh ephemeral [codex exec](https://developers.openai.com/codex/noninteractive/) with user configuration ignored. The report shows the requested model ID. Task text, prior handoffs and repository content accessed by Codex may reach the model service and consume quota.

## What counts as a pass?

The checkout starts clean. Execution must create a Git-visible change. RelayProof hashes changed paths, status, file modes and working file contents and checks the fingerprint after verification and review. HEAD must stay fixed. The reviewer must return `PASS` on its first line with supporting text below it. An error stops the run. Review any edits left in the checkout yourself before committing.

The fingerprint excludes ignored files and intermediate changes. It cannot establish authorship, test quality or correctness. Work in a dedicated checkout. One RelayProof run may hold the Git directory's `relayproof.lock` at a time. After a crash check the recorded PID before removing a stale lock.

The local report refreshes during a run. It includes task text and public handoffs. Keep it private and inspect it before sharing. Common token patterns are masked on display, but sensitive content can remain. No account files, workbench install or local proxy are required by the offline demo.

## Development

Run `python -B -m unittest discover -s tests -v`. The suite uses temporary repositories and a simulated model boundary. When reporting an issue, include the OS, Python, Git and Codex versions and the smallest reproducible example. Omit private prompts, credentials and logs.

This independent implementation was inspired by a private multi-role workbench experiment. It uses the Codex CLI as an external program. MIT covers the code in this repository. OpenAI does not sponsor or endorse this project.
