# ERP-017 · Cancellation and delayed fulfillment

[中文说明](#中文复现步骤) · [Live evidence replay](https://testos.zephastra.com/)

A small independent order service exposes an order screen, simulated payment, refund, persistent job queue, inventory and sales ledger. A controlled delivery endpoint lets the test choose the order of events. The service uses no production credentials or external payments.

From the TestOS checkout, install Git, Python 3.12+, uv and k6. Put k6 on PATH or set K6_BIN. Then run

```sh
uv sync --all-packages --extra web
uv run --no-sync playwright install chromium --only-shell
uv run --no-sync testos start examples/erp
```

Choose 6, decline AI for the built-in case, accept the default criterion, then approve execution. The first run should BLOCK. The printed command with --fixed runs the corrected control. Without --fixed the same digest evaluates your implementation. Use option 4 to inspect local reports.

## 中文复现步骤

在 TestOS 仓库根目录执行上面的命令。需要 k6 与 Chromium。选择 **6 独立验收**，首次可不调用 AI，按回车接受默认需求，审核范围后输入 y。也可直接运行 `uv run --no-sync testos accept examples/erp`。

- 三个版本使用同一个服务程序的三条显式路径。baseline 同步扣库存，candidate 在退款后仍处理旧消息，fixed 在消费者提交前复核订单状态。它们是可控的参考实现，并非三个生产版本。
- Playwright 下单、取消，HTTP 释放和再次投递消息。k6 用 4 个虚拟用户执行 24 笔订单，覆盖正常支付、投递前取消和投递后取消。每个版本合计 25 笔订单。每单一件、99 元，初始库存 100。
- 每笔订单独立核对状态、缓存、库存流水、净收款和销售账。库存应剩 92 件，销售净额应为 792 元。未消费消息、执行异常、数据未清理或基线异常均不能放行。
- 新版有 9 笔退款仍被计入销售，账差 891 元。比较同一订单的 WEB-01 事件，可看到退款后发生了履约。88 是 k6 请求数，不包括浏览器与控制请求。
- 首次 BLOCK 时复制终端输出的复测命令给开发 Agent。保留原计划、测试和负载，仅修复 erp.py 中的候选实现，然后运行原命令。加 --fixed 只验证预置对照，不会改写你的源码。报告中的 variant 区分候选实现和修复对照。
- 计划、每轮证据和 agent-feedback.json 位于 Git 私有目录 testos-agent/acceptance 下。反馈文件给出最小失败信息、证据位置及参数数组。每次测试保留独立 JSON，计划摘要改变后不能冒用原记录。缺陷登记为 ERP-017，后续提交可复用同一个 --run 指纹。测试只对明确批准的规则负责。

## 运行环境和证据边界

默认临时 SQLite 和进程内缓存，逐版销毁。网站记录来自本地 PostgreSQL 与 Redis 的同一轮验证，P95 为 k6 全部请求的单轮测量，包含连接和串行写锁开销。没有性能验收阈值，无法据此推算线上容量。修复后账实一致，延迟升高仍需复测。浏览器操作与 SQL 记录通过订单号关联，事件时间来自同一服务时钟。

可选模式仅使用专用本机测试实例。安装 Python redis、psycopg 客户端后，通过 TESTOS_LAB_PG_PORT 指定 PostgreSQL 的回环端口，使用 postgres 数据库、testos 角色及 TESTOS_LAB_PASSWORD 环境变量。TESTOS_LAB_REDIS 指定本地临时 Redis 端口。每轮只创建并删除随机测试 schema 和隔离前缀的缓存键。切勿指向共享或生产数据库。受测项目是本地可信代码，临时数据隔离不等于操作系统沙箱。

## AI 与审核

配置 TestOS API 地址 TESTOS_API_URL 和人的会话令牌 TESTOS_ACCESS_TOKEN。使用 --ai 输入自然语言，先预览，再批准一次模型调用。仅向模型发送需求正文。AI 提供引用原文的草案和驱动建议；未知范围或疑问需要人工处理。执行层只支持已编写的订单核对、支付通知和已登记的整数比较三种模板。模型草案不会变成可执行代码。固定复测不再调用模型。

若要自动检验示例，设置 TESTOS_ERP_E2E=1 并运行 `uv run --no-sync pytest tests/unit/test_order_lab.py`。受控的消息投递用于复现特定时序，未覆盖真实消息中间件分区、跨时钟因果关系、全部租户或生产压测。
