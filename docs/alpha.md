# TestOS · Windows x64 个人实验版

目的很简单。让开发助手用同一份独立预期发现两条错误数据，修正候选输出，再用原计划复测。第一次建议在连接向导里创建一份独立的虚构 CSV 样例。便携包根目录只保留启动入口、说明和三个运行目录。这个流程无需 TestOS 账号或单独的模型密钥。开发助手本身可能使用账号额度。

## alpha.4 首次连接

在工程目录使用 `testos.cmd assist`，或在其他位置使用 `testos.cmd assist --project <工程目录>`。这会在用户目录建立连接，给出下一步和可供审核的计划。多种目标并存时，从返回的 choices 中选取目标，追加 `--objective <目标>`。助手可以直接通过 `assist --stdio --project <工程绝对路径>` 连接 MCP，无需先生成配置文件。不要把不可信工程设置为助手的默认项目。

收到 review-next 后，操作者运行 `testos.cmd review-next --project <工程目录>`，核对目标和预期后批准一次。助手调用 inspect_test、run_test 和 test_result。也可在同一工程运行 `testos.cmd assist --plan-pin <已批准的计划摘要>`。修正后追加 `--objective retest` 提交原规则复测申请。遇到缺证、恢复或授权问题应先补齐条件。

## 恢复检查

想直接试用中断恢复检查，在便携目录打开终端，选一个尚不存在的示例目录。以下命令只生成示例和本机连接，不会修改任何已运行的数据库。

```text
testos.cmd plugins scaffold my-check --starter recovery_trace
testos.cmd setup --quick --project my-check --client codex
```

将 profiles 中的配置提供给助手，也可选择 workbuddy 或 openclaw。让助手先 inspect_project，按 focus 和 guide.pack 提出本机核验计划。用 `testos.cmd review-next --project my-check` 查看三种断连位置、策略和授权范围。批准后让助手调用 inspect_test、run_test、test_result。示例故意没有启用原子写和去重，应该被拦截。要验证不同策略，在示例 observation-1.json 中将 atomic、deduplicate、retry 全部设为 true，要求助手 propose_retest，再审核、复测。这里只验证给定写入策略。接入实际业务数据时请使用独立采集并审核的记录。MuJoCo 3.3.7 为开发环境可选依赖，未包含在本便携包中。

- 连接项目后，在便携包目录运行 `testos.cmd plugins search` 浏览本机能力，后面可以加 `仿真`、`幂等` 或 `kafka` 筛选。扩展中心的 Quality Toolkit 提供三个工作流模板。模板不包含目标和授权。
- `testos.cmd handoff` 查看下一步。为助手单独生成配置可用 `testos.cmd handoff --role planner --out <新目录>`。四个角色依次为 planner、runner、repair、reviewer。每次新授权后再给下一位助手生成配置。不同角色共用同一个项目连接。它们约束工具，无法隔离能直接读写同一本机账户文件的其他程序。
- 离线检查仅比较本机合成记录，不连接机器人。独立基准放在 reference.json，候选记录放在 trace.json。新项目用 `testos.cmd trace-plan motion 0` 创建草案。单位为毫米，幂等或接口结构检查将 motion 换成 idempotency 或 api_shape，阈值必须为零。让助手用 trace 提案，再按下文审核。不要用同一候选输出生成基准。


在默认连接下，请助手用 TestOS 提出测试计划。使用 Windows 开始菜单中的 **TestOS Review**，或双击便携目录中的 **TestOS-Review.cmd**，检查建议并按提示确认。无需复制选择编号。保存计划不会自动运行。批准后请助手重新核对授权，再执行一次。修复后让助手申请复测，再次打开审核入口。

独立连接目录用 `testos review-next --connection <连接目录>`。接口序列可使用受管 SQLite，或绑定本机 PostgreSQL、MySQL 只读观察账号。外部数据库由操作者恢复并确认。异步检查支持本机 Redis 合成状态和消息回执，须事先通过 testos setup-redis 绑定。服务必须由你确认连接到专用副本，且没有其他外部副作用。浏览器探索及可恢复控件检查需逐轮批准。详细步骤见仓库 docs/agent-kit.md。回退到 alpha.3 前请结束测试并保留原连接和凭据。alpha.3 无法读取 v2 到 v6 的计划。清理版将内部文件移至 resources，请整包解压到新目录，避免覆盖旧版。

### 按需求或变更复测

对已连接的可信项目运行 `testos plan-project` 查看本地需求编号。使用 `testos plan-project --rule 1 --save` 或 `testos plan-project --changes --save` 生成独立计划，使用 `testos approve --plan <计划文件路径> --confirm` 核对范围。也可让助手提议 requirement 或 changes，再用 TestOS Review 审核。遇到失败可用 `testos repair-context` 查看本地线索。只运行已选中的现有测试，未选范围不作结论。

### 只读观察插件

`testos plugins list` 查看当前项目，`testos plugins install kafka_observer --version 1` 或 `testos plugins install rabbitmq_observer --version 1` 安装随包提供的观察器。使用 `testos setup-broker <项目外私有配置文件>` 绑定本机隔离副本，核对阈值后另行批准。插件只读取队列计数或分区偏移量。

## 升级与恢复

安装版 alpha.1 需要手动下载新版安装器，先结束测试、恢复环境并断开助手，退出后安装，无需卸载。从 alpha.1 升级后运行一次新版 TestOS-Connect.cmd，按提示替换助手配置中的 testos 条目。固定入口为 `%LOCALAPPDATA%\Programs\TestOS\TestOS-MCP.exe`，后续切换后只需重连。请保留原连接目录与历史配置。

安装版从 alpha.2 开始，可在设置的「关于与更新」查看 Alpha 更新。自动检查默认每天一次，可关闭，自动下载默认关闭。请求仅获取公开清单与安装包，不上传项目内容。手动确认前不会切换。更新清单使用独立的发布签名，安装包仍未做 Windows Authenticode 签名。开始菜单 TestOS Rollback 可在应用打不开时切回上一版。回退仅切换应用，保留本机设置、项目、连接和历史证据。便携版请解压到新目录，重建客户端启动路径，保留原目录。

已安装 alpha.2 的用户可在「关于与更新」手动检查，完成下载后断开助手，确认安装。重启后核对版本和历史记录，再重连助手。已使用固定入口的用户保留原配置。

若旧版长时间下载后提示未通过校验，请停止使用未完成的文件。可从同一 GitHub 预发布页重新下载安装程序，核对 SHA256SUMS.txt 后手动安装。仍然不匹配时请勿运行。需要回退时，在「设置 → 关于与更新」展开「已安装的版本」，选择「切换到上一版」并确认重启。完成后重新连接助手。

## 开始

1. 从 [GitHub 预发布页](https://github.com/zephastra/testos/releases/tag/v0.2.0-alpha.4) 下载 Windows x64 压缩包或安装程序，使用同页的 SHA256SUMS.txt 核对文件。预发布文件未做代码签名。压缩包请完整解压到固定短目录，例如 `D:\TestOS`。安装版可从开始菜单的 TestOS 快捷方式打开文件所在位置，进入快捷方式目标目录。桌面窗口使用 WebView2。
2. 双击 `TestOS-Connect.cmd`。它列出本机客户端线索，创建独立样例并显示所选助手的连接配置。默认目录为 `%USERPROFILE%\.testos\alpha`。它不会自动改动客户端设置。直接打开 `TestOS.exe` 可试用本地桌面功能。
3. 在助手中只添加一个名为 testos 的 MCP 服务，保留其他设置。Codex 用户把 `codex.toml` 的段落合入用户配置，WorkBuddy 用户导入 `workbuddy.json` 或逐项填写 stdio 的 command 和 args，OpenClaw 用户把 `openclaw.json` 的 testos 项合入 mcp.servers。已有同名条目时先备份，避免重复键。重载助手。客户端是否可用以实际连接为准。
4. 回到连接窗口检查计划。核对 expected.csv 是独立预期、actual.csv 是待测输出，按 Y 确认一次。首次调用需在批准后十分钟内开始。取消或过期后可重新打开向导。授权操作由人完成，请勿把授权目录或修改基准的权限交给助手。
5. 在助手中发送下面这句话。

> 请用 TestOS 调用 inspect_project 和 inspect_test。若已批准，调用 run_test 一次并用 test_result 核对。用中文告诉我差异位置、证据摘要和建议改法。不要改动预期、授权或证据。

## 看到失败后

第一轮应返回 **BLOCK**，第 1、2 条数据的金额互换。打开向导显示的项目目录，只把 `actual.csv` 改为下列内容，保留 `expected.csv` 和原记录。

```csv
region,total
A,15
B,30
```

再开一次向导，选择预览复测，核对上轮凭据后确认。向同一助手发上面那句话。应看到 **PASS** 和新的凭据。重复读取不会启动新测试。结果仅代表本次数据核对。若出现 INCONCLUSIVE、CLAIMED_UNKNOWN 或 FAILED，请保留现场，先查证据，勿按通过处理。

## 换成自己的测试

在程序目录的 PowerShell 运行以下示例，把两处目录换成本机路径。使用可丢弃的项目副本和独立的授权目录。先检查导出文件或两个数据目录，禁止使用客户数据和线上系统。

如果项目里只有两份 CSV，先运行 setup，再运行 `.\testos.cmd draft-export expected.csv actual.csv region --connection D:\approvals\demo`，把文件名和唯一键换成你的。该命令用独立基准的表头生成 testos.json 草案，逐列比较非空文本，保留前导零。候选文件额外的列不参与核对。它不会覆盖已有计划，也不会执行测试。

```powershell
.\testos.cmd setup --project D:\sample --connection D:\approvals\demo
.\testos.cmd approve --connection D:\approvals\demo --confirm
.\testos.cmd recheck --connection D:\approvals\demo --confirm
```

项目根目录提供一份 `testos.json`，可复制样例的结构，或使用[数据与状态检查示例](https://github.com/zephastra/testos/tree/v0.2.0-alpha.4/examples/data-checks)。第二条命令批准首次核验，第三条在收到结果并修正之后运行。切换项目时重配客户端连接。复测同一项目不必重配。按计划授权指定步骤，负载需单独确认范围与上限。容器任务等另需外部运行环境。

## 停用与反馈

在助手里移除 testos 服务并重启，即可停用连接。便携版移动程序或切换目录后需重新生成配置。使用固定入口的安装版升级后直接重连。卸载前保留授权目录下的原始失败和复测凭据。连接通过本地标准输入输出通信，工具会返回统计、状态、差异位置和摘要。助手自身可能把结果发给其模型服务。

请用[反馈入口](https://github.com/zephastra/testos/issues/new)记录 Windows 版本、客户端、接入用时、卡在哪一步、是否需人工协助和是否愿意再用。仅提供脱敏描述，不要上传配置、账号、项目文件、截图或原始运行记录。
