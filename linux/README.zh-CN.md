# RelayProof Linux 1.0.0

这是面向 x86-64 图形桌面的公开版，在 Ubuntu 22.04 上构建。需要兼容的 glibc、X11 或 XWayland，以及可用的桌面图形库。使用系统密钥库保存 API 密钥时需要 Secret Service，例如 GNOME Keyring。

## 安装

从 GitHub 发行页下载 `RelayProof-Linux-1.0.0-x86_64.run` 和 `SHA256SUMS.txt`，放在同一目录。用自己的桌面账户在该目录运行以下命令，无需 sudo。

```sh
sha256sum -c SHA256SUMS.txt
sh ./RelayProof-Linux-1.0.0-x86_64.run
```

安装器会在当前用户的数据目录下创建 `relayproof`，默认路径为 `~/.local/share/relayproof`，并添加应用菜单入口。加上 `--no-launch` 可只安装。程序不含 API 密钥，首次使用请在 **API 平台连接** 中添加自己的密钥。

## 继续聊天

点击左侧 **历史协作** 下的一条对话即可继续输入。也可以从 **Codex 任务** 或 **反重力任务** 选择本机任务，在预览中回看最近 12 轮。发送前展开 **发送上下文** 核对将交给模型的内容。回看范围与实际发送范围分别控制。需要在重启后继续时，请勾选 **保存到本机**。

## 从源代码打包

需要 Python 3.11 或更新版本、Tk 和图形运行库。在仓库根目录运行以下命令。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install 'pyinstaller>=6.16,<7' certifi cryptography PyQt5
QT_QPA_PLATFORM=offscreen python -B -m unittest discover -s tests
python -m PyInstaller --clean --noconfirm --onefile --windowed --noupx --name RelayProof --collect-data certifi --paths . linux/entry.py
python linux/package.py dist/RelayProof RelayProof-Linux-1.0.0-x86_64.run
```
