# RelayProof 1.0.1 · Windows x64

修复 Windows 自动审批将普通文件识别为可执行脚本的问题。「请求批准」仍是默认选项。「自动批准 · 拦截风险」会检查脚本后缀、系统 PATHEXT 和解释器声明。构建配置、新建、删除、重命名及大范围改动仍需审批。

**Windows x64** · 下载 [RelayProof-Windows-1.0.1-x64.exe](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.1/RelayProof-Windows-1.0.1-x64.exe) 后双击运行，无需安装 Python 或 Qt。可在 PowerShell 中运行 `Get-FileHash .\RelayProof-Windows-1.0.1-x64.exe -Algorithm SHA256`，与 [SHA256SUMS-Windows.txt](https://github.com/ljp20260803-web/RelayProof/releases/download/v1.0.1/SHA256SUMS-Windows.txt) 核对。首次使用请在 **API 平台连接** 中添加自己的密钥。

公开版未签名，不含私人密钥。Linux 用户继续使用 [1.0.0 发行版](https://github.com/ljp20260803-web/RelayProof/releases/tag/v1.0.0)。

Windows automatic approval now distinguishes ordinary edits from executable scripts. The default manual approval mode and Linux execution checks are unchanged.
