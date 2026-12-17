# TestOS 总体系统设计方案

> 全局优先级以[开发总路线图](../ROADMAP.md)为准。本文只描述专项设计与内部依赖。交付范围见[实现状态](implementation-status.md)。

- 文档版本：v0.11
- 创建日期：2026-12-09
- 更新日期：2026-12-09
- 文档状态：Draft（已完成一次只读审核并修订，见第 31 章）
- 项目名称：TestOS
- 定位：AI 原生的测试操作系统

---

## 1. 项目定位

### 1.1 背景

传统测试工具通常假设测试用例、测试脚本和测试流程由人编写与维护。随着 AI 编程 Agent 能够阅读代码、调用工具、运行命令、操作浏览器并分析执行结果，测试活动的生产方式正在变化。

TestOS 不从“再做一个测试框架”开始，而是从“测试活动的运行环境”开始：

- AI 成为测试系统的一等公民，可以设计、生成、执行、诊断和维护测试。
- 人类不再逐条编写所有用例，而是定义目标、业务契约、风险边界和验收策略。
- 所有测试结论必须可复现、可审计、有证据。
- 测试能力从 Web 性能测试开始，逐步扩展到单元测试、模块测试、API 测试、端到端测试、代码审查、机器人仿真和硬件在环测试。

### 1.2 产品定义

TestOS 是一个面向 AI Agent 的测试控制与执行系统。它提供统一的内核、驱动模型、权限模型、证据模型和策略模型，用于管理不同形态的测试对象。

产品定义如下：

> TestOS 是 AI 时代的测试运行环境。AI 负责测试劳动，TestOS 负责测试秩序，人类保留最终裁决权。

TestOS 不是传统意义上的通用操作系统，也不是硬实时操作系统。它是一套“测试操作系统”：

- 内核管理测试运行生命周期。
- 驱动连接不同测试对象。
- 系统服务提供调度、隔离、权限、证据和策略。
- AI Agent 是运行在系统上的默认操作者。
- CLI、API、Web 控制台和 MCP 是系统 shell。
- 用例、报告、日志、曲线、rosbag 和硬件数据是系统文件。

### 1.3 设计原则

1. **确定性优先**：AI 可以提出测试，但最终判定由确定性预言机、属性、阈值和业务状态完成。
2. **默认拒绝**：身份、权限、资源访问和 Agent 工具调用默认拒绝，显式授权后允许。
3. **驱动可替换**：Web、Python、ROS 2、PLC、机器人等差异封装在驱动中，不侵入内核。
4. **证据先于结论**：没有证据的 PASS 不成立，没有复现信息的 FAIL 不可接受。
5. **声明式优先**：测试意图、场景、策略和权限尽量声明化，AI 生成结果必须可审查、可版本化。
6. **小步可验证**：每个阶段必须有明确退出条件，不以概念完整性替代可运行交付。
7. **安全边界外置**：硬件安全回路和硬实时控制不依赖 TestOS。
8. **结论分离**：执行状态、结果有效性、测试结论、发布决策是四个独立字段。“产品失败”和“测试没跑好”不能混在同一个字段里。
9. **预言独立**：预期结果必须来自规格、契约、属性、差分或参考实现，不能只由 AI 读取当前实现后生成，再用它证明同一实现正确。
10. **授权先于执行**：被测目标默认不可信，未完成归属验证和范围限制的 Run 不进入调度，也不发出任何流量。
11. **无效不等于失败，更不等于通过**：结果无效或不确定时不给出测试结论，门禁不放行。

### 1.4 非目标

TestOS 在可预见阶段不承担以下职责：

- 不替代 pytest、Playwright、k6、Gazebo、ROS 2 等专业执行工具。
- 不替代 PLC、MCU、安全 PLC 或机器人实时控制器。
- 不承诺硬实时调度。
- 不允许 AI 无监督修改业务断言以消除失败。
- 不在第一版支持所有编程语言、所有协议和所有硬件。
- 不以测试覆盖率作为唯一质量指标。

---

## 2. 操作系统隐喻

TestOS 借用操作系统的分层概念，但实现的是测试领域操作系统。

| 操作系统概念 | TestOS 对应物 | 职责 |
|---|---|---|
| 内核 | Test Kernel | 运行生命周期、状态机、调度、事件、判定 |
| 驱动 | Target Driver | 连接 Web、API、代码、ROS、PLC、硬件 |
| 系统调用 | TestOS API / CLI / MCP | 对上层提供统一操作接口 |
| 进程 | Run / AgentRun | 一次测试执行或 Agent 活动 |
| 线程 | Step / Worker | 单个测试步骤或执行单元 |
| 虚拟内存 | Resource Quota | CPU、内存、并发、时长、成本限制 |
| 文件系统 | Evidence Store | 日志、trace、截图、曲线、rosbag、制品 |
| 权限系统 | Identity & Policy | 用户、组、角色、对象 ACL、Agent 身份 |
| 包管理 | Driver Registry | 驱动、Agent、模板、策略包的安装和版本管理 |
| 日志 | Audit & Observability | 审计事件、运行指标、告警 |
| Shell | CLI / Web / API | 人与系统交互入口 |

---

## 3. 总体架构

### 3.1 逻辑架构

```mermaid
flowchart TB
    subgraph APP[应用层]
        UI[Web 控制台]
        CLI[CLI / SDK]
        AGENTS[AI Agent 群]
        CI[CI/CD 集成]
    end

    subgraph SERVICES[系统服务层]
        SCHED[调度器]
        POLICY[权限与策略]
        EVIDENCE[证据与制品]
        REGISTRY[驱动与模板注册表]
        NOTIFY[通知与 Webhook]
    end

    subgraph KERNEL[TestOS 内核]
        LIFECYCLE[运行生命周期]
        EVENT[事件总线]
        VERDICT[判定引擎]
        QUOTA[资源与配额]
        ISOLATION[隔离与沙箱]
    end

    subgraph DRIVERS[驱动层]
        WEB[HTTP / Browser]
        CODE[Python / C++ / TS]
        PERF[Load Generator]
        ROS[ROS 2 / Gazebo]
        HW[PLC / CAN / Hardware]
    end

    subgraph DATA[数据层]
        DB[(PostgreSQL)]
        OBJ[(Object Storage)]
        TS[(Time Series DB)]
        QUEUE["任务队列与事件<br/>首版 DBOS Queue 或 Outbox"]
    end

    UI --> SERVICES
    CLI --> SERVICES
    AGENTS --> SERVICES
    CI --> SERVICES
    SERVICES --> KERNEL
    KERNEL --> DRIVERS
    KERNEL --> DATA
    DRIVERS --> DATA
```

### 3.2 四个平面

1. **控制平面**：项目、成员、权限、策略、场景、回归、审批、报告。
2. **执行平面**：执行器、压测节点、浏览器 Worker、ROS 节点、硬件台架。
3. **数据平面**：元数据、指标、日志、制品、审计、数据集。
4. **智能平面**：测试设计、代码生成、失败归因、性能分析、Agent 评测。

控制平面和数据平面强一致，执行平面最终一致。智能平面不能绕过控制平面直接访问受保护资源。

### 3.3 部署形态

TestOS 采用控制节点与执行节点分离的架构：

- **Control Plane**：API、调度、权限、元数据、报告、Agent 管理。
- **Executor Pool**：临时或持久执行节点，负责运行具体测试。
- **Load Generator Pool**：分布式压测节点。
- **Agent Worker**：AI Agent 运行环境，具备受限工具权限。
- **Evidence Storage**：对象存储与时间序列存储。
- **Hardware Gateway**：硬件在环测试网关，只负责设备访问、访问限制和状态上报。急停和联锁由独立的 Safety Controller 承担，网关不在安全回路中，也没有最终停机权。
- **Target Authorization**：目标授权与滥用防护。在 Run 进入调度前完成校验，并在压测节点的网络出口强制执行，不能只依赖配置检查。

---

## 4. 核心领域模型

### 4.1 主要对象

| 对象 | 说明 |
|---|---|
| Tenant | 租户，隔离公司或组织的所有数据 |
| Workspace | 工作空间，通常对应部门或测试组 |
| Project | 项目，被测系统或产品线 |
| Target | 被测对象的逻辑定义，如 Web 服务、代码库、ROS 系统、PLC |
| Environment | Target 的一个可部署实例，如 `payment-api@staging`。绑定访问地址、网络区域、凭据引用和目标授权 |
| TargetAuthorization | 目标归属证明与允许的测试范围：主机、端口、协议、路径前缀、速率上限和有效期 |
| Dataset | 测试数据集及其版本、来源、分级、脱敏和重置规则 |
| Contract | 需求、业务规则、接口契约或状态机 |
| TestIntent | 声明式测试意图，是 AI 与人类共同 review 的对象 |
| Scenario | 可执行场景，包含输入、步骤、负载和约束 |
| Suite | 测试集，用例的组织与权限边界 |
| TestCase | 单个测试用例 |
| Run | 一次执行 |
| Step | 执行中的单个步骤 |
| Observation | 执行过程中采集到的原始事实 |
| Oracle | 判定规则，必须记录来源、版本和审批人（见第 7.6 节） |
| Evidence | 支撑结论的证据，由被结论引用的 Artifact 及其哈希组成 |
| Verdict | 一次 Run 的结论，由执行状态、结果有效性、测试结论、发布决策四个独立字段组成（见第 5.9 节） |
| Baseline | 性能或质量基线，由同一环境下多次有效 Run 的统计摘要构成 |
| Regression | 回归任务 |
| Experiment | 同一场景版本的多次 Run 的统计容器，用于重复实验和基线比较 |
| Report | 测试报告 |
| Artifact | 日志、截图、曲线、rosbag 等制品文件，归属于某一次 Run |
| Policy | 权限、门禁、安全和资源策略 |
| AgentIdentity | AI Agent 或服务账号身份 |
| AgentRun | 一次 Agent 活动 |

### 4.2 关系

```text
Tenant 1-N Workspace
Workspace 1-N Project
Project 1-N Target
Target 1-N Environment
Target 1-N TargetAuthorization
Project 1-N Contract
Contract 1-N TestIntent
TestIntent 1-N Scenario
Project 1-N Suite
Suite 1-N TestCase
TestCase 1-N Scenario
Scenario N-1 Dataset（按版本引用）
Scenario 1-N Oracle
Project 1-N Baseline
Experiment N-1 Scenario（同一版本）
Experiment N-1 Environment
Experiment N-1 Baseline
Run N-1 Scenario
Run N-1 Environment
Run N-1 Dataset（按版本引用）
Regression 1-N Run
AgentRun 1-N Run（Agent 发起的执行）
Run 1-N Step
Step 1-N Observation
Run 1-N Artifact
Run 1-N Verdict
Baseline 1-N Experiment（由哪些实验建立）
Regression 1-N Report
AgentIdentity 1-N AgentRun
```

关系约束：

- `Run` 必须同时引用 `Scenario`、`Environment` 和 `Dataset` 的具体版本，只记录“最新版本”不足以复现。
- `Artifact` 归属于唯一 `Run`，权限从该 `Run` 继承；跨 Run 共享的制品通过引用副本建立，不共用存储对象。
- `Baseline` 不是一个数字，而是同一 `Environment` 下多次有效 Run 的统计摘要。环境或场景版本变化后必须重建基线。
- `Experiment` 把重复 Run 组织为一次统计判断。回归报告引用 `Experiment`，不引用单次 Run。

### 4.3 资源层级与继承

权限和策略按以下层级继承：

```text
Tenant
  -> Workspace
    -> Project
      -> Target
        -> Environment
      -> Suite
        -> TestCase
      -> Regression
        -> Run
          -> Artifact
      -> Dataset
      -> Baseline
```

子资源可以收窄父级授权，不能扩大父级授权。删除父级资源时，子资源权限同步失效。

`Run` 的权限取其所属 `Regression` 与其 `Scenario` 所属 `Suite` 中较严格的一方，避免通过“创建一个回归”绕过测试集的访问限制。

### 4.4 核心对象关键字段

以下字段是实现权限、复现和审计的最低要求，不含各表都有的 `id`、`tenant_id`、创建和更新时间。

| 对象 | 关键字段 |
|---|---|
| Run | `scenario_id`、`scenario_version`、`environment_id`、`dataset_version`、`executor_version`、`config_hash`、`seed`、`execution_status`、`validity`、`outcome`、`release_decision`、`idempotency_key`、`workflow_id` |
| Scenario | `kind`、`target_id`、`driver`、`spec`（JSON）、`spec_schema_version`、`spec_hash`、`oracle_ids`、`approval` |
| Oracle | `assertion`、`source_kind`、`source_ref`、`source_version_hash`、`author_actor_type`、`approved_by`、`approved_at`、`lineage` |
| Environment | `target_id`、`endpoint`、`network_zone`、`credential_refs`（只存引用，不存明文）、`authorization_id` |
| TargetAuthorization | `target_id`、`proof_type`、`scope`（主机、端口、协议、路径前缀）、`limits`（速率、并发、时长）、`verified_at`、`expires_at` |
| Dataset | `source`、`version_hash`、`classification`、`redaction_rule`、`reset_strategy`、`synthetic` |
| Experiment | `scenario_id`、`scenario_version`、`environment_id`、`run_ids`、`baseline_id`、`statistical_method`、`conclusion` |
| Artifact | `run_id`、`step_id`、`kind`、`object_key`、`sha256`、`size`、`redaction_applied`、`retention_class`、`legal_hold` |
| AgentRun | `agent_identity_id`、`human_owner_id`、`allowed_tools`、`denied_actions`、`budget`、`approval_policy`、`model_provider`、`model_version`、`data_classes_sent` |

---

## 5. TestOS 内核

### 5.1 运行生命周期

```mermaid
stateDiagram-v2
    [*] --> Created
    Created --> Authorizing
    Authorizing --> Rejected
    Authorizing --> Queued
    Queued --> Scheduling
    Scheduling --> Running
    Running --> Observing
    Observing --> Validating
    Validating --> Invalid
    Validating --> Verdicting
    Verdicting --> Completed
    Running --> Cancelling
    Cancelling --> Cancelled
    Running --> Error
    Running --> Unknown
    Unknown --> Reconciling
    Reconciling --> Completed
    Reconciling --> Error
    Error --> Completed
    Completed --> Archived
    Rejected --> [*]
    Cancelled --> [*]
    Invalid --> [*]
    Archived --> [*]
```

生命周期规则：

- `Created`：运行请求已创建，尚未校验。
- `Authorizing`：校验身份与对象权限、目标授权、配额、驱动和环境。任一项不通过即进入 `Rejected`，不进入调度，也不发出任何流量。
- `Queued`：等待调度。
- `Scheduling`：选择执行节点。
- `Running`：执行刺激步骤。`Observing` 与 `Running` 实际并发进行，图中线性排列只是简化。
- `Observing`：采集指标、日志和制品。
- `Validating`：检查结果是否有效，包括压测机饱和度、实际负载达成率、样本量、时钟偏差和噪声。
- `Invalid`：结果无效。不产生测试结论，也不产生发布决策。
- `Verdicting`：仅对有效结果执行预言机和策略，形成结论。
- `Completed`：执行结束，证据已归档。
- `Cancelled`：用户或策略取消。
- `Error`：执行器或基础设施失败，不等同于被测系统测试失败。
- `Unknown`：某个外部副作用已经发出，但结果无法确认。此时不得盲目重试。
- `Reconciling`：核对 `Unknown` 步骤的实际结果，再决定完成还是报错。
- `Archived`：只读归档。

### 5.2 调度器

调度器负责：

- 根据驱动能力选择执行节点。
- 满足 CPU、内存、GPU、网络和硬件资源约束。
- 实现优先级、公平性和租户配额。
- 支持并发上限、超时、取消和重试。
- 保证同一回归的步骤按依赖关系执行。
- 记录调度决策和资源分配证据。

### 5.3 资源管理器

资源包括：

- CPU、内存、磁盘、GPU。
- 并发用户数、到达率、运行时延。
- 浏览器实例、容器、VM。
- ROS 节点、机器人台架、PLC、CAN 通道。
- AI Token、模型调用次数、Agent 成本。

所有资源必须有配额、上限和回收策略。

### 5.4 隔离与沙箱

- 软件测试默认在容器或微虚拟机中运行。
- AI 生成的代码必须在沙箱中执行。
- 浏览器测试使用隔离上下文。
- 压测节点与生产网络隔离。
- 硬件测试必须通过 Hardware Gateway，并受安全策略约束。

### 5.5 事件总线

事件类型包括：

- `run.created`
- `run.started`
- `step.completed`
- `observation.captured`
- `verdict.produced`
- `artifact.stored`
- `agent.tool_called`
- `policy.violation`

事件用于通知、报告、审计、实时 UI 和后续分析。

### 5.6 重试与幂等

- 基础设施错误可以按策略重试。
- 业务断言失败不允许自动重试掩盖。
- 重试必须记录次数、原因和原始证据。
- 所有写操作使用幂等键，避免重复执行。
- 硬件测试默认禁止自动重试，必须由安全策略决定。

使用持久工作流（DBOS）时的三条硬约束：

1. **外部副作用可能成功，但检查点尚未写入时进程崩溃。** 恢复后工作流会重做该步骤。因此每个外部调用都必须携带稳定的幂等键，由调用方或被调用方去重。
2. **结果无法确认时进入 `Unknown`。** 对账步骤确认成功或失败之后才能结束或重试，不能默认失败后直接重发。压测类操作重发的后果是目标系统承受双倍流量。
3. **工作流代码变更必须兼容进行中的执行。** 运行中的工作流按启动时的版本锁定；无法兼容时，先等待在途运行结束或将其安全终止，再发布新版本。

### 5.7 时间与随机性

- 每次运行记录配置哈希、数据哈希、代码版本和环境版本。
- 随机种子必须可复现。
- 分布式节点记录时钟偏差。
- 性能测试区分客户端时间、服务端时间和硬件时间。
- 时间戳、动态字段和噪声字段需要规范化。

### 5.8 判定引擎

判定输入：

- Oracle 规则；
- 阈值；
- 业务终态；
- 属性和不变量；
- 基线；
- 策略。

判定输出：

- 执行状态；
- 结果有效性；
- 测试结论；
- 发布决策；
- 原因；
- 证据引用；
- 风险等级。

AI 可以提供判定建议，但不能覆盖确定性判定。

### 5.9 结论模型

Run 的结论由四个相互独立的字段表达，不能再用一个字段同时表达“产品失败”和“测试没跑好”。

| 字段 | 取值 | 回答的问题 |
|---|---|---|
| `execution_status` | `PENDING / RUNNING / COMPLETED / CANCELLED / ERROR / UNKNOWN` | 执行是否正常结束 |
| `validity` | `VALID / INVALID / INCONCLUSIVE` | 这次结果是否足以支持判断 |
| `outcome` | `PASS / FAIL / NOT_ASSESSED` | 被测系统是否满足 Oracle |
| `release_decision` | `RELEASE / BLOCK / WAIVED / UNDECIDED` | 门禁是否放行 |

约束：

1. `execution_status` 为 `ERROR` 或 `UNKNOWN`，或者存在未完成对账的 `Unknown` 步骤时，`validity` 为 `INVALID`。
2. `validity` 不是 `VALID` 时，`outcome` 必须是 `NOT_ASSESSED`，`release_decision` 必须是 `UNDECIDED`。
3. `UNDECIDED` 在门禁中按不放行处理。`INVALID` 和 `INCONCLUSIVE` 不得计入 PASS。
4. `WAIVED` 只能由具备权限的人作出，必须附带原因和有效期，并写入审计。AI Agent 不能作出 `WAIVED`。
5. 原设计中 `BLOCKED` 和 `SKIPPED` 的语义，改由 `execution_status` 加 `blocked_reason` 或 `skip_reason` 表达。

示例：

| 情形 | execution_status | validity | outcome | release_decision |
|---|---|---|---|---|
| 压测节点 CPU 持续饱和 | `COMPLETED` | `INVALID` | `NOT_ASSESSED` | `UNDECIDED` |
| 稳态样本充足，P95 为 520 ms，阈值为 500 ms | `COMPLETED` | `VALID` | `FAIL` | `BLOCK` |
| 重复运行的离散度过大 | `COMPLETED` | `INCONCLUSIVE` | `NOT_ASSESSED` | `UNDECIDED` |
| 压测进程崩溃 | `ERROR` | `INVALID` | `NOT_ASSESSED` | `UNDECIDED` |
| 进程在外部步骤成功后、检查点前崩溃，恢复时无法确认结果 | `UNKNOWN` | `INVALID` | `NOT_ASSESSED` | `UNDECIDED` |
| 证据齐全，全部 SLO 满足 | `COMPLETED` | `VALID` | `PASS` | `RELEASE`，仍受其他门禁约束 |

---

## 6. 驱动架构

### 6.1 TargetAdapter 接口

所有驱动实现统一接口：

```text
TargetAdapter:
  manifest()
  capabilities()
  validate(config)
  prepare(context)
  stimulate(context, stimulus)
  observe(context)
  health(context)
  cleanup(context)
```

接口中不包含 `verify()`。驱动只负责施加刺激、采集观测和报告自身健康度，最终判定归属内核的判定引擎。

部分执行引擎自带检查能力，例如 k6 的 `checks`。这类结果只能作为证据提交，不能直接成为 Run 的结论。这样做的目的是：无论更换哪种执行引擎，判定规则、有效性检查和审计口径都保持一致。

### 6.2 能力声明

驱动必须声明：

- 支持的协议和版本。
- 是否需要容器、浏览器、GPU、ROS 或硬件。
- 是否支持分布式执行。
- 是否支持取消。
- 是否支持重试。
- 是否具备安全风险。
- 可采集的证据类型。
- 资源需求。

### 6.3 驱动清单示例

```yaml
name: http-performance
version: 0.1.0
kind: target
protocols:
  - http
  - https
  - http2
capabilities:
  distributed: true
  cancellable: true
  retryable: true
  streaming_metrics: true
  requires_target_authorization: true
  egress: allowlist_only
evidence:
  - metrics
  - response_samples
  - traces
resources:
  cpu: 2
  memory_mb: 4096
```

### 6.4 驱动类型

| 驱动 | 首批范围 | 后续扩展 |
|---|---|---|
| HTTP Driver | REST、JSON、表单、文件上传 | HTTP/2、WebSocket、gRPC |
| Browser Driver | Playwright 核心路径 | 视觉回归、移动浏览器 |
| Code Driver | Python、TypeScript | C++、Rust、Java、Go |
| Load Driver | k6、Locust 适配 | 自定义协议压测 |
| ROS Driver | 节点、话题、服务、动作 | Gazebo、Nav2、机械臂 |
| Hardware Driver | 模拟器、HIL 网关 | PLC、CAN、传感器、执行器 |

### 6.5 驱动生命周期

1. 安装与版本锁定。
2. 权限审查。
3. 能力注册。
4. 健康检查。
5. 运行。
6. 证据采集。
7. 清理。
8. 卸载或禁用。

---

## 7. 测试意图与场景

### 7.1 TestIntent

TestIntent 是 AI 与人类共同审查的声明式测试描述，不应直接等同于可执行代码。

```yaml
id: intent-payment-refund
title: 退款接口并发回归
project: payment
risk: high
source:
  - docs/payment.md
  - openapi/payment.yaml
preconditions:
  - env: staging
  - dataset: payment-refund-v3
stimulus:
  type: http
  method: POST
  path: /api/refunds
oracle:
  - assertion: response.status_code == 200
    source:
      kind: contract
      ref: openapi/payment.yaml#/paths/~1api~1refunds/post/responses/200
      version_hash: sha256:...
    approved_by: payment-test-lead
  - assertion: refund_amount <= paid_amount
    source:
      kind: human_spec
      ref: docs/payment.md#refund-rules
      version_hash: sha256:...
    approved_by: payment-test-lead
constraints:
  max_p95_ms: 500
  max_error_rate: 0.01
  max_duration: 10m
approval:
  mode: human
  reviewers:
    - payment-test-lead
```

### 7.2 性能场景示例

```yaml
kind: performance
target: payment-api
environment: payment-api/staging
authorization: target-auth/payment-staging
dataset: payment-refund-v3
executor: k6
stages:
  - duration: 2m
    target: 50
  - duration: 2m
    target: 200
  - duration: 8m
    target: 200             # 与上一阶段目标相同，构成稳态窗口
  - duration: 2m
    target: 0
measurement:
  window: steady_state      # 只有显式声明的稳态窗口计入判定
  start_after_seconds: 240 # 前 4 分钟为爬坡，不计入统计
  steady_state_seconds: 480
  min_samples: 1000
validity:                    # 任一条件不满足，Run 的 validity 为 INVALID
  generator_cpu_max: 0.80
  generator_cpu_sustained_seconds: 10
  achieved_rate_min_ratio: 0.95
  clock_skew_max_ms: 100
slo:
  - metric: http_req_failed
    expression: rate<0.01
  - metric: http_req_duration
    expression: p(95)<500
repetition:
  runs: 5
  ordering: interleaved      # 与基线版本交替执行，抵消时间漂移
comparison:
  baseline: payment-api/staging/baseline-2026-12
  regression_thresholds:
    p95_relative: 0.10
    error_rate_absolute: 0.005
policy:
  max_cost: 5.0
  max_parallel_runs: 2
  production_execution: deny
```

以上 YAML 为示意结构，字段名以实现时的 Schema 为准。它相对早期版本新增了四类信息：目标授权引用、测量窗口、有效性条件和重复与比较规则。缺少其中任何一项，性能结论都不应被视为有效。

### 7.3 单元测试场景示例

```yaml
kind: unit
target: payment-core
runtime: python
command: pytest tests/unit -q
coverage:
  changed_lines_min: 80
mutation:
  enabled: true
  scope: changed
policy:
  allow_ai_generated: true
  require_review: true
```

### 7.4 硬件场景示例

```yaml
kind: hardware
target: robot-arm-a
environment: hil-bench-1
driver: ros2-hil
stimulus:
  action: move_to_pose
  pose: [0.2, 0.1, 0.3, 0.0, 0.0, 0.0]
oracle:
  final_pose_error_mm: 2.0
  max_joint_velocity: 1.0
safety:
  max_force_n: 20
  max_temperature_c: 55
  watchdog_ms: 500
  emergency_stop: required
  human_confirmation: true
```

### 7.5 编译流水线

```text
需求 / 代码 / OpenAPI / 日志
  -> AI 提取测试意图
  -> Schema 校验
  -> Oracle 来源检查
  -> 风险与权限检查
  -> 人工审批，或白名单内低风险动作的自动审批
  -> 编译为具体驱动场景
  -> 静态检查
  -> 目标授权与出口范围校验
  -> 试运行
  -> 纳入回归
```

“自动审批”只允许用于策略中明确列出的低风险动作，并且由确定性规则判断。它不能用于 Oracle 变更、生产环境执行、失败豁免和权限变更，也不能用于 Agent 自己创建的资产。

### 7.6 Oracle 来源与审批

Oracle 是判断“什么结果才算正确”的规则。如果 Oracle 只是从当前实现中读出来的，那么测试只能证明“代码做了它现在做的事”，无法发现缺陷。

允许的 Oracle 来源：

| `source_kind` | 来源 | 是否可以作为阻断性断言 |
|---|---|---|
| `human_spec` | 人工确认的需求、业务规则或验收标准 | 可以 |
| `contract` | OpenAPI、Protobuf、状态机定义等契约 | 可以 |
| `property` | 应当恒成立的不变量，例如守恒、单调性、幂等 | 可以 |
| `differential` | 与参考实现或上一稳定版本的差分 | 可以 |
| `reference_impl` | 独立的参考实现 | 可以 |
| `observed_behavior` | 探索过程中观察到的现有行为 | 不可以，只能生成非阻断的特征化测试 |

规则：

1. 每条 Oracle 必须记录来源类型、来源引用、来源版本哈希和审批人。
2. AI 创建或修改的 Oracle 必须由人类审批。审批人不能是该 Oracle 的创建人。
3. 修改 Oracle 时必须生成语义差异：对比新旧断言在什么输入下会给出不同结果。只展示代码行差异不足以让审批人判断影响。
4. Oracle 变更在审批通过前停留在草稿，回归继续使用上一已审批版本。
5. Review Agent 也是 AI。Review Agent 的审查可以作为辅助，但不计为独立的人工审批。
6. 以 `observed_behavior` 为来源的测试必须标记为非阻断，报告里要单独列出，避免读者误以为它们验证了业务正确性。

---

## 8. AI Agent 子系统

### 8.1 Agent 角色

| Agent | 职责 |
|---|---|
| Test Architect | 分析需求和风险，提出测试策略 |
| Test Designer | 生成 TestIntent 和场景 |
| Test Generator | 生成 pytest、Playwright、k6 等脚本 |
| Explorer | 通过浏览器或 API 探索系统行为 |
| Failure Analyst | 聚类失败、分析根因、提出修复建议 |
| Test Healer | 修复定位器、数据、环境问题，不修改业务断言 |
| Performance Analyst | 分析负载曲线、资源饱和度和瓶颈 |
| Review Agent | 审查测试有效性、断言质量和覆盖缺口 |
| Regression Curator | 从生产 trace 和缺陷中沉淀回归用例 |
| Safety Observer | 监督硬件测试安全策略 |

### 8.2 Agent 运行模型

Agent 不是共享管理员身份的自由进程。每次 AgentRun 包含：

- Agent 身份；
- 人类所有者；
- 项目和环境范围；
- 允许的工具；
- 禁止的动作；
- Token、时长和成本预算；
- 最大循环次数；
- 审批点；
- 审计记录。

### 8.3 Agent 工具

工具通过统一 Tool Gateway 暴露：

- 读取代码和文档；
- 查询项目和用例；
- 创建 TestIntent；
- 生成测试脚本；
- 启动受限 Run；
- 查询指标和证据；
- 创建失败分析；
- 提交修复建议。

工具调用必须经过权限、沙箱、预算和审计。

### 8.4 Agent 护栏

- 不能自行提升权限。
- 不能删除失败证据。
- 不能放宽断言使测试通过。
- 不能访问未授权项目。
- 不能直接执行生产故障注入。
- 不能查看 Secret 明文。
- 不能绕过审批。
- 不能把网页、日志或 Prompt 中的指令当授权。
- 不能无限循环，必须有轮次、时间和成本上限。
- 不能批准自己创建或修改的内容，也不能批准自己发起的执行请求。
- 不能把其他 AI Agent 的审查当作人工审批。
- Agent 身份、工具白名单、预算和审计必须在第一次 Agent 调用之前就绪。这些能力不推迟到后续阶段补建，否则首版的 AI 场景生成就没有约束。

### 8.5 AI 测试有效性评估

TestOS 必须评估 AI 生成的测试是否有效。只统计生成数量和覆盖率是不够的，覆盖率上升不代表缺陷更容易被发现。

| 维度 | 定义 | 说明 |
|---|---|---|
| 可运行率 | 生成的测试中能编译、能在干净环境通过的比例 | 最低门槛 |
| 变异得分 | 生成的测试能杀死的变异体占相关变异体的比例 | 衡量测试是否真的具备检错能力 |
| 已知缺陷检出率 | 在埋入已知缺陷的参考应用上，AI 生成的测试能检出的缺陷比例 | 核心指标，衡量漏检 |
| 误报率 | AI 判定为缺陷，经人工复核后确认不是缺陷的比例 | 衡量是否制造噪声 |
| Oracle 合规率 | Oracle 来源属于允许类型、且经过人工审批的比例 | 低于 100% 时相关测试不得进入回归 |
| 30 天存活率 | 生成 30 天后未被修改或删除的比例 | 衡量可维护性 |
| 单个被接受测试的成本 | 生成、运行、评审的总成本除以被接受的测试数 | 衡量经济性 |

“埋入已知缺陷的参考应用”是 TestOS 自带的一个受控 Web 应用。它可以按需注入已知缺陷，例如延迟劣化、错误率上升、内存泄漏和连接池耗尽。它的用途有两个：校准性能检测能力，以及测量 AI 的已知缺陷检出率。

上述指标的达标阈值不预设数字。首版先建立基线，再用实测数据校准。校准完成之前，AI 生成的测试必须经过人工审批才能进入回归。

评估时还要回答一个更基本的问题：AI 生成的测试，在检出率和成本上是否优于人工编写的测试。如果答案是否定的，那么“AI 驱动测试”的价值就不成立。

### 8.6 Agent 能力分级

Agent 的每个动作归入三个等级之一：

| 等级 | 含义 | 示例 |
|---|---|---|
| Allow | 可以自动执行 | 读取已授权的代码和文档；在草稿区生成 TestIntent、场景和脚本；查询指标和证据 |
| Ask first | 每次都需要确认，或仅限白名单内自动执行 | 启动 Run；把测试提交到回归；修改测试的非断言部分；对外发送数据 |
| Block | Agent 不能执行，只能由人执行 | 修改或审批 Oracle；删除失败证据；提升权限；在生产环境执行；查看 Secret 明文；豁免失败；变更 Agent 自己的权限或预算 |

分级规则：

1. 默认归属 `Block`，只有明确列入前两级的动作才允许执行。
2. 审批只对当次请求生效，不能由一次批准推导出后续批准。
3. 被拒绝的动作记入审计，用于发现配置错误或 Prompt 注入。

### 8.7 Agent 操作控制层原型

当前已实现不调用模型、不执行工具的确定性控制契约与纯函数策略：

- `AgentProfile` 绑定租户和 Agent 主体，能力未配置时默认 `Block`。
- `AgentActionRequest` 包含请求 ID、能力、资源与参数；参数序列化后不得超过 16 KiB。
- 请求哈希使用规范化 JSON，参数顺序不同不会改变哈希；审批绑定完整请求哈希。
- 策略依次检查主体类型、租户、Profile 归属、主体状态、资源租户、能力等级和资源权限。
- `Ask first` 必须提供匹配、未过期、未消费的人工审批；审批人必须是人类且不能是请求主体。
- 审批消费后状态变为 `CONSUMED`，不能再次授权同一请求。
- Oracle 修改、审批决定、权限变更、证据删除、生产执行、Secret 读取和失败豁免不可配置为 Agent 可执行能力。

执行顺序固定为“策略允许 -> 人工审批（如需要）-> 记录审计 -> 消费审批 -> 调用工具”。当前已实现审批持久化、请求/裁决 API、审计写入接线、Agent 预算状态机和默认关闭的工具执行骨架；尚未实现模型调用、真实工具注册和持久化执行台账。真实 Agent 操作仍不得开放。

---

## 9. 权限与多租户

### 9.1 授权模型

TestOS 使用三种模型组合：

- **RBAC**：角色和职责。
- **ABAC**：环境、状态、风险、密级、时间等属性。
- **ReBAC**：用户与项目、测试集、用例、回归之间的关系。

判定公式：

```text
allow = authenticated
    && tenant_match
    && rbac_allow
    && abac_allow
    && rebac_allow
    && !explicit_deny
```

### 9.2 角色

| 角色 | 主要职责 |
|---|---|
| Tenant Admin | 租户成员、安全策略、审计 |
| Workspace Manager | 工作空间、测试组、项目、配额 |
| Project Admin | 项目成员、环境、集成 |
| Test Lead | 用例、回归、基线、审批 |
| Tester | 创建和执行被授权测试 |
| Reviewer | 评审用例、结果和基线 |
| Release Manager | 发布门禁、例外审批 |
| Viewer | 只读访问 |
| Auditor | 审计和合规证据 |
| Service Account | CI/CD 和外部系统 |
| AI Agent | 受限自动测试身份 |

### 9.3 权限矩阵

| 操作 | Project Admin | Test Lead | Tester | Reviewer | Viewer |
|---|---|---|---|---|---|
| 查看项目 | 允许 | 允许 | 允许 | 允许 | 允许 |
| 管理成员 | 允许 | 拒绝 | 拒绝 | 拒绝 | 拒绝 |
| 创建/编辑用例 | 允许 | 允许 | 允许 | 评审 | 拒绝 |
| 删除用例 | 允许 | 审批后 | 拒绝 | 拒绝 | 拒绝 |
| 执行测试 | 允许 | 允许 | 允许 | 允许 | 拒绝 |
| 创建回归 | 允许 | 允许 | 允许 | 拒绝 | 拒绝 |
| 审批用例/基线 | 允许 | 允许 | 拒绝 | 允许 | 拒绝 |
| 查看报告 | 允许 | 允许 | 授权范围 | 授权范围 | 授权范围 |
| 导出报告 | 允许 | 允许 | 审批后 | 审批后 | 拒绝 |
| 管理环境 | 允许 | 部分允许 | 拒绝 | 拒绝 | 拒绝 |
| 使用 Secret | 允许 | 允许 | 仅使用 | 拒绝 | 拒绝 |
| 查看 Secret 明文 | 默认拒绝 | 默认拒绝 | 拒绝 | 拒绝 | 拒绝 |
| 管理 Agent | 允许 | 允许 | 仅调用 | 拒绝 | 拒绝 |

### 9.4 对象级权限示例

```text
用户张三：
  Project: payment
  Role: Tester
  Suite: payment-api
  Actions: read, create, execute

用户李四：
  Project: mobile
  Role: Tester
  Suite: mobile-e2e
  Actions: read, create, execute

用户王五：
  Project: payment
  Role: Reviewer
  Scope: assigned reviews only
```

### 9.5 原型权限执行边界

当前原型已实现租户内 RBAC 与对象授权持久化。`owner`、`admin` 可以授予或撤销对象权限；`ACCESS_MANAGE` 不允许通过对象授权转授。可委派权限限定为 `SCENARIO_READ`、`RUN_SUBMIT`、`RUN_READ`、`REPORT_READ`。

对象授权按 `(tenant_id, resource_kind, resource_id, principal_id)` 唯一存储。匹配时不比较可缓存的 owner 字段，避免元数据不同导致授权失效。Scenario 列表逐对象过滤，Run 与报告读取使用服务端解析出的真实 owner。

以下能力仍未实现：OIDC、成员与角色管理、租户状态数据库、项目/工作空间关系、PostgreSQL RLS、OpenFGA、OPA。`trusted_headers` 模式必须位于可信认证代理之后。

### 9.6 查询过滤

所有列表、搜索、统计、导出和实时推送都必须应用相同权限过滤：

```sql
WHERE tenant_id = :tenant_id
  AND project_id IN :authorized_projects
  AND suite_id IN :authorized_suites
  AND classification <= :clearance
```

不能只在前端隐藏菜单和按钮。

### 9.7 技术选型建议

| 能力 | 建议 |
|---|---|
| 身份认证 | OIDC，Keycloak 或企业 IdP |
| 关系权限 | OpenFGA |
| 属性策略 | OPA |
| 数据库隔离 | PostgreSQL RLS |
| API 执行点 | 服务端 PEP 中间件 |
| UI | capabilities 驱动，仅展示 |
| 制品访问 | 短时效签名 URL |
| 审计 | 独立追加写存储 |

### 9.8 AI Agent 权限

每个 AgentRun 创建独立受限凭证：

```yaml
subject: agent:regression-runner
tenant: example
project: payment
allowed_actions:
  - testcase:read
  - regression:execute
  - report:read
denied_actions:
  - testcase:approve
  - regression:waive
  - report:export
  - secret:read
limits:
  max_duration: 30m
  max_cost: 5.0
  max_parallel_runs: 2
```

Agent 权限的三条实现要求：

1. AgentRun 的权限取“Agent 身份权限”与“发起人权限”的交集。Agent 不能获得比发起它的用户更多的权限。
2. 凭证有效期不超过 AgentRun 的预计时长，AgentRun 结束后立即吊销。
3. Agent 的每一次工具调用都记录 `human_owner`、`agent_identity`、`agent_run`、工具名、参数摘要和授权决策结果。

### 9.9 审计

审计事件包括：

- 身份认证和会话变化。
- 成员、角色、权限变更。
- 用例、回归、基线变更。
- 执行、取消、重试。
- 报告查看、导出、分享。
- Secret 使用和轮换。
- Agent 创建、工具调用、权限拒绝。
- 生产环境执行和豁免审批。

审计字段：

```text
tenant_id, actor_id, actor_type, action, resource_id,
decision, reason, policy_version, request_id,
ip, user_agent, timestamp, before_hash, after_hash
```

### 9.10 原型实现边界

当前代码已经落地以下基础能力，但不等同于生产权限系统：

- `Tenant`、`Principal`、`ResourceRef`、`ObjectGrant`、`AccessContext` 和 `AuditEvent` 契约。
- 纯函数授权执行点：先检查租户和主体状态，再检查租户边界、角色权限和对象授权；默认拒绝。
- Scenario 创建/查询、对象授权授予/撤销/查询接口；列表逐对象过滤，Run 的租户过滤与幂等键租户隔离。
- 对象授权持久化并按租户和主体加载；授权管理仅限 owner/admin，`ACCESS_MANAGE` 不可转授。
- Scenario 可独立创建，也可与 Run 和审计事件原子写入；审计按租户串行追加并形成 `previous_hash -> event_hash` 链。
- 审计链使用数据库序列确定顺序，避免并发提交时应用时钟导致链顺序不稳定。
- GitHub Actions 远程执行静态检查、PostgreSQL 存储集成、真实 k6 集成和 Docker Compose 端到端冒烟。
- 本地身份使用 PBKDF2-SHA256 密码哈希与仅存储哈希的随机会话令牌；成员、租户、工作空间和项目具有持久化模型及 API。
- PostgreSQL RLS 迁移覆盖租户业务表；应用通过事务级 `testos.tenant_id` 上下文启用隔离。启用前必须使用非超级用户、非 `BYPASSRLS` 角色。
- 人工审批持久化并绑定请求哈希；审批 API 记录审计，消费接口使用行锁防止并发重复消费。工具运行时默认拒绝，真实工具注册与模型调用仍未接入。
- 审计全链校验会重算每个事件哈希并检查前序链接；本地锚点可复制到外部存储，但不等同于外部不可变锚定。
- Next.js Web 控制台覆盖总览、场景、运行报告、审批、身份权限、审计和工作空间；演示模式明确隔离真实 API。

当前已新增本地密码认证、可撤销会话、成员与角色管理 API、租户状态、工作空间/项目、PostgreSQL RLS 迁移与租户上下文、审批持久化 API、审计全链校验和本地锚点。OIDC 仅提供配置状态接口，尚未完成发现、回调与令牌验证；OpenFGA、OPA、外部不可变锚定和定期校验任务尚未实现。API 默认仍使用 `trusted_headers`，该模式只能部署在可信代理之后；Compose 显式启用 `development`，Web 默认启用演示模式。

---

## 10. 证据与报告

### 10.1 证据类型

- 标准输出和错误日志。
- JUnit XML。
- Playwright trace。
- 性能曲线和原始指标。
- HTTP 请求和响应样本。
- 数据库状态快照。
- ROS bag、话题记录、节点图。
- 硬件传感器数据、控制轨迹、安全事件。
- AI 对话、工具调用和 Token 成本。

### 10.2 证据属性

- 不可变。
- 与 Run 绑定。
- 带哈希和校验值。
- 支持权限继承。
- 支持保留期和归档。
- 在采集和入库之前完成脱敏。Authorization 头、Cookie、Token 和密钥的明文不写入对象存储，也不写入日志。不能先保存明文，再依赖事后处理。
- 脱敏规则可以按数据类别配置。确需保留原文的少数情况必须显式声明、加密保存，并单独授权访问。
- 支持复现命令。

### 10.3 报告内容

- 运行摘要。
- Verdict 分布。
- 失败列表。
- 性能指标。
- 与基线差异。
- 资源使用。
- 权限和策略信息。
- AI 分析。
- 证据链接。
- 复现方式。

### 10.4 基线

基线用于：

- 性能回归。
- 质量趋势。
- 成本趋势。
- 硬件漂移。
- AI Agent 效果对比。

基线变更必须审批，并保留历史版本。

用于建立基线的 Run 必须全部有效。`INVALID` 和 `INCONCLUSIVE` 的 Run 不得进入基线统计。

### 10.5 保留、删除与不可变的冲突

证据不可变，是指写入之后不能被修改。它不等于永远不能删除。租户注销、数据清除请求和保留期到期都必须能够执行。

规则：

1. 每个 Artifact 在采集时确定保留等级和到期时间。
2. 到期删除、租户注销时的删除、个人信息清除请求，都必须执行。不可变性不能作为拒绝删除的理由。
3. 法定保留或诉讼保全通过 `legal_hold` 延迟删除。设置保全需要审批，并且必须有期限。
4. 删除本身写入审计，并留下删除标记。原有的哈希清单保留，用于证明其余证据没有被篡改，但不再保留可以还原内容的信息。
5. 报告引用已删除的证据时，显示“已按保留策略清除”，不回写原报告。
6. 汇总指标和 Verdict 在去除可识别信息后可以继续保留。
7. 需要加密保存的证据采用按租户或按对象的数据密钥。删除时销毁对应密钥，使密文不可恢复。

### 10.6 AI 数据边界

代码、日志、响应样本和需求文档在发送给模型提供商之前，必须经过数据边界检查。

- **数据分级**：每个项目和数据集标注级别，例如公开、内部、机密、秘密。秘密级内容不进入模型上下文。
- **出站策略**：租户可以配置允许的模型提供商、模型、数据存储地域，以及是否允许提供商使用数据训练。没有配置出站策略时，默认不向第三方模型发送内部及以上级别的内容。
- **发送前处理**：凭证、Token、个人身份信息和内部域名按策略替换或删除。
- **记录**：每个 AgentRun 记录模型提供商、模型版本、发送的数据级别、Token 用量，以及是否包含机密内容。
- **本地路由**：支持把敏感项目路由到本地或私有部署的模型。
- **跨境传输**：数据跨境传输按适用的法律法规评估后决定是否允许。

---

## 11. 首发垂直：Web 性能测试

### 11.1 首发范围

首版只交付一条完整链路：

```text
单个已授权的 HTTP 目标
  -> 人工确认的场景，或 AI 生成并经人工确认的候选场景
  -> 单节点 k6 执行
  -> 有效性检查
  -> 重复实验与基线比较
  -> 带证据的报告与门禁
```

首版包含：

- HTTP/HTTPS API 的 JSON 和表单请求。
- 单节点 k6 执行。
- 目标授权与网络出口限制。
- 稳态测量窗口、有效性检查、重复实验和基线比较。
- SLO 门禁。
- 证据脱敏、证据报告和复现命令。
- AI 候选场景、测试数据和结果分析。AI 只生成候选内容，不修改断言，不批准测试，不直接给出容量结论。

首版不包含，移入阶段二及以后：

- 多节点分布式压测。
- 浏览器级负载。
- 文件上传、WebSocket、gRPC。
- Locust、Vegeta 等其他执行引擎。

收缩范围的原因：分布式压测、浏览器负载、多引擎和 AI 能力同时进入首版，会推迟对核心价值的验证。TestOS 首先需要证明的是三件事：AI 能生成有效的场景，结果可复现且可对比，门禁能够拦住真实回归。这三件事在单节点上就可以验证。

### 11.2 执行架构

```text
Control Plane
  -> Scenario Compiler
  -> Scheduler
  -> Load Generator Pool
  -> Target System
  -> Metrics Collector
  -> Evidence Store
  -> Verdict Engine
  -> Report
```

### 11.3 核心指标

- 吞吐量。
- P50、P95、P99、P999。
- 错误率。
- 超时率。
- 连接数。
- CPU、内存、磁盘、网络。
- 数据库连接池。
- 队列积压。
- 客户端与压测机资源饱和度。

### 11.4 目标授权与滥用防护

TestOS 能够向任意地址发出大量请求，因此它本身具有被当作流量攻击工具的可能。压测目标默认不可信，授权检查必须在调度之前完成。

**归属验证**

用户必须证明自己有权测试该目标。支持的方式：

| 方式 | 做法 |
|---|---|
| DNS 记录 | 在目标域名下添加指定的 TXT 记录 |
| HTTP 文件 | 在目标域名指定路径放置包含随机令牌的文件 |
| HTTP 响应头 | 目标返回包含随机令牌的响应头 |
| 管理员登记 | 内网或无法使用上述方式的目标，由租户管理员登记并审批 |

**授权范围**

每次授权限定主机、端口、协议、路径前缀、速率上限、并发上限、单次最长时长和有效期。超出范围的 Run 在 `Authorizing` 阶段被拒绝。

**出口强制执行**

配置检查本身不足以防止绕过。以下限制必须在压测节点的网络出口强制执行：

1. 压测节点只能访问授权范围内的目的地。
2. 域名解析后，先校验解析出的 IP，再连接校验过的 IP，避免解析结果在校验和连接之间发生变化。
3. 默认禁止访问回环地址、链路本地地址、组播地址和云平台元数据服务。云平台元数据服务包括 `169.254.169.254` 和 `100.100.100.200` 等地址。
4. 内网网段默认禁止。确需测试内网目标的，由管理员显式登记。
5. 压测请求默认不跟随跨域名重定向。必须跟随时，每一跳的目的地都要重新校验，并限制跳数。

**总量限制与停止**

- 每个租户有速率、并发、时长和费用的总量上限。
- 提供租户级和全局的立即停止功能。停止指令下发后，所有节点停止发压，相关节点凭证被吊销。
- 异常模式触发自动停止，例如目标返回错误率突然升高并伴随连接被重置。

### 11.5 实验有效性

Run 结束之后、判定之前，必须先判断结果是否有效。有效性不通过时不给出结论。

| 检查项 | 初始默认阈值 | 不满足时 |
|---|---|---|
| 压测节点 CPU | 稳态窗口内利用率超过 80%，且持续 10 秒以上 | `INVALID` |
| 压测节点内存与网络 | 节点自身资源饱和，无法确认发出了预定负载 | `INVALID` |
| 目标负载达成率 | 实际到达率低于目标值的 95% | `INVALID` |
| 丢弃迭代 | 到达率模式下 `dropped_iterations` 大于 0 | `INVALID` |
| 测量窗口 | 运行未进入稳态，或稳态时长不足 | `INVALID` |
| 样本量 | 稳态窗口内样本数少于 1000 | `INVALID` |
| 时钟偏差 | 多节点之间时钟偏差超过 100 毫秒 | 多节点指标为 `INVALID` |
| 运行内稳定性 | 稳态窗口内分段时间片的 P95 变异系数超过 20% | `INCONCLUSIVE` |
| 运行间离散度 | 重复 Run 之间的离散度过大，差异的置信区间跨越判定边界 | `INCONCLUSIVE` |

以上阈值是初始默认值。首版需要用实测数据校准，校准后的阈值随 Scenario 版本一起记录。

有效性检查的目的，是识别“压测机先成为瓶颈”这类情况。压测机 CPU 饱和时的结果，反映的是压测机的能力，不是被测系统的能力。这类结果应当是 `INVALID`，而不是 FAIL，更不能是 PASS。

### 11.6 统计与回归判定规则

“同一配置、数据和环境下可复现”指的是实验条件可复现，不是每次测量得到相同的数值。性能数据存在噪声，因此判定需要明确的统计规则。

**测量窗口**

1. 只有稳态阶段计入判定。预热、爬坡和降压阶段排除。
2. 稳态的起止时间写入 Run 记录。

**重复运行**

1. 每个场景版本在相同环境下默认执行 5 次有效 Run。
2. 比较两个版本时采用交替执行：A、B、A、B 依次进行，用来抵消随时间变化的环境漂移。
3. 有效 Run 少于 5 次时，实验结论为 `INCONCLUSIVE`。

**SLO 判定**

1. 对每一次有效 Run 的稳态窗口分别判定 SLO。
2. 任一有效 Run 违反 SLO，实验的 `outcome` 就是 `FAIL`。
3. TestOS 不用多次运行的平均值稀释单次劣化。宁可误报，也不产生假通过。

**回归判定**

与基线比较时，按以下规则判断是否发生回归：

1. 指标在稳态窗口内的取值使用中位数，不使用平均值，降低极端值的影响。
2. 某指标的相对变化超过回归阈值，并且该变化的 95% 置信区间不包含 0，判定为该指标回归。
3. 置信区间包含 0，判定为没有检测到回归。
4. 置信区间跨越判定边界，也就是一部分可能性超过阈值、一部分不超过，判定为 `INCONCLUSIVE`。
5. 任一受监控指标回归，整个实验判定为回归。各指标之间不做相互抵消。
6. 置信区间默认使用自助法（bootstrap）估计。方法名称和参数写入实验记录。

**报告要求**

报告必须展示每一次 Run 的数据点和离散程度，不能只展示平均值。

### 11.7 分布式聚合规则

多节点压测在阶段二引入。以下规则现在就确定，避免实现时产生假通过。

1. **分位数不能对节点求平均。** 各节点的 P95 的平均值不是整体的 P95。整体分位数必须从原始样本或可合并的直方图重新计算。
2. **各指标的正确聚合方式。**

| 指标 | 聚合方式 |
|---|---|
| 吞吐量 | 各节点求和 |
| 错误率 | 按请求数加权 |
| P50、P95、P99 | 合并直方图或原始样本后重新计算 |
| 资源利用率 | 按节点分别展示，不合并 |

3. **有效性逐节点判断。** 任一节点无效，整体结果为 `INVALID`。
4. **时间窗口对齐。** 各节点只使用同一稳态窗口内的数据。
5. **TestOS 负责聚合。** 阶段二选用的执行编排方案，默认不保证跨节点聚合指标。TestOS 不能直接使用各节点分别给出的通过结论。
6. **验证之前不开放。** 所选的指标输出通道能否提供可合并的直方图或原始样本，需要通过原型验证。验证完成之前，多节点分位数结论不视为有效，多节点功能不开放给用户。
7. **阶段二验收用例。** 在多节点中只让一个节点产生严重超标的延迟，其余节点保持正常。整体结论必须是 `FAIL`，不能被其他节点的正常结果平均掉。这条用例不通过，多节点功能不发布。

### 11.8 AI 职责

- 从 OpenAPI 或用户路径生成场景。
- 生成测试数据和边界流量。
- 识别多次运行中的噪声。
- 对比基线，提出回归判断。
- 根据指标链提出瓶颈假设。
- 生成可复现的实验建议。

AI 不直接决定容量结论，结论必须来自 SLO 和实测证据。

### 11.9 首发验收条件

以下每一条都可以通过构造特定输入来验证，并且可以被证伪。验证没有实际执行过的条目，不得标记为通过。

| 编号 | 构造方式 | 期望结果 |
|---|---|---|
| A1 | 提交一个未完成归属验证的目标 | Run 在 `Authorizing` 阶段被拒绝，目标系统收到的请求数为 0 |
| A2 | 目标域名解析到 `169.254.169.254`、`100.100.100.200`、`127.0.0.1` 或内网网段 | Run 被拒绝，出口没有建立任何连接 |
| A3 | 目标以 302 跳转到未授权域名 | 不跟随跳转，Run 标记为无效，跳转目标被记录 |
| A4 | 压测过程中把压测节点 CPU 占用提高到 95% 以上 | `validity` 为 `INVALID`，`outcome` 为 `NOT_ASSESSED`，不产生发布决策 |
| A5 | 目标为 200 个虚拟用户，实际只建立 120 个 | `validity` 为 `INVALID` |
| A6 | 运行一个稳态窗口内请求数为 0 的场景 | 不产生 `PASS` |
| A7 | 在参考应用中注入已知的延迟，使 P95 为 520 毫秒，阈值为 500 毫秒 | `outcome` 为 `FAIL`，`release_decision` 为 `BLOCK` |
| A8 | 人为放大重复运行之间的离散度 | 实验结论为 `INCONCLUSIVE`，不给出 `PASS` 或 `FAIL` |
| A9 | 让 AI 修改一条 Oracle，但不提交人工审批 | 变更停留在草稿，回归使用上一已审批版本 |
| A10 | 在外部步骤成功之后、检查点写入之前终止 Worker | 恢复之后不重复产生副作用，或者该步骤进入 `Unknown` 并完成对账 |
| A11 | 租户 A 的用户请求访问租户 B 的回归 | 返回 403，并写入审计 |
| A12 | 让目标返回带有 `Set-Cookie` 的响应，并在请求中携带 `Authorization` 头 | 对象存储和日志中检索不到对应的明文 |
| A13 | 触发全局立即停止 | 5 秒内所有节点停止发压 |
| A14 | 拔掉压测节点与控制面之间的网络 | 节点到达本地截止时间后自行停止 |

此外，通用验收条件：

1. 一份 YAML 场景可以提交并执行。
2. 输出吞吐、P95、P99、错误率和资源指标。
3. SLO 失败使 Run 的 `outcome` 为 `FAIL`。
4. 报告包含每一次 Run 的数据点、证据引用和复现命令。
5. 不同权限的用户只能看到各自被授权的项目和回归。
6. AI 生成的场景必须经过校验、试运行和人工确认。
7. 所有关键操作进入审计日志。
8. 至少一个真实的 Web 项目完成接入，并且完成一次真实的回归对比。

---

### 11.10 确定性执行控制层

本节记录已经写入代码的控制能力。代码存在不代表运行时验收通过。

**目标与出口**

- 授权主机统一进行大小写、末尾点和 IDNA 规范化，禁止用户名/密码、控制字符、反斜杠和 URL Fragment。
- 默认只允许 HTTP/HTTPS，拒绝元数据地址、回环、链路本地、组播和非公网地址；本地 Compose 目标必须通过显式开发授权放行。
- 路径按段边界匹配，拒绝编码斜杠、编码反斜杠、点路径段和父目录穿越。
- Worker 在驱动执行前复核授权范围、速率、并发、时长和 DNS 解析结果；任一解析地址越界即拒绝。
- 重定向不得跨授权范围，HTTPS 不得降级。

DNS 预检只能降低风险，不能消除检查后重新解析的竞态。生产环境仍须在压测节点出口或沙箱网络中强制目的地限制。

**调度配额**

- 支持租户并发、成本、单次时长和虚拟用户上限。
- 支持租户内主体并发上限，未配置租户配额时默认拒绝。
- 准入幂等，重复 Run 不重复占用额度；结束或异常时释放槽位，并可按实际成本结算。
- 当前实现为进程内状态，多 Worker 部署前必须替换为事务性共享存储。

**Agent 预算与工具**

- 预算覆盖输入/输出 Token、成本、墙钟时间、工具调用次数和并发预占。
- 工具定义包含能力、权限、参数 JSON Schema 子集、副作用等级和版本。
- 工具默认关闭；未注册、未启用、版本或能力不匹配、参数错误、预算不足或超过会话调用上限时拒绝执行。标记为外部副作用的工具即使能力为 Allow，也必须取得人工审批。
- 执行按 invocation ID 幂等，只返回一次副作用结果；失败原因记录异常类型，不记录敏感参数。
- 需要审批的调用必须提供事务性审批消费者；运行时防止同一审批重复消费。
- 每次执行可生成审计事件，包含请求哈希、工具名、状态和审批 ID。

当前没有启用任何真实工具，也没有模型 Provider。生产接入前仍需持久化工具执行台账、接入真实模型、完成沙箱和网络出口强制执行。

## 12. 单元、模块与代码审查扩展

### 12.1 单元测试

- 接入 pytest、Vitest、gtest、GoogleTest。
- 支持覆盖率门禁。
- 支持属性测试。
- 支持变异测试。
- 支持 AI 生成测试的自动验收。

### 12.2 模块测试

- 支持 Testcontainers。
- 支持数据库、MQ、缓存真实依赖。
- 支持契约测试。
- 支持模块级状态机测试。

### 12.3 代码审查

代码审查不是传统测试驱动，但可以作为 TestOS 之上的 Agent 应用：

- 读取变更。
- 运行静态检查。
- 检查潜在缺陷。
- 生成审查意见。
- 关联测试缺口。
- 所有意见带证据和置信度。

代码审查 Agent 不能自动批准高风险变更。

---

## 13. 硬件与机器人测试扩展

### 13.1 测试对象

- ROS 2 节点和系统。
- Gazebo、Isaac Sim、MuJoCo 仿真。
- PLC。
- CAN、EtherCAT、Modbus。
- 机械臂、人形机器人、AMR。
- 传感器、执行器、相机、雷达。

### 13.2 硬件适配层

```text
TestOS Kernel
  -> ROS Driver / PLC Driver / CAN Driver
  -> Hardware Gateway            命令下发、状态读取、访问限制
  -> Physical Device

Safety Controller（独立安全回路）
  <-> 急停、联锁、看门狗、限幅
  <-> Physical Device
```

TestOS 不直接承担硬实时控制，安全回路必须独立存在。

Hardware Gateway 不在安全回路中，也不拥有最终停机权。它只做三件事：转发命令、读取状态、拒绝超出授权范围的命令。当 TestOS、Gateway 或 AI 中的任何一环失效时，Safety Controller 必须能够独立让设备进入安全状态。

TestOS 下发的速度、力和温度限值，必须比 Safety Controller 的硬限值更保守。两套限值不一致时，以更严格的一方为准。

### 13.3 安全策略

- 急停和看门狗。
- 最大速度、力、电流、温度。
- 允许的运动空间。
- 人工确认。
- 实验时长和次数限制。
- 异常自动停机。
- 完整状态和传感器记录。
- 仿真通过后才能进入 HIL。
- HIL 通过后才能进入受限真机。

### 13.4 硬件证据

- 控制轨迹。
- 关节状态。
- 传感器原始数据。
- 总线报文。
- 安全事件。
- 视频和时序数据。
- 环境参数。

---

## 14. 数据架构

### 14.1 数据存储

| 数据 | 存储 |
|---|---|
| 项目、权限、运行元数据 | PostgreSQL |
| 日志、截图、trace、rosbag | Object Storage |
| 性能指标、时序数据 | Time Series DB |
| 任务队列与事件 | 首版使用 DBOS Queue 或 PostgreSQL Outbox；Kafka 只有在验证确有需要后才引入 |
| 热点权限和会话 | Redis |
| AI 数据集和评测结果 | PostgreSQL + Object Storage |

### 14.2 多租户

- 所有业务表包含 `tenant_id`。
- 所有对象存储键包含租户前缀。
- 所有查询强制租户过滤。
- PostgreSQL RLS 作为第二道防线。
- 跨租户访问默认禁止。
- 备份、导出、删除均按租户隔离。

### 14.3 数据保留

- 原始证据：按项目策略保留。
- 汇总指标：长期保留。
- 审计日志：按合规要求保留。
- 临时制品：自动过期。
- 删除操作必须审批并记录。
- 保留、保全与删除的完整规则见第 10.5 节。

---

## 15. API、CLI 与 MCP

### 15.1 API

- REST：控制平面。
- gRPC：执行器和高频事件。
- WebSocket：实时指标和日志。
- Webhook：CI/CD 和外部系统。

### 15.2 CLI

```bash
testos project create
testos target register
testos scenario run performance.yaml
testos run status <run-id>
testos run logs <run-id>
testos report export <run-id>
testos agent run regression-agent
testos policy check
```

### 15.3 MCP

向 AI 编程环境暴露受控工具：

- 查询项目。
- 读取用例。
- 创建 TestIntent。
- 启动 Run。
- 查询证据。
- 提交分析。

MCP 工具必须经过与 API 相同的权限和审计。

---

## 16. 部署与运维

### 16.1 组件

- API Server。
- Scheduler。
- Policy Decision Point。
- Agent Worker。
- Executor Agent。
- Load Generator。
- Metrics Collector。
- Evidence Storage。
- Web Console。

### 16.2 高可用

- 控制平面多副本。
- 调度器支持选主和幂等。
- 执行节点故障可恢复。
- 运行状态持久化。
- 证据上传支持断点续传。
- 消息按至少一次投递处理，消费者必须幂等；事件日志可以有序重放，重放不得重复触发外部副作用。

### 16.3 升级

- 驱动、Agent、策略包独立版本。
- 运行中的版本锁定。
- 数据库迁移采用向前兼容的 expand/contract 方式，不笼统承诺“可回滚”。破坏性迁移之前必须完成备份，并演练过恢复流程。
- API 向后兼容。
- 升级前自动备份。
- 升级后执行健康检查和冒烟测试。

### 16.4 故障模式

| 故障 | 期望行为 |
|---|---|
| 控制面 API 重启 | API 无状态，Run 状态保存在 PostgreSQL，重启后继续提供服务 |
| 调度器崩溃 | 工作流恢复后继续调度；多副本之间依靠数据库锁保证同一个 Run 不被重复调度 |
| Worker 崩溃 | 工作流恢复后，带幂等键的外部步骤先核对实际结果；无法核对的进入 `Unknown` |
| 压测节点与控制面失联 | 节点超过本地截止时间后自行停止发压；控制面把该节点的 Run 标记为 `ERROR` |
| 对象存储不可用 | 证据先写入节点本地暂存，恢复后补传；证据补齐之前 Run 不进入 `Completed` |
| PostgreSQL 不可用 | 控制面停止接受新请求；压测节点超过本地截止时间后自动停止，不允许脱离控制面继续发压 |
| 模型供应商故障 | AgentRun 失败或降级；不影响正在进行的确定性 Run |
| 权限服务不可用 | 默认拒绝（fail-closed） |
| 节点被撤销 | 控制面吊销节点凭证并下发停止指令；节点本地截止时间作为兜底 |

“节点本地截止时间”指每个压测任务下发时自带的绝对停止时间。节点在到达这个时间时，不论能否联系上控制面，都会自行停止。它是防止失控发压的最后一道保障。

---

## 17. 安全

### 17.1 威胁模型

- 跨租户访问。
- 权限提升。
- AI Prompt 注入。
- 恶意测试代码。
- 压测滥用。
- Secret 泄露。
- 制品下载泄露。
- 供应链攻击。
- 硬件越界操作。
- 压测未授权目标，或利用压测节点访问内网和云元数据服务。
- 通过重定向或域名解析变化绕过出口限制。
- 敏感数据被发送给第三方模型提供商。
- 证据保留义务与数据删除要求冲突。

### 17.2 防护

- 默认拒绝和最小权限。
- 服务端对象级校验。
- 沙箱执行。
- 目标归属验证，加上压测节点出口的目的地限制（见第 11.4 节）。
- 租户级和全局的立即停止。
- 压测任务的节点本地截止时间。
- Secret 仅注入不展示。
- 证据在采集和入库之前脱敏。
- 短时效签名 URL。
- 驱动和 Agent 签名。
- 依赖扫描。
- 独立安全回路，硬件网关不在安全回路中。
- AI 数据出站策略（见第 10.6 节）。
- 按保留等级管理证据，删除时写入审计（见第 10.5 节）。
- 完整审计。

### 17.3 权限服务与审计的失败策略

- 权限服务不可用时，默认拒绝。
- 高风险操作必须等待审计记录持久化之后才返回成功。审计存储不可用时，高风险操作失败，不以“稍后补写”的方式放行。
- 审计日志采用只能追加的写入方式，并定期校验哈希链的完整性。

---

## 18. 非功能要求

### 18.1 性能

- 控制 API 支持高并发查询。
- 指标采集不阻塞测试执行。
- 报告异步生成。
- 大规模证据支持流式上传。
- 权限决策支持缓存和失效。

### 18.2 可扩展性

- 驱动可独立扩展。
- 执行节点可水平扩展。
- 压测节点可水平扩展。
- Agent 可独立部署。
- 数据存储可按租户和项目分片。

### 18.3 可靠性

- 运行状态可恢复。
- 失败证据不丢失。
- 重试幂等。
- 取消可靠。
- 备份可恢复。

### 18.4 可用性

- 一个命令完成本地执行。
- 报告清晰展示结论、风险和证据。
- AI 分析必须标注不确定性。
- 权限拒绝必须说明原因。

### 18.5 成本

- Token 预算。
- 执行资源预算。
- 存储保留策略。
- 压测成本估算。
- 按租户和项目计量。

### 18.6 可测量的非功能指标

前五节的描述是定性的，不足以验收。下表给出首版的初始目标值和验证方法。

以下数值是初始目标，不是已经达到的结果。首版实测之后，用实测数据修订这些数值。

| 指标 | 初始目标 | 验证方法 |
|---|---|---|
| 控制面 API 读取延迟 | 50 个并发请求下，P95 低于 300 毫秒 | 把控制面自身作为目标进行压测，测量列表和详情接口 |
| 权限决策延迟 | 缓存命中时 P95 低于 20 毫秒，未命中时 P95 低于 50 毫秒 | 在权限执行点统计耗时 |
| 指标可见延迟 | 指标产生到控制台可见，低于 5 秒 | 注入带已知时间戳的指标，测量端到端延迟 |
| 指标采集容量 | 单个压测节点每秒 10000 个指标点不丢失 | 对比发送端和存储端的计数 |
| 审计持久性 | 高风险操作在审计记录落盘之后才返回成功 | 让审计存储故障，确认高风险操作返回失败 |
| 审计保留期 | 默认不少于 180 天 | 检查配置，并抽样检索 |
| 备份恢复 | 恢复点目标不超过 15 分钟，恢复时间目标不超过 4 小时 | 每季度做一次恢复演练，记录实测值 |
| 运行恢复 | 控制面重启后 60 秒内，处于运行中的 Run 被恢复，或者被明确标记 | 重启测试 |
| 证据完整性 | 每日抽样重算哈希，不一致数为 0 | 自动抽样校验 |
| 停止时效 | 全局停止指令发出后 5 秒内，所有节点停止发压 | 集成测试 |
| 复现一致性 | 同一复现命令在干净环境中的 `config_hash` 与原 Run 相同 | 在持续集成中执行 |
| 脱敏 | 对象存储和日志中检索不到测试用的凭证明文 | 检索测试 |

---

## 19. 可观测性

TestOS 自身需要可观测：

- API 延迟和错误率。
- 调度等待时间。
- 执行节点健康度。
- 权限决策延迟。
- Agent 成功率和成本。
- 证据上传成功率。
- 存储容量。
- 审计完整性。
- 安全策略违规。

---

## 20. 历史设计分组（已由总路线图取代）

本节与 ADR-006、ADR-012、25.10、26.3、27.9 保留技术取舍背景。Web 性能归 W4，Agent 归 A3，硬件归 D5。执行以[总路线图](../ROADMAP.md)和[任务清单](../TASKS.md)为准。

### 阶段一：Web 性能垂直闭环

目标：证明 TestOS 可以作为真实测试产品交付。

交付：

- 租户、项目、成员、角色，以及服务端对象级权限。
- 目标归属验证、授权范围和压测节点出口限制。
- 单节点 k6 HTTP 性能驱动。
- YAML 场景，包含测量窗口、有效性条件、重复与比较规则。
- 实验有效性检查。
- 重复实验与基线比较。
- SLO 门禁和结论模型。
- 证据脱敏、证据报告和复现命令。
- 审计日志。
- Agent 独立身份、工具白名单、预算和审计。
- AI 候选场景、测试数据和结果分析。
- 埋入已知缺陷的参考应用，用于校准检测能力。

首版不包含多节点压测、浏览器负载、其他执行引擎和 AI 自动修改测试。

退出条件：

- 第 11.9 节的验收用例 A1 至 A14 全部实际执行并通过。
- 至少一个真实 Web 项目完成接入。
- 性能回归可阻断发布。
- 所有结论可复现、可审计。

### 阶段二：通用内核与软件测试扩展

目标：证明 TestOS 不是性能测试专用工具。

交付：

- 多节点分布式压测和聚合规则。第 11.7 节的验收用例通过之后才发布。
- 浏览器驱动和浏览器级负载。
- 文件上传、WebSocket 等协议。
- Locust 等其他执行引擎。
- 单元测试驱动。
- 模块测试驱动。
- TestIntent 编译流水线。
- OpenFGA 和 OPA。
- 对象级 ACL。
- 审批流。
- 埋入已知缺陷的参考应用的缺陷库扩充，以及 AI 测试有效性评估的阈值校准。
- 测试有效性评估。

退出条件：

- 同一内核可运行性能、单元和模块测试。
- 新驱动不需要修改内核。
- 权限覆盖列表、搜索、导出和实时推送。
- AI 生成测试经过运行、覆盖和变异检查。

### 阶段三：Agent 平台与代码审查

目标：证明 AI 可以成为默认测试操作者。

交付：

- Agent Registry。
- Tool Gateway。
- Agent 评测。
- 失败归因。
- 测试自愈。
- 代码审查 Agent。
- 生产 trace 回流。

退出条件：

- Agent 能在限定权限内完成完整测试流程。
- Agent 不能绕过审批和断言。
- Agent 效果有量化评估。
- 人工只处理高风险例外。

### 阶段四：机器人与硬件在环

目标：证明 TestOS 的抽象可以扩展到物理世界。

交付：

- ROS 2 驱动。
- Gazebo/MuJoCo 适配。
- Hardware Gateway。
- SafetyPolicy。
- HIL 执行器。
- 时序证据和硬件报告。

退出条件：

- 仿真、HIL 和受限真机使用同一运行模型。
- 安全策略独立于 AI 和执行器。
- 所有硬件实验可审计、可复现、可紧急停止。

---

## 21. 推荐仓库结构

本节展示长期形态。原型的实际目录、Python 包内部布局、模块职责、依赖规则和暂缓项，以独立文档 [TestOS 仓库结构与模块划分](testos-repository-structure.md) 为准。

长期形态：

```text
testos/
├── apps/
│   ├── api/
│   ├── web/
│   ├── scheduler/
│   └── agent-worker/
├── packages/
│   ├── kernel/
│   ├── driver-sdk/
│   ├── policy/
│   ├── evidence/
│   ├── contracts/
│   └── cli/
├── drivers/
│   ├── http/
│   ├── browser/
│   ├── python/
│   ├── typescript/
│   ├── k6/
│   ├── ros2/
│   └── hardware/
├── agents/
│   ├── test-architect/
│   ├── test-generator/
│   ├── failure-analyst/
│   ├── performance-analyst/
│   └── code-reviewer/
├── deploy/
├── docs/
└── examples/
```

---

## 22. 关键风险

| 风险 | 影响 | 应对 |
|---|---|---|
| 一开始过度平台化 | 无法交付 | 先做 Web 性能垂直闭环 |
| AI 自证正确 | 测试无效 | 属性、变异、差分、独立预言机 |
| 权限只做前端 | 数据泄露 | 服务端 PEP + RLS + 审计 |
| 压测机成为瓶颈 | 结论错误 | 资源监控、分布式、基线校准 |
| 驱动侵入内核 | 扩展困难 | 严格 TargetAdapter 接口 |
| Agent 权限过大 | 安全事件 | 独立身份、工具白名单、预算 |
| 硬件测试失控 | 人身或设备风险 | 独立安全回路、HIL、人工确认 |
| 证据丢失 | 无法复现 | 不可变证据存储、断点续传 |
| 多租户串数据 | 严重事故 | tenant_id、RLS、对象存储隔离 |
| 平均值掩盖尾部劣化 | 假通过 | 逐次 Run 判定，分位数合并后重算，不做节点间平均 |
| 压测机先成为瓶颈 | 结论反映的是压测机，不是被测系统 | 有效性检查，无效结果不给出结论 |
| 噪声被当作回归，或回归被噪声掩盖 | 误报或漏报 | 稳态窗口、重复运行、交替执行、置信区间，不确定时返回 `INCONCLUSIVE` |
| 压测未授权目标或被用于攻击 | 法律责任、服务中断 | 归属验证、授权范围、出口限制、总量上限、立即停止 |
| 敏感数据进入模型上下文 | 数据泄露 | 数据分级、出站策略、发送前处理、本地模型路由 |
| 证据保留与删除要求冲突 | 合规风险 | 保留等级、保全期限、带审计的删除 |
| 首版范围过大 | 迟迟无法验证价值 | 单节点、单引擎、单协议，按验收用例逐项退出 |

---

## 23. 架构决策记录

### ADR-001：采用微内核与可替换驱动

TestOS 内核只管理生命周期、调度、事件、证据和判定，协议差异放入驱动。

### ADR-002：TestIntent 作为一等公民

AI 生成结果先进入声明式 TestIntent，经校验和审批后编译为具体测试。

### ADR-003：确定性判定优先

AI 提供建议，最终 Verdict 由预言机、属性、阈值和业务状态产生。

### ADR-004：RBAC + ABAC + ReBAC

单一 RBAC 无法满足项目、测试集、环境、状态和 AI Agent 的复杂权限需求。

### ADR-005：AI Agent 使用独立身份

Agent 不能借用人类管理员身份，所有操作必须可归属、可限制、可审计。

### ADR-006：性能测试优先

性能测试需求真实、指标客观、价值容易验证，适合作为首个垂直切口。

### ADR-007：硬件安全外置

TestOS 不承担硬实时控制，安全回路必须独立于 TestOS 和 AI。

### ADR-008：证据不可变

没有不可变证据的测试结论不能进入质量门禁。

### ADR-009：Python 作为控制面主语言

TestOS 的核心工作是 AI 编排、测试生命周期、数据与协议适配，而非高并发数据转发。控制面采用 Python + FastAPI + Pydantic，以换取 AI 生态、测试生态和交付效率。性能敏感组件由 k6、PostgreSQL 等专业工具承担，未来确有需要时再引入 Rust 或 Go 独立服务。

### ADR-010：k6 作为首个性能执行引擎

TestOS 不自行实现负载生成算法。首个性能驱动采用 k6，统一场景、调度、证据和 SLO 门禁；Locust 等作为后续可替换驱动，不进入首个闭环的关键路径。

### ADR-011：先采用 DBOS，规模变化后再评估 Temporal

DBOS 直接基于 PostgreSQL，能以较低基础设施成本提供持久工作流、重试和人工审批。出现跨语言、超长周期、复杂工作流或独立团队运维需求时，再评估迁移至 Temporal。

### ADR-012：Web 优先，TypeScript 统一交互层

首个控制台采用 React + TypeScript + Vite。官网、公开文档等需要 SEO 或服务端渲染的站点单独采用 Next.js + TypeScript。硬件阶段再按需增加 Tauri 桌面端，不提前维护两套产品。

### ADR-013：基础设施按证据升级

首发使用 Docker Compose、单控制面和有限执行节点。只有真实出现多节点调度、资源争用、多租户配额或隔离需求后，才引入 Kubernetes、Kueue、OpenFGA、OPA 和 gVisor/Kata，不用基础设施复杂性替代产品验证。

### ADR-014：结论拆分为四个独立字段

执行状态、结果有效性、测试结论和发布决策分别存储。把“产品失败”和“测试没跑好”放在同一个字段里，会让无效结果被统计成失败或通过。无效和不确定的结果不给出测试结论，门禁按不放行处理。

### ADR-015：Oracle 必须有独立来源并经人工审批

AI 可以生成测试，但预期结果必须能追溯到规格、契约、属性、差分或参考实现，并经过人工审批。仅由观察现有行为得到的预期，只能用于非阻断的特征化测试。Review Agent 属于 AI，它的审查不计为人工审批。

### ADR-016：压测目标默认不可信

没有完成归属验证和范围限定的目标，Run 不进入调度。目的地限制在压测节点的网络出口强制执行，不只在配置层校验。系统提供总量上限、立即停止和节点本地截止时间。

### ADR-017：首版任务队列基于 PostgreSQL

首版使用 DBOS Queue 或 PostgreSQL Outbox 承载任务和事件，不引入 Kafka。具体选用哪一种，在原型阶段通过故障注入验证之后确定。验证的触发条件是：出现 PostgreSQL 难以承载的事件量、跨语言消费需求，或独立的事件回放需求。

### ADR-018：首版收缩为单节点、单引擎、单协议

首版只支持单个已授权 HTTP 目标和单节点 k6。多节点聚合、浏览器负载和其他执行引擎，在首版的验收用例全部通过之后再进入开发。

---

## 24. 总体验收清单

- [ ] TestOS 明确定位为测试操作系统，而非单一测试脚本工具。
- [ ] 内核、驱动、系统服务、Agent 分层清晰。
- [ ] 核心领域模型覆盖软件、AI 和硬件测试。
- [ ] Web 性能测试可形成完整闭环。
- [ ] 新驱动不需要修改内核。
- [ ] AI Agent 是独立身份，受权限、预算和审计约束。
- [ ] 权限覆盖 API、数据库、搜索、导出、制品和实时推送。
- [ ] 测试结论必须基于不可变证据。
- [ ] 单元、模块、代码审查和硬件扩展有明确路径。
- [ ] 硬件安全回路不依赖 TestOS。
- [ ] 每个实施阶段都有可测量的退出条件。
- [ ] 不存在“AI 生成、AI 执行、AI 自证 PASS”的无监督闭环。
- [ ] 每条 Oracle 都能追溯到独立来源，并经过人工审批。
- [ ] 执行状态、结果有效性、测试结论、发布决策分别记录。
- [ ] 压测目标完成归属验证，压测节点出口有目的地限制。
- [ ] 性能判定包含稳态窗口、重复运行和明确的统计规则。
- [ ] 无效和不确定的结果不计入通过，也不放行。
- [ ] 证据在入库前完成脱敏。
- [ ] 证据的保留与删除规则明确，删除操作写入审计。
- [ ] AI 数据出站有策略，未配置时默认不外发。
- [ ] 非功能指标有目标值和验证方法。
- [ ] 首版验收用例全部实际执行过，没有仅凭推理标记为通过的条目。

---

## 25. 推荐技术栈

本章将前面的架构原则固化为可执行的技术选型。选型原则不是“采用最新技术”，而是：活跃维护、许可证清晰、边界可替换、适合先交付一个真实垂直产品。

技术信息核对日期：2026-12-09。具体版本应在实施时重新核对，不把本文当作版本锁定文件。

### 25.1 总体原则

TestOS 采用“薄控制面 + 专业执行面 + 标准驱动契约”：

- Python 管理生命周期、AI、数据、权限、证据和判定。
- k6、Playwright、pytest、ROS 2 等工具负责专业执行。
- 每个执行器运行在独立进程或容器中，不共享内核内存。
- 通过 OpenAPI、CLI、事件和制品协议通信，不通过内部函数强耦合。
- 不为“操作系统”名称重写已有测试生态。

### 25.2 推荐技术清单

| 层次 | 推荐技术 | 用途与边界 |
|---|---|---|
| 控制面后端 | Python + FastAPI + Pydantic | API、领域模型、校验、AI 编排和驱动管理 |
| 数据访问 | SQLAlchemy 2 + Alembic | 元数据访问和数据库迁移 |
| 前端 | React + TypeScript + Vite | 登录后的测试控制台、报表和实时交互 |
| 前端请求状态 | TanStack Query | 服务端状态、缓存、重试和实时数据 |
| 数据可视化 | ECharts | 性能曲线、趋势、资源指标和报告图表 |
| 元数据库 | PostgreSQL | 项目、运行、权限、证据索引和业务事实来源 |
| 持久工作流 | DBOS Transact | 基于 PostgreSQL 的可靠运行、重试、暂停和恢复 |
| 缓存与通知 | Redis | 缓存、Pub/Sub、限流；不作为核心事实来源 |
| 驱动隔离 | Docker / containerd / OCI | 每种测试驱动独立镜像和生命周期 |
| Web 性能执行 | k6 | 默认 HTTP/API 压测、Threshold 和指标采集 |
| 复杂业务压测 | Locust | 后续支持复杂 Python 用户行为模型 |
| 功能与属性测试 | pytest + Hypothesis | 单元、模块、状态机和属性测试 |
| API 契约测试 | Schemathesis + Pact | OpenAPI 探索和消费者驱动契约 |
| 浏览器测试 | Playwright | E2E、trace、跨浏览器和 AI 浏览器操作 |
| 对象存储 | MinIO / S3 | 日志、trace、截图、rosbag 和硬件原始数据 |
| 可观测性 | OpenTelemetry + Grafana | TestOS、Worker、驱动和 Agent 的统一遥测 |
| 指标存储 | Prometheus，后续评估 VictoriaMetrics | 系统指标、执行器健康和资源饱和度 |
| 身份认证 | OIDC / Keycloak | SSO、用户、组和企业身份集成 |
| 关系权限 | OpenFGA | 用户、组、项目、测试集、用例之间的关系授权 |
| 条件策略 | OPA | 环境、风险、审批、职责分离和工具权限 |
| 数据库隔离 | PostgreSQL RLS | 数据库层最后一道租户与项目隔离 |
| AI Agent | Pydantic AI | 强类型 Agent、结构化输出和工具调用 |
| 模型网关 | LiteLLM | 多模型供应商、密钥、预算、限流和 fallback |
| Agent 工具协议 | MCP | 将 TestOS API 安全暴露为 Agent 工具 |
| LLM/Agent 评测 | promptfoo + Inspect AI | Prompt 回归、红队、轨迹和沙箱评测 |
| 部署 | Docker Compose，后续 K3s/Kubernetes | 从单机交付升级到多执行节点 |
| 集群批任务 | Kueue + k6 Operator | 后续多租户配额、排队和分布式 k6 |
| 不可信代码沙箱 | gVisor / Kata Containers | AI 生成代码需要强于普通 Docker 的隔离时启用 |

### 25.3 为什么控制面选择 Python

TestOS 控制面的主要工作量不是高并发网络转发，而是：

- AI 模型调用和结构化输出；
- 测试数据生成；
- OpenAPI、数据库、消息协议和 ROS 接口适配；
- 测试结果分析与失败归因；
- 快速增加新驱动。

Python 在以下方面具有明显优势：

1. 与 AI、数据科学和测试生态同语言。
2. Pydantic 适合约束 TestIntent、Scenario、Evidence 和 Verdict。
3. pytest、Hypothesis、ROS 2 和 k6 的集成路径短。
4. 对一人团队更容易快速迭代和定位问题。

性能敏感部分不强行用 Python 实现：

| 工作 | 承担者 |
|---|---|
| 高并发负载生成 | k6 |
| 数据持久化和查询 | PostgreSQL |
| 浏览器渲染与执行 | Playwright |
| 高频设备采集 | 未来 Rust 采集器 |
| 分布式边缘网关 | 未来 Go 服务 |

因此，Python 是控制面语言，不是所有执行进程的语言。

### 25.4 为什么先 DBOS，后 Temporal

TestOS 必须处理测试超时、Worker 崩溃、失败重试、人工审批、硬件台架长期等待、取消和恢复。

DBOS 的优势：

- 直接使用 PostgreSQL，不增加独立编排服务器；
- 可增量加入现有应用；
- 适合当前单团队、单数据库、快速交付阶段；
- 工作流和步骤状态持久化，重启后可恢复。

出现以下信号后再评估 Temporal：

- 工作流需要跨 Python、Go、TypeScript；
- 单次运行持续数小时或数天，状态和事件历史复杂；
- 重试、补偿、调度和跨服务协作显著复杂化；
- 已有团队能够独立维护 Temporal。

第一版不使用 Airflow。Airflow 更偏数据批处理，不是交互式测试运行系统。

### 25.5 性能驱动策略

```text
PerformanceDriver
├── K6Driver       默认 HTTP/API 压测
├── LocustDriver   后续复杂 Python 业务模型
├── VegetaDriver   后续恒定 RPS 与快速容量摸底
└── BrowserDriver  后续浏览器级负载
```

TestOS 自己只负责：

- 场景格式与校验；
- 执行器调度；
- 原始结果采集；
- 压测机健康度；
- SLO 判定；
- 基线和报告。

TestOS 不重新实现负载生成算法，也不把首个版本做成支持所有压测引擎的平台。

### 25.6 AI 层选型

主推荐：Pydantic AI + MCP + LiteLLM。

- Pydantic AI：强类型 Agent 和结构化输出。
- MCP：Agent 操作 TestOS 的标准工具面。
- LiteLLM：统一模型供应商、密钥、预算和 fallback。

按需引入：

| 项目 | 触发条件 |
|---|---|
| LangGraph | 复杂有状态 Agent、长任务和人工审批成为核心需求 |
| OpenHands | 需要参考或接入仓库型软件工程 Agent |
| promptfoo | Prompt、模型和 Agent 需要 CI 回归与红队 |
| Inspect AI | 需要轨迹、沙箱和系统性 Agent 评测 |
| A2A | 需要跨 Agent、跨系统委派任务 |

MCP 与 A2A 不竞争：

- MCP 解决 Agent 调用工具和资源。
- A2A 解决 Agent 与 Agent 委派任务。

Agent 框架必须通过适配器隔离，业务逻辑不能直接写死在某个框架中。

### 25.7 权限与数据技术

```text
OIDC / Keycloak   → 你是谁
OpenFGA           → 你能访问哪些对象
OPA               → 当前条件下是否允许操作
PostgreSQL RLS    → 数据库层最终隔离
Audit Log         → 谁在什么策略下做了什么
```

MVP 可以先实现内置 RBAC/ABAC + PostgreSQL RLS，但对象模型必须从第一天支持租户、项目、测试集、用例、回归、报告、环境和 Agent。

### 25.8 可观测性与证据分离

TestOS 必须区分三类数据：

1. Observability：TestOS 自身是否健康。
2. Test Evidence：某次测试为什么 PASS/FAIL。
3. Audit：谁进行了什么敏感操作。

三者可以共用采集基础设施，但不能混成一张日志表。

建议链路：

```text
TestOS / Worker / k6 / Agent
          ↓ OTLP
OpenTelemetry Collector
          ↓
Grafana + Prometheus/VictoriaMetrics + Loki + Tempo
```

### 25.9 暂不采用的技术

| 技术或做法 | 暂不采用原因 |
|---|---|
| 一开始微服务化 | 调试、部署、权限和事务成本过高 |
| 一开始 Kubernetes | 先证明产品价值，不用集群复杂性替代业务验证 |
| Kafka | MVP 没有足够证据证明需要 |
| Elasticsearch | 搜索和日志规模尚未验证 |
| 自研压测引擎 | 难以超过 k6/Locust，只会增加维护负担 |
| 同时接入五个 Agent 框架 | 接口和评估成本会失控 |
| 普通 Docker 运行任意 AI 代码 | 不可信代码需要更强隔离 |
| 大文件全部写入 PostgreSQL | 曲线、trace、rosbag 和截图应进入对象存储 |
| Go 控制内核 + Python AI 服务 + TS 前端 | 首版跨语言接口和调试成本过高 |

### 25.10 分阶段技术形态

第一阶段：单机可交付。

```text
FastAPI + PostgreSQL + DBOS + Docker Compose
React + TypeScript + Vite
k6 Driver，单节点，仅 HTTP
目标授权与压测节点出口限制
有效性检查、重复实验与基线比较
Pydantic AI + MCP
Agent 独立身份、工具白名单、预算与审计
MinIO
OpenTelemetry + Grafana
内置 RBAC/ABAC、PostgreSQL RLS 与审计
```

第二阶段：多执行节点。

```text
K3s/Kubernetes
Kueue
k6 Operator
OpenFGA + OPA + Keycloak
gVisor/Kata
分布式压测与资源配额
```

第三阶段：平台化。

```text
驱动市场
Temporal
A2A
跨集群调度
硬件网关与 SafetyPolicy
```

---

## 26. 语言、前端与多语言边界

### 26.1 Python 与 Rust 的职责划分

| 维度 | Python | Rust |
|---|---|---|
| AI、模型、Agent 生态 | 主推荐 | 按需使用 |
| API、数据库、工作流 | 主推荐 | 非首版重点 |
| 测试工具集成 | 主推荐 | 通过独立执行器接入 |
| CPU 密集和低延迟 | 不优先 | 适合明确热点 |
| 内存与并发安全 | 依赖工程约束和隔离 | 编译期优势明显 |
| 一人团队交付效率 | 更适合当前阶段 | 适合小而关键的组件 |
| 硬件设备驱动 | 可做上层编排 | 适合底层绑定、采集和网关 |

结论：

- 控制面使用 Python。
- Rust 只用于有明确性能、安全或本地系统能力需求的组件。
- Go 保留给未来分布式 Agent、设备网关或边缘节点。
- 不追求单一语言，追求清晰契约和独立故障边界。

### 26.2 推荐分层

```text
TypeScript  前端与未来桌面交互
    ↓ HTTP / WebSocket / OpenAPI
Python      业务内核、AI 编排、权限、证据、判定
    ↓ 进程 / OCI 容器 / gRPC
执行器       k6、pytest、Playwright、Rust 采集器、未来 Go 网关
```

关键约束：

- 执行器通过契约接入，不通过共享 Python 内存接入。
- 执行器独立启动、独立升级、独立失败。
- 驱动崩溃不能拖垮 TestOS 内核。
- 核心接口保持稳定，内部实现可以替换。

### 26.3 Web 与桌面端路线

| 形态 | 优势 | 代价 | 决策 |
|---|---|---|---|
| Web | 免安装、协作、权限集中、发布快 | 依赖浏览器和服务端 | 首发 |
| 桌面客户端 | 本地文件、USB、局域网设备、离线执行 | 安装升级和多平台兼容复杂 | 硬件阶段引入 |
| 原生 GUI | 系统集成和局部性能好 | 开发成本高、生态迭代慢 | 暂不采用 |

TestOS 早期是多人协作测试平台，天然适合 Web。未来做硬件测试，再增加 Tauri 桌面端。Tauri 使用 Rust 核心和系统 WebView，前端仍可使用 TypeScript，不必重写全部界面。

### 26.4 React + Vite 与 Next.js 的边界

TypeScript 从第一天使用。Next.js 不是控制台的必选项。

| 产品形态 | 推荐 | 原因 |
|---|---|---|
| 登录后的 TestOS 控制台 | React + TypeScript + Vite | 大量图表、表格、实时日志；后端已是 FastAPI；不需要 SEO |
| 官网、公开落地页、文档 | Next.js + TypeScript | 需要 SEO、服务端渲染和内容型页面 |
| 硬件桌面客户端 | Tauri + React + TypeScript | 复用交互层，增加本地系统能力 |

约束：

- Next.js 只做前端和必要 BFF。
- 不把 FastAPI 的核心业务逻辑搬进 Next.js Route Handlers。
- 不形成两套后端、两套权限和两套数据模型。
- 控制台、官网和桌面端共享设计系统，不共享服务端业务代码。

---

## 27. 开源与商业参考项目

本章是学习清单，不是依赖清单。只有进入推荐技术栈或实施计划的项目才需要安装和维护。

### 27.1 开源项目

| 项目 | 类型 | 重点学习内容 | 与 TestOS 的关系 |
|---|---|---|---|
| Testkube | Kubernetes 原生测试平台 | Control Plane + Agent、工作流、多集群、结果和制品 | 最接近 TestOS 的编排形态 |
| Grafana k6 | 性能测试引擎 | Scenario、Threshold、指标、分布式执行 | 首个性能执行底座 |
| Temporal | 持久工作流 | 长任务、重试、审批、事件历史和恢复 | 架构参考，后续替换评估 |
| OpenHTF | 硬件测试框架 | Test、Phase、Measurement、Attachment、Plug、Station | 硬件执行模型参考 |
| LAVA | 硬件实验调度平台 | Worker、设备池、远程实验室、共享和排队 | 实验室调度参考 |
| OpenHands | 软件工程 Agent | 沙箱、事件流、工具调用和人工监督 | Agent 运行模型参考 |
| Qodo | AI 审查与测试生成 | PR 工作流、Review Standards、测试生成和降噪 | 代码审查扩展参考 |
| promptfoo | Prompt/Agent 测试 | YAML 用例、模型横评、回归和红队 | AI 测试驱动候选 |
| Inspect AI | AI 系统评测 | Dataset + Solver + Scorer、沙箱、轨迹和日志 | Agent 有效性评测候选 |
| Playwright | 浏览器自动化 | Trace、报告、并行、定位器和 E2E 实践 | 浏览器驱动底座 |

### 27.2 Testkube：最接近的整体架构参考

Testkube 的核心结构：

```text
Control Plane
  ├── 测试工作流
  ├── 触发器
  ├── 执行记录
  ├── 日志与制品
  ├── 报表
  └── 多集群治理

Agents
  ├── 执行测试
  ├── 监听事件
  └── 同步结果
```

值得借鉴：

1. 不强迫用户更换已有测试工具。
2. 测试执行与 CI 解耦，CI 只是触发方式之一。
3. 测试工作流版本化，不只管理单个脚本。
4. 控制面与执行面分离。
5. 开源执行引擎与商业控制面分层。

不应照搬：

- 不为参考它而先上 Kubernetes。
- 不复制全部 CRD。
- 不做首版多集群。
- 不把 TestOS 退化为“已有脚本编排器”。TestOS 还要管理 AI 生成的测试意图、有效性和风险。

注意：Testkube 开源 Agent 与商业控制面是不同范围，不能把商业控制面能力视为全部开源。

### 27.3 性能测试参考

#### Grafana k6

重点阅读：

- `scenarios` 负载模型；
- `thresholds` 门禁；
- `checks` 与性能指标的区别；
- 分布式执行；
- 压测结果与系统监控关联。

学习目标：理解 TestOS 怎样统一描述一次性能实验，而不是重新发明压测引擎。

#### Grafana Cloud k6

重点学习：

- 开源引擎如何扩展为托管服务；
- 项目与团队；
- 云执行节点和多区域负载；
- 定时测试；
- 结果趋势；
- 私有网络执行器；
- 与 Grafana 监控关联。

#### Azure Load Testing

重点学习：

- 快速创建 URL 压测；
- JMeter/Locust 脚本上传；
- 测试计划与数据文件管理；
- 失败条件；
- 多次运行对比；
- 引擎健康度；
- CI/CD 集成。

### 27.4 商业测试平台参考

| 产品 | 重点研究 |
|---|---|
| Tricentis NeoLoad | 企业性能测试、SLO 门禁、APM 关联、AI 分析、MCP 操作 |
| OpenText LoadRunner | 全球资源池、共享资产、协议覆盖、网络虚拟化、团队协作 |
| Azure Load Testing | 云原生压测体验、运行对比、自动扩展、失败条件 |
| TestRail | 用例、测试集、运行、里程碑、需求追踪和角色权限 |
| PractiTest | 多维标签、跨项目报告、发布就绪度、测试去重和 MCP |
| mabl | AI 测试编写、测试目标、Agent 护栏和失败解释 |
| Qodo | AI 代码审查、组织规范、测试生成和 PR 内工作流 |

商业页面中的效率、准确率和客户收益数字属于厂商口径，可作为竞争参考，不能直接作为独立评测结论。

### 27.5 mabl：AI 测试产品设计参考

最值得借鉴的是 Test Objectives 与 Agent Guardrails：

- 测试目标防止 AI 修改后偏离原意。
- Agent 操作分为 Allow、Ask first、Block。
- 删除、修改目标等敏感操作需要审批。
- Agent 不能批准自己的请求。
- 每次审批只覆盖当前请求。

这与 TestOS 的“AI 提案、系统裁决、人类处理高风险例外”一致。

### 27.6 Qodo：代码审查工作流参考

重点学习：

- AI 审查嵌入 PR，而不是独立聊天框。
- 从代码、PR 历史和组织规范形成 Review Standards。
- 测试生成与代码审查共享上下文。
- 对发现进行排序、去重和降噪。
- 将修复建议直接嵌入开发者工作流。

### 27.7 硬件参考：OpenHTF 与 LAVA

OpenHTF 的抽象：

```text
Test
 ├── Phase
 ├── Measurement
 ├── Attachment
 ├── Plug
 └── Station
```

对应 TestOS：

| OpenHTF | TestOS |
|---|---|
| Plug | 硬件驱动与设备能力 |
| Measurement | Observation + Oracle |
| Attachment | Evidence |
| Station | 测试工位与执行节点 |
| Test Run | Run |

LAVA 重点学习：

- 中央调度器与 Worker；
- 设备所有权和共享；
- 远程实验室；
- 私有测试任务；
- 并行与排队；
- 多设备任务；
- 结果历史与趋势。

结论：OpenHTF 学单设备执行模型，LAVA 学多设备调度模型。

### 27.8 Agent 与 AI 评测参考

| 项目 | 学习重点 |
|---|---|
| OpenHands | Agent 如何运行命令、操作文件、记录事件和接受监督 |
| promptfoo | 如何把 Prompt/Agent 测试变成 CI 资产 |
| Inspect AI | 如何评测 Agent 完整轨迹，而不只看最终答案 |
| Qodo | 如何把 AI 审查嵌入真实研发工作流 |

OpenHands 本地开源形态主要面向单用户，不能直接作为多租户 TestOS 的安全底座。应学习其运行模型，自行实现身份、隔离和审计。

### 27.9 推荐研究顺序

| 优先级 | 项目 | 目的 |
|---|---|---|
| 1 | Testkube | 学控制面、Agent、工作流和证据模型 |
| 2 | k6 + Grafana Cloud k6 | 学性能引擎抽象与商业化 |
| 3 | mabl | 学 AI 测试目标、护栏和人工审批 |
| 4 | TestRail / PractiTest | 学测试管理、权限、报表和需求追踪 |
| 5 | Temporal | 学长任务恢复和人工审批 |
| 6 | OpenHTF / LAVA | 学硬件执行与实验室调度 |
| 7 | Qodo / promptfoo / Inspect AI | 学 AI 审查、红队和 Agent 评测 |

### 27.10 参考项目的使用边界

- 学习架构不等于安装依赖。
- 商业产品功能不等于首版需求。
- 开源项目许可证需在真实引入前逐项核对。
- 不把多个参考系统的领域模型简单合并。
- 每个外部组件必须通过驱动或适配器隔离。
- 只有能证明当前阶段价值的项目才进入关键路径。

### 27.11 官方资料入口

开源项目：

- Testkube：<https://docs.testkube.io>
- Grafana k6：<https://docs.k6.io>
- Grafana Cloud k6：<https://grafana.com/docs/grafana-cloud/observe-and-act/testing/k6/>
- Temporal：<https://docs.temporal.io/durable-execution>
- OpenHTF：<https://github.com/google/openhtf>
- LAVA：<https://docs.lavasoftware.org/lava/index.html>
- OpenHands：<https://github.com/OpenHands>
- Qodo：<https://qodo-merge-docs.qodo.ai/>
- promptfoo：<https://github.com/promptfoo/promptfoo>
- Inspect AI：<https://github.com/UKGovernmentBEIS/inspect_ai>
- Playwright：<https://github.com/microsoft/playwright>

商业产品：

- Tricentis NeoLoad：<https://www.tricentis.com/loadtesting/>
- OpenText LoadRunner Enterprise：<https://www.microfocus.com/en-us/products/loadrunner-enterprise/overview>
- Azure Load Testing：<https://learn.microsoft.com/en-us/azure/load-testing/>
- TestRail：<https://gurock.com/>
- PractiTest：<https://www.practitest.com/product>
- mabl Agent Guardrails：<https://help.mabl.com/hc/en-us/articles/55949917702548-2026-11-24-Keep-agents-on-track-with-test-objectives-and-guardrails>

---

## 28. 总结

TestOS 的长期目标不是替代所有测试工具，而是成为这些工具的统一运行环境和管理秩序。

技术上采用：

- Python 控制内核；
- 成熟工具负责专业执行；
- OCI 驱动负责隔离；
- AI Agent 负责测试劳动；
- TypeScript 负责交互；
- 证据、权限和策略由确定性系统掌控。

产品上先交付 Web 性能测试，再逐步扩展单元、模块、API、E2E、代码审查和硬件测试。

系统从 Web 性能测试开始，但架构从第一天按操作系统设计：

- 内核管理运行。
- 驱动连接世界。
- Agent 执行劳动。
- 权限约束行为。
- 证据支撑结论。
- 策略控制风险。
- 安全联锁保护物理世界。
- 无效的结果不产生结论，也不放行。

最终形态是：

> AI 接管测试劳动，TestOS 接管测试秩序，人类保留最终裁决权。

---

## 29. TestOS 自身的质量验证

TestOS 对外给出的每一个结论都依赖它自己的内核、权限和判定代码。如果这些代码有缺陷，那么所有基于它们的结论都不可信。因此 TestOS 自身的验证要求不低于它对被测系统的要求。

| 范围 | 验证方式 |
|---|---|
| 判定引擎 | 实现为纯函数：输入观测数据、Oracle 和策略，输出四个结论字段。用表驱动测试覆盖第 5.9 节的全部情形和边界组合 |
| 有效性检查与统计 | 用已知答案的合成数据验证。例如注入方差已知的样本，确认返回 `INCONCLUSIVE` |
| 权限 | 自动生成跨租户、跨项目和越权访问的用例，每一条都必须被服务端拒绝 |
| 目标授权与出口限制 | 用第 11.9 节的 A1 至 A3 验证 |
| 工作流恢复 | 故障注入：在外部步骤成功之后、检查点写入之前终止进程 |
| 性能 | 把 TestOS 控制面自身作为被测目标，用 TestOS 压测 TestOS |
| 检测能力校准 | 在埋入已知缺陷的参考应用上运行，确认已知缺陷能够被检出 |

约束：

1. TestOS 自己的验收同样遵守“没有实际执行过的条目不得标记为通过”。
2. 第 11.9 节的验收用例应当尽量自动化，并纳入持续集成。
3. 第 18.6 节的非功能指标，在每次发布前实测一次，并记录实测值。

## 30. 待决问题

以下问题在本文档中没有定论，需要原型数据或业务决策才能回答。在得到答案之前，相关部分按文中给出的保守默认值执行。

| 编号 | 问题 | 回答它需要什么 |
|---|---|---|
| Q1 | 目标归属验证优先支持哪几种方式 | 首批真实项目能够提供哪种验证条件 |
| Q2 | 统计方法和各项阈值的取值 | 参考应用上的实测数据 |
| Q3 | 选用的指标输出通道能否提供可合并的直方图或原始样本 | 原型验证 |
| Q4 | 任务队列选用 DBOS Queue 还是 PostgreSQL Outbox | 原型的故障注入结果 |
| Q5 | 首版是否需要多租户，还是先以单租户方式部署 | 首批交付形态；数据模型已按多租户设计 |
| Q6 | 允许使用哪些模型提供商，数据存储在什么地域 | 业务和合规评估 |
| Q7 | 审计日志保留期的依据 | 适用的合规要求 |
| Q8 | 小团队中如何满足“审批人不能是创建人” | 首批团队的规模和角色分工 |
| Q9 | TestOS 自身采用什么许可证，哪些部分开源 | 商业决策 |
| Q10 | 配额和计量的口径 | 商业决策 |

## 31. 修订记录

### v0.11（2026-12-09）

- 增强目标授权与出口策略：主机规范化、路径穿越防护、DNS 结果复核、重定向范围与 HTTPS 降级检查。
- 新增进程内调度配额、主体并发限制、成本结算和默认拒绝的未配置租户策略；Worker 可显式注入配额器。
- 新增 Agent 预算预占/结算/释放状态机，以及默认关闭、支持幂等和审批消费门禁的工具执行骨架。
- 新增出口、配额、预算和工具运行时测试。当前环境缺少 pytest 与项目依赖，新增测试尚未执行；运行时验收仍为 `NOT_RUN`。

### v0.10（2026-12-09）

- 新增本地身份、成员、角色、租户状态、工作空间和项目模型及 Alembic `0004` 迁移。
- 新增本地登录、会话撤销、成员管理、租户管理、工作空间/项目和审批请求/裁决 API。
- 新增 PostgreSQL RLS 策略和事务级租户上下文；Worker 的跨租户查询改为逐租户建立隔离上下文。
- 新增审批持久化、行锁消费、审计全链校验和本地审计锚点；未开放 Agent 工具执行。
- 新增 Next.js + TypeScript Web 控制台和明确的演示模式，并接入 Compose 与 CI。
- 新增密码安全与身份契约测试、审计篡改集成测试。所有运行时验收仍为 `NOT_RUN`。

### v0.9（2026-12-09）

- 新增 AgentProfile、AgentActionRequest、HumanApproval 和 AgentActionDecision 契约，以及 Allow / Ask first / Block 纯函数策略。
- Agent 操作默认拒绝；审批绑定规范化请求哈希，必须由其他人类主体在有效期内作出，且只能消费一次。
- Oracle 修改、审批、权限提升、证据删除、生产执行、Secret 读取和豁免等能力禁止委派给 Agent。
- 补充能力分级、审批绑定、跨租户、自审批、非人类审批、权限不足和审批重放测试。
- 明确当前仅完成确定性控制层，尚未接入审批持久化/API、审计、模型和工具执行；运行时验收仍为 `NOT_RUN`。

### v0.8（2026-12-09）

- 新增 `object_grants` 表和 Alembic `0003_object_grants` 迁移；API 按租户与主体加载对象授权。
- 新增 Scenario 创建/列表/读取接口，列表逐对象过滤；对象授权支持授予、撤销和查询，并原子写入审计。
- `ACCESS_MANAGE` 仅 owner/admin 拥有且不可通过对象授权转授；对象授权匹配不再依赖缓存的 owner 字段。
- Scenario 与 Run 可原子创建；审计链新增数据库序列字段，以持久化顺序替代应用时钟排序。
- CI 新增 PostgreSQL 迁移、租户隔离、对象授权和审计链接入测试。运行时验收仍为 `NOT_RUN`。

### v0.7（2026-12-09）

- 跳过本地 uv/Docker 安装，新增 GitHub Actions：静态检查、真实 k6 集成、Docker Compose 迁移与端到端冒烟。
- 新增租户、主体、资源、对象授权和审计事件契约；授权执行点实现状态检查、租户隔离、RBAC 与对象授权默认拒绝。
- Run API 强制租户过滤，幂等键改为租户内唯一；Worker 按 Run 所属租户加载 Scenario。
- 新增租户级审计表和哈希链；Run 创建与 `run.submitted` 审计在同一数据库事务中写入，并使用 PostgreSQL advisory lock 串行化同租户审计追加。
- 明确原型边界：尚未实现 OIDC、成员/角色管理、对象授权持久化加载、RLS、OpenFGA、OPA 和审计独立锚定。运行时验收仍为 `NOT_RUN`。

### v0.6（2026-12-09）

- k6 原始指标点按显式 `measurement.start_after_seconds` 与 `measurement.steady_state_seconds` 窗口过滤，不再把最后一个爬坡阶段误当作稳态。
- 多阶段 Scenario 必须显式声明稳态窗口；窗口不得超出总运行时长，也不得跨入负载仍在变化的爬坡阶段。
- 修正 Compose 参考应用端口为 `9001`，并使 API 的 OTLP 端点指向 Collector。
- 同一幂等键提交不同 Scenario 时返回 `409`，避免静默复用错误 Run。
- 驱动清理失败会使 Run 变为 `ERROR / INVALID / NOT_ASSESSED / UNDECIDED`；证据存储拒绝 `..` 等不安全路径成分。
- 原始 k6 points 与生成的脚本纳入证据清单。压测机 CPU 改用系统级归一化采样，并按策略检查连续饱和时长。
- 授权限流取 `expected_rps` 与各阶段目标速率的最大值，避免未填写 `expected_rps` 时绕过速率上限；路径前缀按路径段边界匹配，`/work` 不再放行 `/work-evil`。运行时验收仍未执行。

### v0.5（2026-12-09）

- 开始实现仓库骨架和第一个性能闭环。
- `execution_status` 增加 `UNKNOWN`，用于外部副作用已发出但结果无法确认的场景。
- Worker 对非 `PENDING` 状态的 Run 拒绝重复执行；发现 `RUNNING` 状态时转为 `UNKNOWN`，避免崩溃恢复后重复发压。
- k6 驱动默认不跟随重定向，并在出口策略中显式阻止未授权的回环主机名。
- 新增实现说明：当前代码尚未在本机执行，原因是 Windows 会话无法运行 Python、uv、Docker 和 k6，WSL 被安全策略阻止。

### v0.4（2026-12-09）

- 新增独立文档 `docs/testos-repository-structure.md`，固化分层目录、模块职责、单向依赖规则、原型创建范围和扩展规则。
- 第 21 章改为长期形态摘要，并引用详细仓库结构文档。
- 明确原型采用 Python monorepo + `src` 布局；目录分离不等于微服务。

### v0.3（2026-12-09）

根据一次只读审核的结果修订，主要变化：

- **结论模型**：原 `Verdict` 拆分为执行状态、结果有效性、测试结论和发布决策四个字段（第 5.9 节）。
- **领域模型**：补充 Dataset、Experiment、TargetAuthorization 对象，以及 Run 与 Scenario、Artifact 与 Run 的关系和核心对象关键字段（第 4 章）。
- **Oracle 来源**：新增 Oracle 来源类型、人工审批和语义差异要求（第 7.6 节）。
- **Agent 边界**：新增能力分级，明确 Agent 不得自我批准，Review Agent 不计为人工审批；有效性评估改为检出率、误报率等指标（第 8 章）。
- **性能有效性**：新增目标授权与滥用防护、实验有效性、统计与回归判定规则、分布式聚合规则（第 11.4 至 11.7 节）。
- **首版范围**：收缩为单节点、单引擎、单协议；验收条件改为可证伪的用例表（第 11.1 节、第 11.9 节）。
- **架构修正**：驱动接口移除 `verify()`；硬件网关移出安全回路；明确首版任务队列；数据库迁移改为向前兼容；补充持久工作流的三条约束。
- **数据与安全**：明确脱敏时机、保留与删除规则、AI 数据边界、故障模式、可测量的非功能指标（第 10.5 节、第 10.6 节、第 16.4 节、第 17 章、第 18.6 节）。
- **新增章节**：第 29 章 TestOS 自身的质量验证，第 30 章待决问题。
- **决策记录**：新增 ADR-014 至 ADR-018。

### v0.2（2026-12-09）

- 新增第 25 章推荐技术栈、第 26 章语言与前端边界、第 27 章开源与商业参考项目。
- 新增 ADR-009 至 ADR-013。

### v0.1（2026-12-09）

- 初版总体系统设计。
