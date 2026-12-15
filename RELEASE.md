# RelayProof 1.0.0 · Windows / Linux

- 从侧栏继续最近的聊天，或者打开 Codex、反重力任务，回看最近 12 轮消息。发送前可以单独核对和编辑上下文。
- 修复短消息气泡被拉高的问题，长消息可自动换行。支持切换模型和调整推理强度。
- 改进模型目录的代理连接、重试和本地缓存。生成请求只在确认尚未发送的握手失败时重试。
- 在项目中按需读取文件，默认先审阅差异再批准写入。请确认发送范围，慎用自定义验证命令。

**Windows x64** · 下载 [RelayProof-Windows-1.0.0-x64.exe](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.0/RelayProof-Windows-1.0.0-x64.exe) 后双击运行，无需安装 Python 或 Qt。可在 PowerShell 中运行 `Get-FileHash .\RelayProof-Windows-1.0.0-x64.exe -Algorithm SHA256`，与 [SHA256SUMS-Windows.txt](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.0/SHA256SUMS-Windows.txt) 核对。首次使用请在 **API 平台连接** 中添加自己的密钥。

**Linux x86-64** · 下载同一发行版的 `.run` 和 `SHA256SUMS.txt`，在下载目录执行以下命令。普通桌面用户即可安装，无需 sudo。公开版不附带 API 密钥。

```sh
sha256sum -c SHA256SUMS.txt
sh ./RelayProof-Linux-1.0.0-x86_64.run
```

[Linux 中文使用说明](https://github.com/ljp20260803-web/RelayProof/blob/v1.0.0/linux/README.zh-CN.md)

Windows x64 and Linux x86-64 desktop release. On Windows, run the standalone EXE. The Linux installer was built on Ubuntu 22.04. Resume chats from the sidebar, preview recent messages separately from the context sent to the model, and review proposed edits. Both builds require your own API keys.
