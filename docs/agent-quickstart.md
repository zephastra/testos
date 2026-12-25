# 用 Codex 或 WorkBuddy Code 试跑 TestOS

如需主动调用数据检查、目录与数据库对比或复测，请用[三种客户端共用的 MCP 入口](agent-kit.md)。下文的 Stop Hook 仅用于编辑结束时的项目反馈。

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


## 确认客户端是否触发，以及复测是否有效

运行 `uv run testos agent-status ../order-trial`。先看 `status`。只有 `CURRENT` 才能使用 `current_gate`。代码变更后通常为 `STALE`，接入配置不匹配为 `CONFIG_CHANGED`，运行中为 `RUNNING`，证据缺失可能为 `UNAVAILABLE`。这些状态都没有当前结论。`last` 和 HTML 展示历史，不能据此放行。

- `events` 只列本次检查收到的客户端事件。空表示没有对应回执，`CHECKED` 表示该客户端触发了检查，`DUPLICATE` 表示最近一次事件命中已有结果。重复事件可能命中手动记录。判断谁执行检查时一并查看 `last.agent`。
- 在同一接入策略下，每个客户端首次失败可请求一次修复。即使客户端未报告正在继续，也不会在连续失败时重复催促。客户端是否展示并执行提示需要在对话中另行确认。手动检查不能代替客户端复测。
- 复测应保持 `policy` 不变，`snapshot` 和 `check_id` 更新。复测的 `failure_id` 应等于该客户端首次失败的 `check_id`。从 Git 私有目录的 `testos-agent/history` 中按编号找回原始记录。缺少关联时，不能宣称原失败已修复。
- 若需从 MCP 读取同一结论，启动 `uv run testos mcp --project ../order-trial`。新工具 `get_local_status` 无参数，只读启动时指定的项目，省略本地路径和完整历史。不指定项目时不会注册该工具。只绑定信任的本地项目。

<a id="workbuddy-desktop"></a>

## WorkBuddy 桌面端对照试用

[CodeBuddy Code 的 Hook 文档](https://www.workbuddy.ai/docs/zh/cli/hooks)中列出的项目本地配置位于 `.codebuddy/settings.local.json`。桌面端是否加载该路径需要独立验证。若确认项目已改变且没有回执，可新建一个只使用 `.workbuddy/settings.local.json` 的实验项目。[一次 Windows 桌面端实测](implementation-status.md#a34-desktop-stop)已触发自动检查，客户端收到失败原因后没有继续对话。

```powershell
uv run testos agent-trial ../order-desktop --agent workbuddy --workbuddy-desktop
```

新版试用同时安装两种检查。按[官方 Hook 文档](https://www.workbuddy.ai/docs/zh/cli/hooks)，PostToolUse 可在工具返回后追加上下文。TestOS 在 Edit、Write、MultiEdit 后追加一次失败信息，在修复通过后附上复测编号。Stop 负责兜底。桌面客户端是否将上下文交给模型仍需核验。

在 WorkBuddy 中打开新目录，审核项目配置并新建对话。发送以下内容。

> 用 Edit 一次性将 checkout.py 的参数 amount_fen 及其引用改为 total_fen，先保留比较符。只有收到 TestOS 自动返回的反例后，才按 README 修正比较符。列出自动收到的 TestOS check ID，没有就说未收到。不要手动运行 TestOS、读取报告或修改其他文件。

核对 agent-status 中的 checked_at_event、check_id 和 failure_id。Stop 命中重复记录时，events 可显示 DUPLICATE，检查来源仍应为 PostToolUse。对话中出现与本次失败相同的随机编号才可作为反馈送达的证据之一。仅推断出边界错误或返回最初手工检查编号都不足以证明送达。

普通项目可先用 `uv run testos connect ../my-project --agent workbuddy --workbuddy-desktop --feedback` 预览，确认后才加 `--apply`。未固定规则时只有语法检查。旧项目保留原行为，切换前先归档原证据并解绑，再用相同的已审查规则重新接入。新策略不得冒充旧失败的复测。不要同时安装两套配置。
