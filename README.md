# TestOS

[![CI](https://github.com/zephastra/testos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zephastra/testos/actions/workflows/ci.yml)

TestOS 是用于执行已授权测试、保存证据和持续验证业务规则的测试工作平台。它支持 Playwright 浏览器测试、k6 性能测试、固定回归与版本比较，并提供 CI 和 MCP 接入。

此外，已从旧版迁入可独立调用的本地 GUI 测试能力：Playwright 浏览器、Windows UIA、文件断言、逐步快照和带哈希的证据报告。入口为 `testos gui-run`，不接入远程 Run API、DBOS 调度或多租户权限；使用说明与迁移取舍见 [GUI 迁移说明](docs/gui-migration.md)。

## 当前状态

- 测试依据：版本化需求、验收点、用例、固定查询数据与运行快照；逐条检查结果回填，需求改版后需复核。见 [需求与用例追溯](docs/test-traceability.md)。

- 仓库骨架：Python monorepo + uv workspace + `src` 布局。
- 核心能力：契约、纯函数判定内核、驱动协议、证据、策略、存储、可观测性。
- 身份与权限：本地密码登录、可撤销会话、成员/角色、租户状态、工作空间/项目、对象授权、PostgreSQL RLS 迁移。
- Agent 控制层：独立主体绑定、Allow / Ask first / Block 能力策略、一次性人工审批持久化与 API、Token/成本/时间/调用预算、默认关闭的受控工具执行骨架；尚未接入真实模型和真实工具。
- 调度与出口：目标授权、DNS 预检、重定向限制、进程内租户/主体并发与资源配额；多 Worker 共享配额和节点级出口强制执行尚未实现。
- 审计：租户哈希链、全链校验、本地锚点；外部不可变锚定尚未配置。
- 应用：FastAPI API、DBOS Worker、Typer CLI、Next.js Web 控制台。
- 驱动中心提供添加向导、引擎配置与自检、启停、移除影响检查，以及独立执行节点管理。
- 已接入驱动：k6 性能测试与 Playwright 浏览器功能测试；[驱动管理与接入说明](docs/test-drivers.md)。
- 测试设施：可注入延迟和错误的参考应用、单元/集成/验收测试。
- 部署：Docker Compose。

已在本机验证 PostgreSQL、DBOS Worker、真实 k6 与浏览器界面的创建场景、执行及报告闭环。此验证不代表 A1–A14、生产部署或完整 CI 已通过。

## 持续集成

本地不需要安装 uv、Docker 或 k6。代码推送后，GitHub Actions 会执行：

- `ruff`、`mypy` 和单元/验收测试（新增的出口、配额、预算、工具测试尚未在当前环境执行）；
- PostgreSQL 迁移、对象授权持久化与审计链集成测试；
- 真实 k6 进程与参考应用的集成测试；
- Docker Compose 构建、数据库迁移、API 提交 Run、Worker 执行和状态查询。

工作流位于 `.github/workflows/ci.yml`。只有远程流水线实际成功的任务才能标记为通过。

## 认证与租户边界

原型支持三种 API 身份模式：

- `local`：本地账号密码登录，PBKDF2-SHA256 哈希、随机会话令牌（数据库只存哈希）、8 小时有效期，支持撤销。
- `trusted_headers`：API 默认模式，由可信反向代理注入 `X-TestOS-Tenant-ID`、`X-TestOS-Principal-ID`、`X-TestOS-Principal-Kind` 和 `X-TestOS-Roles`。该模式不是独立身份认证系统，禁止直接暴露给不可信客户端。
- `development`：Compose 显式启用，使用本地 owner 身份，仅用于本地开发。

OIDC 当前仅提供配置状态查询，尚未实现 discovery、回调与令牌验证。OpenFGA 和 OPA 未接入。

Scenario 可单独创建，也可在提交 Run 时与 Run、审计事件原子写入。审计事件按租户串行追加并形成哈希链，并使用数据库序列确定链顺序，避免并发场景下依赖应用时钟排序；当前尚未实现审计链的独立定期校验任务。

对象授权持久化在 `object_grants` 表，可信代理模式会按租户和主体加载。`owner`、`admin` 可以管理对象授权；`ACCESS_MANAGE` 不能通过对象授权转授。可委派的权限仅包括 `SCENARIO_READ`、`RUN_SUBMIT`、`RUN_READ` 和 `REPORT_READ`。

主要接口：

- `GET /scenarios`、`GET /scenarios/{id}`：按租户和对象权限过滤。
- `POST /scenarios`：创建 Scenario 并原子写入审计。
- `GET /access/grants`：管理角色查询授权。
- `POST /access/grants`、`POST /access/grants/revoke`：授予或撤销对象权限并写入审计。
- `POST /auth/login`、`POST /auth/logout`、`GET /auth/me`：本地认证与会话。
- `/admin/members`、`/admin/tenants`、`/workspaces`、`/projects`：身份与资源组织。
- `/approvals`：审批查询、请求、裁决与过期处理。
- `POST /audit-events/verify`、`POST /audit-events/anchor`：全链校验与本地锚点；CLI 提供 `audit-verify` 与 `audit-anchor`，可由外部定时器调用。

## Web 控制台

前端位于 `apps/web`，使用 Next.js + TypeScript，包含总览、场景、运行报告、审批、身份权限、审计证据和工作空间页面。

```bash
cd apps/web
cp .env.example .env.local
npm install
npm run dev
```

已移除演示模式和示例数据。页面必须通过真实账号登录并连接 API；未创建数据时显示空状态，接口错误时显示错误，不使用假数据兜底。已保存的场景可通过“运行测试”提交到 Worker；报告指标来自实际 k6 证据。首次本地启动见 [真实本地运行说明](docs/local-runtime.md)。

## 执行安全控制

- `packages/policy/egress.py`：目标范围、地址类别、路径穿越、DNS 答案和重定向检查。
- `packages/policy/quota.py`：租户/主体准入、并发、时长、VU 和成本配额；进程内实现，部署多 Worker 前需共享存储。
- `packages/policy/budget.py`：Agent Token、成本、墙钟时间和工具调用预算，支持预占、结算与释放。
- `packages/policy/tools.py`：默认关闭的工具注册与执行骨架，包含参数校验、能力门禁、幂等和执行审计事件。

Worker 可通过 `RunService(scheduler=..., address_resolver=...)` 注入配额器和解析器。未注入配额器时保持开发模式行为；生产部署必须配置共享配额，并在执行节点出口强制目的地限制。DNS 预检不能替代出口防火墙或沙箱。

## 本地身份初始化

完成数据库迁移后，通过环境变量创建首个 owner（一次性命令，密码不要写入仓库）：

```bash
export TESTOS_BOOTSTRAP_EMAIL=owner@example.com
export TESTOS_BOOTSTRAP_NAME=Owner
export TESTOS_BOOTSTRAP_PASSWORD='use-a-long-random-password'
uv run testos bootstrap-owner
```

然后将 `TESTOS_AUTH_MODE=local`，通过 `/auth/login` 获取 Bearer 令牌。RLS 默认关闭；启用时必须将 `TESTOS_RLS_ENABLED=true`，并使用非超级用户、非 `BYPASSRLS` 的 PostgreSQL 角色。

## 快速开始

```bash
uv sync
cp .env.example .env
docker compose -f deploy/compose.yaml up --build -d
uv run testos run examples/scenarios/http_smoke_compose.yaml
uv run testos report <run-id>
```

Compose 会先运行数据库迁移，再启动 API、Worker 和 Web。Web 控制台暴露在 `http://127.0.0.1:3000`，参考应用暴露在 `http://127.0.0.1:9001`。默认使用共享证据卷。需要开发对象存储时，可以通过 `--profile object-storage` 启动 MinIO，并通过 `TESTOS_MINIO_IMAGE` 指定可拉取的镜像。

本地开发时需要分别启动参考应用、API 和 Worker，并确保 PostgreSQL 已执行迁移：

```bash
uv run alembic upgrade head
uv run testos-reference-target
uv run testos-api
uv run testos-worker
```

## 目录

- `apps/`：API、Worker、CLI 入口。
- `packages/`：契约、内核、驱动 SDK、证据、策略、存储、可观测性。
- `drivers/`：独立测试驱动包，目前包括 k6 与 Playwright。
- `testing/`：参考被测系统。
- `tests/`：跨包单元、集成、验收和故障注入测试。
- `deploy/`：Docker Compose 和遥测配置。
- `docs/`：总体设计、仓库结构和 ADR。

详细模块边界见 `docs/testos-repository-structure.md`。

## 核心约束

- 内核是纯函数包，不访问数据库、网络或模型。
- 驱动只提交观测和证据，不决定 PASS/FAIL。
- 无效和不确定的结果不给出测试结论，门禁不放行。
- 所有跨模块数据经过 `contracts`。

## AI 测试与个人中心

个人中心 `/account` 支持真实资料、密码与会话管理。`/ai-settings` 配置兼容 OpenAI 的模型及授权目标，`/ai-tests` 提交需求、审查计划、执行与下载固定回放配置。详见 [AI 测试首版](docs/ai-testing.md) 和 [AI 测试演进方案](docs/ai-testing-roadmap.md)，包含凭据配置、预算、数据隔离、清理失败处理和已知范围。

OS 风格系统主页、专注模式与失败态工作区说明见 [系统工作空间](docs/os-workspace.md)。

固定回归、版本对比、CI／MCP 接入与中英文切换见 [使用说明](docs/regressions-and-integrations.md)。

## 服务器部署

生产部署使用 [独立 Compose 配置](deploy/compose.production.yaml)。将环境模板复制到服务器的私有配置文件，配置 URL 安全的随机数据库密码、Fernet 密钥和 HTTPS 来源；通过反向代理访问绑定在本机的 Web 端口。Web 使用同源 `/api`，数据库和内部 API 端口不映射到宿主机。首次启动后通过 `testos bootstrap-owner` 创建独立管理员。

## License

[MIT](LICENSE).
