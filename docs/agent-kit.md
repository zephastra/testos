# 用 Codex、WorkBuddy 或 OpenClaw 调用 TestOS

操作员在客户端之外批准一次测试。使用可信的本地环境，保护配置和凭据目录，助手不应获得审批终端、测试基准或记录目录的写权限。另见[JSON、CSV、受限 GET 与隔离脚本](extensions.md#data-agent)。

## 开发版持续连接

本节对应 dev/next 源码。已发布的 v0.2.0-alpha.1 仍按[个人版说明](alpha.md)使用。下面的命令假设已在仓库执行 `uv sync --locked --all-packages --extra mcp`。先选一份可信、可丢弃的项目副本。所有示例只访问本机回环服务，服务启动、权限和业务预期由项目方提供。

```powershell
$project = "D:\sample"
$link = "D:\approvals\sample"
uv run --no-sync testos setup --project $project --connection $link
```

把连接目录里的一份配置导入助手。对应文件为 `codex.toml`、`workbuddy.json` 或 `openclaw.json`。一个项目只需配置一次。开发助手使用自己的模型理解用户意图。以下工具不调用 TestOS 配置的模型。

| 工具 | 助手能做的事 |
| --- | --- |
| `inspect_project` | 查看项目、测试、接口候选数 |
| `list_capabilities` | 查看可选方法、已检测的依赖和上限。运行前重新核对实际引擎 |
| `analyze_changes` | 相对 HEAD 读取依赖、历史失败和运行观察。无法可靠定位、扫描不全或存在删除时扩大到已识别的全部测试。最多返回 64 条匿名索引，执行选择不按此截断 |
| `propose_test_plan` | 从受限目标和可选 GET 序号生成建议，列出缺项。只读，不写文件 |
| `inspect_test` | 核对当前审批、方法、有效期和上一轮凭据 |
| `run_test` | 检查后领取一次授权，再次请求只读结果 |
| `test_result` | 重读原生证据。显示检查位置、差异数量、未执行步骤和失败类型 |
| `propose_retest` | 引用前一次凭据并给出复测建议。不能签发授权或自动重跑 |

给助手的一句话示例

> 用 TestOS 检查本次修改。先看影响范围和可用工具，再提出计划。缺少依据时说明缺什么。若有授权就执行一次，核对证据并告诉我哪个步骤失败、哪些没跑。只改实现，保留基准和测试。复测等我批准。

### 生成和审核计划

在操作员终端选下面一项。每次生成都新建项目根目录的 `testos.json`，已有文件会保留。助手可用 `objective` 和可选的 `get_step` 指定候选。目标、目录、字段、负载上限和审批仍由操作员在本机填写。未指定目标时只在项目测试和接口候选中有唯一选项时自动选择。

| 目标 | `uv run --no-sync testos draft-plan` 后附加的参数 |
| --- | --- |
| 项目回归 | `project --connection $link` |
| 第一条可用的 OpenAPI 3 GET | `api --get-step 1 --origin http://127.0.0.1:8765 --connection $link` |
| 固定页面检查 | `ui --origin http://127.0.0.1:8765 --page / --connection $link` |
| 接口后查页面 | `web --origin http://127.0.0.1:8765 --connection $link` |
| 负载观测 | `load --origin http://127.0.0.1:8765 --page /health --marker ready --users 1 --seconds 4 --connection $link` |
| CSV 对照 | `data --reference expected.csv --candidate actual.csv --key id --connection $link` |
| 重复操作后的状态 | `state --reference expected --candidate once --repeated again --database store.db --table-key ledger.id --connection $link` |
| 已登记受管表单或组合计划 | `form --ref $formRef --connection $link` 或 `verification --ref $planRef --connection $link` |

```powershell
uv run --no-sync testos approve --connection $link --confirm
# Ask the assistant to inspect, run and read the evidence. Review the fix first.
uv run --no-sync testos recheck --connection $link --confirm
```

首次领取限十分钟内。每次更换审批都要重新调用 `inspect_test`。复测会核对上次的原始凭据，保持检查条件、测试文件和引擎约束。变更测试范围需另行审批。项目测试会实际运行代码，临时目录无法隔离不可信脚本。浏览器要求本机 Chromium，负载还需要 k6。客户端进程和操作员终端必须能访问同一套引擎及证据目录。

### 方法与证据边界

- `agent-plan/1` 依次运行选定的项目测试、GET、固定页面和负载。第一个非 PASS 之后标记 NOT_RUN。表单序列和已有组合验证各自单独使用。页面检查只覆盖指定范围，发现可疑现象或证据不全时保留 INCONCLUSIVE。接口文档草案只检查允许的 GET、状态及必填类型，不推断业务值。未给 `--p95-ms` 时不作性能通过判定。稳态和分段稳定性使用原有预算，`soak` 可在文件中设 2–4 段，段间不计覆盖。
- 下例的 `records` 使用现有 JSON 记录插件，比较两次 GET 中指定列的类型、唯一键和每行内容。键顺序变化不算失败。响应体只在本地内存处理。失败信息包含步骤、按字段名排序的检查位置或行列差异。两次读取一致不能证明写入幂等。
- `json-lines` 插件每行接受一个 JSON 对象，可用 `file-check` 或数据计划核对日志导出。无需 `path`。示例规则为 `{"kind":"json-lines","columns":{"id":"integer","ok":"boolean"},"unique":["id"]}`。
- `state-check/2` 将首次操作、重复操作后的两个快照分别与独立基准核对。目录和关闭的 SQLite 副本由调用方准备，工具不会替用户重复提交。选用 `--workers 2` 时，下面的 `record_batch` 应绑定到重复操作的最终目录。重叠记录缺失不能判通过。

```json
{
  "format": "agent-plan/1",
  "api": {
    "origin": "http://127.0.0.1:8765",
    "steps": [
      {"path": "/items", "fields": {"items": "array"}},
      {"path": "/items", "fields": {"items": "array"}}
    ]
  },
  "records": [
    {"step": 1, "rules": {"kind": "json-records", "path": ["items"], "columns": {"n": "integer"}, "unique": ["n"]}},
    {"step": 2, "same_as": 1, "rules": {"kind": "json-records", "path": ["items"], "columns": {"n": "integer"}, "unique": ["n"]}}
  ]
}
```

以下章节仍适用于只开放三项工具的单次会话。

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
