# 测试驱动与执行节点

## k6 多步只读性能场景

性能场景继续支持原有单请求模式。k6 0.3.0 支持通过 `driver_options.operations` 按顺序运行同源 GET，每项填写 `id`、`path` 以及成功响应必需包含的 `contains` 文本。每条实际请求路径都经授权检查，重定向关闭。每个虚拟用户在同一轮中保留服务端设置的 Cookie，在下一轮开始时隔离 Cookie。每次请求后等待一秒。报告分别显示样本、p95、HTTP 失败和正文断言失败，首个失败之后的操作不会在本轮执行。配置须包含 `workflow_failed` 的失败率阈值。

新版驱动需要按现有安装和节点授权流程启用。旧场景可以重新提交给新版驱动，历史报告和已经固定的执行绑定按原有规则保留。设计范围见 [AI 测试演进方案](ai-testing-roadmap.md)。

TestOS 负责授权、资源准入、编排、判定、证据和追溯；驱动负责调用测试引擎并返回观测。Worker 不导入 k6 或 Playwright 的实现。

## 已实现的边界

- `packages/contracts/src/testos_contracts/drivers.py`：驱动清单、资源申请、原始结果、节点探测、设置和冻结的执行绑定。
- `packages/driver_sdk/src/testos_driver_sdk/registry.py`：通过 `testos.drivers` Python entry points 发现工厂。每次探测和执行创建独立实例，拒绝复用仍存活的实例，加载失败进入目录错误状态。
- `drivers/k6/src/testos_k6/plugin.py`：性能驱动；`drivers/gui/src/testos_gui/plugin.py`：Playwright 浏览器驱动。驱动包不依赖 Worker、数据库、判定内核或证据存储。
- `apps/worker/src/testos_worker/service.py`：统一验证、授权、资源限制、版本检查、执行、清理、制品落盘。按场景类型选择独立 evaluator，驱动不返回最终 PASS/FAIL。
- `apps/worker/src/testos_worker/evaluation.py`：通过 `testos.evaluators` 注册性能和浏览器判定，内核负责最终结果。
- `apps/worker/src/testos_worker/nodes.py`：节点每五秒报告实际可执行文件探测；自检单独执行，真实启动 k6 脚本或浏览器本地文档，不访问测试目标。
- `apps/api/src/testos_api/driver_routes.py`：驱动目录、租户配置、自检任务。可用状态来自 Worker；仅安装 Python 包不会显示引擎可用。心跳超过二十秒的节点不能接收新运行。
- `apps/web/src/app/drivers/page.tsx`：驱动、引擎版本、执行节点、心跳、故障原因、自检、启停与限额。所有读取角色可以查看，只有 owner/admin 可以管理。

## 生命周期和可重复性

提交时冻结驱动 ID/版本、引擎版本/文件 SHA-256、节点、设置及设置哈希。执行前重新探测；版本、文件或配置哈希变化会拒绝执行，需重新提交。历史运行的绑定不随设置变化。

当前设置按租户和驱动保存：最长执行时间、最大并发用户、同时运行数上限。数据库事务锁保证并发争抢不会突破同时运行上限。禁用阻止后续启动，包括排队任务；不终止已启动的运行。Worker 当前仍串行消费任务，配置上限不意味着已经实现多线程并行调度。

节点 ID 必须唯一。Worker 持有 PostgreSQL 会话锁，拒绝同节点重复启动。节点重启后把残留 RUNNING 标成 UNKNOWN，不重做无法确认完成状态的外部操作。历史无执行绑定的记录保留兼容路径，不具备新版版本锁定保证。

## 接入新的引擎

独立包声明 `testos.drivers` entry point，名字等于清单 ID，指向返回 `DriverRegistration(manifest, factory)` 的注册函数。工厂实现 `TargetAdapter` 的 probe/self_test/validate/prepare/execute/cleanup。安装到执行节点环境后重启 Worker；目录从节点报告发现它。

同一场景类型的新引擎可复用现有契约和 evaluator，只需实现适配器。新增完全不同的测试类型还需要扩展场景契约、判定规则和输入界面，不能只换引擎名称。`driver_options` 预留给具体驱动的配置，目前两个适配器拒绝非空选项，避免静默忽略。

## 浏览器与本地桌面的区别

远程浏览器场景通过 `/scenarios`、`/runs` 进入统一 Worker，必须有目标授权；导航、子请求经过 URL 授权检查，阻止 WebSocket，禁用下载和 Service Worker。浏览器断言失败是有效 FAIL，动作、越界网络或清理错误是 INVALID/NOT_ASSESSED。

`testos gui-run` 保留为可信本地 CLI，编排已移至 `apps/cli/src/testos_cli/local_gui.py`。Windows UIA 仍只在该入口使用，没有伪装成已经支持远程多租户桌面节点。

## 当前范围

这是受信任插件的进程内注册机制，不是代码隔离或插件市场。引擎安装、升级由运维管理；没有网页上传执行任意插件、在线安装引擎、硬件驱动、分布式压测或运行中热升级。URL/DNS 检查也不替代系统防火墙与网络隔离。

浏览器目前支持显式步骤和页面断言，界面提供文本断言及截图的基础创建流程；需求—用例—数据的自动覆盖回填仍限性能指标检查。截图可能含业务数据，不承诺图像内容自动脱敏。

## 本地验证

相关回归位于 `tests/unit/test_driver_registry.py`，原子准入和租户隔离位于 `tests/integration/test_driver_storage.py`；真实浏览器拦截与 PASS/FAIL 位于 `drivers/gui/tests/test_remote_browser.py`。集成分别需要隔离的 PostgreSQL 和 `TESTOS_RUN_GUI_INTEGRATION=1` 的 Chromium 环境。


## 驱动中心与节点接入（生命周期版本）

首页 `/drivers` 只列出当前空间明确接入的驱动；`/driver-packages` 是节点已经安装并上报的适配器目录，两者分开。添加向导依次选择适配器、节点、版本/引擎路径，再保存配置、自检和启用。不能通过包名或上传一个任意工具自动获得适配能力；当前适配器包的首次系统安装仍由节点部署完成，网页负责接入生命周期。

`/execution-nodes` 可以登记待上线机器、接入已发现的 Worker、启用/停用节点以及解除当前空间的接入关系。登记不会伪造在线状态或创建服务器。增加远程机器须部署 Worker、设置唯一 `TESTOS_NODE_ID` 及数据库/授权配置。节点有驱动连接或未完成任务时不能解除接入。

接入配置存储于租户隔离的 `driver_installations`，状态为 DRAFT、CHECKING、READY、FAILED、REMOVED，并单独保存 enabled。保存或升级增加 revision、清除自检结果并停用。自检绑定 revision；旧自检结果不能覆盖新配置。自检成功后仍需明确启用；缺失引擎、节点离线、未自检、节点/连接/驱动停用都会阻止新任务。

运行进一步冻结 installation_id、installation_revision 和 engine_configuration。Worker 工厂只为当前实例应用引擎路径，不改变全局环境；执行前重新检查版本、引擎指纹、当前连接和节点状态。数据库准入与配置修改、移除共用控制锁。更新配置时若存在 RUNNING 则拒绝；排队旧绑定会失效并被 Worker 明确拒绝。心跳探测到已验证引擎消失或变更，会把连接转为 FAILED，要求重新自检。

移除前 `/drivers/{id}/impact` 列出关联场景、排队/运行任务、历史记录与其他连接。存在未完成任务时拒绝移除；有关联场景时必须明确确认影响。移除仅软删除当前空间的连接，不删除场景、历史运行、报告、证据或其他空间使用的系统驱动包。当前尚无网页级系统包卸载功能，避免把共享依赖卸载误称为当前空间的删除。

当前“空间”隔离范围为 tenant，场景尚未绑定 ProjectModel，因此不声称已经提供项目级驱动授权。硬件清单、设备预订、远程机器自动部署和任意第三方包安装不在此版范围。

已有连接在迁移 `0007_driver_lifecycle` 中保留；新空间不会自动接入所有节点和驱动。相关真实 PostgreSQL 回归增加 `tests/integration/test_driver_lifecycle.py`，涵盖移除阻断、历史保留、自检/启用门槛、过期结果隔离、节点停用、跨租户访问与引擎漂移。
