# RelayProof

[English](README.md) · Python 3.11 及以上 · Git · MIT

RelayProof 把一次代码修改分成规划、润色、执行、检查四步。只有执行产生了 Git 可见的文件变化，而且你指定的命令运行成功，检查者才会接手。打开本地 HTML 报告就能看到每个角色的公开发言、改动路径、内容指纹和验证退出码。

[![跨平台测试](https://github.com/ljp20260803-web/RelayProof/actions/workflows/checks.yml/badge.svg)](https://github.com/ljp20260803-web/RelayProof/actions/workflows/checks.yml)

## 0.3.0 独立桌面窗口

从[发布页](https://github.com/ljp20260803-web/RelayProof/releases/tag/v0.3.0)下载后执行 `python -m pip install ./relayproof-0.3.0-py3-none-any.whl`，或在仓库根目录执行 `python -m pip install .`。运行 **`relayproof gui`** 打开中文窗口。桌面功能需要带 Tk 的 Python，命令行不依赖 Tk。

1. 选择干净的 Git 仓库和一个已跟踪的 UTF-8 文件。填写任务及可信的验证命令，格式为 JSON 数组，例如 `["python", "-B", "check.py"]`。
2. 按角色选择平台，输入关键词后展开列表筛选模型，也可手动输入模型 ID。Codex 读取本机 CLI 目录，STA1N 读取公开价格目录。其他平台读取目录需要相应环境变量。目录可见性并不保证调用权限。
3. 用同一单位填写每次调用的预估费用和总上限。确认后可在同一窗口查看每个角色的公开发言和检查结果。点击停止会阻止后续请求，当前步骤会先完成，已写入的改动会保留。

### 跨厂商实测

[下载完整 HTML 记录](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.3.0/cross-provider.html)，或打开[仓库副本](examples/cross-provider.html)。STA1N 上的 Gemini 4 Carbon High 规划，Claude Sonnet 5.5 复核并提醒保留混合换行符。Codex CLI 请求 GPT-6.3 Astra 提交替换内容，程序写入后通过 7 项检查，GPT-6.2 Astra 独立检查通过。

网关返回的 Gemini 标识省略了 High。Claude 回复内容完整，但接口把输出 Token 记为零。报告保留了原始统计，数字可能不完整，不能据此确认后端身份或实际费用。

### 预算与停止条件

指定文件模式下，在 `--verify` 前加 `--budget 0.53 --rates 0.38 0.15 0 0 --token-limit 60000`。示例价格依次对应规划、复核、执行、检查，请按实际计费方式修改。订阅服务不计算额外按次费用时可填 0。

- 四次预估总额超过上限时，在首次请求前阻止运行。程序不读余额或账单，无法限制供应商按量计费的最终扣款。
- Token 限制根据每次回复后的输入和输出用量检查，单次可能超额。启用后，用量缺失或异常时停止。设为 0 可关闭。
- 本次跨厂商报告仅使用按次预估。如果开启 Token 限制，会在 Claude 回复后因统计异常停止。

## 查看四个模型的实际协作

[下载本次真实报告](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.2.0/clamp-run.html)，或在本机打开 [examples/clamp-run.html](examples/clamp-run.html)。这次用 Codex CLI 分别请求四个模型。原始函数未通过测试，执行者提交了一处精确替换，程序写入后通过 7 项边界检查。检查者对照新旧内容和测试退出码，给出通过依据。

用 `python -m pip install .` 安装后，把 [clamp.py](examples/clamp.py) 和 [check.py](examples/check.py) 单独复制到临时目录，在那里初始化 Git 并提交两个文件。先执行 `python -B check.py` 确认失败。登录 Codex CLI 后按账号权限替换下方模型 ID。实际调用会消耗额度。

```sh
relayproof run "修复 clamp.py 中闭区间的取值逻辑，假定 low <= high，只改 return 表达式" --model gpt-6.2-sol --refine-model gpt-6.1-terra --execute-model gpt-6.3-astra --review-model gpt-6.2-astra --team --file clamp.py --apply --open --zh --verify python -B check.py
```

`--open --zh` 打开中文本地看板，运行时每 3 秒刷新。每个角色完成后显示公开回复、已接收的上游发言来源、耗时和可用的 Token 统计。终端也会打印 HTML 路径。模型 ID 和接口返回值无法独立证明后端实际使用的模型。统计只包含上报用量的角色，可能包含缓存输入。

### 按角色选择平台

指定 `--file` 后，模型可用 `平台:模型ID` 格式，例如 `--refine-model claude:你的模型ID --review-model gemini:你的模型ID`。开启 `--team` 要求至少两个不同的模型 ID。请只通过环境变量提供接口密钥。

| 平台前缀 | 认证方式 |
| --- | --- |
| `codex:` 或无前缀 | Codex CLI 登录账号，在临时目录使用只读模式 |
| `gemini:` | `GEMINI_API_KEY` |
| `claude:` | `ANTHROPIC_API_KEY` |
| `deepseek:` | `DEEPSEEK_API_KEY` |
| `openai:` | `OPENAI_API_KEY` |
| `sta1n:` | `STA1N_API_KEY`，使用流式请求，缺少结束标记会停止 |

本次公开实测使用 Codex。其他平台的兼容接口仍属实验功能，需要模型支持对应请求参数。RelayProof 不自动重试或切换到备用模型。CLI 和供应商可能另有重试及计费规则。

可重复指定 `--file`，使用 Git 记录的精确路径。只支持已跟踪的 UTF-8 文件，总计最多 48,000 字节。**所有选中文件、任务和前序回复都会发送给所选模型服务。** 仅选择可分享的内容。执行者只能在选中文件之一进行一次唯一匹配的文本替换。检查者收到原文、新内容和验证退出码。模型生成的代码存在风险，请在无敏感凭据的隔离环境中测试。验证命令使用你的本机权限。

![演示一次测试失败后停止的任务，以及一次通过检查的任务](demo.gif)

## 离线体验

在项目根目录分别运行以下命令。每次演示都会创建临时 Git 仓库，按脚本模拟角色发言，实际修改样例文件并运行 Python 检查。无需登录或调用模型。

```sh
python -m relayproof demo --open --zh
python -m relayproof demo --fail
```

第一条命令退出码为 0。第二条故意把加法写成乘法，验证失败后退出码为 1，流程在检查阶段之前停止。终端会打印报告路径。上方动画先展示失败再展示通过，播放时间经过压缩。

## 使用 Codex CLI 操作整个项目

在本目录执行 `python -m pip install .`。安装并登录 [Codex CLI](https://developers.openai.com/codex/cli/)，选择账号可用的模型。进入可信且工作区干净的 Git 项目根目录，替换下方模型名和测试命令。

```sh
relayproof run "修复解析器处理空输入时报错的问题，补充回归测试" --model MODEL_ID --review-model SECOND_MODEL_ID --apply --verify python -B -m unittest discover -s tests
```

把 `--verify` 放在最后，后续内容是要运行的程序和参数。该命令在 Codex 沙箱外使用**当前系统用户的权限**运行，执行的代码可能已被模型修改。建议使用独立的临时检出目录和可信测试命令。测试应避免改变 Git 可见的文件。需要查看完整输出时可单独复跑测试命令。

| 角色 | 请求的权限 | 交接内容 |
| --- | --- | --- |
| 规划 | 只读 | 方案和验收条件 |
| 润色 | 只读 | 对初案的意见、取舍及定稿 |
| 执行 | 工作区可写 | 实际文件修改和说明 |
| 检查 | 只读 | 对照改动与验证结果，给出结论和依据 |

四个角色可以共用一个模型。也可用 `--plan-model`、`--refine-model`、`--execute-model`、`--review-model` 分别指定。每个角色使用独立的临时 Codex 会话，忽略用户配置。报告显示请求的模型名。任务、前序发言及模型访问的项目内容可能发送给模型服务，并消耗额度。

## 通过条件

任务开始时工作区必须干净。执行后必须有可见改动。程序对变动路径、状态、文件模式和工作区内容计算指纹，验证和检查结束时再次比对，并核对 HEAD。检查者须在第一行给出 `PASS`，后续列出证据。失败时停止，保留工作区改动供你审查。

指纹不覆盖 Git 忽略的文件和阶段中的临时变化，无法证明修改者身份、测试质量或程序正确性。每个检出目录同时只允许运行一个任务。若进程崩溃，先核实 Git 目录中 `relayproof.lock` 记录的进程号再处理遗留锁。

本地报告会在运行期间刷新，包含任务及公开发言。分享前请人工检查，常见令牌格式会被遮盖，其他敏感信息仍可能出现。

## 开发与反馈

运行 `python -B -m unittest discover -s tests -v`。测试使用临时仓库和模拟模型接口。反馈问题请附系统、Python、Git、Codex 版本和最小复现步骤，移除私人提示词、凭据和日志。

项目灵感来自私有工作台的多角色协作实验，代码独立编写，以外部程序方式调用 Codex CLI。仓库代码采用 MIT 许可证。项目由社区独立维护。
