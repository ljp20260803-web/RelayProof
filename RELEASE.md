# RelayProof Linux 1.0.0

- 从侧栏继续最近的聊天，或者打开 Codex、反重力任务，回看最近 12 轮消息。发送前可以单独核对和编辑上下文。
- 修复短消息气泡被拉高的问题，长消息可自动换行。支持切换模型和调整推理强度。
- 改进模型目录的代理连接、重试和本地缓存。生成请求只在确认尚未发送的握手失败时重试。
- 在项目中按需读取文件，默认先审阅差异再批准写入。请确认发送范围，慎用自定义验证命令。

**Linux x86-64** · 下载同一发行版的 `.run` 和 `SHA256SUMS.txt`，在下载目录执行以下命令。普通桌面用户即可安装，无需 sudo。公开版不附带 API 密钥。

```sh
sha256sum -c SHA256SUMS.txt
sh ./RelayProof-Linux-1.0.0-x86_64.run
```

[中文使用说明](https://github.com/ljp20260803-web/RelayProof/blob/v1.0.0/linux/README.zh-CN.md) · [Windows 旧版 0.7.0](https://github.com/ljp20260803-web/RelayProof/releases/tag/v0.7.0)

Linux desktop release for x86-64, built on Ubuntu 22.04. Resume chats from the sidebar, preview recent messages separately from the context sent to the model, and review proposed edits. Run the commands above in a graphical session and configure your own API keys.
