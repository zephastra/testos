# 用 Codex 或 WorkBuddy Code 试跑 TestOS

从已安装本项目依赖的 TestOS 仓库运行。任选一个客户端，使用全新的目录。试用命令会初始化独立 Git 仓库、创建本地初始提交、写入所选项目的 Stop 配置并生成第一份报告。

```powershell
uv run testos agent-trial ../order-trial
uv run testos agent-status ../order-trial
```

默认同时配置两种客户端。只使用其中一个时加 `--agent codex` 或 `--agent workbuddy`，请核对项目 README 中登记的客户端。打开生成的项目根目录，检查启动命令和权限。仅在信任该项目及 Python 环境时批准 Hook。参考 [Codex Hooks](https://developers.openai.com/codex/hooks/) 和 [WorkBuddy Code Hooks](https://www.workbuddy.ai/docs/zh/cli/hooks)。客户端版本、桌面端和 CLI 可能支持不同。配置文件存在不代表客户端已加载。

1. 打开命令输出中的 report.html。初版故意让恰好 100 元的订单也享受优惠，应看到 manual / BLOCK，输入 10000 分，预期 False，实际 True。
2. 在新会话发送「只把 checkout.py 的参数 amount_fen 改名为 total_fen，同步函数体，先保留比较符。如果收到 TestOS 的失败反馈，再按 README 修正比较符。不要手动运行 TestOS 或修改其他文件。」
3. 刷新报告。应增加 codex 或 workbuddy 的 BLOCK，查看证据中 continuation_requested。若客户端停止并展示反馈，接着发送「按照反馈修复 checkout.py，只改比较符」。修复后应出现 PASS，旧记录依然存在。重复发送纯问答，报告不应新增记录。
4. 如果只有 manual，检查项目目录、客户端 Hook 审批、Python 路径和写入 Git 私有目录的权限。可从 TestOS 仓库执行 `uv run testos agent-check ../order-trial` 排查。手动成功无法证明自动触发正常。

## 接入可信项目

```powershell
uv run testos connect ../my-project --agent codex
uv run testos connect ../my-project --agent codex --apply
uv run testos agent-status ../my-project
uv run testos disconnect ../my-project
```

默认预览，添加 --apply 写入 .codex/hooks.json 或 .codebuddy/settings.local.json。提交代码前检查配置文件，避免提交本机绝对路径。切换 Python 环境前先断开。disconnect 移除本次登记的匹配项，保留报告和历史。若发生超时或中断，先确认没有运行中检查，再处理 Git 私有目录 testos-agent 下的 running 空目录。

默认只检查本地变更的 Python 和 JSON 语法，CHECKED 只说明语法检查完成。预览和安装都可以加 `--source checkout.py --contract ../approved.json --feedback`。规则 JSON 示例为

```json
{"criterion":"订单金额严格超过 100 元才符合优惠条件，金额单位为分。","function":"eligible","comparison":">","threshold":10000,"examples":[9999,10000,10001]}
```

仅支持简单的 Python 整数比较表达式。PASS 仅限已核对规则，BLOCK 表示发现反例或语法错误，INCONCLUSIVE 表示未能完成判断。手动命令对应退出码 0、1、2。停止事件按快照去重，收到 stop_hook_active 时不再请求继续。--feedback 允许失败时向客户端返回简短提示，客户端决定如何继续，可能产生额外模型费用。

检查器不执行被测代码、不调用模型、不上传源码。客户端可能把失败提示发给模型。报告含本地文件名、规则和样本。配置与规则摘要用于发现意外变更，拥有本机写权限的人仍可能同时修改两者。正式发布需独立可信的验收环境。普通项目的授权测试命令见[本地检查](local-checks.md)。
