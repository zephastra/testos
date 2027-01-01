# TestOS 任务清单

[路线图](ROADMAP.md)决定顺序 · [实现状态](docs/implementation-status.md)记录能力 · [审计](docs/audit-20261213.md)解释缺口 · [实验协议](docs/benchmark.md)定义计分

**当前唯一阶段 Phase 4 · W4**。2026-12-15 按用户决定[调整开工条件](ROADMAP.md)。L2.8 和正式 V1–V5 保留待验。

## W4 专业测试

- [x] W4.P4 / P5 / P7 / P9 · [精确查询与空结果复核](docs/implementation-status.md#w4-exact-lookup)。查询权限限定到本轮标识。对照创建前提示和删除后提示，保留数据行、回显异常和不明确响应的阻断。已在授权副本只读复查历史清理结果。
- [ ] W4.P4 / P5 / P7 / P9 · 维护方确认明细数值约束和可核验的恢复路径后，继续单条记录的提交、重查、修改、清理及关联结果验收。预演未验证服务端或持久化结果。

- [x] W4.P4 / P5 / P7 / P9 · [跨页选择与异常复查](docs/implementation-status.md#w4-linked-observation)。核对双标识、联动字段、明细编辑、必填、筛选和删除后独立重查。保留范围不足、空状态误识别及历史阻断。未提交下游单据。
- [ ] W4.P4 / P5 / P7 / P9 · 由维护方复核网络异常时的输入保留和重置规则，提供修复后的独立副本再验。待验证单据写入、计算和下游联动。

- [x] W4.P4 / P5 / P7 / P9 · [无数据库的单记录界面复查](docs/implementation-status.md#w4-ui-only-flow)。在隔离 HTTPS 表单和本机 Django 管理后台验证重新查询、打开编辑表单、核对字段、唯一归属、删除后查无记录和路径复测。以本地界面证据为限。保留筛选链接导致的中止、复测变号、确认文字相连及错值反例。
- [x] W4.P4 / P5 / P7 / P9 · [单页应用单记录核验](docs/implementation-status.md#w4-json-flow)。在隔离站验证 JSON 提交、登录、查询按钮、弹窗、不可变编号、失败反馈和受控清理。在项目方授权的开发副本由助手分段完成一条合成记录的新增、查询、修改与删除，单独保留第一次中断和续测，无存储级结论。
- [x] W4.P4 / P5 / P7 / P9 · [一次登录完成单条操作与自动复测](docs/implementation-status.md#w4-single-replay)。当前助手使用已审查项目计划从可见控件选步，标准命令直接执行，复测绑定首轮摘要。两次均检查列表、查询响应、重开表单和清理结果，每轮仅对一条新合成记录写入。保留上轮分段运行的中断，未当作本轮通过依据。
- [x] W4.P4 / P5 / P7 / P9 · [文本表单的边界检查和真实副本复现](docs/implementation-status.md#w4-boundaries)。完成空白输入、重复编号、模拟修改失败、长文本读回与清理复核。两次发现保存成功后内容不完整，保留阻断。仅限本轮单记录文本表单。
- [x] W4.P4 / P5 / P7 / P9 · [分页混合表单和历史失败复测](docs/implementation-status.md#w4-mixed-form)。开发副本中预演自动关联 11 个字段，真实新增、查询、修改备注、删除并复查。另一条历史失败按原业务条件复现 文本与提交值不一致，保留 BLOCK。两条合成记录分别查无匹配。未验库。
- [ ] W4.P4 / P5 / P7 / P9 · 由应用维护方确认长度规则并处理截短，提供修复后的独立副本，复测同一组边界。仍需验证具有独立约束的格式错误、跨控件联动的陌生复杂表单及独立配置模型。原只读同字段检查仍未完成。

- [x] W4.P4 / P5 / P7 / P9 · [本机受管副本的一条记录](docs/implementation-status.md#w4-managed-exercise)。两个公开应用使用同版 TestOS，逐步选择控件、写入合成数据、独立核对列表和存储、清理、完整恢复和原路径复测。仅验收受限入口，保留严格控制台策略下的中止及重定向拦截记录。
- [ ] W4.P4 / P5 / P7 / P9 · [客户系统只读复测](docs/implementation-status.md#w4-web-pilot-5)。保留两次导航前中止和一次到达列表的记录。目标字段未唯一匹配，0/1。等待项目方提供当前角色可见的同字段和只读详情路径。无新证据时不重复登录。客户系统写入另需独立可恢复环境、明确范围和预期，本机结果不能替代。

- [x] W4.P4 / P5 / P7 / P9 · [第四轮的按标签核对与助手选查](docs/implementation-status.md#w4-web-pilot-4)。意图展开、首行与弹窗取值、助手选择检查区域和缺证保护已在隔离站验证。客户开发站完成首行、入口与工具栏的只读检查，没有执行详情操作。
- [ ] W4.P4 / P5 / P7 / P9 · 第四轮仍未找到目标字段或确认只读入口，核对 0/1。保留历次证据。请项目方确认当前角色能看到目标值的界面及只读详情路径，或提供获准的可恢复副本供进一步验证。在获得新线索前暂停对同一列表的重复试测。

- [x] W4.P4 / P5 / P7 / P9 · [第三轮前的引导式会话修复](docs/implementation-status.md#w4-web-pilot-3)。登录页变化保护、单会话暂停与恢复、受限默认读取、可见表格识别、排序表头和首行入口分类已用隔离站验证。
- [ ] W4.P4 / P5 / P7 / P9 · 第三轮用标准命令完成一次登录、一次默认列表读取、三次列表观察。状态核对仍为 0/1。保留[第二轮](docs/implementation-status.md#w4-web-pilot-2)和第三轮未核验结论，恢复条件见第四轮。

- [x] W4.P4 / P5 / P7 / P9 · [无源码只读会话的本机修复验证](docs/implementation-status.md#w4-web-session)。在延迟菜单、弹窗表格与独立详情网格中，验证单登录、分步选择、字段恢复、同一记录核对和原路径复测。仅限本机隔离应用。

- [x] W4.P4 / P5 / P7 / P9 · [无源码 HTTPS 功能试测的本机验证](docs/implementation-status.md#w4-web-check)。单域审批、临时登录、登记页面地图、匿名选测、跨页面显示值核对、单条合成数据的界面清理检查、失败回执和同计划复测。范围仅含隔离样站。
- [ ] W4.P4 / P5 / P7 / P9 · [无源码网站只读试测](docs/implementation-status.md#w4-web-pilot)已登录并核对菜单和列表。同一记录的详情状态仍未核验，待项目方明确只读详情入口与对应的业务字段。涉及业务写入另需一次性副本、范围与可核验的恢复方案。独立用户验收仍待安排。

- [x] W4.P3 / P5 / P7 / P9 · [公开日历组件的盲测、同规则复测和只读交接](docs/implementation-status.md#w4-calendar)。原版有四个时区场景不符，局部补丁在本机通过，恢复原版后重现。自定义证据目录的角色配置可独立使用。WorkBuddy 仅通过文本核对，真实工具调用、OpenClaw 和陌生业务系统的首次接入仍待验。

- [x] W4.P3 / P9 · [本机同计划耗时对照](docs/implementation-status.md#w4-oscar)。两种执行顺序共 54 轮。相对原基线，三项目合并中位数下降 32.2%，逐对降幅中位数 25.9%。仅合并用时达到原定 30% 目标。
- [x] W4.P5 / P7 / P9 · [公开购物车折扣错误复现和历史复发](docs/implementation-status.md#w4-oscar)。Codex 读证据并提出修复，本机审核后复测。同规则四次执行核对两次失败、一次重新出现和两次通过。已知上游缺陷，未计作盲测发现。

- [x] W4.EXT · [本地 alpha.5 候选 1798533102720371400](docs/implementation-status.md#w4-local-recovery)。安装器隔离回退、卸载和保留用户文件通过。便携版 alpha.4 → alpha.5 → alpha.4 → alpha.5 原失败与 14 个文件保持一致。干净 Windows 与在线升级不在本次验收范围，未发布。

- [x] W4.P3 / P5 / P7 / P9 · [连续执行、断开续接、三类受控故障的助手修复与历史关联](docs/implementation-status.md#w4-local-recovery)。仅本机，保留第 15 次发布指针失败、客户端超时、未知回执与严格归因缺口。
- [x] W4.P3 / P9 · [上一轮耗时基线](docs/implementation-status.md#w4-local-recovery)交替复测中位数下降 13.1%，当轮未达标。后续复核见[本机对照](docs/implementation-status.md#w4-oscar)。

- [x] W4.P3 / P5 / P7 / P9 · [默认测试复测往返、跨系统首次可见顺序、四路并发重试及已验证失败关联](docs/implementation-status.md#w4-verified-retry)。限本地协议与隔离应用。保留冷启动、采集不完整及总耗时增加的记录，不计入独立用户验收。

- [x] W4.P3 / P5 / P7 / P9 · [三组受控对照、助手简报、跨系统定位与同规则复发检查](docs/implementation-status.md#w4-compare-local)。本机公开项目植入故障，保留工具超时和 TestOS 组一次未完成。未验证自然缺陷检出优势。
- [ ] W4.P3 / P9 · 项目方提供可恢复的已运行副本和独立业务预期后，用未参与接入的开发者复核首次配置、人工介入、漏报、误报与二次使用成本。缺少上述条件时不把本机编制检查的时间当成首次接入结果。

- [x] W4.P3 / P5 / P7 / P9 · [按项目选能力、受约束草案、回执定位与历史复发](docs/implementation-status.md#w4-observed-actions)。验证本地 MCP、CLI 和隔离副本，不计真人使用。
- [x] W4.EXT · [有界重连、退出状态、离线 gRPC 导入及市场缓存恢复](docs/implementation-status.md#w4-observed-actions)。Docker 状态仅模拟，市场未上线新包。
- [x] W4.P3 / P5 / P7 / P9 · [首次接入 Python 库、Codex 选测与同计划复测、三份复核配置](docs/implementation-status.md#w4-local-alpha5)。陌生业务系统和真实三端交接仍按下方条件待验。
- [x] W4.EXT · [主动 gRPC 一元只读调用及 Docker 29 本机核对](docs/implementation-status.md#w4-local-alpha5)。实测退出码 17、零重启、未触发 OOM，未主动制造内存耗尽。
- [x] W4.EXT · [alpha.5 本地重建、两台干净 Windows 沙盒安装、升级与回退](docs/implementation-status.md#w4-local-alpha5)。仅本地验收，不上传、不发布。

- [x] W4.P3 / P5 / P7 / P9 · [隔离开源包、首次草案、批准后执行、关联复测和离线报告](docs/implementation-status.md#w4-reviewed-run)。Windows 本机范围。保留跳过项、首轮执行器问题和恢复记录。
- [x] W4.EXT · [alpha.5 本地候选与 JMeter 导出转换器](docs/implementation-status.md#w4-reviewed-run)。仅验证隔离安装、升级、回退和合成 JTL，未发布。
- [ ] W4.P3 / P9 · 项目方提供已运行的陌生可恢复业务副本、授权范围及独立预期后，从空白配置计时。真实三端交接待使用者完成登录与可用模型配置。

- [x] W4.P3 / P5 / P7 / P9 · [分支基线、子目录接入、独立配置草案、跨系统前置步骤、失败复用和 Git 选测](docs/implementation-status.md#w4-continuous)。仅验已绑定项目与本机隔离服务。
- [x] W4.P7 / W4.EXT · [回环 TCP 故障、规则包样例、镜像审计、累计慢窗口和多路线仿真](docs/implementation-status.md#w4-continuous)。未对客户系统注入故障，未上线新包。24 小时实跑、真实三端交接与独立试用仍待验。

- [x] W4.P3 / P5 / P7 / P9 · [本地分支归档、候选依赖、独立预期生成、双步骤顺序和跨包失败提示](docs/implementation-status.md#w4-sequence)。仅验临时隔离服务和本机助手协议。
- [x] W4.P7、W4.EXT · [并发重放演练、长测失败分段、纯规则包审核与分发](docs/implementation-status.md#w4-sequence)。未上线或发布新安装包。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [字段建议、逐条消息、Codex 复测和候选包](docs/implementation-status.md#w4-consumers)。完成本机范围的专用消息核对、进程重启、30 分钟单用户观测、插件模板与跨版本读取检查。真实三端交接单列。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [连接回退、原失败交接、采集草案、历史选测和保留消息核对](docs/implementation-status.md#w4-client-delivery)。本机隔离范围核验完成。保留消息只核数量。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [四路采集、临时服务重启、真实 Codex 复测和市场审核](docs/implementation-status.md#w4-live-delivery)。完成本机合成操作及签名目录只读验证。
- [x] W4.P9 · WorkBuddy 5.13.2 桌面 reviewer 已实际调用 test_result，审计和原失败、复测编号一致。临时连接已清理。记录见 work/w125/workbuddy-desktop.json。
- [ ] W4.P9 · 用户暂缓真实交接。待 WorkBuddy 已登录会话与 OpenClaw 的可用真实模型在同一获准副本中分别读取 Codex 复测结果，核对工具审计、原失败和复测编号。模拟模型、其他任务的记录和只读自检不能关闭此项。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [命令行多步提案、Git 版本核对与本机扩展验证](docs/implementation-status.md#w4-agent-checks)。本机开发与限定核验完成。工作线程故障演练和四路导出核验不计为外部服务验收。
- [ ] W4.P7 / P9 · 试用者独立接入计时，项目方提供可恢复副本、允许的写入与独立预期。沿原计划保留失败、修复、复测和恢复证明，记录人工补充项。第三方客户端及真实消息与缓存环境继续单列。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [助手工程入口、Git 选测、质量窗口、插件增量更新和仿真](docs/implementation-status.md#w4-assisted-preview)。开发与本地限定核验完成。公开预发布须通过分支 CI、包核对、签名、安装升级及回退检查。真实外部验收保留下列条件。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [按变更选测与交易恢复](docs/implementation-status.md#w4-project-focus)。本机项目上下文、历史复发、依赖选测、交易双边核验、SQLite 断连、规则包交换、移动障碍与限时途经点、便携版旧回执复读。仅同步开发分支。真实用户、独立环境、原生第三方客户端按既有条件验收。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [组合核验与交接开发、限定验证](docs/implementation-status.md#w4-check-pack)。助手选项、独立流水对账、源码关联重采、异常退出保护、持续超限与多窗口退化、声明式检查包、多场景仿真和客户端接续。保留第一轮误报和未归因事件。真实客户端和独立试用仍按下方待办验收。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [本机 P0、P1 开发与限定验证](docs/implementation-status.md#w4-local-relay)。快速接入、共享能力目录、复发选测、并发及关闭后复核、资源对比、插件筛选及锁文件、受控交接、MuJoCo 小车重放。保留首次超时及启动器误测。独立项目和真实客户端严格验收仍待复核。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [本地交接、扩展与二维运动回放](docs/implementation-status.md#w4-local-handoff)。本机验证编号提案、工具分工、授权切换、错误输出复测、历史排序、市场筛选、离线方法和候选便携包。外部验收仍按下列待办执行，不上传或发布。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [服务端数据、回执和缓存联测](docs/implementation-status.md#w4-server-receipts)。隔离环境中复用同一草案，PostgreSQL 和 MySQL 均拦截三类故障及恢复残留。真实 Codex 生成草案并通过 MCP 读证据、建议修复，应用与复测由夹具完成。保留 P7 / P9 的陌生项目计时和独立验收。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [同一操作的多源核验与离线复核](docs/implementation-status.md#w4-linked-receipts)。本机限定范围完成操作关联、接口与数据一致性、异步回执、恢复保护、历史复发、版本差异、助手复测和脱敏证据导出。首次冷启动与真实客户端独立验收保留下一项。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [有出处的业务流程、跨组件检查和原计划复测](docs/implementation-status.md#w4-journeys)。本机测试副本和独立 stdio 验证，另用两次真实 Codex 会话获得草案与修复建议。浏览器按观测缩小范围，离线生成样本，回归优先级、JUnit 和两种 CI 模板完成本地核对。
- [ ] W4.P7 / P9 · 项目方提供已有可恢复副本、可用角色、授权和独立预期后，在陌生应用计时，分别记录人工必填、实际审核、定制代码、未覆盖项和恢复证据。真实客户端自主调用与 GitLab 执行器实跑另验。不得以合成用例计作独立验收。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT · [助手引用原文提案与独立核对](docs/implementation-status.md#w4-cited-rules)。完成本机样本、GET 与 MongoDB 计数、失败上下文、增量排序、一次授权 CI 和观察插件预览。真实客户端自主提案与外部 CI 待验。
- [x] W4.UI · [设置分区和无模型引导](docs/implementation-status.md#w4-cited-rules)。桌面构建产物隔离验证两种主题、回到草稿和更新入口。新装 EXE 原生流程仍待用户试用反馈。

- [x] W4.P3 / P5 / P7 / P9 · [助手接入、规划、无测试样本、修复证据与项目复用](docs/implementation-status.md#w4-guide)。三类配置独立进程切换，匿名目标、独立预期、原计划复测及模板再次运行通过。本轮验收到本机协议，真实客户端和独立用户计时保留待验。
- [x] W4.P5 / W4.EXT · [增强 GET 契约和快照差异，增加三种本机只读观察](docs/implementation-status.md#w4-guide)。已核对 WebSocket 首条事件、MongoDB 普通集合数量、Podman 提供的 Docker 兼容接口。原生 Docker 和真实业务服务未验。

- [x] W4.UI / P7 · [Windows 交付包清理与依赖审核](docs/implementation-status.md#w4-scoped-checks)。本机核对 ZIP、安装器内嵌文件及隔离安装。三组开发样例移出，内部支持文件移至 resources，保留离线浏览器，核对原版升级回退。未发布。
- [x] W4.P3 / P5 / P7 / P9 · [静态推荐、按需求选测、失败定位、变化回归与历史复用](docs/implementation-status.md#w4-scoped-checks)。限已识别的可信测试与同一连接的核验记录，三种本地协议配置验证。真实客户端另验。
- [x] W4.EXT · [RabbitMQ 和 Kafka 观察与项目插件管理](docs/implementation-status.md#w4-scoped-checks)。仅限随包受信观察器及本机隔离副本，已核对版本不兼容、停用、移除、回退与保留历史。多节点和第三方代码不在此范围。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT [受信插件、助手发现、异步回执与 alpha.4 候选](docs/implementation-status.md#w4-observer-plugins)。仅覆盖本机隔离验证。旧计划兼容、两种关系库、Redis、项目记忆及安装回退已核对。真实客户端和用户试用仍按下方待验项处理。

- [x] W4.P3 / P5 / P7、W4.EXT [多步与并发接口的实库观察](docs/implementation-status.md#w4-live-sequence)。两种可恢复本机副本、观察者权限、受控失败、恢复重验、同计划复测和三套助手配置的本地协议均已核对。外部试用及首次接入计时仍独立待验。

- [x] W4.P3 / P4 / P5 / P7 / P9、W4.EXT [alpha.4 本机候选](docs/implementation-status.md#w4-alpha4)。助手提案与独立审核、受管 API 序列与状态采集、历史回归选择、浏览器发现和可逆检查。已完成隔离开发验证及 Windows 候选整理，未公开发布。独立试用沿用下方 P7 / P9 条目。

- [x] W4.UI / P7 [Windows alpha.3](docs/implementation-status.md#w4-alpha3) 已发布，核对公开文件、签名、安装器切换和回退。独立试用单列。
- [x] W4.P7 / W4.EXT [连接自检、备用更新路径和分组事件顺序](docs/implementation-status.md#w4-alpha3) 已完成开发分支的限定验证。实际客户端和首批用户反馈仍按下方 P7 / P9 接收。

- [x] W4.P3 / P5 / P7 / P9、W4.EXT [助手选择、项目历史与受审复测](docs/implementation-status.md#w4-project-history) 及离线数据库、资源、队列和性能核验。本机限定验证。独立试用与真实客户端复核继续保留。

- [x] W4.UI / P7 [Windows 更新与连接迁移](docs/implementation-status.md#w4-desktop-updates) 的本机实现。验证签名、手动安装确认、旧配置保留、固定入口、回退和本机连接。
- [ ] W4.UI / P7 隔离 Windows 的缓存安装、重启、回退、数据和本机协议重连已核对。待维护者复验同机空缓存全程在线升级，独立试用者复核真实用户安装与三款助手的实际登录重连，提供版本与脱敏记录。

- [x] W4.P3 / P4 / P5 / P7 / P9、W4.EXT [开发助手连接与本机核验](docs/implementation-status.md#w4-agent-plans)。同一 MCP 连接按顺序完成方法接入、变更选测、受限草案、失败与复测建议、记录与重复状态核对。仅本机实现及限定验证。独立试用者的冷启动耗时、人工修正次数、真实客户端记录仍在原 W4.P7 / P9 验收范围。

- [x] W4.P3 / P5 / P7、W4.UI [个人实验版与本机连接](docs/implementation-status.md#w4-alpha)。保留团队数据，隐藏桌面团队入口。项目发现、CSV 计划草案、独立授权和复测在同一条连接核对。
- [ ] W4.P7 / P9 [独立试用](docs/alpha.md)。请未参与开发的试用者记录下载版本、接入总时长、人工干预、首次失败与复测结果。待干净 Windows 和真实客户端用户复核，保留未测项。

- [x] W4.P3 / P5 / P7、W4.EXT [共用授权、三种客户端配置与状态核验](docs/implementation-status.md#w4-agent-kit)。可保留原始失败、审核补丁、复用计划复测。已核对真实 Codex、受控响应驱动的 OpenClaw、WorkBuddy 配置的协议调用及本机并发写入对照。
- [ ] W4.P7 [客户端实机复核](docs/implementation-status.md#w4-oscar)。WorkBuddy 桌面模型已按文本复核四份回执，项目与临时用户配置均未产生直接工具调用。待操作者在客户端启用只读连接，核对 test_result 的回执和审计。保留 Codex 附加事件 REVIEW，OpenClaw 真实模型决策按用户决定暂缓。

- [x] W4.P3 / P5 / P7、W4.EXT [多文件命令行任务、助手修复提议及原计划复测](docs/implementation-status.md#w4-cli-repair)。一个未经故障注入的公开发布包在三组输入上发生同一种静默文本损坏。真实 Codex 提案经复核仅应用到本机一次性副本，六项复测通过。客户端附带事件归因仍为 REVIEW。
- [x] W4.P4 / P9 [本机浏览器请求记录投影与静态目录建议](docs/implementation-status.md#w4-cli-repair)。无需手工删除每条记录中的额外字段。两套已有副本的环境声明各少一项，权限和独立判据仍需审核。首次接入总量仍待实测。

- [x] W4.P4 / P9 [从受审请求记录生成单页权限草案](docs/implementation-status.md#w4-scope-data)。两组已有副本各跑通原版、注入故障、复测和恢复。仍依赖环境方预先授权的采集和独立基线，首次接入总量待验。
- [x] W4.P3 / P5 / P7、W4.EXT [接口、导出数据和受限命令行任务](docs/implementation-status.md#w4-scope-data)。验证按键错配、额外文件、凭据复核和更正后的重跑。仅限本机受审样本，不含宿主进程、端口、注册表或工业设备。

- [x] W4.P4 / P9 [采集控件与接口、审阅助手提出的规则、展开一次编辑](docs/implementation-status.md#w4-spa-start)。两套本机副本复测并核对恢复，保留原始失败。用户无需录入控件和字段映射。
- [ ] W4.P4 / P9 首次接入合计 5–8 项的硬门槛仍未通过。先在现有两套副本核算首次准备与授权，减少实际手填项。环境负责人提供明确边界、只读权限和独立基线，不能沿用上一轮的审批。满足总量后再由独立开发者在已运行、已授权、可恢复的第三个应用计时。当前没有该副本。
- [x] W4.EXT [本地文件测试插件与扩展模板](docs/implementation-status.md#w4-file-plugins)。验证 JSON、CSV 正反例与原凭据复核，两个新模板包在 SDK 中安装、编译及移除。发布与真实界面验收未执行。

- [x] W4.P4 / P9 [由编程助手匹配单次编辑和关联日志](docs/implementation-status.md#w4-policy-assist)。两套已有副本各做正常、故障和复测。六次恢复已核对。分别记录初始声明、控件清单和剩余配置量。客户端附加事件仍待复核，未替代新应用计时。
- [x] W4.P4 / P9 [生成和复核单次编辑的策略草案](docs/implementation-status.md#w4-policy)。Grafana、Directus 在复用与不预填日志规则的对照中分别保留 12/34、25/88 个观测值。同一应用的策略摘要一致，12 次提交和恢复已核对。新应用计时仍单列。
- [x] W4.P4 / P9 [单次编辑的通用比对与配置重建](docs/implementation-status.md#w4-single-flow)。Grafana 22/27、Directus 47/54 项可通过已授权的实测观测和模型选择重建。原版、注入、复测均通过预定对照，六次恢复已核实。
- [x] W4.P4 / P9 [从独立的权限清单采集单次编辑](docs/implementation-status.md#w4-intake)。两套本机副本不再预载完整执行配置。兼容和精简草案对照均为 PASS / BLOCK / PASS，12 次恢复已核验。分别记录授权、独立预期、观测重建和新增配置量。
- [x] W4.P4 / P9 [接入已运行服务并复用控件选择](docs/implementation-status.md#w4-attach)。两个已有样本各用真实客户端和离线回放验证一次正常、故障和复测对照，12 次写入及恢复可复核。首次准备、策略规模与后续复用分开计量。部署与复位由环境方负责。

- [x] W4.P4 / P9 [冻结引擎跨应用接入计量](docs/implementation-status.md#w4-grafana)。本机 Grafana 的首次提交、核验与恢复耗时 1,882.309 秒。模型提出 4/27 项配置，外部接入 23 项和 479 行 Python。已有 556 个文件指纹一致，受控关联记录误改被阻断。
- [ ] W4.P4 / P9 新应用首次接入十分钟目标仍未达成。等待环境负责人提供已运行、可恢复的陌生隔离副本、测试角色、授权和独立预期。冻结入口，从编写策略起计入人工修订与重试。环境部署单列，不以旧应用复跑代替。

- [x] W4.P4 / P9 [从合成样本生成单页应用配置草案](docs/implementation-status.md#w4-spa-setup)。同一 Directus 的两套表、三个操作用真实客户端生成候选，测试执行前核对摘要。第三个操作仅加配置，从开始配置到报告生成 524.99 秒。独立新应用十分钟接入尚未验证。

- [x] W4.P4 / P9 [单页应用与 PostgreSQL 关联记录核验](docs/implementation-status.md#w4-spa)。本机 Directus 两轮真实客户端选控件、单次保存、检查变更历史、提出修复与复测均可复查。限定为受控漏记故障，仍需人工接入与独立预期。

- [x] W4.P4 / P9 [第三套开源副本的配置与修复复测](docs/implementation-status.md#w4-notes)。样本生成列表与详情读回配置，Codex 选择字段并定位受控截断故障。原版、注入、原计划复测分别为 PASS、BLOCK、PASS。独立项目验收仍按下一项条件等待。

- [x] W4.P4 / P9 [本机 HTTP 表单提交与独立回读](docs/implementation-status.md#w4-local-site)。两套开源副本共用 JSON 配置入口，无需为测试编写登录、提交或详情回读函数。真实客户端两次提出字段与顺序。四次业务提交与恢复核验通过，原版 Django 的标签缺陷仍阻断整体结论。
- [ ] W4.P4 / P9 在独立项目上复验同一流程。等待项目方提供允许写入的隔离副本、测试角色和独立验收预期。外部客户端归因独立留档，暂不投入开发。

- [x] W4.P4 / P9 [从匿名巡检告警到可恢复试填](docs/implementation-status.md#w4-issue-trial)。合成故障与正常对照分离，两次真实客户端选择和六组工具请求、回复可复核。Django 渲染副本单独按脚本检查。未提交表单。
- [ ] W4.P4 / P9 严格客户端归因仍为 REVIEW。W90 两次记录各有 5 个、W91 两次记录各有 4 个无父调用、无完成状态的通用事件。待客户端提供可关联事件后复测。原始记录不追认。

- [x] W4.P4 / P9 [从本机页面定位无障碍问题](docs/implementation-status.md#w4-browser-accessibility)。CLI、离线报告和只读 MCP 可提供匿名位置。Django 两个渲染页面复现同一处已知问题，并按各自原计划复查。未提交表单或核验业务写入。真实客户端事件归因仍待复核。

- [x] W4.P4 / P9 [由受控表单生成配置](docs/implementation-status.md#w4-browser-setup)。CLI 和只读 MCP 已接入。本机两套开源副本复用同一扫描逻辑。无需预填字段对应表，仍需独立样本、访问范围和本机传输。真实客户端严格归因仍待复核。

- [x] W4.P4 / P9 [第二个开源应用的本地验证](docs/implementation-status.md#w4-django-blind)。Django 原版新增与修改均成功。发现一处共用模板标签缺陷，Codex 提交本机修复并复测。独立点击核对从 0/8 到 8/8。保留第一次执行失败，严格客户端归因仍待复核。

- [x] W4.P4 / P9 [Flaskr 无预填字段映射与自主定位](docs/implementation-status.md#w4-flaskr-blind)。四次真实 Codex 会话，原版通过，存储和展示两处注入故障分别定位并修复，保留一次未复测。严格客户端归因与陌生项目验收仍待完成。

- [x] W4.P4 / P9 [隔离 Flaskr 修复与原计划复测](docs/implementation-status.md#w4-flaskr-repair)。两次真实 Codex 会话均完成 BLOCK → 修改副本 → PASS。错误修复对照仍为 BLOCK，原始失败及恢复均可复查。客户端严格归因仍为 REVIEW，沿用下方独立待办。

- [x] W4 运维维护 · [隔离官网与 TestOS 生产网络](docs/implementation-status.md#w4-site-isolation)。已核对公网资源、服务别名、Web 重建、原有数据卷和启动配置。未停机重启整个官网或公共代理。

- [x] W4.P4 / P9 [本机限定范围](docs/implementation-status.md#w4-form-compiler)。已核对来源、生成步骤、独立规则、跨记录状态、越权与恢复、客户端与开源对照。模型建议 5/6 匹配，1 次无有效响应。
- [x] W4.P4 / P9 [纯文本记录的本机验证](docs/implementation-status.md#w4-browser-case)。服务端分配键、独立回读、权限与恢复、可复用步骤、布局变化后人工重审、MCP 核对。保留早期数值流程在 Flaskr 上未执行的结果。
- [x] W4.P4 / P9 [逐轮浏览器决策的本机验证](docs/implementation-status.md#w4-ui-explore)。通用手势、结构提示、核准范围内选择与离线复核。6 次虚构场景模型决策和离线对照完成。Django Admin、Datasette 在核对依赖后两轮各核验 13/108 个控件，保留原始失败及未覆盖项。
- [x] W4.P4 / P9 [原页面控件覆盖与复原](docs/implementation-status.md#w4-ui-coverage)。同预算核验 24/108。分批扩展三轮各 46/108，含 3 项已声明的主题切换。仅结构生成 43/108。旧记录复核、去重与越界拦截通过。
- [x] W4.P4 / P9 [控件前置条件与约束数据的本机验证](docs/implementation-status.md#w4-ui-paths)。两个前置操作加一个目标的分层回放只在隔离样例通过。开源适配器复查到 1 条启用条件与 2 个窄屏控件，不增加桌面计数。
- [x] W4.P4 / P9 [字段用途建议与可复核试填](docs/implementation-status.md#w4-field-review)。4 组虚构模型建议与本机冲突处理符合预设。两套开源副本各轮 14 个可试填字段均已操作并复原，仅 2 项可从原生声明识别用途，12 项待澄清。未在开源应用中提交表单。
- [x] W4.P4 / P9 [独立预期与逐条回读的本机验证](docs/implementation-status.md#w4-record-readback)。受管表单每步核对页面、接口和 SQLite 的完整整数明细。相同合计下的展示错配、缺证停步、跨记录操作、恢复与原失败复测已验证。
- [x] W4.P4 / P9 [字段澄清、动态约束与生成步骤的本机验证](docs/implementation-status.md#w4-context-plan)。按已核对的表单生成 v4 草案，缺预期不提交。两轮各试填并还原 14 项。原有 12 项用途不明，新一轮仍有 11 项不明。真实模型歧义组不可用。
- [x] W4.P4 / P9 [带上下文的逐步试填和续测](docs/implementation-status.md#w4-form-agent)。虚构表单完成同预算首轮对照并保留两次回复格式失败。短标签组续测成功。默认模型实际参与本机 Django Admin 的 2 次可逆试填。未提交表单。
- [x] W4.P4 / P9 [外部 Agent 逐步检查与离线复查](docs/implementation-status.md#w4-agent-session)。两次真实 Codex 会话均检出同一合成故障，客户端事件保留 REVIEW。两套开源副本由脚本调用会话，复核并还原 43/108。保留续测前的 38/108 和未测原因。
- [x] W4 公开仓库入门维护。两分支中英文说明、30 秒回放、首次失败与修复后复测已核对。[发布范围与检查](docs/implementation-status.md#w4-agent-paths)。流量变化未评估。
- [x] W4.P4 / P9 [外部 Agent 控件依赖检查](docs/implementation-status.md#w4-agent-paths)。本机验证逐层复核、重新批准、恢复和离线核对。两套开源副本复查了 7 个前置操作，1 个表单动作变为可用，未执行。去重后仍为 43/108。
- [x] W4 维护 · [层叠 T 与桌面打包检查](docs/implementation-status.md#w4-brand-t)。统一两端的品牌标志、浏览器标签和 Windows 图标，补齐本地打包依赖。
- [x] W4.P4 / P9 [未验证控件的原因复查](docs/implementation-status.md#w4-gap-review)。在两套本机副本上复核 11 项隐藏、3 项禁用、5 项缺少按钮预期。旧报告可回查，状态变化不计入已测。
- [x] W4.P4 / P9 [结构配对、受约束的多步计划与跨端交接](docs/implementation-status.md#w4-guided-ui)。同一清单两轮各 45/108，含 2 个新核验的导航开关。独立 PyDoc 清单两轮各 12/142。受管连续表单、历史比较、本机 EXE、Web 引用与离线交接已核对。
- [x] W4.P4 / P9 [Local client reply checks, control relationships and review templates](docs/implementation-status.md#w4-client-replies). All 10 new replies matched local evidence. Both isolated runs reproduced 45/108. The incomplete local template cannot create an executable reference.
- [ ] W4.P4 / P9 Strict Codex acceptance remains open. Preserve both 0/4 series. The new series had zero connection errors and 18 unverified tool events. The maintainer needs an independently attributable client trace or a supported direct-call mode before rerunning the same strict check. Do not retry unchanged sessions.
- [x] W4.P4 / P9 [Reversible menu prerequisites and offline comparison](docs/implementation-status.md#w4-menu-prerequisites). Two local trials each confirmed two supplemental openers, four distinct visible links and an enabling path for one of three disabled form commands. No menu destination or form command was invoked. The original score remains 45/108.
- [x] W4.P4 / P9 [Conditional menus and paired lists on disposable views](docs/implementation-status.md#w4-view-conditions). Two final local trials each reproduced eight recovered checks in five states. Two menu entries became visible in separate variants. A populated list enabled one command on load and selecting its item enabled another on the edit page. The original add page remains separate. No menu destination or form command was activated. Original coverage remains 45/108.
- [x] W4.P4 / P9 [Model-directed submissions on two disposable copies](docs/implementation-status.md#w4-directed-submissions). The default model drafted samples and decided when to fill and submit. Four posts, one injected silent edit caught, both databases restored and both receipts verified offline. Desktop bridge and Web reference handling checked separately. Original coverage remains 45/108.
- [ ] W4.P4 / P9 Review whether an agent can use the anonymous counts to choose a useful first step or request missing context on isolated, ambiguous controls. Compare with the same options without counts and keep unobserved dependencies, the two icon-button warnings and console event open. Preserve the 63 original gaps separately from supplemental checks, theme checks and PyDoc. Additional pages, queries and writes require owner approval. Business actions also require independent expectations and resettable data.
- [ ] W4.P4 / P9 复查带图组的第二步与不同模型在同一来源下的表现。原额度已用完，须由用户授权新的目标模型与额度后恢复。不将离线模拟计为真实能力。
- [ ] W4.P4 / P9 在获准的可恢复副本上核对陌生字段与独立业务预期。结构核验已超过本机 40% 检查点。字段语义与业务正确性分开验收，保留原始未知和模型失败记录。缺证不得判为业务通过。
- [ ] W4.P9 独立项目试用。模型未接入真实业务项目。含单独声明的历史对照仍有 62 项未核验，保留 Trac、Excalidraw 等缺口。项目方提供授权可恢复副本、角色、独立业务预期和复核人后恢复。

<a id="w4-professional"></a>

按[总路线图](ROADMAP.md)逐项核验。已有范围的通过记录保留，扩展能力单独验收。2026-12-21 [合并专项回归](docs/implementation-status.md#w4-professional) 400 项通过，0 失败、0 跳过。真实客户端事件仍需复核。勾选仅表示对应的限定范围已核验。

- [x] W4.P4 / P7 / P8 / P9 [本机连续验证与控件对照](docs/implementation-status.md#w4-form-sequence)。浏览器与自有 Windows 复选框共用判定。连续表单的三种错误阻断、两种缺证停止、关联复测、恢复、Web 保存引用、桌面执行和 Agent 回读已核验。限同一条新记录和受管副本。
- [ ] W4.P4 / P9 陌生业务预期仍需人工核对。真实模型四份合成建议中两份未得到可用结果，授权已耗尽。后续经授权核查失败类型与边界样本。项目方提供可恢复副本、测试角色、写入许可、独立业务预期与试用者后恢复外部验收。
- [x] W4.P4 / P9 [三类开源应用隔离基线](docs/implementation-status.md#w4-oss-ui)。17 个登记页面，51 份记录，25 对同计划比较。保留 1 次已确认误报、3 个页面的快照缺口和白板资源限制。独立写入对照不计作自主测试。
- [x] W4.P4 / P9 [隔离应用中的角色会话、范围探索与可逆控件](docs/implementation-status.md#w4-role-session)。两类开源应用、两种适配器角色、过期停止及 18 对计划已核对。保留 Trac 的选项复位失败与两项未验证。
- [x] W4.P4 / P9 [控件行为与跨页独立回读](docs/implementation-status.md#w4-control-effects)。Trac 命令式选择与原失败分开核对。19 次合成跨页试验，8 次阻断、4 次证据不足、7 次关联复测通过。受管副本均恢复或未变，限单次提交。
- [x] W4.P4 / P8 / P9 [通用界面验证的本机范围](docs/implementation-status.md#w4-universal-ui)。状态和动作契约、限额发现、约束推导、独立核验、缺证阻断、跨驱动复核、增量计划和 MCP 只读交接。101 个已登记页面、2 个已知反例与同范围复测、3 类上游隔离页面已复查。保留原失败，不能据此批准全站或替代外部验收。
- [x] W4.P4 / P9 [本地表单写入与恢复](docs/implementation-status.md#w4-form)。已核对离线表单、独立回读、受管副本恢复、保留原失败的同范围复测和 MCP 只读交接。11 次合成试验与 106 项相关回归，限于已审核的本地应用和 SQLite 副本。
- [x] W4.P4 / P9 [本机动态表单验证](docs/implementation-status.md#w4-form-client)。离线核对 Fetch / XHR 的请求与计划，同应用角色和副本下独立回读。React 和 Vue 共 6 组植入故障与关联复测。129 项相关回归通过，已重新核验原生表单的 11 份旧报告。限于经审核的单文件脚本及受管副本。
- [ ] W4.P4 / P9 下一项是独立项目方授权的可恢复环境验收。由项目方提供已隔离的测试应用、可回滚数据、测试角色与独立预期，确认写入范围、核对方式及恢复证明后再运行。缺条件保持 NOT_RUN。真实 Agent 与独立试用继续按 P8 / P9 记录。
- [x] W4.P2 / P4–P6 / P8 / P9 本机入口。[画布、联合验证和 Agent 交接](docs/implementation-status.md#w4-workflow-local)已核对，桌面原始阻断保留，限定一次的 MCP 复测通过。仅合成服务和协议级调用。Web 无本机执行权限。不替代下列独立验收。
- [x] W4.P1 [专业测试能力审计](docs/professional-audit-20261220.md)。沿实际调用路径复查十一项能力、限制和证据。
- [ ] W4.P2 k6。[五种负载、限额、保护、历史对比与无指标观测](docs/professional-testing.md)已在本机核验。已复查两次 30 分钟单用户观测，首次负载机饱和无效，复跑 30 个窗口完整。本次同一服务四段各 30 分钟均有效，共 7122 次请求，段间空档 8.60 秒。未设延迟目标，保留 INCONCLUSIVE。连续多小时与真实容量仍需获准的环境及指标。
- [x] W4.P3 API 本机限定范围。OpenAPI 3 JSON 候选、GET 顶层契约、显式白名单参数、上一步数据核对、正反例、同计划复测。鉴权、复杂嵌套和写入不在范围内。
- [ ] W4.P4 Playwright。已复查授权交互、窄屏和主题、原图核验、基线与复测。动态文字定位、未批准变化阻断与计时页复测已核对。陌生站点的登录会话和独立业务验收待验。
- [x] W4.P5 数据与资源本机限定范围。已核验 SQLite 行数、整数合计与可选的逐键摘要，可选进程的 CPU 时间与驻留内存逐阶段记录。无多进程或外部数据库结论。
- [x] W4.P6 多驱动本机限定范围。[同一计划](tests/integration/test_local_verification_e2e.py)串联浏览器、接口、负载和数据，HTTP 结果符合预期而合计改变时阻断。另有[两种结构](tests/integration/test_local_consistency_e2e.py)核验接口与数据库不符、等总量互换及缺证。
- [ ] W4.P7 环境。[受管 SQLite 副本](docs/adr/0052-local-recovery-and-retest.md)已验证自动复位、初态污染阻断、独占租约、失败后停测与手动恢复。外部系统需环境负责人提供获准的复位范围和复核条件。
- [ ] W4.P8 Agent。已通过离线跨进程回读和防重复执行。本轮新增两次真实 Codex CLI 限定修复，均同计划 BLOCK → PASS，第二次回读复测结果。首个调用前有连接异常，另有通用工具事件，保留 REVIEW。由客户端维护方复核事件含义，另行授权后才能新增会话。陌生项目与 WorkBuddy 未验。
- [ ] W4.P9 独立验证。FastAPI、Vuex 后新增 Datasette 0.65.1 本机适配验证，[15 次运行](docs/implementation-status.md#w4-professional)已复查。动态计时文本曾导致无法判定。本轮保留计时文字完成另 15 次核验。新增 `plan-local` 只读草案和四个开源包目录扫描。仍缺独立使用者记录首次接入时间和干预成本。
- [ ] W4.P10 [四组对照](docs/professional-testing.md)。[合成预实验](docs/professional-testing.md#pilot-w58)中自测漏掉重复读取错误，TestOS 未覆盖出库写入，原始候选未发现缺陷。正式对照 NOT_RUN，等待独立保管样本、复核人、固定版本与同额授权。保留 V1–V5。

- [x] W4.UI · [十项通用能力审计](docs/testing-audit-20261220.md)。265 项本机专项回归通过。分开记录静态发现、可执行测试、受控样本和未验证范围。
- [x] W4.UI · [合成对照设计与封存](scripts/logic_pilot/corpus.py)。10 题、20 个隐藏故障、三组各 40 条补测。限定数据、预算和评分，不占正式试验席位。
- [x] W4.UI · [Codex 补测对照和离线回放](docs/implementation-status.md#w4-logic-pilot)。未发现原始实现缺陷。三组均补上 4 个自测缺口，合并检出为 20、18、18。TestOS 组没有显示额外检出优势。未启动真实项目单人工程试验和正式 V1–V5。

- [x] W4.UI · [隔离 Windows 原生选目录与本地验收准备](docs/implementation-status.md#w4-picker-trial)。首页、一键测试、工作流三处选择器及报告回读经实测。已核对无答案试用包、WorkBuddy 故障与正常对照、SQLite 合成订单。
- [x] W4.UI · [WebView2 启动兼容、异常提示和 Windows 安装维护](docs/implementation-status.md#w4-windows-recovery)。隔离系统复现旧版首次失败，新版无外部路径指定进入工作台，完成真实选目录、报告回读、升级、回退、切回与卸载。并行负载下启动与首报均超时，单独自动化复测达标。
- [ ] W4.UI · [独立 Windows 试用](docs/local-pilot.md)仍需设备负责人提供正常登记的干净 Windows 和非开发试用者。保留首次计时，另核实跨版本报告兼容。L2.8、W4.UI.8、W4.UI.9 和 W4.3 保留各自验收条件。

- [x] W4.UI · [Windows 内部试用包与公开样本复测](docs/implementation-status.md#w4-native-alpha)。已核对 ZIP、实际 EXE 五组场景和三项公开源码及对照。补充测试暴露一处分隔符边界差异。保留六项开源复测结果、未判定和首次失败。原生选目录由上项补验，独立新用户及 W4.UI.8 仍待复核。

- [x] W4.UI · [节点与模板分栏、步骤视图和 TestOS 本机产品回归](docs/implementation-status.md#w4-editor-walkthrough)。修复首次创建工作空间后无法创建项目。565 项 Python 测试分组复核通过，双端编辑、隔离控制台与真实本机 k6 已验证。W4.UI.8 独立复核仍待验。

- [x] W4.UI · [可审阅的工作流修订、本地输入与证据回查](docs/implementation-status.md#w4-guided-edit)。双端和隔离交互已检查，保留原有失败及未验项。
- [x] W4.UI · [真实规划复查、授权发现、依赖与完整复测](docs/implementation-status.md#w4-discovery-retest)。原 6/8 保留，另获授权的 4/4 次复查符合预期。两个 Python 项目与 Vuex 本机复跑，保留跳过和不确定结论。W4.UI.8 仍待独立复核。

- [x] W4.UI · [首页、工作流会话和模板交互](docs/implementation-status.md#w4-session)。多标签关闭、草稿恢复、桌面选模、助手上下文、签名模板和断网回退完成本机回归。付费模型未调用。W4.UI.8 独立复核继续待验。

- [x] W4.UI · [指定结果观察与独立逻辑样本](docs/implementation-status.md#w4-reusable-observations)。已核对跨场景复用、区域错配、缺证、整数反例和旧计划兼容。控件顺序草案仅验证模拟模型，真实模型建议质量及人工复核仍归 W4.UI.8。

- [x] W4.UI · [本机页面发现、授权交互与同页多步回归](docs/implementation-status.md#w4-local-exercises)。Vuex 库存对照复现与同计划复测、Django 必填输入恢复及缺证保护已验证。仅限浏览器端隔离状态。未验收真实账号、跨页面写入或服务端数据回滚。

- [x] W4.UI · [dev/next 集成、主流程走查与公开项目复测](docs/implementation-status.md#w4-project-review)。修复测试候选与执行范围混淆、Node 空执行误报通过、pytest 预期异常缺失未被识别。独立用户和正式盲测仍待验。

- [x] W4.EXT [官方签名扩展目录上线](docs/implementation-status.md#w4-market) · 真实 Windows 客户端验证两版安装、执行、回退和卸载后证据保留。本机 Web 连接线上目录并模拟断网。未升级生产工作区。

- [x] W4.EXT [本地声明式扩展与双端验证](docs/implementation-status.md#w4-ext) · 按 [ADR 0041](docs/adr/0041-local-extensions.md) 完成 SDK、巡检证据端口、模板、安装管理、项目历史与助手推荐。仅限内置操作组合，未开放第三方代码与公共分发。独立试用仍待验。
- [x] W4.EXT [统一系统工具导航](docs/implementation-status.md#w4-ext) · 扩展中心和驱动中心均为独立页面，保留单包详情抽屉及画布内模板选择。完成双端本机回归。

- [x] W4.1 [多步业务采样（本地验证）](docs/implementation-status.md#w41)。对照足量请求、流程样本不足、参与虚拟用户不足和业务失败。核验缺证不放行。
- [x] W4.2 [本地多轮对比验证](docs/implementation-status.md#w42)。固定负载、验收门槛、数据策略和版本，重复运行并区分可比、不可比和未测项。
- [ ] W4.3 **延后，等待 ERP 环境负责人确认**。授权环境多会话验收。确认账号隔离、业务操作、并发上限、阈值和恢复方式，保留复跑、清理和对比证据。缺少授权时不开展 ERP 测试。
- [x] W4.UI.1 [本地验证](docs/implementation-status.md#w4ui1) · [单页浏览器信息与事件采集](docs/ui-testing.md)，隔离正反例、授权边界、证据完整性。
- [x] W4.UI.2 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 受控导航、页面状态地图和未探索原因。
- [x] W4.UI.3 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 版本化巡检规则与阴性对照。
- [x] W4.UI.4 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 组件测试计划、判据及风险确认。
- [x] W4.UI.5 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 界面覆盖率和未测项。
- [x] W4.UI.6 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 多视口、多主题检查。
- [x] W4.UI.7 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 视觉基线与跨版本回归。
- [ ] W4.UI.8 模型辅助诊断与复核。[聚合指标](docs/implementation-status.md#w4uitour)、[匿名草案走查](docs/implementation-status.md#w4-ui-planner-check)、[原始漏选](docs/implementation-status.md#w4-label-check)、[观测记录复验与函数样本](docs/implementation-status.md#w4-seq)保留。[真实模型合成截图复核](docs/implementation-status.md#w4-visual-check)检出 1/2，漏报 1，两张正常图无误报。浏览器旁证另列。独立复核待有未参与开发的人选后用 work/w4-visual-46/review.html 继续。本轮额度 4/4，新增模型请求需另获授权。
- [ ] W4.UI.9 Agent 反馈与固定计划复测。[本次 Codex 本机修复](docs/implementation-status.md#w4execution)已验证，WorkBuddy 按用户要求暂缓。
- [x] W4.UI.10 [限定范围本地验证](docs/implementation-status.md#w4uitour) · 跨浏览器和移动视口验收。

### W4.UI 本轮产品验收（2026-12-16）

- [x] [统一操作弹窗和报告边界](docs/implementation-status.md#w4-themed-decisions)。覆盖项目重命名、取消与归档、报告追溯布局和两端共享样式，保留系统文件选择与打印。

- [x] [修复 PR #4 的严格类型检查](docs/implementation-status.md#w4-type-checks)。2026-12-19 本机 207 个源文件通过，远端验收以对应提交的 GitHub Actions 结果为准。

- [x] [工作区布局、资产目录与桌面标题栏](docs/implementation-status.md#w4-work-surfaces) · [ADR 0040](docs/adr/0040-work-surfaces.md)。2026-12-19 主窗口固定一体式顶栏，旧系统标题栏偏好与双端布局已做本机隔离回归。Windows 跨屏、贴靠和干净设备独立试用待验。

- [x] [主流程走查、项目追溯、输入预检、需求与数据导入](docs/implementation-status.md#w4-input-review) · [ADR 0039](docs/adr/0039-input-review.md)。2026-12-19 完成本机隔离验证，25 组中 1 组超时后复测通过。独立试用及跨设备恢复仍待验。

- [x] [项目与任务归属](docs/implementation-status.md#w4-product-model) · 固定[产品模型](docs/adr/0038-product-model.md)，统一草稿、命名、首次保存与运行、六页筛选和历史关联。22 组桌面侧隔离检查与 Web 回归通过，保留跨设备恢复及独立试用待验。

- [x] [React Flow 共享画布与临时测试](docs/implementation-status.md#w4-react-flow) · 统一节点库、空值连线、断线保留内容、改接与撤销。18 组本机回归通过，外部验收仍待进行。

- [x] [输入端口与无测试文件项目](docs/implementation-status.md#w4-typed) · 共享输入、源码分析、FastAPI 与 HTTP 清单、项目摘要模拟规划、边界样本重新核对和标签隔离。仅限本机验证。

- [x] [工作流编辑器试用反馈](docs/implementation-status.md#w4-editor) · 扫描进度与取消、纯 Python 源码提示、输入草稿与绑定、自动命名、提问和本机 k6 测量。仅限本机隔离回归。
- [ ] 多标签已支持独立编辑和按目录隔离的只读检查。通用并行调度仍待验证预算、跨窗口互斥、停止与恢复归属，见 [ADR 0036](docs/adr/0036-typed-inputs.md)。

- [x] [版本化输入、八章运行报告和证据联动](docs/implementation-status.md#w4-standard-report) · 已验证双端共享视图、本机输入与前台执行、状态分离、旧记录、HTML 和无头 Edge 打印样例。仅限隔离验证。
- [ ] W4.UI 独立试用时复核输入的发现与复用、失败定位、跨设备恢复和系统打印。需要第二设备与独立试用者，未计为通过。

- [x] [双端工作流交互与证据定位](docs/implementation-status.md#w4nodes) · 四步展开、实时阶段、未验证原因、失败优先跳转。本机自动化验证，含 Web 隔离登录和真实临时配对。

- [x] [新建测试与只读四步计划](docs/implementation-status.md#w4flow) · 本机双端验证。范围仅含导航、计划预览、离线故障样例与证据打开。
- [x] [关联本机 UI 巡检运行、原计划和报告](docs/implementation-status.md#w4archive)，桌面刷新后从执行中心与测试报告恢复，Web 仅限同一次配对（接口隔离已验证）。

#### W4.UI · 产品完善优先，正式试用延后

- [x] W4.UI [产品结构与判据约束定稿](docs/implementation-status.md#workflow-product) · 仅文档决策。
- [x] W4.UI [驱动中心分离节点库](docs/implementation-status.md#workflow-product) · 本机迁移取消、单项确认与独立授权回归通过。
- [x] W4.UI [驱动中心列表、分类筛选和管理抽屉](docs/implementation-status.md#driver-center) · 双端布局与隔离本机包管理回归通过，未验线上团队服务。
- [x] W4.UI [网站与项目共享工作流编辑器](docs/implementation-status.md#workflow-product) · 首页快捷操作、手动模板、AI 采用、项目审查与 UI 证据本地回归。
- [x] W4.UI [六类节点与双端属性面板标准化](docs/implementation-status.md#node-inspector) · 节点库、固定操作区、全局参数、Agent 选中摘要及本地回归，真实模型与独立试用未验。
- [x] W4.UI [项目选择状态、可操作预检及无测试文件时的检查方式](docs/implementation-status.md#project-preflight) · 本地实测原试用项目、旧计划拒绝、语法与边界检查、模拟模型和文档回放，真实模型与独立验收未验。
- [x] W4.UI [项目归属、任务与版本、执行、问题、报告和复测关联](docs/implementation-status.md#project-context) · 本机及隔离接口验证通过。真实团队与旧端回退另验。
- [x] W4.UI [项目范围下的六个共享页面与首页](docs/implementation-status.md#project-pages) · 双端本机界面、隔离模拟接口、旧报告回看、停止后恢复的限定验证。独立用户及跨端回退另验。
- [x] W4.UI [多入口项目绑定与双端新旧前端往返](docs/implementation-status.md#w4-journey) · 本机样例复跑、变化拒绝、旧报告回读和原失败不变，限定隔离验证。
- [ ] W4.UI 在真实团队隔离环境验证跨设备绑定和已部署旧客户端回退。按 [ADR 0028](docs/adr/0028-workflow-product.md) 核对原失败、旧报告与派发次数，留存双端证据。

- [x] W4.UI [受控会话本机回归](docs/implementation-status.md#guided-session) · 取代下方直接分流。两条真实规划分段回放通过，独立项目对照、持续会话与真实模型工具选择未验。

- [x] W4.UI [首页网站需求分流](docs/implementation-status.md#w4siteentry) · 双端预填、本机授权、发现页面、选定操作、复测并查看截图。独立站点验收仍待进行。

- [x] W4.UI [发布前验证](docs/implementation-status.md#w4preflight) · [草稿 PR #3](https://github.com/zephastra/testos/pull/3) 代码提交 32823fc 六项检查通过。独立试用另计。
- [x] W4.UI [UI 证据与断言](docs/implementation-status.md#w4uiproof) · 侧栏模型规划、选择同源页面及入口交互、ui.v1 端口和独立验收，限本机隔离验证。
- [ ] W4.UI 真实模型规划质量和独立项目对照待授权。通用跨驱动端口和业务断言不在本轮验收结论内。
- [x] W4.UI [Agent 起草和节点调试](docs/implementation-status.md#w4assistplan) · 双端起草、配置预检、局部执行与进度，本地隔离验证。外部模型质量和真实使用待验。
- [x] W4.UI [工作区助手](docs/implementation-status.md#w4agent) · 两端摘要、确认发送与引用隔离验证。真实模型及独立试用待验。
- [x] W4.UI [节点拖动修复](docs/implementation-status.md#w4drag) · 标题和正文拖动、跨原点移动、取消与保存回归。
- [x] W4.UI [专业画布与操作验证](docs/implementation-status.md#w4canvas) · 双端工作区、节点库、拖线和框选、属性面板、AI 草案、运行日志、步骤视图与已存版本展开复用。
- [ ] W4.UI 后续架构专项 · 除已有 ui.v1 局部证据消费外的通用类型化数据端口、版本化嵌套子工作流与第三方节点协议，需先明确资产授权、兼容与证据链。当前不作为已支持能力。
- [x] W4.UI [共享界面升级与本地回归](docs/implementation-status.md#w4studio) · 导航、首页、组件、工作流、报告与驱动入口。独立用户和真实环境仍待验。
- [x] W4.UI [小窗口布局回归](docs/implementation-status.md#w4layout) · 首页、侧栏、计划、执行确认与工作流，限双主题和内置样例。保留独立试用待验。

[实现与验证范围](docs/implementation-status.md#w4editor) · [决策与回退](docs/adr/0023-workflow-editor.md)

- [x] 1–2 现有能力映射、共享节点定义与执行适配器。固定目录，未来第三方驱动仍需接入适配器。
- [ ] 3 [k6、Node.js 离线版本管理](docs/test-drivers.md)已实现。桌面包自带 Node.js 的检测、安装和实际执行已验。k6 多真实版本仍待验。
- [x] 4–5 双端通用新建入口、模板、本地匹配、可编辑依赖图、计划确认。限当前四种能力与汇总。
- [ ] 6–7 UI 巡检图已接入后台进程与共享目录接管。本机桌面支持项目测试与 UI 依赖、阻断和分项报告。真实异机接管、团队压测后台编排未验或未接入。
- [ ] 8 桌面 Hook 预览、注册、状态与解绑，Web 只读状态。Codex 本机会话已复测，[WorkBuddy 入口](docs/workbuddy-ui-trial.md)已保存，实际会话暂缓。
- [ ] 9 桌面默认真实模型已对虚构需求生成正确前序依赖、移动视口、暗色参数及澄清问题。团队直连和多样本稳定性未验。
- [x] 10 本机版本保存、重开、变更提示和结构模板导入导出已实现。文件往返未做原生双端验收。
- [ ] 11–12 [公开项目及双端检查](docs/implementation-status.md#w4mixed)已开展。Windows HTTP 内容差异未消除，仍不交付正式试用。保留原权限与证据判据。

[操作与结果](docs/implementation-status.md#w4studio)。延续 W4.UI.2–10，不改变 ERP 恢复条件。

- [x] Web 配对和独立桌面包共用本机巡检入口。限定开发机验证。
- [x] 同源链接、缺少的静态资源、候选控件发现和审批。
- [ ] 扩展原生与 ARIA 展开恢复已验证。跨页面登录、写入和复杂业务数据核验待验。
- [ ] W4.UI.8 截图模型传输通过本地替身，真实视觉判断待验。
- [x] 运行进度、覆盖、地图、截图与报告（本机）。
- [x] [巡检拦截原因与资源计数](docs/implementation-status.md#w4blocked)已在本机验证，保留旧报告和原判定。
- [ ] 独立 Swagger UI 四组隔离验证完成，HTTP 环境存在拦截，尚未完整通过。由环境维护者提供响应未改变的本机环境，按[对照步骤](docs/ui-testing.md#http-check)复验。
- [x] [W4.UI.9 原始证据校验和配对范围](docs/implementation-status.md#w4integrity) · 本地隔离回归通过，未代替真实客户端验收。
- [ ] W4.UI.9 本轮 Codex 已改码并提交一次信号，独立客户端自动接收与 WorkBuddy 待验。

## A3 原对话中的修复和复测（暂缓）

2026-12-15 用户决定先推进 W4。待用户恢复真实 Codex 会话后续接 A3.3 和 A3.5，保留原试用目录和证据。

- [x] A3.1 统一项目快照与当前验收状态。CLI、Hook、显式绑定项目的 MCP 一致拒绝旧结果和变更的规则，保留历史。
- [x] A3.2 验证两种 Hook 的失败反馈、原失败标识、受控重试、固定规则复测、重复事件和解绑。分别核对补测草稿、固定套件及失败证据标识。
- [ ] A3.3 Codex 真实会话，记录触发、收到反馈、只改实现、原验收依据复测、解绑。
- [x] A3.4 WorkBuddy 真实会话，首轮未触发，第二轮[桌面端对照](docs/implementation-status.md#a34-desktop-stop)已自动检查并返回反例，客户端未继续。第三轮[真实编辑反馈](docs/implementation-status.md#a34-real)已核对两个编号、同会话修复、同策略复测与重复事件，[三个试用项目均已解绑](docs/implementation-status.md#a34-disconnect)，旧命令已拒绝，历史保留。不得把手工、协议模拟或另一客户端的结果计入。
- [ ] A3.5 [本机回归已核验](docs/implementation-status.md#a34-disconnect)。等待 A3.3 的真实 Codex 会话、回执及解绑，之后再作阶段验收决定。

## L2 本地产品化

勾选仅指[本机候选版验证](docs/implementation-status.md)，真实模型与独立试用仍待验证。L2.8 由未参与开发的试用者在干净 Windows 上完成[试用记录](docs/local-pilot.md)后再评审。

- [x] L2.1 本地模型管理与凭据保护
- [x] L2.2 一键识别项目、环境和测试框架
- [x] L2.3 自然语言计划和确认
- [x] L2.4 实时执行进度
- [x] L2.5 报告和有依据的诊断
- [x] L2.6 无账号首次引导
- [x] L2.7 Windows 安装、升级和回退
- [x] L2.1–7 界面收尾 · 2026-12-15 共享模型管理、主题、工作台组件及跨端检查。[范围与验证](docs/adr/0013-shared-ui.md)
- [x] L2.1–7 共享界面收尾 · 2026-12-15 导航、首页、任务与报告组件、列表和桌面拆分，双端构建与 13 类元素明暗主题检查通过。[验证记录](docs/implementation-status.md#shared-ui-1215)
- [x] L2.1–7 公共页面专项 · 2026-12-15 在早期组件复用基础上完成双端源码复核、桌面拆分、外壳与命令、首页、任务与工作台、报告与诊断、驱动与项目资产、跨端回归。仅确认[本机公共页面范围](docs/implementation-status.md#shared-pages-1215)，保留各平台业务操作。
- [x] L2.8 前置复核 · [本机与独立开源包复核](docs/local-validation-20261215.md)，两项隔离选测未判定，按用户选择暂缓真实模型。
- [x] L2.8 前置修复 · [选测与隔离](docs/adr/0014-suite-resources.md)，原两项未判定入口在新包各两轮通过。独立试用仍待验。
- [x] L2.8 前置再验 · 新旧安装包独立目录回退、自检长路径修复、无模型首次执行与历史回读通过。[候选 1797306878170879900 及未验范围](docs/implementation-status.md#l2-review-1215)
- [ ] L2.8 干净 Windows 陌生人独立试用，记录首次启动与报告用时，按[独立试用表](docs/l2-windows-trial.md)复核并形成阶段验收决定

## 治理收尾 · 2026-12-13

- [x] G1–G3 盘点工作区代码、说明、验收记录，核对重叠和历史冲突。见[审计](docs/audit-20261213.md)。
- [x] G4–G6 专项归档到[总路线图](ROADMAP.md)，维护本清单和[开发约束](AGENTS.md)。
- [x] G7 明确本阶段验收证据和停止条件。
- [ ] G8 已收尾本地可核对项 V0。正式实验 V1–V5 保持未验收，本次仅按用户决定调整 L2 前置条件。

## V1 公开样本接入修复 · 2026-12-14

- [x] 按用户选择完成[公开项目复核](docs/public-validation-20261214.md)。日程异常、修复对照及再引入均稳定。价格变异检出从 1/3 到 2/3，再经定向补充到 3/3。外部 Codex 生成数据，实验者编排用例。正式 V1 不变。

- [x] 环境选择、Django 回归、文件识别、异常原因及原项目复测。见[状态](docs/implementation-status.md)。
- [ ] 无整数匹配时的 AI 草稿已用本地替身验证。实际在线模型和复杂规则可执行性仍缺证据。公开样本不进入正式计分，V1 仍缺独立交接材料。

## Phase 1 暂存 · 用两个独立项目验证价值

| 编号与状态 | 要解决的问题 | 依赖与下一步 | 核销依据 |
|---|---|---|---|
| V0 已核对 | 能否正确区分合成试验与正式证据 | 保留原结果与配对表，不重新抽签 | [审计记录](docs/audit-20261213.md)核对 24 个三组配对及未运行状态 |
| 单人工程试验 已登记未启动 | 无独立保管人时能否先跑通流程并记录成本 | 待用户决定开始。先提交基线，再选非内置样例的真实项目，缺陷限于已验证的检查能力。[条件](docs/benchmark.md) | 不计分、不替代 V1–V5。记录检出、误报、三次重放、干净版本误拦、人工和接入成本 |
| V1 阻塞 | 谁能独立判定结果 | 独立保管人提供两个授权、未曝光项目的脱敏快照与操作范围，指定盲审人。真实与植入缺陷分层 | 按[交接表](docs/benchmark.md#handoff)登记两份快照摘要、判据版本及密封位置，参试者无答案 |
| V2 待办 | 保证比较公平 | V1 后，实验主持人冻结原生、加强 Skill、TestOS 的资料、预算、版本、随机种子、复位和历史资产条件 | 两项目各有单命令验证入口，冷启动与历史组隔离，开跑前留存配置摘要和偏差说明 |
| V3 待办 | 测量真实增量 | V2 后，操作者按封存分配表运行两个客户端，先冷启动再历史组 | 每席都有执行或未完成原因、快照、费用或未知、首次耗时、操作次数、失败证据与清理结果 |
| V4 待办 | 排除误报和偶然成功 | V3 后，盲审人独立去重、裁决、同输入回放三次，分别核查修复与再引入 | 匿名裁决后再解盲，记录双向增量、共同遗漏、干净误拦、稳定性和成本，保留零增量 |
| V5 待办 | 能否结束本阶段 | V4 后，维护者复核偏差和误放行、规则变更、未恢复数据 | 归档可复核的脱敏明细和局限，在实现状态登记验收结论。证据不足则保持当前阶段，零增量须收窄结论，禁止宣称优势 |

## 其他阶段 · 只登记，不并行启动

| 编号 | 阶段与现状 | 恢复条件与验收证据 |
|---|---|---|
| U0 | 0 协议试点已完成 | 持续保护原失败、固定计划及仅观察指标，见[协议](docs/architecture.md) |
| L2 | 2 本地安装候选待验 | 按上方 L2 清单，干净 Windows 无开发环境或密钥，陌生人独立导入、测试、找到报告并复测，记录 30 秒启动和 3 分钟结果目标、升级恢复与缺驱动行为 |
| D5 | 5 设备证据候选 | [机器人仿真长期备选](docs/robotics-verification-proposal.md)中的二维回放已在 W4.EXT 开始，物理引擎和真实设备仍保留候选。有独立设备需求和授权才评估，先验只读标识关联、单位及时钟误差，无法关联不归因 |
| C6 | 6 同步和团队节点已有原型 | 有团队需求及成本上限才评估，核验隔离、冲突恢复、跨机执行与回滚。官网体验及下载中心最后，依赖本地独立试用 |

各项技术债按[审计编号](docs/audit-20261213.md)归属上述任务。补证时记录日期、验证环境、结果、证据位置、跳过项及剩余阻塞，保留历史记录。
