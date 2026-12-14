### 0.4.2 · 跨平台协作

新增阿里云千问 Token Plan 中国站连接，可用三平台预设将独立复审分配给 Kimi。下方实测使用 OpenAI 和 STA1N，未请求阿里云推理。

连接 OpenAI 与 STA1N 后可一键分配角色。支持多行任务、折叠预算和独立验证状态。下方 three-models.html 提供本次公开示例的四次真实回复与本地验证结果。预估数值为请求配额，非实际费用。

Use **跨平台协作** to populate a mixed team. This release adds a multiline task field, collapsible limits and separate evidence for file changes and local verification. The attached three-models.html shows the actual API handoffs and local result. Quota units are not charges.

### 独立桌面版 · Standalone desktop

- **Windows x64** — download and run `RelayProof-Windows-x64.exe`. This community build is unsigned.
- **Linux x86-64** — extract `RelayProof-Linux-x86_64.tar.gz` and run `./RelayProof` in a graphical session. Built on Ubuntu 22.04. The desktop requires a display and compatible system libraries.
- **Python** — install the wheel with Python 3.11+ and Tk, then run `relayproof gui`. The desktop UI is in Chinese.

Use **离线体验** for a local scripted demo. Use **API 连接** to add your own key. OpenAI requests use the Responses API with storage disabled. No Codex CLI, Git or separate Python installation is needed for the native folder workflow with built-in syntax checks. Codex CLI and Git verification remain optional.

Select only files you can share with all providers. The built-in check parses Python, JSON and TOML without executing them. A custom verification command runs with local permissions and needs its own tools. Use trusted, isolated projects. User-supplied estimates cannot cap the provider's actual bill.

[中文指南](https://github.com/ljp20260803-web/RelayProof/blob/v0.4.2/README.zh-CN.md) · [English](https://github.com/ljp20260803-web/RelayProof/blob/v0.4.2/README.md)
