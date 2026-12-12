# Local project checks · 本地项目检查

## Start · 交互工作台

Run `testos start` when the CLI is on PATH, or `uv run testos start` from the checkout. Pass a project folder to select another Git repository. The interactive menu is in Chinese.

在项目中输入 `testos start`。首次使用源码安装时可从仓库运行 `uv run testos start`。菜单显示当前项目、套件、最近一次结果以及是否收到客户端事件。输入数字并回车。

1. 立即测试。确认后在项目根目录运行 pytest 或 npm test。pytest 优先使用项目 .venv，否则使用 TestOS 的 Python。没有可用套件时只检查变更语法。
2. 开启自动测试。先跑一次，再监听 Git 工作区稳定变化。仅在可信项目使用，后续修改也会执行。Ctrl+C 停止。测试中代码改变时，上次结果标记为未完成并暂停监听。
3. 开发工具连接。配置、查看或断开项目级 Stop 事件。客户端需要加载并批准配置。此处的自动检查不运行项目套件。
4. 查看报告。通过浏览器打开本地历史。Git 私有目录 testos-agent/local.html 展示最近 20 次摘要，历史 JSON 保留在 local-runs，原始日志不写入报告。
5. 测试设置。选择检测到的默认套件，仅对当前项目有效。自动监听关闭后需重新开启。
6. 独立验收。使用 [ERP-017 示例](../examples/erp/README.md) 检查退款后延迟履约。可选 AI 草案，用户确认后按计划指纹复测。

对于受信任项目，可以对开发 Agent 说「用 testos start --run 测试当前项目。若测试失败，先解释原因，只修复本次改动并复测，保留原验收规则。」该参数授权本次执行项目代码，退出码 0 表示所选套件成功，1 表示失败，2 表示未完成。通过不代表覆盖全部业务或前端。

## Independent local acceptance · 本地独立验收

When a project has a pinned integer rule, both **1** and **2** check it alongside the selected suite. The result includes the original rule digest, inputs and counterexamples. This also works with `testos start --run` and does not depend on a client event.

在有固定规则的项目里，菜单 1、菜单 2 和 `testos start --run` 会同时核对独立规则和项目测试。没有套件时仅检查已登记的整数规则和语法。报告与客户端事件分开，手动运行不会被记为客户端触发。

用 [订单试用项目](agent-quickstart.md) 验证这一流程。初版应报告 10000 分的反例。只修复比较符再复测，检查两次报告的规则摘要一致。如果规则在运行期间变化，结果为 INCONCLUSIVE。只覆盖受支持的简单整数比较，不证明完整订单流程。正式验收仍需隔离执行并由独立人员审核规则。

## CLI

Run these commands from the TestOS checkout with Git, Python 3.12+ and uv installed. Replace ../app with a Git worktree. TestOS uses the repository root even when you select a subdirectory.

请在 TestOS 仓库目录执行，把 ../app 换成目标 Git 项目路径。选择子目录时仍检查整个仓库。Windows 路径中有空格时请加引号。

| Command | Behavior / 行为 |
| --- | --- |
| `uv run testos init ../app` | Read-only discovery of manifests and common test markers. 只读识别，不写入项目配置。 |
| `uv run testos check ../app` | Compare working files against HEAD, including new files. 检查实际工作区内容，包括未跟踪且未忽略的文件。 |
| `uv run testos check ../app --base main` | Compare against a named commit. 与指定版本比较。 |
| `uv run testos watch ../app` | Check after two stable polls. 默认每 3 秒检查一次，连续两次快照一致后输出，相同快照不重复报告。Ctrl+C 停止。 |
| `uv run testos verify ../app --allow-project-tests` | Run pytest once. 使用 TestOS 所在 Python 环境，需事先提供目标项目依赖。 |
| `uv run testos watch ../app --suite npm --allow-project-tests` | Run npm test after stable edits. 稳定变化后执行 npm test，可改为 pytest。 |

## Reading the output · 如何理解结果

For check, exit 0 means no changes or supported syntax is valid, 1 indicates a syntax error, and 2 means incomplete coverage or invalid input. The result is scoped to Python and JSON syntax. A deletion, symlink, unsupported format, or file over 2 MB is not a passing assertion. Filenames such as .env and .pem are excluded. Generated directories are skipped. Snapshots are local change identifiers, not deployment proofs.

检查退出码 0 表示无变更或支持的语法通过，1 表示语法错误，2 表示覆盖不完整或输入异常。报告中的 NOT_ASSESSED 表示未做业务验收。不能将其当作发布放行。测试套件退出码和语法检查分开解释，测试过程中快照改变时需要复核。

## Working with an agent · 与 Agent 配合

Start watch in a separate terminal while Codex or WorkBuddy edits your project. Default watch does not execute the project's test scripts. No agent configuration is changed. Running tests is opt-in, uses your operating system privileges, and is not a sandbox. Use only a reviewed project in an isolated environment without production credentials. Stop the watcher before changing trust boundaries. The suite timeout is 600 seconds.

让 Codex 或 WorkBuddy 开发时，另开一个终端运行 watch。默认不启动项目测试脚本，也不修改 Agent 配置。授权测试意味着执行仓库代码，包括后续修改的脚本。请使用可信、隔离且无生产凭据的环境，测试命令超时为 600 秒。支持 Stop 事件的客户端也可选择[项目级自动检查与失败反馈](agent-quickstart.md)。固定回归另见 [MCP](regressions-and-integrations.md)。
