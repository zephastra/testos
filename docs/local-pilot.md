# 本地试验版使用与验证记录

2026-12-13 · [总路线图](../ROADMAP.md) · [正式对照实验的条件](benchmark.md)

## Windows 便携版 · 2026-12-20 · 负责人核对页

1. 需求为 Windows x64 和可用的 WebView2。完整解压到本地短路径。先核对来源和摘要，若设备策略阻止执行就停止。禁止要求试用者关闭系统保护。
2. 负责人自查在仓库中运行 `uv run python -c "from pathlib import Path; from apps.desktop.desk_samples import create; create(Path('work/local-review'))"`（选一个新的目录），从首页「一键测试项目」选择生成的 project-example，核对两个测试文件后确认执行。普通订单通过，换事件编号的重试触发重复扣库存，应出现 1 PASS、1 BLOCK。重新打开后核对记录。无需登录或配置模型。
3. 另一条路径为输入「代码审查」，进入「代码审查」节点，选择项目并审查，确认固定测试。另行记录两种路径，不把已经看过示范的人当作首次试用者。
4. 便携包和安装包二选一。安装器在当前用户下安装，升级时运行新版安装包。开始菜单 TestOS 启动默认版本，TestOS Previous 单次打开上一版，TestOS Rollback 将上一版设为默认，再次使用可切回。仅带安装清单且内容完整的版本支持切换。退出应用后可在 Windows 设置的「已安装的应用」中卸载。保留用户文件和修改过的样例。

### 启动问题排查

在完整解压或安装后的目录中，可用 PowerShell 运行以下命令。只检查包内必要文件和运行时，无需联网、登录或打开项目。

~~~powershell
.\TestOS.exe --check-startup | Out-String
$LASTEXITCODE
~~~

退出码 0 表示启动前检查通过，仍需验证能进入工作台。system 表示使用系统默认运行时，configured 表示沿用明确指定的运行时，recovered 表示本次进程自动找到有效的机器级运行时。无需手动设置路径。失败返回 4。普通启动若无法进入工作台，会用 Windows 对话框说明原因。

| 提示 | 处理 |
| --- | --- |
| PK01 | 必要文件缺失或为空。请完整解压到新目录或使用新的完整安装包，勿单独复制 EXE。 |
| WV01 | 没有可验证的运行时。由设备负责人安装或修复[微软 WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)。 |
| WV02 | 已指定的运行时无效。由设备负责人核实 WEBVIEW2_BROWSER_EXECUTABLE_FOLDER。 |
| WV03 | 正常启动时工作窗口未能创建。关闭其他 TestOS 窗口，核实运行时后重试。 |

诊断日志保留首次失败及复测，不要分享个人路径、账号或密钥。

### L2.8 独立试用记录

仅交付含[空白记录表](l2-windows-trial.md)的独立试用副本。常规 Alpha 包的 START-HERE.txt 包含答案，勿放入试用副本。负责人保留本页、原包与两份摘要，独立试用后核对操作与报告。

交给未参与开发的试用者，在无开发环境和密钥的干净 Windows 上自行完成。记录 Windows 和 WebView2 版本、构建号、双击到可操作时间、到首份报告时间、能否解释 BLOCK、独立导入可信项目和复测、驱动缺失提示、升级回退与任何人工帮助。目标为 30 秒可开始、3 分钟内看到结果。记录实际失败与未测项。请勿提交密钥或项目原始内容。

### 原生文件夹选择器复测 · 仅限隔离系统

由维护人员运行，不与独立试用者共享。使用新建的简体中文 Windows Sandbox，默认 WDAGUtilityAccount，关闭联网与剪贴板。只读映射一个专用目录到 C:\TrialIn，仅提供来源已核实的 alpha.zip 和仓库中的 apps/desktop/check_picker.py、apps/desktop/desk_samples.py。确保两个脚本在同一只读目录。不要映射工作区、真实项目或个人目录。仅使用可销毁的虚拟机。请勿给开发机伪造该账号或跳过检查。

在来宾系统的 PowerShell 核对压缩包 SHA-256 与发布记录。使用包内解释器，无需另装开发环境。以下命令要求 C:\Trial 和本轮输出目录均不存在。

~~~powershell
Get-FileHash C:\TrialIn\alpha.zip
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory('C:\TrialIn\alpha.zip','C:\Trial\TestOS')
# 以上为根目录直接包含 TestOS.exe 的压缩包。旧包若已有 TestOS 目录，应解压到 C:\Trial。
C:\Trial\TestOS\runtime\python.exe -I -B -X utf8 -S -u C:\TrialIn\check_picker.py C:\Trial\check01
$LASTEXITCODE
~~~

先验证系统默认启动。出现 WebView2 报错时保留错误和版本，由环境管理员核对安装状态。若仅为排查，维护者可在隔离系统内核实本机 Microsoft 签名和版本后，用当前进程的 WEBVIEW2_BROWSER_EXECUTABLE_FOLDER 指定确切运行时目录，再单独运行到新目录。不要在用户电脑修改注册表或永久环境变量。指定路径后的结果只能记为有条件验证。

复测针对原生选择器真实操作，覆盖空选、保留已有目录、中文空格路径、切换到不同真实目录、审批前无执行记录、审批后两项各两轮、独立进程回读历史与固定计划。另用空配置复查「新建测试 → 代码测试」的选择、更换与取消，扫描不执行。仅以退出码 0 且有 summary.json、plan.json 和 report.json 的完整运行计入。保留控制台记录和这三个文件，勿导出用户配置。计时包含自动化操作和等待，不计作独立用户体验。

### 安装与回退复测 · 仅限维护人员的可销毁系统

用 scripts/build-installer.ps1 为两份有不同版本号的完整目录分别生成安装器。构建时的 --verify 在独立临时目录验证相同版本再安装、切换、拒绝内容变更、卸载和保留改动，不注册真实应用。另用上述 Windows Sandbox 环境验证当前用户的真实安装。核对两个安装器及其 EXE 摘要后，将两个安装器作为 prior.exe 和 next.exe、旧程序本体作为 prior-app.exe、当前完整便携版作为 alpha.zip，连同 [check-desktop-install.py](../scripts/check-desktop-install.py) 一起只读映射到 C:\TrialIn。仅映射空的结果目录到 C:\TrialOut。安装位置、开始菜单和注册项必须为空。

按上文解压 alpha.zip 后在来宾系统执行。注意 C:\Trial\prior.exe 是用于核对的旧程序，C:\TrialIn\prior.exe 才是旧程序的安装器。脚本限定简中环境和只有一个机器级 WebView2 版本的本次复现条件。旧版本仅在其进程指定该运行时，当前版本始终按默认环境启动。不要在宿主机运行。

~~~powershell
Copy-Item -LiteralPath C:\TrialIn\prior-app.exe -Destination C:\Trial\prior.exe
C:\Trial\TestOS\runtime\python.exe -I -B -X utf8 -S -u C:\TrialIn\check-desktop-install.py
$LASTEXITCODE
~~~

保留输出与退出码。脚本验证取消安装、安装旧版、升级、从默认入口对应的 EXE 进入工作台、两次切换及旧版启动、取消卸载、按注册命令卸载、快捷方式与程序清理、个人数据标记保留。跨版本用户报告的实际兼容性另验。完成后关闭该临时系统。

## 早期版本操作记录

Windows 便携包请完整解压，双击 TestOS.exe。需要 WebView2。主页「订单重试回归」提供[项目回归演练](project-center.md)。进入「状态模型实验室」→「退款后发货」→「验证候选」，查看最短失败路径和净收款、发货数的差异。再回到实验室选择「示例修复对照」。最近 60 条记录在 %LOCALAPPDATA%/TestOS/model-history.db。

本地首页支持从目标进入项目补测，现阶段可生成的用例受整数比较缺口限制。Ctrl K 搜索应用、项目或输入目标。证据中心可浏览历史。选测回归报告的「测试计划」按项目标识、快照和计划指纹核对原文件，缺失时不会用当前计划替代。

右上角「团队登录」打开同一窗口中的团队视图。顶部「返回本地」隐藏团队页，「关闭团队视图」释放页面，切换站点前请先关闭。关闭页面不会注销网站账号。共用电脑请先退出登录。

## Alpha 20261213 快速验证

- 首页「一键测试项目」选择可信目录。若识别到可执行回归，先核对测试文件、次数及未覆盖项，确认后运行。没有回归时尝试文档示例，无可执行项时保留扫描结果。
- 项目补测可选择文档候选需求，先核对来源再调用服务。需求引文不是自动认可的业务事实。
- 阻断报告展开「交给开发 Agent」，复制交接内容，开启等待修复后让开发工具修改实现。复测窗口为 120 秒，计划范围、测试或执行器发生变化时中止。交接内容不应直接当作命令执行。
- 状态模型实验室「运行基准」保存独立合成报告，结果仅供复核。6 个缺陷中冒烟检出 2 个，深度 2 检出 3 个，深度 4 和 TestOS 各检出 6 个，对照组未误拦截。详见[独立实验条件](benchmark.md)。

## 同步与离线工作

1. 顶部「同步」可创建本地需求、用例、数据集与 AI 任务草稿。仅填写非敏感内容。普通字段用表单，复杂数组或参数可切换高级 JSON。保存后可离线重新打开。
2. 「连接账号」独立于网站会话。填写可信 API，例如本机 http://127.0.0.1:8000 或已升级站点的 /api 前缀。使用已更新的同站点 /api 登录后，进入「连接账号」选择「使用当前账号打开团队工作台」。原团队视图会被替换，普通网站登录不会反向授权本地同步。账号权限以服务器为准。不要将访问密钥写入资产。
3. 可以勾选每分钟自动拉取，仅浏览资产时生效，编辑时暂停。拉取最新团队版本，展开草稿逐条确认发布。若收到 409，重新拉取并比对远端和本地。仅在复核后将本地编辑基于新版本再次发布。需求编辑后必须重新确认。先发布需求和数据集，再关联具体版本的用例。
4. 在 AI 任务中刷新授权目标，指定目标网址和环境，确认提交规划，回到团队工作台审批执行。离线保存不产生模型调用。
5. 管理员可在「执行节点」登记并接收任务。刷新节点，选择目标，提交含 rule 和 candidate 两个对象的状态模型。接收方核对后手动确认执行。停止接收后等待约 20 秒离线。此通道只接受状态模型，不接收脚本。

数据保存在当前 Windows 用户的 WebView2 本地存储，未加密。清理应用数据前另存重要草稿。同步退出不清空本机缓存。服务端兼容说明见 [ADR 0009](adr/0009-desktop-sync.md)。

打开随包 example 目录会读取 rule.json 和 candidate.json。可在示例副本中把 candidate.json 内容换成 control.json，再从当前证据页「按原规则重跑候选」。重新打开目录会重新读取规则。也可在实验室分别选择两个 JSON。状态模型只能验证给定模型的可达状态。

本地扫描和内置样例无需在线账号。AI 补测需要 TestOS 服务、访问令牌及服务端模型配置。预览会发送需求和比较符，确认后才调用模型。仅对可信项目批准执行，临时目录不限制网络和文件访问。

开发构建需要 Windows、Rust MSVC、C++ Build Tools、Node、已同步的 Python 3.12 工作区及 WebView2。运行包内已附带 Python。未签名，尚未验证全新虚拟机。对外分发前需复核运行库许可和系统兼容性。

~~~powershell
npm ci --prefix apps/web
npm ci --prefix apps/desktop
node apps/web/node_modules/typescript/bin/tsc -p apps/desktop
$bundle = uv run --no-sync python scripts/package-desk.py
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
uv run --no-sync python apps/desktop/check_native.py "$bundle"
if ($LASTEXITCODE -ne 0) { throw "Desktop smoke failed" }
uv run --no-sync python apps/desktop/check_ui.py "$bundle"
~~~

原生冒烟检查只用于新构建的可信样例，写入包内 smoke-state。界面检查需要开发机上的 Edge 和 Playwright，使用临时历史目录。发布时排除 smoke-state。

## 一、合成实验

执行 `uv run --no-sync testos benchmark`。每次创建独立的 testos-results/时间戳 文件夹，包含规则、干净模型、变异模型和 report.json。规则用显式转移表表示，另写程序计算候选的可达状态。变异只改候选中的一次转移。两个模型具有相同可观察字段，内部状态可以不同。使用广度优先搜索可达状态对，保留最短可复现路径。穷尽后可判定有限模型等价，超过 4096 个状态对则证据不足。状态字段均为整数，每个状态必须显式声明所有操作。缺失、未知或不兼容字段不得判通过。

| 预埋偏差 | 最短操作序列 | 常规流程 | 两步枚举 | 四步枚举 | TestOS |
| --- | --- | --- | --- | --- | --- |
| 支付丢失 | pay | 命中 | 命中 | 命中 | 命中 |
| 退款后发货 | pay → cancel → refund → deliver | 漏掉 | 漏掉 | 命中 | 命中 |
| 重复退款 | pay → cancel → refund → refund | 漏掉 | 漏掉 | 命中 | 命中 |
| 未占位 | hold | 命中 | 命中 | 命中 | 命中 |
| 已确认预约被过期事件释放 | hold → confirm → expire | 漏掉 | 漏掉 | 命中 | 命中 |
| 同一资源重复确认 | reserveB → confirm | 漏掉 | 命中 | 命中 | 命中 |

每项按缺陷、干净对照、重新引入运行三次，共 54 条记录。按 6 项独立缺陷计分，三次重复不增加样本量。干净对照 18 次零误拦，仅有两个不同的干净模型。TestOS 相比四步穷举独有发现 0，反向也为 0。每轮的 baseline_ns 为常规与两步检查合计，depth4_ns、testos_ns 单独记录，均不含建模或人工成本。已在首次观察后加入四步强对照，结果属于探索性校准。没有真实 Agent 组、独立盲审或通用缺陷发现率证据。

## 二、Agent 项目接入

使用开发环境中的 TestOS CLI，在可信 Git 项目中准备独立的 rule.json 和 candidate.json。先预览，再审核并授权。可将 both 改成 codex 或 workbuddy。

~~~powershell
uv run --no-sync testos connect . --agent both --source candidate.json --contract rule.json --feedback
uv run --no-sync testos connect . --agent both --source candidate.json --contract rule.json --feedback --apply
uv run --no-sync testos agent-check .
uv run --no-sync testos disconnect .
~~~

最后一条解除绑定，保留历史。手动检查只用于排障。真实客户端验收时省略手动检查，先让客户端审核配置，触发一次候选变更，再检查 Git 私有目录的 testos-agent/history、latest.json 和 report.html。规则固定在策略中，未经复核不更新。返回对话只含步数等有限信息，原始路径在本地报告中。已用模拟 Stop 事件运行真实 Hook 子进程，覆盖两种客户端协议。真实应用能否自动触发、接收后自行修复仍需会话验收。

## 三、Web 只读多步会话

创建至少两个同源只读 GET 操作，例如先查询当前用户，再查订单。原有响应包含断言继续执行。选填「会话一致性字段」如 customerId，对应 driver_options.session_field。要求每步响应顶层 JSON 的该值与本轮第一步同值同类型，仅接受非空字符串或安全整数。每次迭代重新取值，不在指标中保存身份值。缺失、格式不符或值变化记录 operation_操作名.session_failed，并计入 workflow_failed.rate。确认操作、授权范围、并发、窗口和失败率上限后才运行。

真实 k6 在本地两个虚拟用户下验证了正常 Cookie 会话、用户变化和字段缺失。后两种情况下 HTTP 失败率为 0，流程失败率为 100%。这项检查无法证明首步身份正确、不同用户彼此独立或系统容量达标。暂未新增密码登录、客户账号池或外网压力测试。
