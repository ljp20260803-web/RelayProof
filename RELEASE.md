### 0.7.0 · 项目读取和写入审批

选好项目和任务即可开始。模型可以按需查找文件、搜索内容和补读指定行。默认先给你看修改对比，批准后才写入。另有「帮我批准」和单次任务的「完全访问权限」。在同一窗口可以撤销最近一次写入。

开始后会向所选服务发送任务、部分路径和相关文件片段。补读默认最多增加 2 次模型调用，可设置 0–5 次。敏感项目请先限定文件。内置检查对 Python、JSON 和 TOML 验证语法，对其他文件仅检查非空文本。附带报告为历史示例。

Models can search the selected project and request relevant excerpts. The default mode asks for approval of the combined diff before writing. Smart and single-run full access modes are optional. Undo is available in the same window while files remain unchanged. The default limit allows up to two extra provider calls for lookups.

### 独立桌面版 · Standalone desktop

- **Windows x64** — download and run `RelayProof-Windows-x64.exe`. This community build is unsigned.
- **Linux x86-64** — extract `RelayProof-Linux-x86_64.tar.gz` and run `./RelayProof` in a graphical session. Built on Ubuntu 22.04. The desktop requires a display and compatible system libraries.
- **Python** — install the wheel with Python 3.11+ and Tk, then run `relayproof gui`. The desktop UI is in Chinese.

Use **离线体验** for a local scripted demo. Use **API 连接** to add your own key. OpenAI requests use the Responses API with storage disabled. No Codex CLI, Git or separate Python installation is needed for the native folder workflow with built-in syntax checks. Codex CLI and Git verification remain optional.

Start only in projects you can share with all selected providers. Use 限定文件 to restrict access. The built-in check parses Python, JSON and TOML without executing them. A custom verification command runs with local permissions and needs its own tools. Use trusted, isolated projects. User-supplied estimates cannot cap the provider's actual bill.

[中文指南](https://github.com/ljp20260803-web/RelayProof/blob/v0.7.0/README.zh-CN.md) · [English](https://github.com/ljp20260803-web/RelayProof/blob/v0.7.0/README.md)
