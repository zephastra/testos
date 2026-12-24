# 开源应用的本机验证

Windows 运行，从 TestOS 项目根目录开始。使用带 TestOS、Playwright 和 httpx 的项目环境及已安装的 Chromium。`$homeDir` 必须指向空的新目录。勿把真实数据库、账号和客户目录传给这些脚本。仅在本机审核第三方依赖后执行。下载依赖和静态包需要联网，试验不访问真实站点。

- [sqlite-web](https://github.com/coleifer/sqlite-web) 0.8.2 使用合成表，只读浏览 6 个预先列举的路由。
- [Trac](https://pypi.org/project/Trac/1.6/) 1.6 新建匿名项目，限 10 个页面。初次部署保留默认资源缺口。配置组改用随包的标志，额外允许一张本地 GIF。
- [Excalidraw](https://github.com/excalidraw/excalidraw) 只取官方镜像固定摘要中的静态前端，不启动容器或协作服务。`extract.py` 校验清单和镜像层，只提取指定目录。仅注册入口。网络限制下缺失的外域脚本、字体和本地文件保持未验证。

`host.py` 在 TestOS 之前用独立的 WSGI 请求确认登记页面返回 HTML。`compare.py` 用另一个浏览器上下文记录参考渲染和成功加载的同源静态资源。登记范围由本轮操作者编写，没有独立评审人。单机服务只接受回环地址的白名单 GET。测试环境及数据必须无敏感信息。不可在 Python 优化模式运行。

```powershell
$homeDir = 'work/w64-new'
$python = '.venv/Scripts/python.exe'
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Path $homeDir -ErrorAction Stop
uv venv --python $python "$homeDir/env"
uv pip install --python "$homeDir/env/Scripts/python.exe" -r scripts/oss_ui/requirements.txt
& $python -B scripts/oss_ui/extract.py "$homeDir/white"
& $python -B scripts/oss_ui/compare.py "$homeDir/before"
& $python -B scripts/oss_ui/compare.py "$homeDir/after" "$homeDir/before"
& $python -B scripts/oss_ui/refine.py "$homeDir/guided"
& $python -B scripts/oss_ui/refine.py "$homeDir/focused" "$homeDir/guided"
& $python -B scripts/oss_ui/control.py "$homeDir/control2"
& $python -B scripts/oss_ui/records.py "$homeDir/crud3"
& $python -B scripts/oss_ui/audit.py $homeDir
```

上一步失败时先停下排查，保留结果。成对复测需要先前本机端口空闲，不能另选端口后声称同计划。每份归档的 `index.json` 记录指纹、耗时及路径，`audit.py` 逐份校验归档并在根目录生成 `index.html` 和 `comparison.json`。同范围比对排除有缺口的视图，不会因两次都缺证而认定通过。初次接入时间统计启动、参考渲染以及基线运行之和，不包含依赖部署、适配和排障，审核批数不是人工操作耗时。

`refine.py` 在隔离样本中用固定清单模拟审核，最多 12 轮。每轮只接纳已观察且在参照范围内的路径。未获准的静态文件不加载，未观察到的页面不补入。完成发现后，只调用既有可逆控件检查。首次留存的 `work/w64/guided` 是筛选顺序修正前的历史对照，含参考清单人工补页。当前脚本两次都按修正版执行，不重造旧失败。

`control.py` 是 Trac 独立对照，在不操作的两次加载间比较正文和控件结构，再在断网状态下核对筛选器用途，避免把自动复位误认为缺陷。`records.py` 是 sqlite-web 对照，仅在 TestOS 创建的受管副本上执行。浏览器离线，WSGI 客户端只允许当前步骤和固定输入，限定更新与删除新建的第 3 行。重定向由适配器核对后在进程内跟随。逐步读回页面和独立 SQL，最后在正常完成或插入后提前停止时检查恢复。这里没有模拟进程崩溃。适配器对照不是自主写入验收。

[实测记录](../../docs/implementation-status.md#w4-oss-ui) · [范围规则](../../docs/adr/0058-observed-resources.md)

## 隔离登录与角色复测

在前一节完成 `before` 后即可独立运行。依赖相同的 Python 环境、上游实例和已审核资源。请先读[会话约束](../../docs/adr/0059-isolated-role-session.md)。下列脚本只为合成应用创建临时本机服务，无需输入任何账号。

```powershell
$trialDir = 'work/w65-new'
New-Item -ItemType Directory -Path $trialDir -ErrorAction Stop
& $python -B scripts/oss_ui/role_trial.py $homeDir "$trialDir/first"
$env:TESTOS_ROLE_REPLAY = "$trialDir/first"
try {
    & $python -B scripts/oss_ui/role_trial.py $homeDir "$trialDir/repeat"
} finally {
    Remove-Item Env:TESTOS_ROLE_REPLAY
}
& $python -B scripts/oss_ui/role_report.py "$trialDir/first" "$trialDir/repeat"
```

- `role_host.py` 为每个场景单独启动适配器。sqlite-web 使用新生成的临时值调用原生登录表单，并核实匿名请求重定向及登录后可访问。Trac 使用上游支持的 Web 服务器身份登录和会话 Cookie，核实匿名及登录页面的区别。适配器仅暴露合成副本的预定只读范围，不能挂到公网、客户站点或共享服务。
- `reader` 和 `analyst` 是适配器规定的两个测试范围，各 3 页和 6 页。不能据此认定应用具备这两个内置角色或已验证真实权限策略。过期组在第二个页面请求时撤回会话。适配器统计登录、文档、资源、拒绝与意外请求，不落盘凭据。
- `role_trial.py` 使用已预审清单模拟本机操作员，按页发现、复核范围、生成可逆动作。最多 8 轮。重放使用同一端口和同一固定计划，新建会话，逐轮核对原摘要。`role_report.py` 回读两轮，生成 `index.html` 与 `role-comparison.json`。实际记录见[本次验证](../../docs/implementation-status.md#w4-role-session)。

## 控件效果与跨页回读

先按本文件开头准备 `$homeDir`、`$python`、本机浏览器、Trac 和 `before` 参考资源。React 和 Vue 的构建依赖见[客户端说明](../../docs/local-form.md#复现-react-和-vue-试验)。以下命令仅对自建的本机样本使用预审计划。使用新的目录，任一步出错就保留现场并停止。

```powershell
$root = 'work/w66-new'
New-Item -ItemType Directory -Path $root -ErrorAction Stop
$previousHome = $env:TESTOS_PROJECT_HOME
$env:TESTOS_PROJECT_HOME = Join-Path (Resolve-Path $root).Path 'history'
try {
    & $python -B scripts/oss_ui/command_trial.py $homeDir "$root/trac"
    if ($LASTEXITCODE) { throw 'Trac trial failed' }
    & $python -B scripts/check-form-write.py "$root/forms" --journey
    if ($LASTEXITCODE) { throw 'Native form trial failed' }
    & $python -B scripts/check-form-clients.py "$root/clients" work/w4-samples/build/node_modules/vue --journey
    if ($LASTEXITCODE) { throw 'Client trial failed' }
    & $python -B scripts/oss_ui/effect_report.py "$root/trac" "$root/forms" "$root/clients"
    if ($LASTEXITCODE) { throw 'Report verification failed' }
} finally {
    $env:TESTOS_PROJECT_HOME = $previousHome
}
```

- `command_trial.py` 使用上游 Trac 1.6 隔离实例。原生选择检查和刻意指定错误目标的对照应失败。命令要求新增同表单的抄送输入框并复位，相同计划再跑一次。`select-25` 等样本标识只存在于适配器或运行计划。
- `--journey` 在两个表单试验中启用入口与独立汇总页，原命令仍可运行单页试验。原生试验包括合成文本、旧读数、错位、缺证、重复入口、错误链接、查询写入和修正版。React 和 Vue 各运行三种故障及其修正版。
- `effect_report.py` 从同级的三个样本目录回读两类归档，校验计划后写入 `index.html`。保持项目路径和 `TESTOS_PROJECT_HOME` 不变才能重建。[本轮实际数据与边界](../../docs/implementation-status.md#w4-control-effects)。

<a id="flaskr"></a>

## 第四个应用 Flaskr

沿用上方项目 Python 环境与 `$homeDir/env` 中的 Flask。固定 [Pallets Flask 示例源码](https://github.com/pallets/flask/tree/22d924701a6ae2e4cd01e9a15bbaf3946094af65/examples/tutorial/flaskr)，下载后先审核来源。脚本核验压缩包摘要，只展开该示例到新目录，未改动其模板或路由。

```powershell
$revision = '22d924701a6ae2e4cd01e9a15bbaf3946094af65'
Invoke-WebRequest "https://codeload.github.com/pallets/flask/tar.gz/$revision" -OutFile "$homeDir/flaskr-source.tar.gz"
& $python -B scripts/oss_ui/flaskr_trial.py "$homeDir/flaskr1"
& $python -B scripts/oss_ui/flaskr_trial.py "$homeDir/flaskr2"
```

适配器只使用两名虚构作者和一次性的本地会话，登录未验证。TestOS 扫描限本机只读 GET 白名单，先只给入口，再给预登记范围与经过检查的静态资源。自动写入检查必须在不支持契约时停止。独立编写的对照使用无外网的浏览器上下文，逐步批准新文章的三次 POST，检查返回列表和数据库，保留另一名作者的数据。清理由 TestOS 受管副本恢复。结果写入各自的 `index.json`，脚本对照不能算入平台的自主提交能力。

<a id="browser-case"></a>

## 文本表单与两套新增只读界面

沿用上方的 `$python`、`$homeDir`、Flask 依赖和固定压缩包。`flaskr_agent.py` 只准备测试角色、传输和独立预期，浏览器定位、样本和动作来自产品。两条已有记录编号为 1 和 2，故意让服务端下一次返回 48。预期编号只在对照脚本核对，产品只使用实测差集。脚本会在一次性副本上批准新增、修改和删除本次新记录各一次，核验恢复后复测。仅可运行于这套合成环境。

```powershell
& $python -B scripts/oss_ui/flaskr_agent.py "$homeDir/text1"
```

以下两个应用使用另一个干净目录和专用依赖。Django Admin 用临时数据库、合成角色和测试客户端会话。Datasette 用不可变的两列样本表。服务仅监听本机，限制 HTTP 方法、路径与可用静态资源，不透传会话。手工声明三页与四页作为核对清单，第二轮复用首轮端口与计划。入口探索与给定清单后的加载分别计数。资源缺口阻止自动交互时保留 INCOMPLETE。

```powershell
$extra = 'work/additional-ui'
New-Item -ItemType Directory -Path $extra
uv venv --python $python "$extra/env"
uv pip install --python "$extra/env/Scripts/python.exe" --only-binary :all: 'Django==5.2.20' 'datasette==0.65.1' 'setuptools==80.10.2' 'httpx==0.27.2'
& $python -B scripts/oss_ui/additional.py "$extra/first"
& $python -B scripts/oss_ui/additional.py "$extra/repeat" "$extra/first"
```

测试程序独立于产品内核，脚本使用断言，不得使用 Python 优化模式。检查 `index.json` 中的 coverage、gaps 和 plan_hash，保留未执行项。依赖版本仅供本机复现实验使用。

<a id="explore"></a>

## 在已核准的发现记录上逐步检查

仅用于可恢复、无真实用户和敏感数据的本机隔离副本。页面初始化 GET 必须获准且无写入。先使用 `testos ui-tour --explore http://127.0.0.1:端口/` 预览单页，或使用 `--plan` 指定已核对的页面和资源清单。核对后追加 `--approve` 和预览摘要执行。使用其生成的 `tour-…` 目录和报告摘要。若发现资源缺失，先核对并调整发现计划，不能直接扩大访问范围。

```powershell
testos ui-explore $folder --sha $sha --goal mixed --limit 4
testos ui-explore $folder --sha $sha --goal mixed --limit 4 --approve $approval
testos ui-explore $folder --sha $sha --verify $id --report-sha $reportSha
```

第一步只预览，检查 `paths`、`assets`、`resources`、`dynamic_text`、`pages`、`actions` 及预算，确认后使用返回的 `approval` 一次。没有候选时没有批准串。第二步的 `id` 与 `report_sha` 需另存，第三步仅核验证据一致性，无需应用或模型。报告保留发现总量、可操作候选、实际操作数、已核验、失败和未核验数。用 `history` 中的运行标识和摘要查单步 `report.html`、`tour.json` 及审计。退出码 1 表示执行未覆盖所有候选或失败，2 表示输入或校验错误。离线验证成功只代表档案一致。

`mixed` 检查可复原的表单及导航控件，`forms` 和 `navigation` 单独筛选。`attachments` 独立选择并清空内存合成文件，不提交。默认在本地排序。使用模型需在预览和批准时都显式加 `--model`，使用既有 `TESTOS_VISION_URL`、`TESTOS_VISION_MODEL`、`TESTOS_VISION_KEY` 环境配置。模型仅选择编号或停止，可能计费。不要把真实秘密写入命令或记录。

复用前节建立的本地环境和首次清单。每次使用新的目录，按原端口顺序运行，关闭其他占用该端口的实例。

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/check1" "$extra" "$extra/first" --exercise
& $python -B scripts/oss_ui/explore.py "$extra/check2" "$extra" "$extra/first" --exercise
& $python -B scripts/oss_ui/check_explorer.py --offline "$extra/synthetic"
```

这两份开源适配器显式核准各自的页面和资源，复用上游原件。Datasette 仅允许页面底部的查询耗时波动。不得把这些设置套用到其他应用。脚本只对内置隔离应用批准检查。真实模型试验需要单独授权，离线命令不使用模型。

<a id="coverage"></a>

### 导航与表单的联合覆盖

针对同一次无凭据、已批准的本机发现，用两个独立计划检查已登记的跳转和可复原控件。预览不会执行。核对目标页面、资源与动作后才使用对应预览返回的 approval。两批必须使用同一个 $folder 和 $sha。命令示例中的编号和摘要均取自各自运行返回的 id 与 report_sha。

```powershell
testos ui-explore $folder --sha $sha --goal navigation --limit 32
testos ui-explore $folder --sha $sha --goal navigation --limit 32 --approve $navigationApproval
testos ui-explore $folder --sha $sha --goal forms --limit 32
testos ui-explore $folder --sha $sha --goal forms --limit 32 --approve $formsApproval
testos ui-explore $folder --sha $sha --coverage "${navigationId}:$navigationSha" --coverage "${formsId}:$formsSha"
```

最后一条命令不启动浏览器或模型。支持 1–16 份不同的 ui.explore/2 记录。按来源内的页面与控件序号去重，verified 包括已证实的失败，failed 保留曾经失败的位置数。unresolved 列出原因、位置与建议，不能据此自动授权。使用原 --verify 核对旧档案。预算用尽为未完成。一次或多次控件通过均不能代替业务验收。

复现时使用前节的两套隔离应用和同一份上一轮清单。先跑相同预算的混合检查，再单独运行两轮扩展检查。目录名必须未使用，串行执行以免争用端口。

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/matched" "$extra" "$extra/first" --exercise
& $python -B scripts/oss_ui/explore.py "$extra/coverage1" "$extra" "$extra/first" --coverage
& $python -B scripts/oss_ui/explore.py "$extra/coverage2" "$extra" "$extra/first" --coverage
```

--exercise 为每个应用 12 次操作，无额外按钮状态说明。脚本的 --coverage 为每个应用分别批准导航与表单，每批最多 32 次，每页每批最多 10 次。Django Admin 的三个页面各有一个主题按钮，适配器预先给出公开状态顺序。其余检查由页面结构产生。两套适配器均不发送真实模型请求。比较 index.json 中的 combined、unique_checks 和原始记录，跨轮不能累加覆盖。报告解读见[实现状态](../../docs/implementation-status.md#w4-ui-coverage)。

<a id="paths"></a>

### 可复原控件的前置条件

继续使用上面的单视图本机发现目录 $folder 和摘要 $sha。在隔离的无凭据副本上，先观察打开、展开或选择后哪些控件可用。预览返回的每个 approval 都只可用于该次计划。先查看具体范围，再决定是否执行。

```powershell
testos ui-explore $folder --sha $sha --goal paths --limit 4
testos ui-explore $folder --sha $sha --goal paths --limit 4 --approve $firstApproval
$parent = "${firstId}:$firstReportSha"
testos ui-explore $folder --sha $sha --goal paths --limit 4 --follow $parent
testos ui-explore $folder --sha $sha --goal paths --limit 4 --follow $parent --approve $secondApproval
testos ui-explore $folder --sha $sha --verify $secondId --report-sha $secondReportSha
testos ui-explore $folder --sha $sha --coverage $parent --coverage "${secondId}:$secondReportSha"
```

- $firstId、$firstReportSha 取自首轮返回的 id 与 report_sha。第二轮如果还发现新的可操作目标，可用第二轮的编号和摘要再预览一次。路径上限是两个前置操作加一个目标。返回空清单时没有新的可执行项。paths 使用本地排序，不接受 --model。
- dependencies 中 replayed 为 false 表示发现候选，为 true 表示该关系已在获准的后续操作中复现。observed_only 只记录发生变化但未获准操作的控件。dynamic_verified 单列动态生成的目标。首次发现不能替代后续验证。所有编号从 0 开始的页面和控件位置只在本次来源内有意义。
- 普通 --goal forms 和路径中的字段可按已批准的小数步长、固定字符组要求试填。小数限 5 位整数及 4 位小数，须有上下界。格式限 1–4 组固定长度的数字、大写或小写字母，总长不超过 96，如 `[A-Z]{2}[0-9]{4}`。不支持的格式不猜测。
- 只有视口不同的两份完整发现可用 `testos ui-map $mobileFolder --sha $mobileSha --mode viewport --previous $desktopFolder --previous-sha $desktopSha` 离线比较。隐藏与显示变化是观察项。结构不同的页面见 unpaired_pages。该命令不发出请求，也不批准新测试。

复用前文开源适配器，在新的目录串行执行。路径脚本只批准第一层，不自动追加点击。

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/paths1" "$extra" "$extra/first" --paths
& $python -B scripts/oss_ui/explore.py "$extra/paths2" "$extra" "$extra/first" --paths
& $python -B scripts/oss_ui/explore.py "$extra/narrow1" "$extra" "$extra/first" --mobile --coverage
```

两轮目录内按应用查看 index.json 的 prerequisites 与原始报告。使用 --paths 的桌面发现与 --mobile --coverage 的窄屏发现比较，二者都没有额外声明主题切换。复核结果见[实现状态](../../docs/implementation-status.md#w4-ui-paths)。

<a id="field-review"></a>

### 字段说明、公开别名和试填

在已有的本机 `state-v1` 无凭据发现上使用。`$folder` 是发现目录，`$sha` 取自该发现的摘要。优先看离线预览的 `field_review.fields`，用 `id` 与 `actions` 中同编号的页面、控件序号对应。`purpose` 是建议用途，`basis` 表示依据，`trial` 是可执行的控件检查，`sample` 存在时展示本地生成的样本，`question` 说明需要什么独立预期。核对允许访问的页面与动作后再运行第二条命令。

```powershell
testos ui-explore $folder --sha $sha --goal forms --fields --limit 6
testos ui-explore $folder --sha $sha --goal forms --fields --limit 6 --approve $browserApproval
```

可选的模型建议使用 `TESTOS_VISION_URL`、`TESTOS_VISION_MODEL` 和本机原有认证配置。先离线查看字段。若几个输入框难以区分，可准备一份仅含公开短别名的 JSON。`source_sha` 必须是同一份发现的完整摘要。每个别名仅支持 1 至 24 个汉字、英文字母及规范空格。只选 1 至 10 项。不要使用真实姓名、账号或业务数据。

```json
{"source_sha":"替换为本次发现摘要","labels":{"c1":"Item count","c2":"Unit price"}}
```

```powershell
testos ui-explore $folder --sha $sha --goal forms --limit 6 --fields --model --labels aliases.json
testos ui-explore $folder --sha $sha --goal forms --limit 6 --fields --model --labels aliases.json --approve $modelApproval
testos ui-explore $folder --sha $sha --goal forms --limit 6 --review $review --approve $browserApproval
testos ui-explore $folder --sha $sha --verify $runId --report-sha $reportSha
```

- 第一步只预览。核对 `send`、`instruction` 和目的地后，第二步才使用第一步的 `approval`。不传 `--labels` 时只提供前十项匿名结构，不接受仅凭数值范围猜出的用途。
- 第二步最多调用一次模型。`DRAFT` 时取返回的 `review` 和新的 `approval`。先审查页面、样本、预算和动作。第三步按原预算和新的批准运行，不会再次调用模型。如需重新查看预览，省略第三步的 `--approve` 及参数。模型失败后改用离线命令重新预览。
- 最后使用报告的 `id` 和 `report_sha` 离线核验。`field_results.fields` 列出每项操作和复原结果。`unknown` 表示用途不明，`NOT_RUN` 表示没有执行对应检查。控件可用不等同于数据已保存。业务预期和真实提交见[受管表单](../../docs/local-form.md)。

在新目录复现。第一条使用虚构响应，第二条只在本机重放保存的建议。需要空闲的原样例端口。其余两条复用上文已准备的独立开源副本环境和已核对清单。四条命令均不调用付费模型。

```powershell
& $python -B scripts/oss_ui/check_fields.py --offline "$extra/mock-fields"
& $python -B scripts/oss_ui/check_fields.py --replay "$extra/mock-fields"
& $python -B scripts/oss_ui/explore.py "$extra/fields1" "$extra" "$extra/first" --fields
& $python -B scripts/oss_ui/explore.py "$extra/fields2" "$extra" "$extra/first" --fields
```

两套样例按应用查看 `index.json` 的 `field_trials` 原始报告。仅当另行获准发送四组虚构输入时，才可使用 `check_fields.py --approved-four-synthetic` 加未使用的目录。该选项使用本机已配置的默认模型。已保存的建议可用 `--replay` 验证，无需再次付费。

<a id="context-field-review"></a>

### 在本机回答字段用途问题

先用 `testos ui-explore $folder --sha $sha --goal forms --fields` 预览。不自动上传标签或表单值。除原生类型外，搜索区域内唯一适用的输入和标准语义属性可提供线索。只有数字键盘提示时仍需确认单位和含义。前置动作改变字段约束时先等待状态稳定，再按原审批范围核对。

```powershell
testos ui-explore $folder --sha $sha --goal forms --fields --purpose c1=quantity
```

其中 `$folder` 和 `$sha` 来自同一次发现。仅当已确认当前计划的 `c1` 代表数量时使用该示例。可重复 `--purpose`，不能与 `--model`、`--labels` 或 `--review` 混用。重复编号、未知类别和计划外字段会被拒绝。与控件声明冲突时保留未知。核对新预览后才能用相同参数及 `--approve` 试填。该过程不提交表单。

模型不可用时返回 `UNAVAILABLE`、失败类别和 `offline_review`，不会自动重试。复现两组匿名结构样例可运行 `& $python -B scripts/oss_ui/check_context.py --offline "$extra/context-offline"`，输出目录必须尚不存在。该命令使用预设响应，只验证协议和本机处理。真实调用应另行获得授权。

<a id="field-agent"></a>

### 让模型逐步选择表单控件

仅用于获准的本机公开测试副本。使用已有 `ui-tour` 发现目录 `$folder` 和摘要 `$sha`。仅支持无登录会话、无预置操作、无页面缺口的单一 Chromium 配置。表单操作仅为可恢复试填，不提交。普通命令行的模型来自 `TESTOS_VISION_URL`、`TESTOS_VISION_MODEL` 与 `TESTOS_VISION_KEY`。不要把密钥写入命令记录、工程或报告。

**1. 先在本机采集。** 第一条仅预览。检查页面、来源和重新加载范围，同意后再把本次 `approval` 填入 `$captureApproval` 运行第二条。

```powershell
$scopeArgs = @('ui-explore', $folder, '--sha', $sha, '--goal', 'forms')
testos @scopeArgs --collect-context
testos @scopeArgs --collect-context --approve $captureApproval
```

本机会在发现目录旁保存短标题、分组和标签，可能只得到部分信息。结果的 `context` 填入 `$context`。单页可以在两条命令中都加入 `--with-image` 获取一张遮挡输入框和私有区域的 `viewport.png`。图片仍可能包含其他文字和人员信息。**请在本机查看图片及短标签，敏感内容未清除时不要批准发送。** 不采集时可直接令 `$context = 'anonymous'`，仅用匿名控件类型、必填标记和结果状态做对照。

**2. 预览和执行。** 先检查 `sharing`、模型目的端、虚构样本、可操作控件和预算。这里的 `quantity` 仅表示优先检查数量，未提供重点时可选 `any`。若要分享已核对的图片，必须在 `$agentArgs` 中再次显式加入 `--with-image`。

```powershell
$agentArgs = $scopeArgs + @('--model', '--agent-context', $context, '--limit', '2', '--focus', 'quantity')
testos @agentArgs
testos @agentArgs --approve $agentApproval
```

其中 `$agentApproval` 必须来自上一条新预览。批准后可能产生模型费用。每次 1–6 轮，逐轮选择已列出的控件，按允许的样本试填并复原。`agent_turns` 记录选择或错误类别。`history[].trial` 区分模型建议、用途依据、约束和需人工核对的业务问题。模型没有决定写入或通过验收的权限。`budget` 代表仍有未验证控件，命令会以非零状态结束并保留报告。

**3. 单独续测和复查。** 用原报告的 `id:report_sha` 作为 `$firstRef`。仅在上次有通过并复原的步骤、因预算或模型异常中断时，可为剩余项申请一次新批准。保持原来的来源、上下文、图片开关和重点。已完成的步骤不重复试填。

```powershell
$more = $scopeArgs + @('--model', '--agent-context', $context, '--focus', 'quantity', '--resume-agent', $firstRef, '--limit', '1')
testos @more
testos @more --approve $newApproval
testos ui-explore $folder --sha $sha --coverage $firstRef --coverage $nextRef
```

最后一条仅按位置合并已核验的控件。`$nextRef` 为续测的新引用。禁止重用旧批准。

**4. 离线比较。** 用已复核、同一来源和相同预算的首次报告做对比。独立参考文件的示例结构为 `{"source_sha":"替换为发现摘要","revision":1,"purposes":{"c1":"amount","c2":"quantity"}}`。只填写有独立依据的编号。参考文件不会发给模型，不能用作业务通过判据。

```powershell
testos ui-explore $folder --sha $sha --coverage $controlRef --coverage $modelRef --compare-fields labels.json
```

`comparison` 以参考字段数为分母，分别列出用途匹配、错误、未知和未验证。模型给出用途但控件没通过或没复原时归入未验证。预设回复仅检查协议。模型调用量显示为决策轮数，独立计费以服务商为准。

**隔离环境复现。** 沿用上文两套开源副本和资源清单，以下命令不访问模型。`$extra` 是带 `env` 和 `white` 的实验目录，`$previous` 指向每个应用具备双轮索引的已核对基线。输出必须使用新目录。

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/context-run" "$extra" "$previous" --collect-context
& $python -B scripts/oss_ui/check_form_agent.py --offline "$extra/agent-run" "$extra" "$extra/context-run/dashboard"
```

真实实验使用同一份预览和本机配置的默认模型，只允许在独立授权、核实清单与遮罩图后使用脚本的付费入口。不要复用已用完的额度。详见 [ADR 0070](../../docs/adr/0070-form-agent.md)。

<a id="ui-agent"></a>

### 给外部 Agent 开放一次本机控件检查

使用带无障碍观察的新发现时，限定为匿名 `forms` 会话。见[如何按告警试填](../../docs/universal-ui.md#page-accessibility)。下列脚本可单独验证两个同类字段的选择、试填、恢复和证据复查。使用新的输出目录，设置好固定 Chromium 和 axe-core 后，从仓库根目录运行。

```powershell
uv run python scripts/oss_ui/check_issue_client.py --offline work/issue-demo last
uv run python scripts/oss_ui/check_issue_client.py --offline work/issue-control control
uv run python scripts/oss_ui/check_issue_client.py --recheck work/issue-demo
```

`first`、`last` 移动故障字段的位置，`control` 保持标签告警但去掉输入故障。离线脚本选择不计为 AI 决策。仅在另获模型额度授权后使用 `--approved-codex` 或 `--approved-codex-static` 替代 `--offline`。后者仅在该试验子进程请求关闭增量工具加载。每次使用一个真实客户端会话。传输选项由既有 `TESTOS_CODEX_TRANSPORT` 控制。

`--recheck` 只读核对已存的试验结果，可复核 FAIL 或 REVIEW。`--strict` 另要求真实客户端的调用、参数、响应、顺序及全部额外事件符合预期。离线试验或客户端 REVIEW 均返回退出码 2。不以进程正常退出替代客户端验收。

使用安装了 `testos-cli[mcp]` 和固定 Chromium 的环境。要求与上节相同，限定已确认 GET 无业务副作用的本机副本。用 `ui-tour` 完成一次无登录会话的完整发现。`$folder` 是发现目录，`$sha` 是其摘要。以下命令中的变量均来自本机记录。每次预览会生成新的批准值。

**1. 在本机检查执行范围。** 默认只提供匿名结构，`forms` 可以加上上节单独核准的 `--context $context` 共享短标签。其他可选目标为 `navigation` 和 `mixed`。不会向客户端返回截图或输入值。

```powershell
$sessionArgs = @('ui-agent', $folder, '--sha', $sha, '--goal', 'forms', '--limit', '2')
testos @sessionArgs
```

核对来源、允许操作、合成样本、预算和 `sharing`。内容不适合分享时不要启动。没有候选时不签发批准值。只把同一预览的 `approval` 放入可信本机启动配置，勿把预览全文、命令行权限或证据目录给模型。

**2. 让 MCP 客户端通过标准输入输出启动服务。** 可执行程序为本机安装的 `testos`，参数等价于下列命令。每次启动认领一份批准。手工在终端执行会等待协议消息并占用该批准。

```powershell
testos @sessionArgs --approve $approval
```

- 调用 `observe_ui()`，读取 `turn` 和 `available`。用返回的本轮标记和一个候选编号调用 `try_control`。参数形如 `{"decision":{"turn":"本轮标记","action":"c1","purpose":"unknown"}}`。字段用途只能选返回的 `purposes`。不知道时可省略用途，停止时用 `action="stop"` 并省略用途。
- 按新响应中的 `turn` 继续。每批最多 6 个控件，启动后 10 分钟内有效。检查 `reason`、`checked`、`evidence` 和未核验数。保存末次返回的 `run` 和 `report_sha`。FINISHED 仅表示本批结束。失败或缺少证据时保留原记录。
- 除 `paths` 外，只有 `reason=budget` 且每步已通过并复原时，才能给原参数追加 `--after "${run}:${reportSha}"`，预览剩余项并重新批准。最多三批，不能在旧客户端里自行续期。

**3. 复核结果。** 单份报告用第一条命令。多批用第二条，在相同来源上重复指定不同的 `--coverage`。这两种方式均不再打开浏览器。

```powershell
testos ui-explore $folder --sha $sha --verify $run --report-sha $reportSha
testos ui-explore $folder --sha $sha --coverage "${run}:${reportSha}" --coverage "${nextRun}:${nextSha}"
```

如果发现和执行目录原本就在同一可信 Git 根目录的 `artifacts/` 下，还可用 `testos mcp --local-only --project $root --measurement "session:${tourId}:${sha}:${run}:${reportSha}"` 注册单独的只读服务。`$tourId` 为发现目录名。只暴露 `get_ui_check_result()`。不要移动原始证据。

**4. 离线复现。** 在本机预设 `PLAYWRIGHT_BROWSERS_PATH`。前两条使用同一虚构页面，单价有意不能保留试填值，预期为数量通过、单价失败、两项均复原。最后一条需要上文 Django Admin 和 Datasette 隔离副本的依赖与首轮清单。运行目录均需为新目录。这些命令不调用付费模型。

```powershell
& $python -B scripts/oss_ui/check_ui_agent.py --offline plain "$extra/control"
& $python -B scripts/oss_ui/check_ui_agent.py --offline testos "$extra/session"
& $python -B scripts/oss_ui/check_ui_agent.py --recheck "$extra/session"
& $python -B scripts/oss_ui/explore.py "$extra/scripted" "$extra" "$extra/first" --collect-context --scripted-agent
```

开源脚本只在隔离适配器内自动批准预设动作，每轮取第一个候选。以 `index.json` 的 `session_coverage` 统计同源覆盖，不能将脚本选择计为真实模型决策。详见 [ADR 0071](../../docs/adr/0071-ui-agent-session.md)。

<a id="agent-paths"></a>

### 复查控件前置条件

在同一已批准的本机发现目录中，先预览可逆的前置操作和动作上界。操作者核对后用本次预览的批准值启动 MCP 服务。不要将批准值传给模型。

```powershell
testos ui-agent $folder --sha $sha --goal paths --limit 2
# 核对后设置 $approval，在可信启动器中使用相同参数
testos ui-agent $folder --sha $sha --goal paths --limit 2 --approve $approval
```

客户端用 `observe_ui()` 获取本轮标记与候选，向 `try_control` 传入形如 `{"decision":{"turn":"本轮标记","action":"候选编号"}}` 的参数。省略用途。仅匿名模式可用，不可与 `--after` 组合。检查 `changes` 和被排除的 `excluded_effects`。即使观察到新的表单操作也不会代为提交。

若 `review_required` 提示有后续候选，保留已复原批次的运行编号和报告摘要。再次预览并取得新的批准值。找不到可核验后续候选时停止。最多重放两个前置操作后核验一个目标。

```powershell
$parent = "${run}:${reportSha}"
testos ui-agent $folder --sha $sha --goal paths --limit 2 --follow $parent
# 核对后设置 $nextApproval
testos ui-agent $folder --sha $sha --goal paths --limit 2 --follow $parent --approve $nextApproval
```

沿用上面的 `--verify` 和 `--coverage` 离线核验。原地图中的重复操作只计一次，新增控件见 `dynamic_verified`。用下列命令在预备好的两套开源隔离副本上复现。使用新输出目录，对照各自 `index.json` 的 `session_coverage` 和 `path_coverage`，不调用模型。

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/agent-paths" "$extra" "$extra/first" --collect-context --scripted-paths
```

### 离线核对未验证的控件

将同一份发现记录下的运行编号和摘要逐个传给 `--coverage`。加上 `--review-gaps` 可以查看隐藏、禁用或缺少按钮预期的具体原因。它只读取核验过的记录，不会访问应用、调用模型或批准动作。

```powershell
testos ui-explore $folder --sha $sha --coverage "${run}:${reportSha}" --coverage "${nextRun}:${nextSha}" --review-gaps
```

`gap_review` 按原始页面编号和控件序号列出这三类未验证的控件。完整未验证清单仍在 `unresolved`。例如 `parent_display_none` 表示上级元素未显示，`ancestor_clip` 表示被上级容器完全裁切。旧记录缺少具体依据时标为 `unknown`。不加参数时保留原输出。

`observations` 关联本次提供的路径记录。`batch` 从 0 开始，对应 `histories` 的位置。`path`、`depth` 和 `trigger` 指向该批次路径、步骤及当时的触发控件。只通过原始控件标识关联，不按操作后的排序猜测身份。若 `change` 为 `enabled` 且 `excluded` 为 `form_action`，只观察到按钮变为可用，未提交表单。后续操作仍须单独核准。

### 配对导航与续测复现

用新目录运行。下列命令不调用付费模型。前两条需先按上文准备隔离副本及清单。第三条使用 CPython 3.12 自带的文档生成器，预先生成三个页面并只允许本机读取固定文件。使用独立浏览器盘点后再跑两次，分母与旧清单分开。

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/pairs1" "$extra" "$extra/first" --collect-context --scripted-paths --navigation-pairs
& $python -B scripts/oss_ui/explore.py "$extra/pairs2" "$extra" "$extra/first" --collect-context --scripted-paths --navigation-pairs
& $python -B scripts/oss_ui/docs_trial.py work/docs-fresh
& $python -B scripts/oss_ui/check_path_client.py --offline work/paths-fresh
& $python -B scripts/oss_ui/check_path_client.py --recheck work/paths-fresh
& $python -B scripts/oss_ui/check_batch_client.py --offline work/batches-fresh
```

只在获准的隔离副本上将发现计划的 `navigation_pairs` 设为 true。核对 `--goal paths` 中的 `nav_toggle` 后单独批准。成功需核对实际折叠、重新显示、元素身份和恢复。普通导航、混合检查及旧计划均不会自动触发。

客户端试验仅使用虚构页面。需要用户授权后才可将第一份客户端脚本的 `--offline` 换为 `--approved-two-codex`（首轮与逐层接续），或 `--approved-codex-handoff`（离线首轮、一次真实接续）。第二份脚本可单独使用 `--approved-after`（一次真实预算续测）或 `--approved-read`（关闭测试服务后一次只读复查）。每次使用新目录。非预期事件、传输异常或工具记录缺失均使验收失败。保留脱敏的 `client.json` 与原始本机检查证据，不自动重试。

### Verify menu prerequisites

Use only the two read-only loopback copies from the previous experiment. Keep the same
runtime, ports, inputs and dependencies. Use fresh output directories. The adapter
approves only its own isolated checks. No external client, business form submission or
model call is needed.

```powershell
$python = ".venv/Scripts/python.exe"
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$base = "work/w69"
$output = "work/w82"
foreach ($name in "trial1","trial2") {
  & $python -B scripts/oss_ui/explore.py "$output/$name" $base "$base/new4" --collect-context --scripted-paths --navigation-pairs --control-context --icon-menus
  if ($LASTEXITCODE) { throw "Review the incomplete trial before continuing" }
}
foreach ($app in "dashboard","catalog") {
  & $python -B scripts/oss_ui/compare_control_context.py --menus "work/w81/context2/$app" "$output/trial1/$app" "$output/trial2/$app"
  if ($LASTEXITCODE) { throw "Review the comparison" }
}
```

For other isolated local applications, opt in with `control_context` and `icon_menus`
in the discovery plan. Preview `ui-explore --goal paths` or `ui-agent --goal paths`.
Inspect the candidate before approval. Each approved icon check attempts to open the
menu and dismiss it with a synthetic body click. Link destinations stay out of scope.
The agent receives anonymous counts and an explicit supplemental flag. A confirmed
opener adds no points to the original link inventory.

To compare previously saved runs without launching the browser, supply both sources
and their own verified histories. Repeat each coverage option as needed.

```powershell
testos ui-explore $current --sha $currentSha --coverage $currentHistory --review-gaps --previous $prior --previous-sha $priorSha --previous-coverage $priorHistory
```

Each history has the form `explore-ID:report_sha`. Include root path histories.
`disabled_commands` shows which controls became enabled and where to check the evidence.
An empty list in the same form is a clue only. The optional `prerequisites` comparison
uses first-level changes to original controls. Compare `prior` and `current` within each
trigger. A missing trial, a changed inventory or a changed effect needs review.
No checks from the prior archive are added to the current score.

### Verify view conditions

Use the isolated Django Admin and Datasette runtime under `work/w69` and the saved
second menu discovery from the previous section. Substitute the actual baseline
directory if you used `trial2`. Keep its two loopback ports free. Run only on the
approved disposable copies, with Python assertions enabled and fresh output paths.
The fixture seeds one unattached group before serving any requests. It allows just
the reviewed document and assets for each view. The only new query hides a public
column. The only new page is the group edit view, with an empty or populated list.
No form submissions, external clients or model calls are required.

```powershell
$python = ".venv/Scripts/python.exe"
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$base = "work/w82/menus2"
$out = "work/w83"
foreach ($name in "trial1","trial2") {
  & $python -B scripts/oss_ui/check_view_conditions.py work/w69 $base "$out/$name"
  if ($LASTEXITCODE) { throw "Keep the failed trial and inspect its log" }
}
& $python -B scripts/oss_ui/check_view_conditions.py --recheck $base "$out/trial1" "$out/trial2"
if ($LASTEXITCODE) { throw "Inspect the recorded difference" }
```

The last command reads saved evidence offline. Each trial must contain eight
successful, recovered gestures over five states. The adapter compares the original
menu observations and the shape of the paired lists with the neutral views.
It then checks each variant against its own reference and independent repeat.
Do not sum discoveries from different states. Menu destinations and form commands
remain untested. See [0074](../../docs/adr/0074-view-conditions.md) for the
general contract, anonymous clues and rollback.

### Recheck client replies and control context

To compare the old discovery with two opt-in runs, reuse the same isolated fixtures, browser, port and reviewed inputs. Use three separate directories. The commands below assume the earlier `pairs1` run is available. No external model is called.

```powershell
& $python -B scripts/oss_ui/explore.py "$extra/context1" "$extra" "$extra/first" --collect-context --scripted-paths --navigation-pairs --control-context
& $python -B scripts/oss_ui/explore.py "$extra/context2" "$extra" "$extra/first" --collect-context --scripted-paths --navigation-pairs --control-context
foreach ($app in 'dashboard','catalog') {
  & $python -B scripts/oss_ui/compare_control_context.py "$extra/pairs1/$app" "$extra/context1/$app" "$extra/context2/$app"
}
```

Set `control_context` to true in an isolated discovery plan to include these hints in `ui-explore --coverage ... --review-gaps`. Within a page, identical group numbers identify one blocking ancestor. `controllers` lists explicit declarations. `empty_lists` counts empty public selects in the same form. Only `observations` records a measured change. A proposed next review grants no permission. An initial anonymous path offer can show `declared_unverified` counts on already authorized actions.

With prior approval for a synthetic live experiment, optionally set `$env:TESTOS_CODEX_TRANSPORT='http'` in the test process before the client commands above. Remove the variable afterward. The harness uses Codex authentication and its default endpoint selection. It stores only the CLI version, requested transport, timing, categories, counts and digests in the client diagnostics. Review failures offline with the following commands. A stage that failed before the overall index was written can still be checked individually.

```powershell
& $python -B scripts/oss_ui/check_path_client.py --recheck-live-stage "$pathTrial/0"
& $python -B scripts/oss_ui/check_batch_client.py --recheck $batchTrial
```

The replay prints the local evidence and reply comparison before checking all client events. A nonzero exit still means the strict check failed. Missing historical reply digests cannot be reconstructed from the local record alone.

<a id="flaskr-repair"></a>

### Isolated Flaskr repair and retest

Use the pinned Flaskr archive and isolated Flask dependencies from the Flaskr trial above.
Each new directory must be absent and directly beside the archive and its `env` folder.
Use the TestOS Python environment with MCP and Chromium installed. The scripted controls
use disposable synthetic rows only. They do not invoke a paid client.

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$python = ".venv/Scripts/python.exe"
$trial = "scripts/oss_ui/check_flaskr_repair.py"
& $python -I -B $trial --offline work/w64/repair-positive
& $python -I -B $trial --wrong work/w64/repair-negative
& $python -I -B $trial --recheck work/w64/repair-negative
```

With explicit permission to use Codex account quota for this synthetic exercise, use
`--codex` with a fresh directory. The optional `--codex-metadata` variant requests
experimental event metadata from the installed CLI for a separate trial. Set
`TESTOS_CODEX_TRANSPORT=http` for the HTTP experiment. Each invocation starts one
real client in a temporary working directory. Only synthetic context, a faulty tuple,
check categories and short receipts are offered. The client has no general file editor.
Its replacement must use submitted variable names and preserve the record key. Only
the disposable application changes. The two TestOS runs each use one approved slot
and restore the SQLite copy. The approval, saved failure and audit stay local.

Use `--recheck DIR` for offline reconciliation and `--strict DIR` for the separate
client check. Strict mode exits 2 on REVIEW, including missing request digests or
extra events. Missing or invalid evidence fails the replay. A successful retest alone
does not resolve unrelated client events or approve a release.

<a id="flaskr-blind"></a>

### Flaskr field selection and source diagnosis

Use the same pinned archive, MCP environment and browser setup as above. Each trial
needs a new directory beside the archive. Preserve previous directories for replay.

```powershell
$trial = "scripts/oss_ui/check_flaskr_blind.py"
& $python -I -B $trial --offline work/w64/control-original clean
& $python -I -B $trial --offline work/w64/control-wrong storage
& $python -I -B $trial --offline work/w64/control-alternative listing
& $python -I -B $trial --recheck work/w64/control-wrong
```

These scripted controls exercise an unchanged app, a wrong repair that must still
block, and a valid alternative template repair. They make no external model calls.
With explicit permission to share the public Flaskr tutorial, its form descriptions
and redacted outcomes, run `--codex NEW_DIR clean|storage|listing` once per case.
Each invocation uses one real Codex CLI session. Use `--recheck DIR` for local
evidence review and `--strict DIR` for the separate client event check. An incomplete
review or a failed live retest returns 2. Strict mode also returns 2 for extra events.

The browser reads public native text forms in an isolated copy. The model chooses
the result column for each randomized control ID. The runner checks the suggestions
against an independent sample before permitting a create and an edit of that new
row. Both forms must share names. Missing, conflicting or ambiguous proof stops the
trial. Routes, permissions, expected effects and the public result columns remain
fixed. Sample values and the local evidence directory stay off the model channel.

After a failure the client may read files from the pinned public tutorial tree and
propose up to 16 replacements across inspected application files. The candidate
must match the reviewed package byte for byte to execute automatically. For other
proposals, inspect `--proposal DIR` in a second terminal. Only after reviewing the
entire change for safe execution, use `--review DIR TICKET` during the 75-second
wait. This allows local application code to run as the current user. Tests, harness,
approval records and evidence are outside the editable tree. An expired review
leaves the original failure intact. Use a fresh directory for a new attempt.

<a id="django-blind"></a>

### Second application with upstream forms

Use the TestOS Python environment with MCP and the pinned browser described above.
The trial expects Django 5.2.20 in the environment or in
`work/w69/env/Lib/site-packages` and the existing checked axe-core 4.10.3 file in
`work/ui-tools/node_modules/axe-core/axe.min.js`. Review the public source before
executing it. The preparation step checks the archive digest and copies only the
application's Python and HTML files. It supplies local settings, CSRF checks, a
synthetic SQLite database and reviewed routes. The upstream server stays offline.

From the repository root, use a new trial directory beside the archive each time.
The offline control uses scripted field choices. It should report a business PASS
and a label BLOCK on the original template. The separate focus probe only clicks
captions. Its results do not change any recorded verdict.

```powershell
$python = ".\.venv\Scripts\python.exe"
$trial = "scripts/oss_ui/check_django_blind.py"
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$rev = "f610a77511b98965cbf483aad8697917703fad5a"
if (!(Test-Path work/w87)) { New-Item -ItemType Directory work/w87 }
if (!(Test-Path work/w87/upstream.tar.gz)) {
    Invoke-WebRequest "https://codeload.github.com/piinalpin/django-crud-sqlite/tar.gz/$rev" -OutFile work/w87/upstream.tar.gz
}
& $python -I -B $trial --offline work/w87/new-control
& $python -I -B $trial --focus work/w87/new-control
```

With explicit approval for a real client session, the public application code,
anonymous form descriptions, redacted results and local submissions, set
`$env:TESTOS_CODEX_TRANSPORT = "http"` and use `--codex work/w87/new-live`.
Only after a BLOCK can the client inspect source and propose template edits.
In another terminal, inspect `--proposal work/w87/new-live` and review the full
change. To authorize that exact candidate for local execution within 240 seconds,
use `--review work/w87/new-live TICKET`. The tests, public captions, expectations
and managed database must remain outside the edit scope.

Use `--recheck DIR` for evidence replay, `--strict DIR` for event attribution and
`--focus DIR` for a fresh browser probe of the reviewed copy. Replay requires
the same archive, seed, local records and adapter digest. For a recorded older
adapter, keep its source as `work/w87/<sha256>.py` for digest comparison only.
The first failed live attempt and an incomplete strict check return exit code 2.

### Reproduce shared setup on both public examples

Use the pinned sources, local dependencies, browser and private disposable
environments above. Start each trial in a new directory beside its archive.
The following commands exercise the reviewed create and edit scopes, then
restore the managed copy. Neither command calls a model.

```powershell
$trial = "scripts/oss_ui/check_browser_setup.py"
& $python -I -B $trial --tutorial work/w64/setup-tutorial
& $python -I -B $trial --student work/w87/setup-student
& $python -I -B $trial --recheck work/w87/setup-student
```

The tutorial uses the CLI implementation end to end. For replay use
`browser-result` with the run reference in the summary and set
`TESTOS_PROJECT_HOME` to the absolute records directory under that trial.
The student case uses the same scanner inside its existing CSRF-aware
transport and keeps the separate detail and accessibility checks. The expected
upstream outcome is business PASS with an overall label BLOCK.

Only with approval for a new Codex session on the public student example, use
`--student-codex work/w87/setup-client`. Its two read-only setup tools return
only the approved captions and column names, anonymous form descriptions and
a check receipt. The local trial checks both requests and replies against
independent observations before it can submit anything. An extra event without
attribution leaves strict client acceptance at REVIEW. The client never receives
the answer key or an execution grant. See the [operator guide](../../docs/local-form.md#browser-setup).

<a id="local-site"></a>

### Compare applications over local HTTP

Use the same pinned archives and environments as above, plus the approved local
axe-core file. [Fixture preparation](site_fixtures.py) starts from the public
application modules with a fresh SQLite copy and synthetic records. Read the
[scopes](local_sites.json) before running. These commands submit one new
record and update it once in each copy, without contacting a model.

```powershell
$trial = 'scripts/oss_ui/check_local_site.py'
& $python -I -B $trial --offline work/w64/site-blog blog
& $python -I -B $trial --offline work/w87/site-directory directory
& $python -I -B $trial --recheck work/w64/site-blog
& $python -I -B $trial --recheck work/w87/site-directory
```

Use fresh directories for every run. With separate explicit approval for paid
sessions, replace `--offline` with `--approved-codex`. The client selects
anonymous fields and fill order. The local runner compares the tool requests
and responses with the saved selection before it authorizes either operation
on these specific disposable fixtures. Server request traces must match the
approved flow, including login and detail reads. Only the student example
should block on the known label issue. Both should save and restore.
`--recheck` reads the archived evidence without starting a server or client.
The previous adapter-based experiments remain available for historical runs.
See [operator setup](../../docs/local-form.md#local-site).

<a id="notes"></a>

### Verify a storage repair on a disposable Notes copy

Use the same local browser and axe-core setup. From the repository root, place
the [pinned Notes archive](https://codeload.github.com/ahmad-mirzaei/notes-app/tar.gz/11562925d2bc33d82b36f24ebc87ae3f1518ca2a)
at `work/w92/notes.tar.gz`. The fixture verifies the archive digest before reading
only application modules and templates. The local service uses synthetic SQLite
records and fresh settings. Review the notes scope in `local_sites.json`.

```powershell
uv pip install --target work/w92/deps --only-binary :all: django==5.1.15 jdatetime==5.3.0 jalali_core==1.0.0 asgiref==3.11.1 sqlparse==0.5.5 tzdata==2026.2
$python = ".\.venv\Scripts\python.exe"
$trial = "scripts/oss_ui/check_local_site.py"
& $python -I -B $trial --offline-repair work/w92/reproduction notes
& $python -I -B $trial --recheck work/w92/reproduction
```

Use a fresh directory for each trial. The runner verifies two writes on the
original, injects truncation in the disposable copy and checks that the first
write blocks further edits. It then verifies two writes under the same plan
after the repair. The SQLite copy is restored after each run. The original
application files are restored at the end. The offline control uses a scripted
repair. Only with explicit approval for **two paid Codex sessions**, replace
`--offline-repair` with `--approved-codex-repair`. The first session receives
anonymous controls, reviewed captions and column names. The second receives
redacted check outcomes and five public source files. Its proposal must match
an independently reviewed safe result before execution. Rechecking requires
the original checkout, archive and evidence directory. It uses no client or server.

## Directus 9.26.0 and PostgreSQL 15 on a disposable local pod

Use the Windows project Python environment, Chromium, and rootless Podman in
WSL Ubuntu with localhost forwarding. The [upstream release](https://github.com/directus/directus/tree/v9.26.0)
serves both the JavaScript client and JSON API. No hosted service is involved.
Preload the pinned images once. Each run needs a new private output directory.

```powershell
wsl.exe -d Ubuntu -- podman pull docker.io/directus/directus@sha256:91fa79bc7f801299b9a35831d83ebdc11bdaf381669156057d113c511f81f0ff
wsl.exe -d Ubuntu -- podman pull docker.io/library/postgres@sha256:5431b29c59f807043386076eca4cada025b77cf0a4210578a98ec39f833ad9d9
$python = ".\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
if (Test-Path work/browsers) { $env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path }
& $python -I -B scripts/oss_ui/check_spa.py --offline work/w93/reproduction
& $python -I -B scripts/oss_ui/check_spa.py --recheck work/w93/reproduction
```

`--offline` uses scripted choices and a known fix with the live local app.
For **two paid Codex sessions** with explicit consent and a configured CLI, set
`$env:TESTOS_CODEX_TRANSPORT = "http"` and use `--approved-codex` instead of
`--offline` in a fresh directory. The first session sees anonymous controls,
reviewed labels and requested column names. The second receives check categories
and a selected public service excerpt with the injected error. The runner only
installs a patch that exactly restores the pinned module in a disposable copy.
Keep the four tool receipts and the offline recheck separate from strict client acceptance.

Review `directus_lab.py` for the fixture owner, login, synthetic SQL, permitted
paths and independent before/after projections. The lab grants one exact edit
per attempt. It blocks the SPA's page-tracking update and separately caps
session refresh. The history check must be the sole failure for the injected
copy. The retest must quote the original failed record. Each attempt stops the
app, rebuilds its own database from the pristine template and compares normalized
logical dumps. Pod removal runs on exit. After an abrupt host interruption,
identify the exact pod by creation time, both image digests and the unique
`testos-<16 hex digits>` name before removing only that lab. Preserve partial
records as incomplete. Never reuse a previous pod or infer recovery from deletion.
See [offline verification](../../docs/local-form.md#spa-edit) for checking a pinned record.

<a id="spa-setup"></a>

### Generate a draft and check it on a fresh copy

Use the same prerequisites and pinned images as above. The shared contract accepts
only operator-approved synthetic tables and a local application. The Directus
fixture owns deployment, credentials, the event-log assertion and restoration.
No changes to the application or model prompts are needed to switch cases.

```powershell
$folder = "work/w94/my-first-draft"
& $python -I -B scripts/oss_ui/setup_spa.py --offline --case library $folder
& .\.venv\Scripts\testos.exe spa-draft $folder
```

For **one paid Codex session**, only with permission, replace `--offline` with
`--approved-codex` and use a fresh folder. The offline option scripts the proposal.
Both inspect a real browser, a separate authenticated API response and PostgreSQL.
The agent receives reviewed labels, anonymous control IDs, public field and table
names and primary keys. It cannot submit, request SQL, change values or approve.
Only the fixture owner supplies the role, request boundaries and expected effects.

Inspect `draft.json`, including form identity, field order, changed and preserved
values, login path, reads, refresh, suppressed writes, relationship and checks.
The preview submits zero business writes. The command below permits three attempts
on separate restored copies, each with one exact PATCH. The middle attempt uses
the known missing-history injection. The last restores the pinned upstream code.
Do not approve a draft if any of these effects is outside your scope.

```powershell
$pin = Read-Host "Paste the reviewed draft digest"
& $python -I -B scripts/oss_ui/setup_spa.py --apply $pin $folder
& $python -I -B scripts/oss_ui/setup_spa.py --recheck $folder
```

Each folder can be executed once. New deployments get new fixture pins. The
operator-approved plan and selected controls must still match after observation.
The same execution scope is used for all three runs. On drift, preserve the
directory, check the reason and prepare a fresh draft. The offline recheck needs
the profile, the pinned fixture definitions and the evidence. No model, containers
or network are needed. Keep the original references separately for trust.

See [directus_setup.json](directus_setup.json) for the common login and approved
read paths. `tasks` edits two task fields. `library` edits a book and keeps its
note. `return_note` changes just the note on another book. All samples are
synthetic. The caller supplies the fixture, page, endpoint, sample ID, table and
route allowlists, public labels, starting values and exact changes. Do not put
credentials in profiles. Do not supply customer databases or URLs.
