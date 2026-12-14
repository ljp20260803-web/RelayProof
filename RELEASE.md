### 0.5.0 · 按名称选任务，每个阶段可添加多个模型

点击「按名称选任务」搜索本机标题。选择后只带入任务名称和目录，原聊天正文不会自动加载。点「＋」增加同阶段模型，点目录数量可搜索。支持保存组合、限制交接长度、统一写入与多模型独立验收。

Search local task titles. Use + to add multiple models per stage. The desktop now limits handoffs, stages edits in memory, and requires all independent reviewers to approve. Each model row is a separate request. The attached three-model report is from a previous release.

### 独立桌面版 · Standalone desktop

- **Windows x64** — download and run `RelayProof-Windows-x64.exe`. This community build is unsigned.
- **Linux x86-64** — extract `RelayProof-Linux-x86_64.tar.gz` and run `./RelayProof` in a graphical session. Built on Ubuntu 22.04. The desktop requires a display and compatible system libraries.
- **Python** — install the wheel with Python 3.11+ and Tk, then run `relayproof gui`. The desktop UI is in Chinese.

Use **离线体验** for a local scripted demo. Use **API 连接** to add your own key. OpenAI requests use the Responses API with storage disabled. No Codex CLI, Git or separate Python installation is needed for the native folder workflow with built-in syntax checks. Codex CLI and Git verification remain optional.

Select only files you can share with all providers. The built-in check parses Python, JSON and TOML without executing them. A custom verification command runs with local permissions and needs its own tools. Use trusted, isolated projects. User-supplied estimates cannot cap the provider's actual bill.

[中文指南](https://github.com/ljp20260803-web/RelayProof/blob/v0.5.0/README.zh-CN.md) · [English](https://github.com/ljp20260803-web/RelayProof/blob/v0.5.0/README.md)
