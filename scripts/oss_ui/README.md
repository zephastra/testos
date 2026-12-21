# 三类开源应用的本机验证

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
