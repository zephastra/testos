# TestOS 仓库结构与模块划分

> 历史仓库草图。当前分层以[统一架构](architecture.md)为准，交付顺序只查[总路线图](../ROADMAP.md)。

- 文档版本：v0.6
- 创建日期：2026-12-09
- 文档状态：Draft
- 对应总体设计：[testos-system-design.md](testos-system-design.md)
- 适用范围：仓库骨架、原型实现、后续驱动与前端扩展

---

## 1. 设计原则

TestOS 的仓库按“应用、内核能力、驱动、测试设施”分层。分层的目的不是提前微服务化，而是让不同变化速度的代码保持独立。

1. **目录分离不等于部署分离。** 原型可以只有一个容器，但代码边界从第一天保留。
2. **内核保持纯净。** 生命周期、有效性、判定和统计不依赖数据库、网络、模型或具体驱动。
3. **驱动可替换。** 新驱动通过协议接入，不修改内核。
4. **依赖方向单向。** 应用依赖能力包，能力包依赖契约，驱动依赖驱动协议。
5. **测试设施是一等公民。** 参考应用、故障注入和验收用例与产品代码一起进入仓库。
6. **按证据扩展。** 没有真实需求之前，不创建空目录和空包。

---

## 2. 总体目录

```text
testos/
├── apps/
│   ├── api/                      # FastAPI：场景、Run、报告 API
│   ├── worker/                   # DBOS Worker、调度、驱动执行
│   ├── cli/                      # Typer：本地触发与查询
│   └── web/                      # Next.js：控制台、报告、审批、审计
│
├── packages/
│   ├── contracts/                # Pydantic 模型、枚举、Schema
│   ├── kernel/                   # 生命周期、有效性、判定、统计
│   ├── driver_sdk/               # TargetAdapter 协议、注册表、上下文
│   ├── evidence/                 # 对象存储、哈希、脱敏、保留策略
│   ├── policy/                   # 权限、出口、配额、预算、受控工具运行时
│   ├── storage/                  # SQLAlchemy 模型、Repository
│   └── observability/            # OpenTelemetry 初始化与埋点
│
├── drivers/
│   └── k6/                       # 首个性能驱动
│
├── testing/
│   └── reference_target/         # 可注入已知缺陷的 Web 应用
│
├── tests/
│   ├── unit/                     # 跨包单元测试
│   ├── integration/              # DBOS + PostgreSQL + k6
│   ├── acceptance/               # 总体设计 A1–A14 验收用例
│   └── fault_injection/          # 崩溃、CPU 饱和、网络失联
│
├── examples/
│   └── scenarios/                # 可复现的 YAML 场景
│
├── deploy/
│   ├── compose.yaml
│   ├── otel-collector.yaml
│   └── grafana/                  # 可视化面板，可后置
│
├── migrations/                   # Alembic 迁移脚本
├── docs/
│   ├── testos-system-design.md
│   ├── testos-repository-structure.md
│   └── adr/                      # 后续 ADR 独立文件
│
├── .github/workflows/ci.yml     # 远程静态检查、k6 集成、Compose 冒烟
├── pyproject.toml                # uv workspace、ruff、mypy、pytest
├── uv.lock
├── .python-version
├── .env.example
├── Makefile
├── .gitignore
└── README.md
```

命名约定：

- Python 包目录使用下划线，例如 `driver_sdk`。
- 文档和概念名使用连字符，例如 `driver-sdk`、`reference-target`。
- Python 应用入口统一放在 `apps/<name>/src/testos_<name>/`；Web 使用 `apps/web/src/app/` App Router。
- 能力包统一放在 `packages/<name>/src/testos_<name>/`。

---

## 3. Python 包内部布局

以 `kernel` 为例：

```text
packages/kernel/
├── pyproject.toml
├── src/testos_kernel/
│   ├── __init__.py
│   ├── lifecycle.py
│   ├── validity.py
│   ├── verdict.py
│   └── experiment.py
└── tests/
```

其他能力包遵循相同布局。包内测试覆盖该包内部实现；跨包行为放在仓库根目录的 `tests/` 中。

---

## 4. 模块职责

| 模块 | 职责 | 明确不做 |
|---|---|---|
| `contracts` | Scenario、Run、Observation、Verdict、Policy 等数据契约和枚举 | 不访问数据库，不执行测试 |
| `kernel` | 生命周期规则、有效性检查、确定性判定、重复实验统计 | 不访问数据库，不启动进程，不调用模型 |
| `driver_sdk` | `TargetAdapter` 协议、能力声明、驱动注册、执行上下文 | 不实现具体协议，不做最终判定 |
| `evidence` | 制品读写、哈希、脱敏、保留与删除策略 | 不决定测试结论 |
| `policy` | 身份/对象权限、Agent 能力与审批、目标授权、出口、配额、预算和默认关闭的工具运行时 | 不实现认证、成员管理、模型调用；不注册真实外部工具 |
| `storage` | SQLAlchemy 模型、Repository、对象授权持久化、审计链与事务边界 | 不把数据库模型泄漏到内核 |
| `observability` | OpenTelemetry 初始化、指标、追踪、日志关联 | 不替代测试证据和审计 |
| `drivers/k6` | 编译 k6 场景、启动执行、采集原始指标和日志 | 不决定 PASS/FAIL |
| `testing/reference_target` | 提供正常行为和可注入的已知缺陷 | 不作为生产服务 |

### 4.1 `contracts` 的内容

`contracts` 是跨模块通信的唯一数据语言，至少包含：

- `Scenario`、`TestIntent`、`Oracle`；
- `Run`、`Step`、`Observation`；
- `ExecutionStatus`、`Validity`、`Outcome`、`ReleaseDecision`；
- `Artifact`、`Evidence`、`Report`；
- `TargetAuthorization`、`Policy`、`Quota`；
- `Tenant`、`Principal`、`ResourceRef`、`ObjectGrant`、`AccessContext`、`AuditEvent`；
- `UserIdentity`、`TenantMembership`、`Workspace`、`Project`、`LoginRequest`、`LoginResponse`。

所有跨进程、跨包传输的数据必须先转换为 `contracts` 中的类型，不允许直接传递 SQLAlchemy 对象或驱动私有对象。

### 4.2 `kernel` 的纯净性

`kernel` 中的核心函数必须满足：

```text
输入：Observation + Oracle + Policy + Baseline
输出：Validity + Outcome + ReleaseDecision + 原因 + 证据引用
```

它不读取环境变量、不连接数据库、不调用 HTTP、不启动子进程。需要 I/O 的代码放在 `apps`、`storage`、`evidence` 或 `drivers` 中。

这样判定引擎可以用表驱动测试穷举关键组合，也方便未来替换实现。

---

## 5. 依赖规则

```mermaid
flowchart TD
    API[apps/api] --> CONTRACTS[contracts]
    WORKER[apps/worker] --> CONTRACTS
    CLI[apps/cli] --> CONTRACTS

    WORKER --> KERNEL[kernel]
    WORKER --> SDK[driver_sdk]
    WORKER --> EVIDENCE[evidence]
    WORKER --> POLICY[policy]
    WORKER --> STORAGE[storage]
    WORKER --> OBS[observability]

    KERNEL --> CONTRACTS
    SDK --> CONTRACTS
    EVIDENCE --> CONTRACTS
    POLICY --> CONTRACTS
    STORAGE --> CONTRACTS
    OBS --> CONTRACTS

    K6[drivers/k6] --> SDK
    K6 --> CONTRACTS
```

硬规则：

1. `contracts` 不依赖任何内部包。
2. `kernel` 只依赖 `contracts`。
3. `drivers/*` 只依赖 `driver_sdk` 和 `contracts`，不依赖 `kernel`、`storage` 或 `apps`。
4. `apps/*` 负责组装，可以依赖多个能力包。
5. 不允许循环依赖。
6. 不允许驱动把私有结果类型直接写入数据库或 API 响应。

---

## 6. 应用入口职责

### 6.1 `apps/api`

- 提供 REST API；
- 请求与响应 Schema 校验；
- 认证和对象级权限；
- 创建 Scenario、Run、Experiment；
- 查询状态、报告和证据；
- 不直接运行 k6，不实现判定逻辑。

### 6.2 `apps/worker`

- 启动 DBOS Worker；
- 消费工作流和调度任务；
- 调用驱动执行刺激；
- 采集 Observation 和 Artifact；
- 调用 `kernel` 完成有效性和判定；
- 处理取消、超时、崩溃恢复和对账。

### 6.3 `apps/cli`

提供运行、状态、报告、故障注入和首个 owner 初始化命令。

### 6.4 `apps/web`

Next.js + TypeScript App Router。`src/app/` 按业务页面组织，`src/components/` 保存布局与通用交互，`src/lib/` 保存 API 客户端、类型和演示数据。前端只消费 API，不实现授权判定；演示模式通过显式环境变量启用，并在界面标识。

- 提交场景；
- 启动和查询 Run；
- 获取报告；
- 复现实验；
- 不实现独立业务逻辑，只调用 API 或共享应用服务。

---

## 7. 驱动目录

首个驱动：

```text
drivers/k6/
├── pyproject.toml
├── src/testos_k6/
│   ├── __init__.py
│   ├── driver.py
│   ├── compiler.py
│   ├── runner.py
│   └── parser.py
└── tests/
```

职责拆分：

- `compiler.py`：把通用 Scenario 编译为 k6 脚本和参数；
- `runner.py`：启动、监控、取消 k6 进程；
- `parser.py`：把 k6 输出转换为 `Observation` 和 `Artifact`；
- `driver.py`：实现 `TargetAdapter` 协议。

后续新增驱动时，只增加 `drivers/<name>/`，不修改 `kernel`。如果必须修改 `driver_sdk`，说明抽象缺失，需要先补 ADR。

---

## 8. 测试设施

### 8.1 `testing/reference_target`

一个 FastAPI 参考应用，至少提供：

- 正常请求路径；
- 可配置延迟；
- 可配置错误率；
- 空响应和慢响应；
- 故障注入开关；
- 健康检查。

它用于校准检测能力，不用于演示假数据。

### 8.2 `tests/`

| 目录 | 覆盖范围 |
|---|---|
| `unit/` | 跨包契约、状态迁移、权限规则 |
| `integration/` | 真实 PostgreSQL、DBOS、k6 进程 |
| `acceptance/` | 总体设计第 11.9 节 A1–A14 |
| `fault_injection/` | 进程崩溃、CPU 饱和、网络失联、存储故障 |

约束：

- 验收用例必须实际运行后才能标记通过。
- 故障注入脚本必须可重复执行，并清理现场。
- 不用 Mock 替代关键路径上的真实 PostgreSQL 和 k6。

---

## 9. 部署与配置

原型 `compose.yaml` 包含：

- `postgres`：元数据和工作流状态；
- `minio`：证据和制品；
- `api`：控制面；
- `worker`：DBOS Worker 和 k6 执行；
- `reference-target`：被测参考应用；
- `otel-collector`：可选的遥测采集。

k6 在原型阶段由 `worker` 容器执行。进入多节点阶段后，再拆出独立的 load generator 节点。

配置约定：

- `.env.example` 只包含变量名和示例值，不包含真实凭据；
- 数据库迁移统一放在 `migrations/`；
- `pyproject.toml` 使用 uv workspace 管理内部包；
- `Makefile` 提供 `dev`、`test`、`lint`、`typecheck`、`migrate` 等入口。
- `.github/workflows/ci.yml` 提供不依赖开发本机的远程验证：quality、真实 k6 集成和 Docker Compose 冒烟。
- API 默认使用 `development` 身份；`trusted_headers` 必须位于可信代理之后。
- 审计事件按租户追加并形成哈希链；Run 创建与提交审计在同一事务中完成。

---

## 10. 原型创建范围

### 10.1 立即创建

- `apps/api`、`apps/worker`、`apps/cli`；
- `packages/contracts`、`kernel`、`driver_sdk`、`storage`；
- `packages/evidence`、`policy`、`observability` 的最小实现；
- `drivers/k6`；
- `testing/reference_target`；
- `tests/unit`、`tests/integration`、`tests/acceptance`；
- `examples/scenarios`；
- `deploy/compose.yaml`；
- Python 工程配置。

### 10.2 暂缓创建

- `apps/web`：前端控制台；
- `agents/`：AI Agent；
- 多节点和 Kubernetes 配置；
- Grafana 面板；
- `docs/adr/` 下的独立 ADR 文件；
- `LICENSE`：等许可证决策之后创建；
- 其他驱动和协议。

暂缓目录不创建空包，避免形成“看起来已完成”的假结构。

---

## 11. 第一个可运行闭环

```text
CLI / API
  -> 读取 Scenario YAML
  -> 创建 DBOS Workflow
  -> Worker 调用 K6Driver
  -> k6 请求 reference_target
  -> 采集 Observation 和 Artifact
  -> kernel 做有效性检查与判定
  -> 写入 Run 四字段结论
  -> 输出报告与复现命令
```

最低验收：

1. 正常场景产生 `VALID` 结论；
2. 注入已知延迟后产生 `FAIL`；
3. 压测机饱和时产生 `INVALID`；
4. 空负载不产生 `PASS`；
5. 崩溃恢复不重复产生外部副作用，或进入 `Unknown` 并完成对账；
6. 每个 Run 都有配置哈希、证据引用和复现命令。

---

## 12. 扩展规则

| 扩展 | 新增内容 | 不应修改 |
|---|---|---|
| 新驱动 | `drivers/<name>/` | `kernel` |
| 新协议 | 驱动内新增协议适配 | API 和核心判定 |
| 新测试类型 | `contracts` 新类型、驱动、Oracle | 生命周期内核，除非状态机确实变化 |
| Web 前端 | `apps/web/` | FastAPI 业务逻辑 |
| AI Agent | `agents/<name>/`，通过 Tool Gateway 调用 API | 权限和判定内核 |
| 硬件测试 | `drivers/ros2/`、`drivers/hardware/` | 独立安全回路 |
| 新存储 | 实现 `storage` 或 `evidence` 的端口 | `kernel` 和 `contracts` |

每次扩展先回答三个问题：

1. 新增的是驱动、能力包，还是应用？
2. 依赖方向是否仍然单向？
3. 是否可以用验收用例证明扩展没有破坏原有结论？

---

## 13. 明确禁止

- 在 `kernel` 中导入 FastAPI、SQLAlchemy、httpx 或模型 SDK。
- 在驱动中直接写数据库。
- 在 API 响应中返回 ORM 对象。
- 用 `apps/worker` 承载业务判定规则。
- 为“未来可能用到”创建空目录和空包。
- 用目录结构替代实际验收。

---

## 14. 结构验收清单

- [ ] 所有内部包使用 `src` 布局。
- [ ] `contracts` 没有内部依赖。
- [ ] `kernel` 只依赖 `contracts`，核心函数无 I/O。
- [ ] 驱动只依赖 `driver_sdk` 和 `contracts`。
- [ ] 应用层负责组装，不把业务规则散落在入口。
- [ ] 跨模块数据全部经过 `contracts`。
- [ ] 参考应用和故障注入设施进入仓库。
- [ ] 验收用例与总体设计第 11.9 节一一对应。
- [ ] 没有空包、空目录和未实现的占位模块。
- [ ] 暂缓项没有进入原型关键路径。

---

## 15. 修订记录

### v0.5（2026-12-09）

- 将 `apps/web` 从长期形态更新为已落地的 Next.js 控制台。
- 补充身份、成员、工作空间、项目契约及 `apps/cli` 的 owner 初始化职责。
- 补充 Web 目录边界：前端不实现授权判定，演示模式必须显式标识。
- 运行时结构验收仍未执行，清单不因代码存在而自动勾选。
