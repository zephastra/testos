# 专业测试调用路径审计

2026-12-20 · Phase 4 / W4.P1 · Windows x64，Python 3.12.11，k6 2.4.0。记录本轮改动前的可调用范围。后续实现以[状态页](implementation-status.md#w4-professional)为准。运行只用本机隔离数据，未接入客户环境。

| 能力 | 实际入口和已验证行为 | 尚不能推断或缺少的能力 |
| --- | --- | --- |
| k6 | [桌面快速测量](../apps/cli/src/testos_cli/quick_performance.py)限回环单 GET，1–5 个虚拟用户、3–30 秒，必填 P95 和允许错误率。[团队驱动](../drivers/k6/src/testos_k6/compiler.py)支持阶段负载和稳态采样。真实多步会话检查覆盖身份变化 | 快速测量无纯观测入口。实验室命令只接受内置场景。虚拟用户数不能证明独立账号、同时在途数或容量 |
| API | [k6 操作](../drivers/k6/src/testos_k6/operations.py)允许同源最多 8 个 GET，响应文本和同一会话字段核对，失败中止后续操作 | 无通用 OpenAPI 导入、任意数据传递、写入和恢复 |
| 浏览器 | [ui-tour](../apps/cli/src/testos_cli/ui_tour.py)用固定计划探索页面，按证据复测。真实浏览器与样例覆盖导航、表单、分组及页面观测 | 未证明陌生公网登录、业务预期推断、服务端复位和无人工维护 |
| 数据 | [order_lab](../apps/cli/src/testos_cli/order_lab.py)以 Playwright、HTTP、k6 和 SQLite 复查三组版本及清理，库存 92 / 83 / 92 | 对账依赖样例结构。无通用表映射。k6 的主机 CPU 只用于发生器有效性，不能回答目标进程瓶颈 |
| MCP | [服务](../apps/cli/src/testos_cli/mcp_server.py)实际枚举 list_regressions、get_regression、submit_regression、get_regression_result。额外绑定项目根后可只读获取 get_local_status | 未提供任意本地执行工具。测试采用隔离客户端，不代表真实客户端已操作 |
| CLI | [命令](../apps/cli/src/testos_cli/main.py)可独立运行 performance-lab、ui-tour、ci 和 performance-compare。后两者需要获准的服务范围 | CLI 没有把本地应用目标直接带入快速性能检查的入口 |
| Agent | 原生 Hook 与[状态检查](../tests/unit/test_agent_status_mcp.py)可回读固定计划状态，缺证保留未判定 | 未验证此次真实模型自主生成、修复及复测 |
| 工作流 | [后台执行器](../apps/cli/src/testos_cli/flow_worker.py)执行已绑定的本机套件和 UI 依赖。共享队列拒绝运行本地代码 | 不能把画布上的连线当作跨驱动数据和权限，后台不支持任意混合场景 |
| 执行节点 | [运行器](../drivers/k6/src/testos_k6/runner.py)检查截止时间和取消。现有 Windows 包复测桥接关闭及接管 | 同机隔离演练不等于跨主机可靠性或分布式压测 |
| 测试资产 | [历史](../apps/cli/src/testos_cli/project_history.py)查询固定项目与计划。既有性能对比要求版本和测量条件可核对 | 新场景不可自动沿用旧计划授权，真实项目长期复用成本待测 |
| 报告 | [内核](../packages/kernel/src/testos_kernel/performance_series.py)对不可比和无样本单独处理。实测四个单轮均通过绝对门槛，配对后识别延迟回归 | 缺少指标时不能宣布合格。单次观测不能用作正式版本验收 |

## 核对方法与原件

- 本机 work/w56/audit.xml、audit.log 共 226 通过、2 跳过。对跳过的两项指定已有 TESTOS_FLOW_PACKAGE 为 TestOS-Local-1797760524294242100 后两项均通过，详见 work/w56/bridge.xml。去重 228 项。pytest-asyncio 有默认循环范围弃用提示。
- 从仓库根设置测试专用 TESTOS_PROJECT_HOME、本机 K6_BIN 和 PLAYWRIGHT_BROWSERS_PATH，设置 K6_NO_USAGE_REPORT=true、TESTOS_RUN_GUI_INTEGRATION=1、TESTOS_ERP_E2E=1。后者只启动隔离订单参考服务。
- 运行 python -m pytest -q tests/unit/test_workflow_ux.py tests/unit/test_driver_registry.py tests/unit/test_order_lab.py tests/unit/test_agent_status_mcp.py tests/unit/test_integration_cli.py tests/unit/test_performance_series.py tests/unit/test_workflow_sampling.py tests/unit/test_workflow_checks.py tests/unit/test_flow_worker.py tests/unit/test_evidence.py tests/unit/test_verification.py tests/unit/test_local_acceptance.py drivers/gui/tests drivers/k6/tests。补跑 python -m pytest tests/unit/test_flow_worker.py -k closed_bridge。
- 首次运行 performance-lab 的进程没有得到 K6_BIN，返回 INCONCLUSIVE。显式配置本机二进制后运行 testos performance-lab --rounds 2 --output-dir work/w56/paired，预期退出 1。查看各轮 report.json 和 comparison.json，整体及第二个操作的 P95 回归均触发 BLOCK。该故障由测试样例主动加入。
- 本次审计包括真实引擎、固定示例和替身测试。用户上手、客户容量和独立缺陷检出能力仍未验收。
