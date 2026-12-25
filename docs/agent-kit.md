# 用 Codex、WorkBuddy 或 OpenClaw 调用 TestOS

适用范围为本机的 [JSON、CSV、受限 GET 与隔离脚本](extensions.md#data-agent)，以及本文的目录、SQLite 和并发结果检查。开发助手只负责选择何时调用、解释证据和提出修复。操作员在客户端之外批准一次测试。使用可信的本地环境，保护配置和凭据目录，助手不应获得审批终端、测试基准或记录目录的写权限。

## 第一次试用

请在本机的 TestOS 仓库根目录运行以下命令。需要 Python 3.12、uv 和一个尚不存在的会话目录。首次获取开发版可运行 `git clone --branch dev/next https://github.com/zephastra/testos.git`，然后进入 testos 目录。安装依赖后，示例仅比较两份本机 CSV。使用客户端里的模型时可能消耗其额度。

```powershell
uv sync --locked --all-packages --extra mcp
New-Item -ItemType Directory -Path testos-results -Force | Out-Null
uv run --no-sync testos agent-kit examples/data-checks/export.json testos-results/first
```

核对两个文件、字段、唯一键和授权内容。示例特意让两行的金额互换，合计保持不变。确认后在本机把 APPROVAL_DIGEST 替换为上一步的 approval_digest。也可以用已经安装的 testos 直接运行。

```powershell
uv run --no-sync testos agent-kit examples/data-checks/export.json testos-results/first --approve APPROVAL_DIGEST
```

选择一个客户端。仅合并生成文件中的 testos 条目，保留现有服务器配置。检查客户端信任提示并重载连接。文件包含本机绝对路径和单次授权信息，请勿发给他人、提交到 Git 或粘贴进模型对话。远程托管的客户端需要能在运行 TestOS 的同一台机器启动标准输入输出进程。

| 客户端 | 取用的文件 | 配置位置 |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | codex.toml | config.toml 中的 `[mcp_servers.testos]`，用 `codex mcp list` 核对 |
| [WorkBuddy](https://open.workbuddy.cn/docs/connector) | workbuddy.json | 本地 MCP 配置的 `mcpServers.testos`。仅支持手动填表时选 stdio，复制 command 和 args 数组，保留每个参数的边界 |
| [OpenClaw](https://docs.openclaw.ai/tools/mcp) | openclaw.json | openclaw.json 中的 `mcp.servers.testos`，用 `openclaw mcp probe testos --json` 核对 |

在助手中发送下面这句话。客户端可能给工具名称加上 testos 前缀。

> 请用 TestOS 查看我已批准的测试。可以运行就运行一次，然后取回结果。告诉我失败位置和建议修复。不要修改预期、授权或测试记录。

| 工具 | 作用 |
| --- | --- |
| inspect_test | 查询本次计划摘要、可用状态、有效期和上一次结果摘要 |
| run_test | 执行唯一一次获批的测试。完成后再次调用会核对并返回缓存凭据 |
| test_result | 断线后重读已核对的结果，不会发起测试 |

本例应得到 **BLOCK**，变化位置为第 1、2 条数据。三个配置共用一次机会，首次执行需在批准后 10 分钟内开始。过期须新建目录并重新批准。若出现 CLAIMED_UNKNOWN，原进程可能尚在运行或中断，先用 test_result 核实，排除待清理状态后再决定是否重新授权。INCONCLUSIVE 无法证明通过。工具不接受外部地址、命令、路径或输入值。默认结果包含计数、差异位置和摘要，详细文件名只保留在本机。

## 修复并复测

开发助手可根据差异在其已有权限内提出修复。对于带源码清单的隔离任务，也可用 [data-agent](extensions.md#data-agent) 单独审核可分享的公开源码。先预览具体内容，再在带有 `--offer` 的同一命令上追加 `--clients testos-results/proposal-config`，把生成的同名 testos 条目临时替换到所选客户端。提议会话只接受一次编辑草案。使用 `--patch` 导出供人审查的补丁，无自动应用权限。普通导出与状态检查无源码读取或补丁能力。

在工作副本修正程序并重新产生候选输出，保留原始失败和独立基准。重新核实授权时请将预览中的 parent 与原来的 receipt 比对。两次调用均使用相同的尚未创建的新目录。

```powershell
uv run --no-sync testos agent-retest testos-results/first testos-results/second
uv run --no-sync testos agent-retest testos-results/first testos-results/second --approve APPROVAL_DIGEST
```

替换客户端中的 testos 条目并重载。原连接仍只指向旧结果。用 `testos data-result testos-results/first/result RECEIPT` 可在本机离线核对原数据凭据。状态检查使用 `testos state-result`。移除 testos 条目即可断开，保留原凭据与已消耗标记。

## 目录、数据库与并发检查

将以下内容保存为 plan.json。expected 是独立准备的预期树，actual 是受测工具产生的实际树，两者是 plan.json 旁不同的目录。仅检查文件时去掉 database 和 keys。每个目录最多 512 项、16 MiB、12 层子目录。比较相对路径、空目录和文件内容，忽略时间与权限，拒绝链接、多硬链接及空基准。结果只涉及最终状态，过程中创建又删除的文件不在覆盖范围内。

```json
{
  "format": "state-check/1",
  "reference": "expected",
  "candidate": "actual",
  "database": "output.sqlite",
  "keys": {"accounts": ["id"], "operations": ["id"]}
}
```

指定数据库时，两侧都应有已关闭、无旁路日志的 SQLite 回滚日志格式副本。逐表声明非空唯一键，可用复合键。最多 32 张普通表、总计 5 万行。内存副本中检查完整性、外键、结构、每个键的所有列值及类型。未声明的表、重复键、不可读或变化的副本均不能获得通过。其他文件仍按内容检查。可用 `testos state-check plan.json testos-results/result` 预览，再用 `--approve DIGEST` 本机检查，或将该计划交给 agent-kit。

并发检查在计划中增加 `"workers": 2`。由项目方在获准的隔离测试程序中调用以下接口，独立准备正确的最终状态，在两个操作后分别核对业务记录和操作流水。先用全新的测试目录，待检查完成后按项目环境管理约定恢复副本。

```python
from pathlib import Path
from testos_cli.state_check import record_batch

# submit_once(worker_id) is supplied by the trusted local test harness.
# Return after completion. Raise on a failed operation. Set a timeout in the client.
record_batch(Path("actual"), 2, submit_once, Path("batch.json"))
```

该函数会实际并发调用传入的函数 2–8 次，必须自行确认目标、写权限和复位方案。助手不能从 MCP 提交函数。观测器使用同一进程高精度时钟，记录每次调用起止、完成状态和最终目录摘要。操作未真正重叠、证据缺失、操作异常或目录摘要不匹配均不能判通过。重叠表示客户端调用窗口有交集，数据库内部可能串行。该检查不推断容量、不同用户身份或全机无副作用。历史轨迹由可信测试人员单独保留，复测时须为新一批操作保留新的 batch.json。
