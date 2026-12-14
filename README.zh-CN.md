# RelayProof

[English](README.md) · Windows · Linux · MIT

RelayProof 把一次代码修改分成规划、润色、执行、检查四步。只有执行产生了可核对的文件变化，而且你指定的命令运行成功，检查者才会接手。打开本地 HTML 报告就能看到每个角色的公开发言、改动路径、内容指纹和验证退出码。

[![跨平台测试](https://github.com/ljp20260803-web/RelayProof/actions/workflows/checks.yml/badge.svg)](https://github.com/ljp20260803-web/RelayProof/actions/workflows/checks.yml)

## Windows 和 Linux 独立版 · 0.6.0

[Windows x64](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.6.0/RelayProof-Windows-x64.exe) · [Linux x86-64](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.6.0/RelayProof-Linux-x86_64.tar.gz) · [校验值](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.6.0/SHA256SUMS.txt)

Windows 直接运行 EXE，当前版本未签名。Linux 解压后在图形桌面运行 `./RelayProof`。Linux 包在 Ubuntu 22.04 构建，面向兼容的 glibc 环境，需 X11 或 XWayland。两个桌面包均内置 Python、Tk 与证书。使用普通文件夹及内置检查时无需安装 Codex、Git 或额外的 Python。

### 按任务名选择，按阶段添加模型

点击 **按名称选任务** 搜索本机 Codex 任务标题、曾用名和已保存的 RelayProof 任务。选择后只带入名称和目录，请填写本次要求，选取允许分享和修改的文件。此操作不读取 Codex 聊天正文，也不会发送请求。执行前可核对调用次数和文件大小。原聊天中的要求需要自行补充。

每个阶段点 **＋** 添加模型，点 **－** 删除增补行。每行可以独立换平台。点 **选 · 数量** 搜索，普通下拉始终保留完整目录。**保存组合** 在本机保存模型和平台，下次打开自动恢复。**我的组合** 可随时恢复。预设会替换当前各行。请先确认所选模型支持文本请求。

### 规划轮数

| 模式 | 最多轮数 | 规划方式 |
| --- | --- | --- |
| 节省 | 1 | 按行补充前面的建议 |
| 标准（默认） | 2 | 首轮独立提案，第二轮交叉评议 |
| 深度 | 3 | 第三轮尝试形成共同方案 |
| 自定义 | 1–99 | 按选定轮数执行，同样适用提前结束规则 |

多轮时每位规划者只看上一轮的同一组方案节选。若所有规划者明确同意同一个未截短的方案并说明理由，剩余规划轮次会跳过，不再调用。单个规划者在首轮后做自查。达到轮数上限仍有分歧时，由方案复核处理。后续的执行、验证与独立检查仍需完成。点击 **保存组合** 同时保存轮数，旧组合默认为标准。点击 **离线体验** 可用两个模拟角色测试此设置。

每位规划者每轮调用一次，其余每行调用一次。例如 3 位规划者、2 轮和另外 3 行，最多 9 次调用。启动前按最大次数核对预估费用。每次交接最多 1200 字符，规划阶段按人数分配，后续阶段通常保留最近 4 条节选。每次仍发送任务和所选文件，独立复审只看任务、变更文件前后版本和验证信息。手动带入的历史摘要另限 1200 字符。执行模型依次处理内存草稿，最后统一写入，再运行一次验证。独立检查者都给出带依据的 PASS 才算通过。原有三模型 HTML 示例来自先前版本。

### 一键选择跨平台组合

**三平台 · 阿里云复审** 另接入阿里云千问 Token Plan 中国站（环境变量 ALIYUN_API_KEY，前缀 aliyun:），由 Kimi K3.1 Pro 进行最后复审。请使用该服务的专用密钥。可为任一角色独立切换阿里云模型。

配置 OpenAI 与 STA1N 后，点 **跨平台协作** 可填入四个角色。点 **仅 OpenAI** 可切回单一平台。右侧用不同颜色区分模型发言、实际改动和本机验证，顶部单独显示退出码。展开 **预算与估价** 可设置按次预估及 Token 上限。估价为 0 仍可能收费。开启 Token 限制后，接口用量缺失或输出为零会阻止后续请求。

[下载本次实测报告](https://github.com/ljp20260803-web/RelayProof/releases/download/v0.6.0/three-models.html) · [仓库副本](examples/three-models.html)。STA1N Gemini 4 Carbon High 提出计划，Claude Sonnet 5.5 指出手算不能充当实测，官方 GPT-4.1 mini 返回修改，程序写入文件并跑完 7 项断言，官方 GPT-4o mini 给出通过结论。报告保留各模型原话，包括不准确的陈述。每次请求按 1 个配额单位记录，不能推算账单。网关返回的 Gemini 名称省略了 High，Claude 输出用量为零。

个人配置可使用与程序同目录的加密文件 `RelayProof.rpk`。已有三把密钥时优先使用现有值，否则启动时输入独立解锁码，仅在本次进程载入。请将配置与解锁码分开保管，切勿分享。公开包不含个人配置。

### 第一次使用

1. 点击 **离线体验**，用预设角色修改并检查一个临时 JSON 文件，无需账号。
2. 点击 **API 连接**，选择平台并输入本人的密钥。默认使用 OpenAI 官方 Responses API，设置 `store: false`。API 费用独立于 ChatGPT 订阅，启动前请核对价格及模型权限。
3. 选择项目目录和一个或多个 UTF-8 文件，总计不超过 48,000 字节。所选文件都会发送给所选模型服务，也都允许修改。每次最多 16 处精确替换，全部校验后才写入。默认只比较所选内容，需要完整工作区校验时勾选 Git。
4. **内置语法检查**支持 Python、JSON、TOML，只验证语法。需要验证功能时，请改填可信命令，例如 `python -B check.py`。命令直接以本机权限在项目目录执行，依赖相应工具。建议使用隔离环境。窗口右侧能看到各角色公开回复、修改、验证和结论。

默认仅会话内使用密钥。可选保存方式为 Windows 当前用户 DPAPI 或 Linux 系统密钥环。Linux 需要安装提供 `secret-tool` 的 libsecret 工具并解锁密钥环，然后选择 **读取已保存**。没有系统密钥环仍可使用会话模式。发布包不含任何账号和密钥。

勾选 **在本机保存本次协作** 后，程序把报告和摘要存入用户目录。报告可能包含源码和任务内容。未勾选时，报告仅写入临时目录，保留至清理。选择 **上次协作** 可预览同目录最近一次已保存的摘要，编辑并确认后才会发送给下一次任务。

命令行使用 `--folder --file 路径` 进入免 Git 模式，仍需提供验证命令。模型写为 `openai:模型ID` 可直连官方 API，无前缀沿用 Codex CLI。实测中，GPT-4.1 mini 和 GPT-4o mini 在清空可执行程序搜索路径的情况下直接通过 API 完成了公开示例，使用指定路径的 Python 运行通过 7 项功能检查。

## 历史版本 · 0.3.0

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
