# 测试驱动与执行节点

## 桌面端项目测试与页面巡检

1. 在「项目」打开可信项目，确认已有测试计划。到「新建测试」选「代码测试」，再添加 UI 自动巡检。从代码测试输出点连接到巡检输入点，两个节点都要能到达汇总。没有连线的独立分支不会因其他分支失败而自动停止。
2. 填写 `http://127.0.0.1:端口/路径`。如有脚本或样式，选「自动发现页面资源」。先确认单次访问入口，再逐项核对路径；确认采用只会填入草案。发现请求本身不证明站点通过。页面改用其他地址时重新发现。
3. 预览并确认项目代码、资源和截图影响，点「提交本机后台测试（仅当前项目）」。本机服务要保持运行。关闭界面后，从原项目的「后台巡检与接管」查询。试用时请核对每个文件的两次执行记录，以及浏览器实际加载、操作和验证数量。
4. 混合任务在桌面端 `%LOCALAPPDATA%/TestOS/ui-runs/local-jobs` 下保存索引及 UI 证据，代码报告保留在原项目证据库。只能在原机原项目恢复。项目代码、测试计划或托管引擎已变更时，重新审查并生成新任务。Web 及团队性能回归不使用该本机权限。

## 后台巡检与接管

1. 跨执行器接管仅支持真实回环地址的纯 UI 节点。在「新建测试 → 自定义工作流」添加本机 UI 巡检节点，连接到汇总。团队回归、压测和内置样例继续使用原执行方式。Web 需在执行机启动 ui-connect 前设置 `TESTOS_FLOW_BACKGROUND=1` 并完成配对。桌面端可直接使用。
2. 预览，核对地址、屏幕、主题和截图授权，勾选确认后选择「提交后台巡检（可关闭界面）」。普通「运行工作流」仍依赖应用会话。保持测试站点、执行机及其登录会话可用，任务完成前不要移动便携包。每个任务单独启动执行进程，不安装开机服务。
3. 在「新建测试 → 后台巡检与接管」保存当前任务凭证。当前空间只记住最近一个，请妥善保管每个任务的凭证。点击「查询后台任务」刷新，展开「查看检查结果」。FINISHED 表示采集完成，OBSERVED 仅代表观察范围。REVIEW 请逐项检查。完整报告位于面板显示的相对目录下各运行编号的 report.html。默认根目录为桌面端 %LOCALAPPDATA%/TestOS/ui-runs/background，Web 执行器为 ~/.testos/ui-runs/background。
4. 如需跨机接管，提交前在双方设置 `TESTOS_FLOW_HOME` 指向同一个可信、权限隔离、支持原子硬链接且强一致的共享目录。先确认两机的本机地址指向相同构建和数据环境。不能使用异步同步盘或复制任务文件夹。该目录含目标、截图和报告，有写权限的人能修改记录。不要与无关人员或不可信租户共享。
5. 原设备选择「暂停后续步骤」。若任务已推进，重新查询再操作。等待 PAUSED，另一台设备输入凭证、查询、核对目标并点「在本机接管并继续」。Web 仍需本机配对。READY 可先暂停再接管。PAUSING 请等待当前步骤结束，仅在核实原进程已中断后才手工标记中断。该操作不会杀死旧进程，原步骤记为 INCOMPLETE，下游跳过。缺少历史证据时保留原目录并排查，禁止重写原结果。

## Node.js 测试运行时

新版 Windows 桌面包在打包时记录随 Playwright 提供的 Node.js 版本和摘要。无自定义清单时，到「驱动中心 → 代码测试 → 查看本机引擎包」核对版本和摘要，确认后点「安装并启用」。安装使用副本，不删除 Playwright 自带文件。切换桌面版本前先停用旧托管版本，或通过原清单维护它。检测到系统运行时只表示存在，兼容性以实际运行结果为准。k6 继续使用管理员核验的独立清单。

「驱动中心 → 代码测试 → 查看本机引擎包」使用与 k6 相同的离线分发方式。设置 `TESTOS_NODE_CATALOG` 和独立的 `TESTOS_NODE_HOME`，清单旁为版本目录及 node.exe（非 Windows 为 node）。不要与 k6 共用安装目录。安装、升级和回退核对 SHA-256 及 --version。只管理单文件运行时，不安装 npm 依赖。node:test 用例和变异运行前复核托管摘要，切换后重新审查计划。无托管选择时使用系统 Node.js。已保存的旧报告保留，执行器代码变更后需要新计划。

## k6 离线引擎包

管理员从可信渠道独立核对二进制及其 SHA-256。TESTOS_K6_CATALOG 指向受控 JSON 文件，例如 `{"2.4.0":"替换为64位小写十六进制摘要"}`。文件旁放置 2.4.0/k6.exe（非 Windows 为 k6）。保留旧版本目录项以便回退。启动前设置 TESTOS_K6_HOME 指向专用安装目录，让执行器和工作进程读取同一个目录及清单。Web 配对执行器默认只读，只有管理员在执行器设置 TESTOS_ENGINE_MANAGE=1 才可管理。

驱动中心 → 性能测试 → 查看本机引擎包。安装验证摘要及版本后激活，升级保留旧版，可回退。卸载前先切换或停用。显式路径和 K6_BIN 优先，已有团队绑定不会被覆盖。重启工作进程后自检。异常中断后先核对 active.json 和文件摘要，确认无操作进行才可移除遗留的 changing 空目录。停用托管版本后可恢复原有路径配置。

## k6 多步只读性能场景

性能场景继续支持原有单请求模式。TestOS k6 适配器自 0.3.0 起支持通过 `driver_options.operations` 按顺序运行同源 GET，每项填写 `id`、`path` 以及成功响应必需包含的 `contains` 文本。每条实际请求路径都经授权检查，重定向关闭。每个虚拟用户在同一轮中保留服务端设置的 Cookie，在下一轮开始时隔离 Cookie。每次请求后等待一秒。报告分别显示样本、p95、HTTP 失败和正文断言失败，首个失败之后的操作不会在本轮执行。配置须包含 `workflow_failed` 的失败率阈值。

新版驱动需要按现有安装和节点授权流程启用。旧场景可以重新提交给新版驱动，历史报告和已经固定的执行绑定按原有规则保留。设计范围见 [AI 测试演进方案](ai-testing-roadmap.md)。

TestOS 负责授权、资源准入、编排、判定、证据和追溯；驱动负责调用测试引擎并返回观测。Worker 不导入 k6 或 Playwright 的实现。

### 0.4.0 多步业务采样

通过场景 API 提交多步性能计划时，可在原有 `driver_options` 内声明以下条件。只使用获授权的只读路径。示例接口需由目标环境提供。

```json
{
  "operations": [
    {"id":"session","path":"/session","contains":"ready"},
    {"id":"orders","path":"/orders","contains":"ready"}
  ],
  "session_field":"customerId",
  "min_workflows":2,
  "min_participating_vus":2
}
```

- `measurement.min_samples` 仍统计 HTTP 请求。`min_workflows` 要求稳态窗口内至少有指定数量的流程结果，包括提前失败的流程。以结果发生时间归入窗口，左闭右开。
- `min_participating_vus` 统计产生上述结果的不同 k6 虚拟用户编号。缺少编号时不推测参与数。两项配置均为可选正整数。计数不足或必需证据缺失时判定 INVALID / NOT_ASSESSED，不能用于放行。样本有效时再用 `workflow_failed` 等已确认阈值判定业务结果。
- 虚拟用户数不能证明账号互异、请求同时在途或系统最大容量。`session_field` 仅验证一轮操作内的响应身份是否一致。不要把口令、令牌或真实账号写入场景。
- [k6 的 stages 简写](https://grafana.com/docs/k6/latest/using-k6/k6-options/reference/#stages)使用顶层 `vus` 指定初始负载。0.4.0 修正多步场景首段人数，可能比原版本实测初始负载高。升级前复核授权，重新自检、启用和建立基线。单请求模式未变。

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

同一场景类型的新引擎可复用现有契约和 evaluator，只需实现适配器。新增完全不同的测试类型还需要扩展场景契约、判定规则和输入界面，不能只换引擎名称。`driver_options` 预留给具体驱动的配置，k6 按多步场景契约校验选项，未声明的字段不予接受。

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

## 多轮性能对比（W4.2）

本机安装 k6 或设置 K6_BIN 后，在仓库根目录运行 `uv run testos performance-lab --rounds 3 --output-dir work/w42`。每轮交替执行两个本地版本，使用独立会话只读查询订单。故意让候选查询变慢，预期退出码 1（BLOCK），0 表示 PASS，2 表示无法判断。每次实验新建目录，打开 report.html，或在 Web 回归页、桌面证据中心的“多轮性能对比”导入 comparison.json。导入文件不作为可信发布依据。

已有授权环境由外部流水线交替部署并提交两版执行，保留签名证明。配置集成凭据后执行 `testos performance-compare REGRESSION_ID --baseline BASELINE_RUN_ID --repository owner/repo`。选择连续序列的首条基线，保持原计划、数据和环境不变。该命令不部署、不发起负载。Web 可按需请求模型解释服务端对比。详见[判定与回退](adr/0017-performance-series.md)。
