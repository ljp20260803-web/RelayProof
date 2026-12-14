### 0.6.0 · 多轮规划

默认两轮，首轮独立提案，第二轮交叉评议。可改为节省一轮、深度三轮或自定义 1 至 99 轮。全员明确赞成同一份完整方案时，自动跳过余下规划调用。后续复核、执行、验证和检查保持不变。启动前会显示最多调用次数和费用预估，离线体验可演示多轮协作。

Two planning rounds by default, with one-round, three-round and custom modes. Explicit agreement on the same complete proposal ends planning early. The confirmation shows maximum calls and estimated cost. The included three-model HTML transcript predates this feature.

### 独立桌面版 · Standalone desktop

- **Windows x64** — download and run `RelayProof-Windows-x64.exe`. This community build is unsigned.
- **Linux x86-64** — extract `RelayProof-Linux-x86_64.tar.gz` and run `./RelayProof` in a graphical session. Built on Ubuntu 22.04. The desktop requires a display and compatible system libraries.
- **Python** — install the wheel with Python 3.11+ and Tk, then run `relayproof gui`. The desktop UI is in Chinese.

Use **离线体验** for a local scripted demo. Use **API 连接** to add your own key. OpenAI requests use the Responses API with storage disabled. No Codex CLI, Git or separate Python installation is needed for the native folder workflow with built-in syntax checks. Codex CLI and Git verification remain optional.

Select only files you can share with all providers. The built-in check parses Python, JSON and TOML without executing them. A custom verification command runs with local permissions and needs its own tools. Use trusted, isolated projects. User-supplied estimates cannot cap the provider's actual bill.

[中文指南](https://github.com/ljp20260803-web/RelayProof/blob/v0.6.0/README.zh-CN.md) · [English](https://github.com/ljp20260803-web/RelayProof/blob/v0.6.0/README.md)
