# <img src="packages/ui/testos.svg" width="30" height="30" alt=""> TestOS

**Windows x64 个人实验版** · [下载 v0.2.0-alpha.4](https://github.com/zephastra/testos/releases/tag/v0.2.0-alpha.4) · [首次试用](docs/alpha.md)。完整解压后双击 `TestOS-Connect.cmd`，让开发助手核对一组 CSV 数据并复测。预发布文件未做 Windows 代码签名，桌面团队入口暂时隐藏。

**AI 写代码，TestOS 验证。** 在本机运行浏览器测试和压力测试，按你确认的业务规则核对结果，再把能复现的失败证据交给开发 Agent。

[English](README.md) · **简体中文** · [本机试用](#快速开始) · [免安装回放](https://testos.zephastra.com/#lab) · [接入 Agent](#接入-agent) · [使用文档](#使用文档)

[![主分支 CI](https://github.com/zephastra/testos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zephastra/testos/actions/workflows/ci.yml) · [MIT 许可证](LICENSE) · [反馈问题](https://github.com/zephastra/testos/issues)

## 88 次请求全部成功，为什么还有 9 笔订单退款后被扣库存？

在本地订单服务里，Playwright 记录了浏览器退款流程，k6 的 88 次请求也全部成功。TestOS 按订单号核对库存和销售流水，发现后台在退款后又处理了旧消息，导致**库存少了 9 件，销售额多记了 891 元**。

[![30 秒实测回放。从一笔已退款订单追踪到延迟扣库存，再查看修复后的对账结果和升高的 P95 耗时。](docs/images/testos-replay-zh.gif)](https://testos.zephastra.com/#lab)

[交互式回放](https://testos.zephastra.com/#lab) · [查看原始记录](apps/web/src/app/erp-traces.json) · [在本机复现 ERP 案例](examples/erp/README.md)

修复后账差归零，但这一轮 P95 耗时升高，性能仍需复测。回放来自本地合成订单。

## 快速开始

**亲手发现一个边界错误，修复并复测，保留原始失败记录。** 这个小例子只需 Git、Python 3.12+ 和 [uv](https://docs.astral.sh/uv/)，无需注册、配置模型、安装数据库或浏览器。

选择一个尚无 `testos` 和 `testos-order-demo` 的目录。最后一条命令会新建独立 Git 示例项目，在示例内写入 Codex 项目级 Hook，并在本机执行首次检查。整个过程不会启动 Codex。

```sh
git clone https://github.com/zephastra/testos.git
cd testos
uv run --all-packages --locked testos agent-trial ../testos-order-demo --agent codex
```

1. **打开命令输出中 `report` 指向的文件。** 首次出现 `BLOCK` 符合预期。规则要求订单金额**严格超过 100 元**才能享受优惠。恰好 10000 分时，预期是 `false`，程序却返回 `true`。
2. **修复示例。** 打开 `../testos-order-demo/checkout.py`，把 `>= 10000` 改成 `> 10000`。
3. **回到 TestOS 目录执行复测。** 刷新同一份报告，查看原来的 `BLOCK` 和这条规则复测后的 `PASS`。

```sh
uv run --locked testos agent-check ../testos-order-demo
```

想先只读检查自己的 Git 项目？运行 `uv run --locked testos check ../my-project`，检查已变更的 Python 和 JSON 文件语法。刚克隆的仓库显示 `CLEAN`，表示当前没有本地改动。

## 接入 Agent

| 你想做什么 | 从哪里开始 |
| --- | --- |
| 让 Codex、WorkBuddy 或 OpenClaw 运行测试并复测 | [生成本机 MCP 配置](docs/agent-kit.md)，用一份已批准的计划检查 CSV、JSON 接口、隔离脚本、目录或 SQLite 数据，保留原始失败。 |
| 在 Codex 或 WorkBuddy Code 中接收测试反馈 | 按照[项目级 Hook 试用指南](docs/agent-quickstart.md)新建独立目录。使用 WorkBuddy 时改用 `--agent workbuddy`。请先审核 Hook 再启用。只有 `manual` 记录时，客户端自动触发仍待验证。 |
| 让 MCP 客户端调用 TestOS | [配置限定范围的回归工具](docs/regressions-and-integrations.md)，查看已批准的用例、提交回放并读取结果。 |
| 开发时持续检查改动 | 运行 `uv run --locked testos watch ../my-project`。详见[检查范围与退出码](docs/local-checks.md)。 |

项目测试会使用本机权限，请在可信的隔离环境里运行。检查通过只涉及已核准的范围。证据不足时不能批准发布。

## 应该用哪个版本？

- **[main](https://github.com/zephastra/testos/tree/main)** 是默认分支，上面的命令以它为准。TestOS 仍处于 Alpha 阶段。如需固定版本，可查看[版本标签](https://github.com/zephastra/testos/tags)。
- **[dev/next](https://github.com/zephastra/testos/tree/dev/next)** 是开发分支。体验[工作流编辑器](https://github.com/zephastra/testos/blob/dev/next/docs/workflow-experience.md)、[本机专业测试](https://github.com/zephastra/testos/blob/dev/next/docs/professional-testing.md)前，请先核对[实现状态](https://github.com/zephastra/testos/blob/dev/next/docs/implementation-status.md)。

## 体验工作流

打开 Web 工作空间或 Windows 客户端，进入 **新建测试 → 自定义工作流**。在 UI 自动巡检节点勾选「离线故障样例」，即可查看失败证据。测试本机网站时，填写本机回环地址，点击「发现页面与控件」，只勾选获授权的页面和交互。Web 端需配对本机执行器。

点击 **添加验收断言**，设置问题数为零和最低交互验证次数。预览执行范围，确认后运行。缺少页面或截图时显示 `INCONCLUSIVE`。调试单个节点会重新执行它的上游步骤，结果只适用于本次检查范围。

顶栏 **Agent** 支持本机起草和 AI 规划。确认模型和发送内容后才会发起模型请求，采用草案和运行测试还需单独确认。能力边界见[工作流说明](docs/workflow-experience.md)和[证据契约](docs/adr/0026-ui-assertion.md)。

[尝试 Windows 离线模型工作台和合成对照实验](docs/local-pilot.md)

[导入普通项目、检查现有测试线索和复测可信的 Python 示例](docs/project-review.md)

## 使用文档

运行 `uv run testos start` 打开中文交互菜单。Windows 用户也可以使用 [PowerShell 启动脚本](scripts/testos-start.ps1)。

- [启动完整工作台](docs/local-runtime.md) · [项目结构](docs/testos-repository-structure.md) · [开发与部署](docs/operations.zh-CN.md)
- [需求与用例](docs/test-traceability.md) · [变更分析和发布检查](docs/change-impact.md) · [驱动扩展](docs/test-drivers.md)
- [系统设计](docs/testos-system-design.md) · [产品总纲](https://github.com/zephastra/testos/blob/dev/next/VISION.md) · [开发路线图](https://github.com/zephastra/testos/blob/dev/next/ROADMAP.md)

**试用时卡在哪一步了？** 欢迎[反馈问题](https://github.com/zephastra/testos/issues/new)，附上执行命令、预期结果和最小复现步骤。分享前请移除密钥、私人路径和业务数据。
