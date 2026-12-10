# 真实本地运行

界面已移除演示模式、假登录、假审批和固定性能数字。列表来自真实 API；空数据库显示空状态；接口失败显示错误。点击运行会发送真实流量。

## 当前机器

- 控制台：`http://127.0.0.1:3001`
- API：`http://127.0.0.1:8000`
- 参考目标：`http://127.0.0.1:9001/work`
- PostgreSQL：独立实例，端口 `54329`，数据位于 `work/postgres-data`，不使用其他项目数据库。
- 本地账号：`owner@testos.local`，租户 `default`，随机密码见 `work/local-access.txt`。

`work/local-runtime.json` 和 `work/local-access.txt` 含本地凭据，已通过 `work/` 忽略规则排除出版本控制及 Docker 构建，不应分享。已有账号不会被初始化脚本覆盖。

## 再次启动

```powershell
uv sync --all-packages --dev
npm.cmd --prefix apps/web install
# PostgreSQL 不在默认路径时设置：
# $env:TESTOS_POSTGRES_BIN='C:\path\to\PostgreSQL\bin'
# 将官方 k6 Windows 发行版解压到 work/tools/k6。
./scripts/start-local.ps1
```

页面中新建场景，保留本机参考目标配置，保存后点击“运行测试”。确认发送流量后，会进入报告页并轮询实际状态。初期仅登记本机与 Compose 参考目标授权，不能随意对其他地址发压。

Worker 必须运行，否则任务会停留在 PENDING。当前采用单 Worker，本地部署不代表生产配额、多 Worker 并发和网络隔离已验收。

## 报告和验证

报告显示真实稳态指标、判定原因、执行时间和证据路径；“导出报告 JSON”下载实际 API 报告，不声称已经打包全部原始证据。

已实际验证 PostgreSQL 迁移、真实账号登录、场景创建、DBOS Worker 调用 k6，以及浏览器报告显示。一次通过运行完成 2,797 个请求，p95 为 2.57 ms；这些是该次测量值，不是固定样例值。

可重复的浏览器检查位于 `tests/e2e/test_real_console.py`，需要设置 `TESTOS_RUN_CONSOLE_E2E=1`、`TESTOS_E2E_EMAIL` 和 `TESTOS_E2E_PASSWORD`，并安装 Playwright Chromium。

Docker Compose 同样采用真实本地认证；启动后需先在 API 容器通过 `testos bootstrap-owner` 建立 owner，再登录控制台。CLI 可使用 `TESTOS_ACCESS_TOKEN` 发送 Bearer 凭证。API 和 Worker 共享证据卷，API 只读挂载。

本次验证结果：相关自动测试 74 项通过、2 项可选浏览器测试跳过；真实控制台端到端测试 1 项通过，覆盖场景执行、报告下载、刷新保持、未知运行错误及退出登录。前端类型检查和生产构建通过。全项目其他既有问题不因此视为已解决。
