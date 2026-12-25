# TestOS 统一架构

[总路线图](../ROADMAP.md) · [详细系统设计](testos-system-design.md) · [决策与兼容性](adr/0002-verification.md)

## 专业测试基础设施

**充分利用大模型自身的理解、推理、规划和决策能力。TestOS 专注于提供通用测试工具、执行环境、可靠观察、独立验证、测试证据和长期记忆。避免通过大量业务硬编码重复实现大模型已经具备的智能能力。**

模型根据获准的上下文提出下一步。TestOS 在已观察、已批准的范围内执行，返回实际变化、未验证项与恢复结果。模型更换后仍能复核历史证据和复用已确认的业务预期。开发新能力时，先说明模型变强后仍需要工具保证什么，再决定是否扩展内核。

通用层只处理已声明的能力、状态、动作与证据。客户术语、路径、字段映射、角色、业务预期和允许的效果归项目资产或隔离适配器。模型建议不能增加权限、改变已确认的判据或直接决定结果。不同页面结构使用同一组可核对的契约。

[本地执行与证据契约](adr/0051-local-professional-testing.md) · [使用与复现](professional-testing.md)

[产品方向](../VISION.md)采用本地优先、Agent 可直接使用的入口。CLI、MCP、桌面和 Web 是同一套执行能力的适配层。工作流画布供需要编排的人使用。初次接入可从已授权目标、现有计划或测试脚本开始。当前支持范围以[运行记录](implementation-status.md)为准。

- 用户提供目标、业务预期和许可边界。Agent 只能提出方案。运行前列出可执行项、所缺数据、负载、写入和清理影响，绑定到原生计划与执行器。无约定的性能阈值时只观测，不补默认验收门槛。
- 在已有执行器内组合浏览器、HTTP、负载、数据核对和资源采样。驱动报告观测，内核按已确认的规则判定。按运行、步骤、时间窗和隔离数据集核对证据，分别报告业务结果、性能、环境与恢复。缺证、取消、清理失败和不可比较均保留为独立状态。
- 首轮保留计划、版本、观测、最小反例和复现入口。Agent 修复后沿用批准范围复测，原始失败可回查。通用层不绑定客户表名、订单字段、测试账号或业务常量。

## 项目与运行追溯

[ADR 0038 产品模型](adr/0038-product-model.md) 固定项目、测试任务、工作流、目标、资产、计划、运行和证据的关系。新建任务必须有项目归属，编辑草稿不进入业务列表。

按 [ADR 0032](adr/0032-project-context.md) 通过项目 ID 关联测试对象、任务、版本、运行和问题。客户端索引与自愿共享的运行摘要只用于定位。执行与发布判定仍由既有契约和证据决定。

## 工作流边界（目标结构）

按 [ADR 0028](adr/0028-workflow-product.md) 统一计划表示，分别适配团队 Scenario / Run 与本机已有执行契约。节点间默认只有控制依赖，ui.v1 按既有契约消费。通用判定须遵守 [ADR 0029](adr/0029-verdict-bindings.md)。[迁移状态](implementation-status.md#workflow-product) 与目标结构分开记录。

## 长期演进原则

业务目标独立于执行计划，需求引用可跨任务和版本延续。仅按有明确范围的证据分别报告已验证、未执行和无法判定。驱动和模型通过适配器演进，替换驱动需重新核对兼容性与执行批准，替换模型不改变已批准的固定计划。保留原失败、版本、数据来源和复测证据，作为后续回归资产。界面步骤摘要只用于比较，不能充当业务判据。

## 入口与执行

用户或 Agent 提交目标和需求 → AI 提取带出处的规则与缺口 → 人或已批准的项目策略确认 → 匹配能力与节点 → 校验范围、成本、数据与版本 → 固定原生计划 → 执行和清理 → 评估有效性与业务结果 → 反馈、原计划复测和归档。

| 边界 | 职责 | 已有落点 |
| --- | --- | --- |
| 入口 | 收集意图、显示差异和证据，不自行决定放行 | apps/web、apps/cli、apps/api、apps/desktop |
| 智能规划 | 提议规则、场景与诊断，标明推断和证据缺口 | packages/ai、apps/api/src/testos_api/independent.py |
| 契约与判定 | 类型、计划身份、可比性、有效性和判定 | packages/contracts、packages/kernel |
| 方法与场景 | 决定检查哪些性质、怎样探索和缩减，组织一个或多个工具 | 本地 verification 适配器、Worker EvaluationRegistry |
| 驱动与节点 | 探测引擎版本，执行受控动作，提供观察结果 | packages/driver_sdk、drivers、apps/worker |
| 证据与历史 | 保存原计划、代码快照、数据版本、原始失败、清理状态及基线 | packages/storage、packages/evidence、本地 Git 私有目录 |

## 统一描述协议 testos-verification/1

[契约源码](../packages/contracts/src/testos_contracts/verification.py)定义计划视图和结果视图。以下字段可以跨入口读取，不能据此还原授权或启动任意命令。

| 字段 | 意义 | ERP-017 | Web 性能 |
| --- | --- | --- | --- |
| target_kind | 测什么 | erp | http |
| objective | 为什么测 | consistency | performance |
| methods | 怎么发现问题 | scenario、load、reconciliation | load |
| drivers | 需要哪些执行工具 | playwright、http、k6、sql | 场景 executor |
| metrics | 判定关注的量 | stock、difference_cents、affected_orders | 已确认 SLO 的 metric |
| observed_only | 只采样、不判定 | p95_ms | 默认空 |

- origin 与 plan_ref 指向本地计划摘要或服务端配置摘要。variant 区分 candidate、fixed-control、run。evidence_ref 在对应计划目录或有权访问的租户中解析为报告文件名或运行 ID。禁止跨项目仅凭摘要共享证据。
- 本地读 run-*.json 的 verification，Worker 读 report.json 的 details.verification。旧报告没有该字段时读取旧格式，不能根据字段缺失推断通过。ERP 的 difference_cents 对应 runs 中以分计的 difference，affected_orders 来自 affected，p95_ms 来自 load.p95。
- gate 只总结本次范围。Worker 运行未完成或有效性不合格时为 INCONCLUSIVE。有有效结果时，失败或显式阻止为 BLOCK，通过为 PASS，其余为 INCONCLUSIVE。原生执行状态、有效性、业务结果和发布决策仍独立保留。放行必须回查原记录、变体与政策。
- 本地 adapter 复核固定字段并委托既有执行器。计划仍以原生文件审批，原生计划中的 driver 是历史场景适配器标识，不能当作单个引擎。执行参数、SLO、授权和环境仍由原生计划管理。共享描述不重复保存密钥、地址、输入内容或脚本。

## 接入新能力

1. 先判断缺口。用户需要新业务规则时添加项目规则和数据。要探索操作顺序时增加方法。需要访问新协议时增加驱动。需要新物理环境时增加执行节点。只有真正缺少语义时扩展契约。
2. 比如用户要求 100 人查询 ERP 订单。先分清 100 个活跃会话与每秒 100 个请求。确认测试目标、只读范围、账号与会话、负载上限、成功判据、采样窗口及阈值。识别登录或采样能力不足就标明缺口，不用单个 GET 代替整条流程。分别报告业务失败、环境错误和性能未评估。
3. 新增本地方法时在 [CLI 适配器](../apps/cli/src/testos_cli/verification.py)登记描述、prepare 和 execute，接入明确的需求匹配与确认界面，增加正例、反例、条件变更和清理失败测试。通用协议不应包含项目文件名或业务预期。当前 CLI 选择、预览和部分输出仍需显式接入。
4. 增加 Worker 引擎时沿用[驱动协议](test-drivers.md)与现有注册、探测、限额和版本绑定。新场景类别还需扩展原生解析及判定，不能只注册名字就宣称支持。
5. 比较不同版本前核对环境、负载、数据与测量口径。设备证据先验证业务标识和时钟误差，无法可靠对齐时保留未知。

本地 Tauri 原型已使用 SQLite 保存模型历史。干净机器体验、跨节点调度统一和通用方法自动发现仍未完成。首版不迁移生产数据库。
