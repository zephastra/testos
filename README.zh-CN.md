# TestOS

[产品总纲](VISION.md) · [开发总路线图](ROADMAP.md) · [实现状态](docs/implementation-status.md)

[English](README.md) · **简体中文** · [项目网站](https://testos.zephastra.com/)

[![CI](https://github.com/zephastra/testos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zephastra/testos/actions/workflows/ci.yml) · [MIT](LICENSE) · [GitHub Issues](https://github.com/zephastra/testos/issues)

**AI 写代码，TestOS 验证。** 这是一个开源的独立测试工作台。把业务需求关联到用例，在新版本上重复验证，查看每个结论背后的原始证据。

![ERP 订单对账实测回放](docs/images/testos-zh.png)

## 88 次请求全成功，你敢发布吗？

[本地参考 ERP](examples/erp/README.md) 的异步改版在退款后仍处理库存消息，导致库存少了 9 件、销售账多了 891 元。TestOS 按订单号核对浏览器操作、消息、缓存和数据库流水。修复对照版账实一致，单轮 P95 仍需复核。官网回放本机记录，无需连接线上业务系统。

[尝试 Windows 离线模型工作台和合成对照实验](docs/local-pilot.md)

[导入普通项目、检查现有测试线索和复测可信的 Python 示例](docs/project-review.md)

## 快速开始

准备 Git、Python 3.12+ 和 [uv](https://docs.astral.sh/uv/)。本地项目识别和语法检查无需账号、数据库或模型密钥。

```sh
git clone https://github.com/zephastra/testos.git
cd testos
uv sync --all-packages
uv run testos start
```

按 **1** 立即测试，按 **2** 监听改动。Windows 用户可以在克隆后直接运行 `./scripts/testos-start.ps1` 准备环境并打开菜单。只检查变更语法可使用 `uv run testos check`。

刚克隆的仓库没有工作区改动，会显示 `CLEAN`。使用 `uv run testos check ../my-project` 检查另一个 Git 项目，或运行 `uv run testos watch ../my-project`，在你或开发 Agent 编辑代码时持续检查。默认只验证变更的 Python 和 JSON 语法。

[本地命令与退出码](docs/local-checks.md) · [运行完整工作台](docs/local-runtime.md) · [开发、认证与部署](docs/operations.zh-CN.md)

## 体验工作流

打开 Web 工作空间或 Windows 客户端，进入 **新建测试 → 自定义工作流**。在 UI 自动巡检节点勾选「离线故障样例」，即可查看失败证据。测试本机网站时，填写本机回环地址，点击「发现页面与控件」，只勾选获授权的页面和交互。Web 端需配对本机执行器。

点击 **添加验收断言**，设置问题数为零和最低交互验证次数。预览执行范围，确认后运行。缺少页面或截图时显示 `INCONCLUSIVE`。调试单个节点会重新执行它的上游步骤，结果只适用于本次检查范围。

顶栏 **Agent** 支持本机起草和 AI 规划。确认模型和发送内容后才会发起模型请求，采用草案和运行测试还需单独确认。能力边界见[工作流说明](docs/workflow-experience.md)和[证据契约](docs/adr/0026-ui-assertion.md)。

## 选择使用方式

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 验证业务需求 | [需求与用例](docs/test-traceability.md) · 固定人工确认的规则，按原文生成验收草稿 |
| 检查 GitHub PR | [变更分析](docs/change-impact.md) · 找出受影响的回归与未映射文件 |
| 测试本地服务 | [本地专业测试](docs/professional-testing.md) · 没有指标时先测延迟，或同时核对浏览器、API、k6 和 SQLite 证据 |
| 复现一次失败 | [工作台](docs/os-workspace.md) · 查看 Playwright 步骤、截图与 k6 指标 |
| 连接开发 Agent | [CI 与 MCP](docs/regressions-and-integrations.md) · 通过限权工具执行已经审批的回归 |
| 判断是否放行 | [发布门禁](docs/change-impact.md) · 对比基线、核对部署证明，区分业务失败与证据不足 |

## 当前边界

语法通过不能证明业务正确。变更门禁需要可信部署证明才能放行。执行项目测试会使用本地权限，请先审核项目并使用隔离环境。使用 `uv run testos agent-trial ../order-trial --agent codex` 体验 [Codex 和 WorkBuddy Code 项目级自动检查](docs/agent-quickstart.md)，请先审核项目配置。GitHub 自动写回检查、浏览器扩展仍在规划中。详见[开发路线图](ROADMAP.md)。

## 参与开发

[仓库结构](docs/testos-repository-structure.md) · [系统设计](docs/testos-system-design.md) · [驱动扩展](docs/test-drivers.md) · [开发与运维参考](docs/operations.zh-CN.md)

欢迎提交最小复现、预期规则和修复前会失败的用例。分享运行证据前请移除敏感数据。

采用 [MIT 许可证](LICENSE)。
