# TestOS 开发与运维参考

[项目介绍](../README.zh-CN.md) · [本地使用](local-checks.md)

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

已移除演示模式和示例数据。公开首页无需账号，工作台必须通过真实账号登录并连接 API；未创建数据时显示空状态，接口错误时显示错误，不使用假数据兜底。已保存的场景可通过“运行测试”提交到 Worker；报告指标来自实际 k6 证据。首次本地启动见 [真实本地运行说明](local-runtime.md)。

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

Compose 会先运行数据库迁移，再启动 API、Worker 和 Web。Web 控制台入口为 `http://127.0.0.1:3000/console`，参考应用暴露在 `http://127.0.0.1:9001`。默认使用共享证据卷。需要开发对象存储时，可以通过 `--profile object-storage` 启动 MinIO，并通过 `TESTOS_MINIO_IMAGE` 指定可拉取的镜像。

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

个人中心 `/account` 支持真实资料、密码与会话管理。`/ai-settings` 配置兼容 OpenAI 的模型及授权目标，`/ai-tests` 提交需求、审查计划、执行与下载固定回放配置。详见 [AI 测试首版](ai-testing.md) 和 [AI 测试演进方案](ai-testing-roadmap.md)，包含凭据配置、预算、数据隔离、清理失败处理和已知范围。

OS 风格系统主页、专注模式与失败态工作区说明见 [系统工作空间](os-workspace.md)。

固定回归、版本对比、CI／MCP 接入与中英文切换见 [使用说明](regressions-and-integrations.md)。

## 服务器部署

生产部署使用 [独立 Compose 配置](../deploy/compose.production.yaml)。将环境模板复制到服务器的私有配置文件，配置 URL 安全的随机数据库密码、Fernet 密钥和 HTTPS 来源；通过反向代理访问绑定在本机的 Web 端口。Web 使用同源 `/api`，数据库和内部 API 端口不映射到宿主机。首次启动后通过 `testos bootstrap-owner` 创建独立管理员。

<a id="zephastra-ingress"></a>

### Zephastra 现有生产主机

主机目录为 `~/deploy/testos`。使用 [生产配置](../deploy/compose.production.yaml) 和 [主机覆盖配置](../deploy/compose.zephastra.yaml)（在主机上名为 `compose.host.yaml`）。保留私有 `.env`、镜像版本和网络，项目名固定为 `zephastra_testos`。应用更新使用主机上的 `release.sh`，不要用旧版本生成的配置覆盖这两个文件。

- `zephastra_testos_default` 仅供 Web、API、worker、数据库和迁移任务使用。旧版 Web 内置的 `api` 别名只留在此网络。新构建使用 `http://zephastra-testos-api:8000`。
- `zephastra_testos_ingress` 是独立持久的外部网络。首次部署前由运维创建。官网 Compose 仅将公共 Nginx 加入这个网络，保留其原有官网网络和别名。TestOS 仅将 Web 加入此网络。不能把 TestOS 服务连接到 `zephastra_default`。
- 数据和证据绑定原有外部卷 `testos_postgres-data`、`testos_evidence-data`。更新应用前先核对卷存在、数据库可读、无在执行的任务。不要使用 `down -v`，禁止两个数据库实例同时挂载同一数据卷运行。

主机的 `start-existing.sh` 使用[启动脚本](../deploy/zephastra-start.sh)，仅启动已有容器。主机的 `enable-ingress.sh` 使用[入口脚本](../deploy/zephastra-ingress.sh)与[代理模板](../deploy/testos.nginx.conf)。入口脚本先从公共代理检查 TestOS，再用实际网络 DNS 地址生成配置，检查并按需重载。网络重建后重新运行该脚本。只更新官网应用时保留公共代理运行，避免停止整套 Compose。

在主机部署目录中核对 DNS 和各站内容。官网的 `web` 只能指向官网容器，TestOS 的上游只能指向其 Web。分别核对页面标题与资源内容，防止串站时 HTTP 仍然返回 200。

```sh
podman exec zephastra_nginx nginx -t
podman exec zephastra_nginx nslookup web
podman exec zephastra_nginx nslookup zephastra-testos-web
curl -fsS https://zephastra.com/ | grep -o '<title>[^<]*'
curl -fsS https://testos.zephastra.com/ | grep -o '<title>[^<]*'
curl -fsS https://zephastra.com/logo.png | sha256sum
curl -fsS https://zephastra.com/favicon.ico | sha256sum
curl -fsS https://testos.zephastra.com/favicon.svg | sha256sum
curl -fsS https://testos.zephastra.com/api/health
curl -fsS https://testos.zephastra.com/registry/index.json -o /dev/null
```

回退时先确认备用上游在专用入口可用，再切回之前已核对的独立代理配置并重载。保留现有数据库和证据卷，单独回退应用镜像。若需要恢复数据，先停止写入、另存现状并在隔离位置验证备份。不要恢复冲突的共享 `web` 别名。

## License

[MIT](../LICENSE).
