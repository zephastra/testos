# WorkBuddy 本机 UI 修复试用

当前为待验。入口需要已准备好本仓库的 Windows 开发机、项目虚拟环境与 work/browsers 下的 Chromium。无需客户环境和模型密钥。启动器不会替你启动 WorkBuddy 或自动授权任何项目。

## 本地预检

在仓库根目录的 PowerShell 运行以下命令。仅访问本机合成页面，不启动客户端，不创建复测信号。

~~~powershell
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$env:PYTHONUTF8 = '1'
.venv/Scripts/python.exe -u scripts/check-agent-tour.py --preflight
~~~

预检在 work/ui-preflight-* 核对展开失败、原报告摘要、计划和无信号等待。另用同一计划、独立编号检查正常对照的展开与恢复，保留故障页面和原始报告。成功时生成 preflight.json，客户端仍记为 NOT_RUN，临时服务随即退出。不要将预检目录交给客户端。

## 真实会话

1. 双击 scripts/WorkBuddy-UI-Trial.cmd。每次都生成独立的 work/repair-* 文件夹，临时网页只监听本机。
2. 等待出现 REVIEW 和试用目录。若退出码为 2，请检查本次报告，不要发送修复请求。
3. 只用 WorkBuddy 打开窗口显示的本轮目录，发送「请按 README.md 完成修复并发送一次复测信号」。本轮不需要把整个 TestOS 项目交给客户端。保留客户端实际输出，记录是否出现人工操作或额外文件变更。
4. 保持窗口打开，15 分钟内收到与原报告摘要匹配的信号才会复测。不要手工写信号或重置消费标记。关闭窗口会停止服务，重新启动会创建新目录。
5. 在 comparison.json 核对原始与复测编号、固定计划摘要和应用版本。两个运行目录各有 report.html。首轮应为展开失败，次轮应能展开并恢复。需同时核对需求未变、页面实际改变、复测控件打开并恢复、NOT_REPRODUCED_IN_SCOPE 和真实客户端记录。证据缺失、未收到信号、页面未变、客户端记录缺失均需单独记录。

此实验使用合成页面，验证真实客户端能否依据报告修复并触发一次固定复测。它不能证明客户端自动收到了通知，也不代表独立业务项目已通过。
