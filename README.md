# RelayProof

[简体中文](README.zh-CN.md) · Python 3.11+ · Git · MIT

RelayProof runs a four-stage code change with Codex CLI. A reviewer gets the handoffs only after Git sees an edit and your verification command exits successfully. A local HTML timeline shows each role's public response, changed paths, a content fingerprint and the test exit code.

![Offline demo showing a failing check stopping review and a passing run reaching review](demo.gif)

## Try it in 30 seconds

From the repository root, run these two commands separately. Both create a temporary Git repository. The roles are scripted, the edits and Python checks are real. No login or model calls are involved.

```sh
python -m relayproof demo
python -m relayproof demo --fail
```

The first run exits 0. The second deliberately exits 1 before review. Open the printed report path to inspect the handoffs. The animation replays these examples in reverse order with shortened timing.

## Use it on a project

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
