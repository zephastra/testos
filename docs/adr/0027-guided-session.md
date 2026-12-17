# 0027 · 首页与侧栏的受控测试会话

2026-12-17 · W4.UI

## 缘由与决策

用户输入网站测试或代码审查后被带入互不相通的页面，选择项目后即使得到了建议也不能据此执行。共享 NewTest 接收首页目标和侧栏 PlanContext 请求。输入本身只更新任务，不能选择目录、访问网站、发送模型请求或触发执行。移除按关键字推断步骤的两张表，URL 提取只作本地预填。无模型时可以直接选择检查或手工按顺序组合步骤。

会话编辑需求、展示问题与观察摘要。生成草案时采用 flow_provider 预览，用户确认目的端和输入后用 flow_plan 执行。模型只能返回结构化步骤或一个无参数只读请求。明确采用后才创建画布节点，执行以原有运行预检和已确认的固定计划为准。UI 巡检继续使用 UiStudio 的 preview、digest 和 run。工具观察、模型建议均不能作为放行依据。执行记录仍归原有项目报告、UI 存档和工作流日志所有。会话内存不写入浏览器存储，切换页面或重启可能失去草案。只读问答仍受来源引用和单独发送确认约束。

## 工具审计

从 testos_cli.main:app 通过 typer.main.get_command(app).commands 核对顶层 CLI。下表是接线边界，不把整条命令包装成模型能执行的 shell。

| 分类 | 命令 | 处理 |
| --- | --- | --- |
| 项目资料 | init, project, discover-tests, review, test-strength | 只复用用户明确选择的项目清单、覆盖线索和语法检查。完整命令未委派 |
| 运行和观察 | status, report, agent-status, performance-compare, audit-verify | 后续候选，必须先核对资源授权与脱敏 |
| 有执行或文件副作用 | check, watch, verify, agent-check, accept, watch-repair, driver-check, mutate, agent-loop, ui-inspect, ui-tour, performance-lab, benchmark, run, gui-run, ci, impact-gate | 只允许用户操作既有入口，模型不能直接调用 |
| 集成或环境变更 | connect, disconnect, agent-trial, start, ui-connect, mcp, bootstrap-owner, audit-anchor, faults | 不委派 |

apps/cli/src/testos_cli/guided.py 注册本机只读操作。模型可以查询 list_drivers（模块存在不代表可运行）、read_limits（支持范围）。用户选择项目后，独立工具集对已有清单执行 review_files、discover_tests，不向模型提供目录或源码。每个工具集有独立资源、身份、允许名单和两次预算，单个工具至多一次。ToolExecutor 生成调用记录与审计事件，写入本机执行器数据目录下 agent-audit/<会话号> 的 JSON。协议拒绝的非法结构不进入执行器。审计写入失败时不返回工具结果。

由 ui_vision.py 在一次授权内执行至多三轮 JSON 请求，最多两次工具观察。规划失败保留手动路径。组件单次挂载限制六次规划，重新打开后重新计数，并非账号计费上限。新 guided 请求与普通工作流的确认摘要隔离，原有 flow_plan 不带 guided 仍可用。Web 通过配对执行器使用，应同步升级两端。降级时关闭会话并恢复原客户端及配对执行器，无需迁移既有计划或存档。

## 证据边界

浏览器不默认访问远端或提交表单。桌面审查覆盖清单中 Python、JSON 的语法和部分断言线索，其他语言不能据此放行。无测试时展示 NOT_RUN。模型不能发起运行、读取密钥、改判据或批准自己。保留既有 FAIL、BLOCK、缺证和未执行状态。独立用户和外部站点仍需分别验收。
