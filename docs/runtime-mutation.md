# 用受控变异检查现有测试

本地 CLI 试点。执行测试会导入所选代码，使用当前用户权限，可能访问网络和本机文件。仅运行可信项目。临时副本隔离的是文件改动，不能限制恶意行为。不要选择带凭据或会修改共享环境的测试。

## 首次使用

在 TestOS 源码目录执行。第一条只生成计划，查看源文件、测试、变异行、额外依赖和内容摘要。第二条用计划末尾显示的完整编号执行。

~~~powershell
uv run testos mutate D:\Projects\Example --source pricing.py --test test_pricing.py
uv run testos mutate D:\Projects\Example --run <计划编号>
~~~

文件路径相对于被测项目，统一使用正斜杠。依赖源文件使用可重复的 --include。默认最多 5 处，--limit 最大 20，--line 只选某行。选中范围内没有支持的比较时停止。每次执行只复制显式文件，每个子进程超时 15 秒。不会修改用户的测试文件。没有安装 pytest 时需在运行 CLI 的 Python 环境中提供它。

- Python 通过 AST 找出多参数函数、分支等位置的整数或其他值比较符，逐一交换严格与包含边界、相等与不等。pytest 禁用插件自动加载及 conftest，项目有这些依赖时不能用本模式代表完整测试。
- JavaScript 和 TypeScript 使用 Node 24 原生 node:test。仅识别独占一行开头的 if 或 return 中变量与数字的比较。含模板字符串、多行注释等文件保守跳过。仅使用 Node 可直接加载的模块和类型语法，不执行构建或安装依赖，不覆盖 Jest 或 Vitest。
- 基线和最终对照都需加载目标副本，变异前后检查测试集合。两次原始断言稳定失败记为 BLOCK。变异后断言失败记为 DETECTED，测试仍通过记为 SURVIVED。超时、加载失败、测试集合变化或证据不足为 INCONCLUSIVE。仅选中范围全部检出才给出 PASS。未检出可能由未覆盖路径、断言不足或等价变异导致，不代表产品有缺陷。退出码分别为 PASS 0、BLOCK 1、INCONCLUSIVE 2。

## 生成补测和修复复测

~~~powershell
uv run testos mutate D:\Projects\Example --draft-from <原计划编号> --function discount --requirement "活动会员订单总额严格超过10000分时优惠1000分，否则为0。参数按总额和会员标记排列。"
uv run testos mutate D:\Projects\Example --run <审核后的补测计划编号>
uv run testos connect D:\Projects\Example --review-plan <计划编号> --agent codex --apply --feedback
uv run testos mutate D:\Projects\Example --revise-from <连接时的计划编号>
uv run testos mutate D:\Projects\Example --run <修订计划编号>
~~~

AI 入口需要登录和已配置的模型。只向服务发送用户预览的需求和未检出的比较符类别。模型须提供原文片段以及 1 至 6 个整数或布尔参数和一个同类预期值。由本地模板生成同步函数测试，模型不能提交代码。只支持简单模块路径与公开函数。请检查原文是否支持预期值、函数签名、参数顺序和调用副作用。执行补测计划代表批准本次运行，不代表永久确认需求。

连接需 Git 项目。WorkBuddy 使用 --agent workbuddy。Stop Hook 只读取最新匹配报告，基线失败可请求开发 Agent 修复。修复只允许改变指定源文件，原测试和依赖摘要必须一致。重新预览会绑定新代码和变异位置，执行后 Hook 才能读取新结果。不同版本变异位置可能不同，不能默认分数可比。报告和反馈存入本地项目目录，控制台输出具体路径。更换驱动版本后需重新生成计划。原始示例与静态变异流程保持独立。

## 2026-12-13 本地证据

| 已安装项目与测试文件 | 基线测试数 → 补充后 | 原检出 | 补后检出 | 仍无法判定 |
| --- | --- | --- | --- | --- |
| colorama 0.4.6 · tests/ansitowin32_test.py | 23 → 24 | 5/9 | 7/9 | 2 |
| jsonschema 4.26.0 · tests/test_utils.py | 26 → 27 | 4/5 | 5/5 | 0 |

在副本中给 colorama 的光标定位补充有效参数与默认参数，覆盖 ansitowin32.py 的 222、223 行。给 jsonschema 的错误文案补充单复数断言，覆盖 _utils.py 第 91 行。补充用例由当前 Codex 会话根据观察编写。仅各取一个测试文件，不代表项目全部测试。未使用真实远程模型，不属于盲测。

另一个独立合成样本中，开发 Agent 将总额判断从 >= 改为 >，测试文件未改。手动发送 Stop 事件验证了 BLOCK → INCONCLUSIVE → PASS。真实客户端自动触发仍待验证。
