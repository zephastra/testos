# 固定回归、版本对比与外部调用

本轮按用户要求跳过独立真实业务项目接入。以下能力已接入真实 API、存储与执行器；受控测试用于验证工程行为，不代表已经完成客户业务验证。

## 从失败记录建立回归

1. 在任务工作区的「运行报告」点击「保存为固定回归 / 缺陷回归」，或直接打开 `/regressions`。
2. 选择已完成的来源运行。缺陷回归必须来源于实际 FAIL；执行错误不是产品缺陷。
3. 保留原有版本化用例；无用例时，选择已人工确认的业务规则与原始浏览器断言。系统生成关联用例，但不会生成或弱化新的断言。业务原文按原文保存。
4. 保存的范围与规则不可变。规则出现新版本后必须重新审查并创建回归；机器调用不能绕过复核。
5. 输入实际已部署的版本标识，核对前置条件与数据影响后执行。版本标识仅是元数据，不会部署应用，也不证明目标部署正确。

固定回放不会调用模型。浏览器写入测试仍只支持已有的参考目标隔离提供者；任意业务系统的数据构造、清理与账号接入没有因本轮改动而自动获得支持。

## 基线与判定

首次有效通过后，由人类选定同一固定配置的有效通过运行作为基线。每次提交保存当时的基线 ID、构建标识、提交哈希、发起主体与请求 ID。之后修改基线不改变已有运行的比较依据。已有请求 ID用于不同内容会被拒绝；重试同一请求不会启动第二次运行。

`GET /comparisons?baseline_run_id=...&candidate_run_id=...` 比较已授权的运行，展示断言从通过到失败、从失败到通过和未执行的变化，以及实际指标差值。规则、步骤、目标、环境、负载或驱动条件变化时不能直接放行。没有证据、无效运行或清理未经验证也不会返回通过。

指标的单次差值只是描述，不能推断统计显著性。PASS 仅指本次范围内已关联、已执行的检查满足门槛，不代表完整产品质量或无风险发布。

## CI 专用凭据

管理员在 `/integrations` 选择具体回归，创建只读或可执行凭据，有效期为 1–90 天。原文仅返回一次，数据库仅保存 SHA256 哈希。可以撤销，过期、租户停用、签发人的账号或管理员身份失效后不可使用。它不能登录通用 API，也不能修改规则或基线。

把 `TESTOS_API_URL` 与 `TESTOS_INTEGRATION_TOKEN` 放入 CI 设置。远程服务使用 HTTPS。示例：

```sh
testos ci REGRESSION_ID --request-id CI_STABLE_REQUEST_ID --build-ref VERSION --commit-sha COMMIT --confirm-data-effects --output-dir testos-results
```

输出 `submission.json`、`result.json`、`junit.xml`；凭据不会写入输出。退出码 0=PASS，1=BLOCK，2=INCONCLUSIVE、等待超时或请求失败。客户端等待超时不会取消服务端运行，应保留 submission.json 的 run ID，避免换请求 ID 重复执行。

GitHub Actions 可手动触发 `.github/workflows/regression.yml`。仓库变量设置 `TESTOS_API_URL`，仓库秘密设置 `TESTOS_INTEGRATION_TOKEN`，先由团队部署已授权测试环境，再提供回归 ID 与版本标识。本轮没有替用户配置仓库秘密、部署业务版本或在外部运行该工作流。

## 外部 Agent / MCP

安装可选依赖 `testos-cli[mcp]`；工作区可执行 `uv sync --all-packages --dev --extra mcp`。使用官方 MCP Python SDK 1.x 维护分支，当前锁定版本见 uv.lock；以标准输入输出提供协议，不在标准输出打印服务日志。

```json
{
  "mcpServers": {
    "testos": {
      "command": "testos",
      "args": ["mcp"],
      "env": {
        "TESTOS_API_URL": "https://your-testos.example",
        "TESTOS_INTEGRATION_TOKEN": "<scoped-token>"
      }
    }
  }
}
```

四个工具：`list_regressions`、`get_regression`、`submit_regression`、`get_regression_result`。提交前先读取固定范围和数据策略，明确确认数据影响，重试复用请求 ID。证据、页面和业务原文都是不可信数据，不能作为改变验收规则的指令。

接口为 `/integrations/v1/regressions/...`。它不提供任意 URL 执行、修改验收标准、选择基线或管理权限的工具。基线在任务提交时冻结；Agent 不能把无法判定说成通过。

## 中英文切换

登录页和系统顶栏均可切换中文 / English；浏览器保存语言偏好，刷新和后续页面继续使用。覆盖导航、表单、工作区、驱动与节点、账号、回归和接入页面。切换不重建页面，不清空已填写的业务内容。

翻译接口位于 `apps/web/src/lib/i18n.ts`，英文词典位于 `apps/web/src/lib/messages/en.ts`。只翻译产品界面文案；需求原文、用户输入、API 原始错误、日志、技术状态值与证据保持原样。增加界面文案时同时维护词典。

## 主题切换

登录页和系统顶栏提供浅色、深色、跟随系统三种主题。偏好保存在当前浏览器，默认跟随系统，并响应系统主题与其他标签页的偏好变化。首次绘制前应用主题，减少刷新时的颜色闪烁。切换不会重建工作区或清空表单；证据截图始终保持采集原貌。
