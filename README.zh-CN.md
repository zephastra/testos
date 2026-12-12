# TestOS

[English](README.md) · **简体中文** · [项目网站](https://testos.zephastra.com/)

[![CI](https://github.com/zephastra/testos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zephastra/testos/actions/workflows/ci.yml) · [MIT](LICENSE) · [GitHub Issues](https://github.com/zephastra/testos/issues)

**AI 写代码，TestOS 验证。** 这是一个开源的独立测试工作台。把业务需求关联到用例，在新版本上重复验证，查看每个结论背后的原始证据。

![订单优惠边界交互示例，刚好 100 元时多减了 10 元](docs/images/testos-zh.png)

## 为什么要独立验收

业务要求「订单超过 100 元，优惠 10 元」。如果实现写成了 `>=`，测试 50 元和 150 元都能通过。只需要再试一笔刚好 100 元的订单，就能发现问题。TestOS 保留需求原文和版本，让团队能说清预期从哪里来。

首页的交互示例可以直接切换比较符，观察三个边界样本的变化。示例在浏览器内计算，不连接真实商城。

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

## 选择使用方式

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 验证业务需求 | [需求与用例](docs/test-traceability.md) · 固定人工确认的规则，按原文生成验收草稿 |
| 检查 GitHub PR | [变更分析](docs/change-impact.md) · 找出受影响的回归与未映射文件 |
| 复现一次失败 | [工作台](docs/os-workspace.md) · 查看 Playwright 步骤、截图与 k6 指标 |
| 连接开发 Agent | [CI 与 MCP](docs/regressions-and-integrations.md) · 通过限权工具执行已经审批的回归 |
| 判断是否放行 | [发布门禁](docs/change-impact.md) · 对比基线、核对部署证明，区分业务失败与证据不足 |

## 当前边界

语法通过不能证明业务正确。变更门禁需要可信部署证明才能放行。执行项目测试会使用本地权限，请先审核项目并使用隔离环境。使用 `uv run testos agent-trial ../order-trial --agent codex` 体验 [Codex 和 WorkBuddy Code 项目级自动检查](docs/agent-quickstart.md)，请先审核项目配置。GitHub 自动写回检查、浏览器扩展仍在规划中。详见[未来测试方案](docs/agent-native-testing.md)。

## 参与开发

[仓库结构](docs/testos-repository-structure.md) · [系统设计](docs/testos-system-design.md) · [驱动扩展](docs/test-drivers.md) · [开发与运维参考](docs/operations.zh-CN.md)

欢迎提交最小复现、预期规则和修复前会失败的用例。分享运行证据前请移除敏感数据。

采用 [MIT 许可证](LICENSE)。
