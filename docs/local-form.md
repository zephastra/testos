# 验证表单是否真正保存

纯文本和系统自动分配编号的场景见[隔离浏览器操作](#browser-case)。

<a id="spa-scope"></a>

## 从一次登录与目标页的请求记录准备权限

可在下面的 `spa-start` 之前使用，也可继续人工提供授权文件。仅限明确授权、可恢复的本机合成副本。环境负责人在已有权限内记录一次登录和一次目标页打开，不能提交业务数据。命令只离线读取整理过的请求元数据，不能替用户获取首次访问许可。

准备 `owner.json`。将两个摘要换成由环境方独立核实的版本与受保护快照。默认账号及只读数据库引用分别为 `env:TESTOS_TRIAL_SESSION`、`env:TESTOS_TRIAL_DB`，可用 `session` 和 `database` 指定其他 TESTOS 环境变量名。刷新路径、登录选项以及按顺序的关联表按需明确提供。

```json
{
  "role": "editor", "assets": "/static", "auth": "basic",
  "endpoint": "/api/entries/1", "method": "PUT", "status": 200,
  "tables": ["entries"],
  "revision": "<approved revision>", "preserved": "<approved snapshot>"
}
```

记录格式如下。仅保留同源请求的方法、无查询的公开路径和资源类型，去掉头、正文、凭据、响应等其他字段。勿输入完整浏览器导出、真实业务数据或含私密标识的路径。上限 1 MiB、2,000 条。两个文档必须依次为登录页和目标页，中间仅有一次登录 POST，另可有声明的刷新。写入目标必须在 GET 中出现。遇到跨源、未预期的导航、目标写入或不清晰的读写关系即停止。

```json
{"log":{"entries":[
  {"_resourceType":"document","request":{"method":"GET","url":"http://127.0.0.1:8080/login"}},
  {"_resourceType":"xhr","request":{"method":"POST","url":"http://127.0.0.1:8080/login"}},
  {"_resourceType":"document","request":{"method":"GET","url":"http://127.0.0.1:8080/editor/1"}},
  {"_resourceType":"xhr","request":{"method":"GET","url":"http://127.0.0.1:8080/api/entries/1"}}
]}}
```

```text
testos spa-scope owner.json routes.har http://127.0.0.1:8080/editor/1 grant.json
testos spa-scope owner.json routes.har http://127.0.0.1:8080/editor/1 grant.json --approve SCOPE_DIGEST
```

第一次只显示草案。核对所有路径，特别是 GET 路径允许携带查询参数、静态资源前缀、后台阻止列表和事件顺序。获准后将第一次的 digest 代入第二行，只导出到新文件。导出并未授权业务提交。权限变动后重新审阅，继续使用下方的独立业务检查和恢复手续。没有既有记录时仍需环境负责人提供或核对完整边界。

### 直接使用受控浏览器记录

手头有本机合成测试的 HAR 时，可在上述两条命令中同时添加 `--browser-har`。仅在本机读取，最大 16 MiB。要求记录包含 _resourceType，包含登录和目标页两个文档。自动提取方法、公开路径和资源种类，不复制请求体、响应、头或查询值。只允许非文档 GET 带查询参数，草案会列出移除查询的请求数。权限覆盖整个路径，务必核对其查询范围。不要使用私人浏览历史或包含凭据和敏感路径的记录，原始文件仍由提供者保管。

如样式表和字体位于同一静态目录树，且其中未观测到业务请求，可在 owner.json 里省略 assets。检查预览中的 review_static_prefix，它代表目录下的前缀权限。不能确定时必须明确给出已批准的目录。身份、刷新权限、写入范围、关联表和独立基线仍由环境方提供。兼容原有精简记录和已有权限文件。

<a id="spa-start"></a>

## 从一句话生成一次编辑的审核清单

适用于已经运行的可恢复本机副本。需要工作区 web、postgres 依赖和 Chromium。使用 MCP 时另装 testos-cli 的 mcp 依赖。全程使用公开合成样本，独立账号，单一测试角色和受限的只读数据库账号。只覆盖单条记录、非空且可唯一匹配的文本字段、同一路径的 GET 与 PUT 或 PATCH、最多两个关联日志表。遇到不能唯一关联的字段或未获准请求就停止，保留失败目录。

**环境负责人提供的边界**。在现有连接配置基础上准备一份 grant.json。示意如下，两个摘要占位符必须换成独立核实的版本和受保护数据快照 SHA-256。登录环境变量格式、列授权、快照与恢复方法同[连接说明](#spa-attach)。禁止将密码或数据库连接串写入文件。

```json
{
  "connection": {
    "target": "http://127.0.0.1:8080", "policy": "policy.json",
    "session": "env:TESTOS_ACCOUNT", "database": "env:TESTOS_READER", "recovery": "external"
  },
  "revision": "<approved revision>", "preserved": "<approved snapshot>",
  "role": "editor", "page": "/editor/1", "assets": "/static",
  "sign_in": "/login", "login_path": "/login", "auth": "basic",
  "reads": ["/api/entries/1"], "endpoint": "/api/entries/1",
  "method": "PUT", "status": 200, "tables": ["entries"], "journals": {}
}
```

按需声明登录选项 option、刷新路径 refresh 和阻止的后台请求 suppress。有日志时 journals 按顺序指定事件名与获准表名。GET 范围以路径为单位，包含其查询参数，仅可加入已确认无业务副作用的路径。授权清单只给上限，实际接口访问和候选列取自浏览器、API 及 PostgreSQL 证据。准备这些权限和基线的人工成本单列。

**操作人员**。选择空的新目录，以双引号或中文弯引号标出每个合成新值。目标里的其他文字、可见控件名和表列名可能交给模型，先确认均可披露。不要把真实数据放进目标或命令历史。

```text
testos spa-start trial --grant grant.json --target http://127.0.0.1:8080/editor/1 --goal "Change the title to “Sample B” and preserve all other records."
testos spa-agent trial --offer OFFER_DIGEST
testos spa-start trial --grant grant.json --review
testos spa-start trial --grant grant.json --accept REVIEW_DIGEST
testos spa-draft trial/draft
```

第二行是提供给客户端的 MCP 标准输入输出启动命令。用完整目录，摘要取自首次采集，检查 trial/offer.json 再开放。客户端依次用 inspect_goal、propose_rules，TestOS 只暂存提议，不代办审批。离线模式只交付已核对的 offer.json 和 proposal.schema.json，用 `--proposal choice.json` 代替 `--review`。不要交付整个目录，capture.json 和审核材料有合成原值、新值和技术细节。

核对修改对象、回读要求、受保护范围及获准的关联记录。缺少任何业务预期都应停止。review.json 和 details.json 可追溯到底层约束。接受规则只启动拦截试演。独立核对计划与提交摘要后，执行 `testos spa-attach trial/connection.json trial/draft --approve PLAN_DIGEST`。收到待恢复凭据后，由环境负责人复位，再用 `testos spa-attach trial/connection.json trial/draft --verify PENDING_DIGEST` 核对。同一目录不重复写入，异常时先恢复，重新采集需新目录和新确认。业务提交、测试角色、恢复、最终结论均无模型授权入口。

<a id="spa-attach"></a>

## 连接已经运行的本机应用

`testos spa-attach` 只处理一个指定页面或一次指定编辑。应用由开发者启动、隔离、备份和恢复。命令不管理容器，不连接生产环境，也不主动调用外部模型。只在获准的可抛弃副本上使用，账号、字段、样本与日志均使用合成数据。安装工作区的 `web` 和 `postgres` 依赖以及 Chromium。仅观察页面可以省略 `postgres`。

### 先看一个页面

在 `page.json` 写入 `{"target":"http://127.0.0.1:8080/form"}`，运行 `testos spa-attach page.json first-look`。目录必须是新的。默认仅允许该页无查询参数的 GET。可显式添加 `"assets":"/static"` 和 `"reads":["/items"]`。只用已知 GET 不会改变业务状态的本机服务。仅支持 HTTP 回环地址和四至五位端口，不跟随重定向。返回控件数量、受阻请求数、可供人工核对的简单同源路径 `review_get`。不收集输入值。缺少依赖或请求失败可能给出 `PARTIAL`。即使是 `OBSERVED`，业务验证仍为 `NOT_RUN`。

### 验证一次真实编辑

把连接信息和可复用的项目授权分开。下面是 `connection.json` 的五项设置。

```json
{
  "target": "http://127.0.0.1:8080",
  "policy": "policy.json",
  "session": "env:TESTOS_SESSION",
  "database": "env:TESTOS_READER",
  "recovery": "external"
}
```

- `target` 只填本机源。会话变量由本机密钥管理方式注入，内容为含 `identity`、`password` 的 JSON 对象。独立接口使用 Bearer 认证时还需 `bearer`。只支持从页面观察到的 JSON 登录和 Cookie 会话。登录与刷新可能建立会话。
- 数据库变量为带用户名、口令、显式端口和数据库名的本机 PostgreSQL URL，仅允许 `127.0.0.1`，不允许额外参数。使用仅可查询获准列的独立角色。TestOS 使用只读事务。不要把连接串、会话变量或真实数据放入文件、命令参数、聊天或报告。
- 不提供 `database` 时也去掉 `recovery`，仅做获准的登录和控件观察。未提供 `recovery` 时禁止实际编辑。只有环境负责人已安排外部复位才声明 `external`。
- 同目录的 `policy.json` 是单独审阅的项目资产。五项连接设置不能取代授权。下面为虚构的授权结构，`revision` 必须替换成负责人实际核实的部署摘要。TestOS 绑定这项声明，无法仅通过网址独立证明正在运行哪个构建。

```json
{
  "scope": {
    "role": "editor", "sign_in": "/login", "login_path": "/session",
    "page": "/editor", "endpoint": "/items/2", "method": "PATCH",
    "reads": ["/items/2"], "assets": "/static", "tables": ["items"],
    "labels": ["Color", "Apply"], "before": {"color": "Blue"},
    "changes": {"color": "Green"}, "status": 200
  },
  "action": "Apply", "auth": "basic", "revision": "<64位小写十六进制摘要>",
  "columns": {"items": ["id", "color", "position"]}
}
```

支持一个目标记录、整数主键、短文本字段、一次 PUT 或 PATCH。关联表和必要外键需一起授权。日志要求用 `streams` 和 `expected` 成对声明，只支持初始匹配日志为空的范围。参考[试验中的独立预期](../scripts/oss_ui/single_flow.json)及[权限](../scripts/oss_ui/edit_permissions.json)。表列、样本初值、预期变更和业务判据由项目方确认。参考数据不能由正在测试的故障版本自行批准。

<a id="spa-policy"></a>

### 从一次浏览器记录准备策略

`testos spa-policy` 帮助整理候选读取路径、表列和单次编辑目标。已有受审策略可直接跳到执行阶段。新项目先准备上面的 `connection.json`，给策略指定尚不存在的文件名。

1. 在获准的本机隔离副本上，从浏览器开发者工具导出一个页面的 HAR。请从指定页面的完整加载开始，尽量只记录一次操作。仅有页面加载记录也可以，无需为录制额外提交。使用合成数据并先在本机脱敏。原始 HAR 可能包含身份信息，勿上传、提交仓库或发给模型。
2. 在本机运行下列命令。每张获准表重复一次 `--table`。指定 `--grants` 才会连接受限的本机 PostgreSQL 角色，查询指定表的列权限元数据。它不读取业务行。若未配置列级授权，可去掉该参数，手工填列清单。

```powershell
testos spa-policy connection.json intake --har page.har --page /editor --assets /static --table items --grants
```

3. 编辑 `intake/review.json` 的 `policy` 部分。删掉无关读取，按上方示例核对角色、登录、控件、声明版本、写入目标和独立的业务预期。生成器只从指定页面之后的同源请求提取路径。遇到可识别的下一个文档时停止。查询参数、请求正文、请求头、响应内容均不写入草案。检查 `query_paths`，原执行器按路径允许 GET，未限制同路径下的查询条件。路径本身仍可能敏感。核对过滤掉的长标识和需要额外批准的读取。POST 仅列入 `post_hints`，不会自动授权。只有一条明确的 PUT 或 PATCH 且目标也在读取记录中时才建议写目标。
4. `streams` 和 `expected` 必须成对填写。两者分别为日志检查规则和预期结果。确定本次不验证日志才可明确将两项写为 `{}`。也可在第 2 步附加 `--checks checks.json`，从只含这两项的已审文件复用规则。修改这些规则、输入的页面、静态资源根目录或表范围，需要重新生成并审阅。授权列候选只可缩减。没有独立基线时先不填 `preserved`，由下一节单独核对。
5. 运行 `testos spa-policy connection.json intake --review`。检查本地文件和变更统计，确认后运行 `testos spa-policy connection.json intake --accept <本次审阅摘要>`。它会新建配置中指定的策略文件，保留 `source.json`、`review.json` 和 `receipt.json`。配置和摘要不匹配、文件已存在都会停止。生成和导出阶段均不重放 HAR，也不批准任何业务写入。

`counts` 按非空标量值计数，列表中的读取路径和列名不受排序影响。`observed` 是保留下来的候选，`declared` 是命令中明确给出的范围，`checks_reused` 是外部提供的独立检查，`added` 与 `corrected` 分别为新补和改写的值。前五项合计为 `total`。移除的候选另计为 `removed`。这些数字不代表人工点击次数、独立用户耗时或模型自主率。

<a id="spa-assist"></a>

### 让编程助手建议控件和日志列

适用于已有本机隔离副本、获准的列级只读角色、公开合成样本和一条编辑需求的团队。已有独立检查文件的团队可以沿用 `--checks`。本流程从空白日志规则开始，不能同时使用 `--checks`。命令不启动模型、浏览器或服务。编程助手只能读取已核对的候选包并提出映射。

1. 项目方在本机准备 `goal.json`。以下示例要求把颜色从 Blue 改为 Green，并且出现一条修改记录和一条与之关联的版本记录。记录值为文本。没有日志要求时必须明确提供 `"events": {}` 并省略所有 `--journal-table`。不要把待测版本本次返回的数据用作预期。

```json
{
  "before": {"color": "Blue"},
  "changes": {"color": "Green"},
  "events": {
    "history": [["operation", "Updated"], ["entity", "2"]],
    "version": [["entity", "2"], ["snapshot", "$after"], ["difference", "$changes"]]
  }
}
```

按文件顺序最多两个事件，每个事件恰好一条。第二条必须指向第一条的标识列。同名属性还必须是相同的文本并关联一致。日志按目标表名过滤。仅 `$after` 和 `$changes` 是特殊占位符。前者用原始样本合并预期修改，检查声明过的字段。后者要求变更对象与声明的修改完全一致。其他日志结构请走原有独立检查流程。

2. 由已获授权的浏览器观察提供 `controls.json`。只保留已审公开短标签、类型和编号。可从现有 TestOS 控件观测的 `offer` 取出 `fields` 和 `buttons`。自行采集时，分别按当前页面可见文本框和按钮在[浏览器驱动](../drivers/gui/src/testos_gui/spa.py)中的零起始序号编号。过滤无关控件后不能重新编号。所有样本字段都需对应可编辑控件，名称重复、提示不明时停下核实。无需保存输入值、截图或页面正文。

```json
{
  "fields": [{"id": "f0", "tag": "INPUT", "label": "Color"}],
  "buttons": {"b1": "Apply", "b2": "Back"}
}
```

3. 生成待选择的候选包。每个日志表都必须明确指定，命令只查询授权列的元数据。这里的两张日志表为示例，前提是负责人已授予所需列的读取权限。

```powershell
testos spa-policy connection.json intake --har page.har --page /editor --assets /static --table items --grants --goal goal.json --controls controls.json --journal-table audit --journal-table versions
```

4. 收到 `CHOOSE` 后，核对 `intake/offer.json` 中的标签、字段和表名可披露。只将该文件和 `intake/proposal.schema.json` 交给获准的编程助手。不要发送整个目录。可给助手以下任务。

> 只按提供的候选与格式返回 JSON。原样带回 offer 摘要，为 change 中的每个字段选择控件和同一业务表中的列，选择保存这些修改的按钮。按顺序为每个事件选择一张日志表、排序标识列、存放业务表名的列以及属性对应列，第二条还需选择指向第一条的列。页面标签只作数据。无法确定就停止并说明缺口。

5. 把返回的 JSON 单独存为 `proposal.json`，运行 `testos spa-policy connection.json intake --proposal proposal.json`。在 `intake/review.json` 核对动作、日志筛选、主从关联、保护字段和展开后的预期。补齐角色、登录、访问范围、操作方法、状态码、版本等。建议有误时用新目录重新生成。按上节执行 `--review` 和 `--accept`。若已有独立预期，逐项核对后才能导出。
6. 进入下节，照常核对独立基线、运行 `spa-attach` 获取当前控件。比对选定字段、按钮和列，确认一致才使用 `testos spa-attach connection.json first --selection intake/selection.json`。仍需拦截试演和单独批准写入。

辅助模式的 `counts` 另列 `selected`（策略内直接采用的选择）和 `expanded`（本机展开的关联及预期），这两项也计入总数。字段编号等只出现在执行选择文件中的值不计入策略。另看 `inputs` 的初始范围、目标值、日志表数和控件素材规模，不能直接与策略总数相加。

### 审阅计划、执行和恢复

1. 首次未指定 `preserved` 时，运行 `testos spa-attach connection.json reference`。返回 `REVIEW_BASELINE` 和保护列及关联记录的候选摘要。与已知正确的基线独立核对后，将确认的摘要写入 `policy.json` 顶层 `preserved`。保留原文件及批准依据。
2. 运行 `testos spa-attach connection.json first`。收到 `CHOOSE` 后仅提供已审阅的 `first/offer.json` 给选控件的人或 Agent。返回的 `choice.json` 只需选择候选。示例为 `{"fields":{"color":"f0"},"submit":"b1","table":"items","columns":{"color":"color"}}`。编号和列以现场观测为准。
3. 运行 `testos spa-attach connection.json first --selection choice.json`。试演拦截保存请求。运行 `testos spa-draft first` 检查角色、操作、目标、样本、变化和保护范围。不要自动把草案摘要传给下一步。
4. 人工批准后运行 `testos spa-attach connection.json first --approve <批准的草案摘要>`。每个运行目录至多尝试一次业务写入。保存 `VERIFY_RESTORE` 返回的待核验摘要。进程中断或返回错误时先排查是否发生写入并恢复副本，禁止直接重试。
5. 负责人将副本还原到已确认的基线，并重新提供同一只读连接。运行 `testos spa-attach connection.json first --verify <待核验摘要>`。该步骤只查询数据库，不执行恢复。未还原时返回 `RESTORE_MISMATCH`。成功时检查 `result.gate`，`VERIFIED` 仅代表完成复核。保护范围以获准投影和日志为限，负责人还应核对完整快照与外部副作用。
6. 保留整个目录和独立保存的最终摘要。可用 `testos spa-result first/run/edit.json <最终摘要>` 离线复查。复测可运行 `testos spa-attach connection.json second --reuse first`，从第 3 步的审阅开始继续。复用控件选择仍会重新采集和试演。原计划、控件或映射发生变化时需要重新选择。新目录使用独立摘要，旧授权无效。

试验复现使用 `scripts/oss_ui/check_attachment.py`，只供内部一次性环境使用。参数为 `organization` 或 `task`、全新证据目录及 `--replay <同应用旧试验根目录>`。经单独授权后可用 `--approved-codex` 替换回放选项。实验脚本负责独立比较已批准范围、注入受控故障和核对完整快照。普通接入不需要安装 Podman 或编写该脚本。

<a id="single-flow"></a>

## 重建一条已观察的编辑配置

使用与 [Grafana 实验](grafana-trial.md) 和 [Directus 实验](../scripts/oss_ui/README.md#spa-setup) 相同的本机工具、Chromium 和固定镜像。只使用一次性副本。[试验资产](../scripts/oss_ui/single_flow.json) 保存获准列、审计规则和独立预期。两种环境共用 [执行脚本](../scripts/oss_ui/single_flow.py)，复用既有的应用部署和故障开关。采集需要已审权限配置。工具不能仅凭网址自动获得这些权限。

首次采集使用[编辑权限清单](../scripts/oss_ui/edit_permissions.json)与上述试验资产。操作者限定登录路径、读写目标、公开标签、允许试演的按钮、表列、测试角色、合成初值及独立预期。不需填写登录字段名、记录编号或控件和数据库列的对应关系。当前仍依赖已部署的受管副本，不能把陌生网站地址直接交给此入口。

下例使用 PowerShell 和新目录。用 `task` 代替 `organization` 可验证另一项操作。默认使用脚本选择作为对照，需获准后才可将 `--offline` 改为 `--approved-codex` 启动一次真实客户端会话。准备阶段拦截提交，保留草案和未解决项。

```powershell
$python = ".\.venv\Scripts\python.exe"
$tool = ".\.venv\Scripts\testos.exe"
$trial = "scripts/oss_ui/single_flow.py"
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$folder = "work/w97/new-organization"
& $python -I -B $trial --offline --observed-only organization $folder
& $tool spa-draft $folder
& $python -I -B $trial --export "$folder/bundle" $folder
& $tool spa-config --observed-only "$folder/bundle/observations.json" "$folder/bundle/inputs.json" "$folder/bundle/profile.json"
```

`spa-config` 仅读取两份导出文件，输出路径不能已存在。对比输出的 `profile_digest` 和导出的 `expected_profile_digest`。二者证明重建内容一致，不能替代计划审批。执行时使用 `spa-draft` 的完整草案摘要。观察文件含公开控件与选择，仅供本地复查。

- `--observed-only` 使用 `observed-edit/1`。重建时仅需角色 `role`、页面 `page`、预期状态码 `status`、变更 `changes`。其中变更必须匹配被拦截的请求正文摘要。仅保留表单字段、选中的提交标签和已观测或独立复核过的读路径。缺少受审表、必要拦截项或会话刷新依据时停止生成。首次采集权限和独立验收条件仍需单独准备。
- 兼容已有 `edit-observations/1` 记录时，在采集与重建命令中都省略 `--observed-only`。旧模式可从已审清单补充漏看的标签和读取项。两种格式不可混用。每次改变范围都需核对新草案。

执行前需逐项确认正常、受控异常、原版复测三次写入和恢复，单次只允许一个指定请求。组织更名的负面对照会误改团队名，任务编辑的对照会破坏变更记录。未获准时停在草案。复测保留原始阻断记录，不能以环境销毁代替恢复证据。

```powershell
$pin = Read-Host "Paste the reviewed draft digest"
& $python -I -B $trial --apply $pin $folder
& $python -I -B $trial --recheck $folder
```

只复核已有记录时仅运行最后一行。类型比较可用 `scripts/oss_ui/check_pg_snapshot.py` 在独立本机数据库中复现。[测量结果与局限](implementation-status.md#w4-intake)。

<a id="spa-edit"></a>

## 单页应用编辑结果复核

需要先生成配置时，按[本机样本步骤](../scripts/oss_ui/README.md#spa-setup)准备草案。运行 `testos spa-draft <目录>` 核对目标记录、预期变更、保留字段、对应控件、读回路径、主外键与摘要。它只读取文件。发现阶段不提交业务写入，重新部署时还要再次匹配样本。试验会依次运行原版、受控故障和原版复测，每次最多一次业务写入并恢复。生成草案本身不授权执行。

该试验的单条记录在 `<目录>/run/` 下，引用位于 `run/summary.json` 的 `refs`。复核整组记录使用 `setup_spa.py --recheck`。下文的 `steps` 适用于之前的 `check_spa.py` 目录。

[本机隔离试验](../scripts/oss_ui/README.md#directus-9260-and-postgresql-15-on-a-disposable-local-pod)使用独立的 `spa-edit/1` 格式。只读命令 `testos spa-result` 不启动应用、浏览器或模型。保留原始目录内的计划、审批、故障和复测记录，并在首次运行后将摘要引用另存到可信位置。以下示例假定已核对原始摘要。

```powershell
$root = "work/w93/reproduction"
$pins = (Get-Content "$root/summary.json" -Raw | ConvertFrom-Json).steps
testos spa-result "$root/fault.json" $pins.fault.ref
testos spa-result "$root/retest.json" $pins.retest.ref --original "$root/fault.json"
```

命令重新计算判定并验证记录指纹、计划、操作审批和失败父记录。命令成功表示记录可复核，仍须读取 `result.gate`。缺证、恢复不明和未提交都不能通过。若同一目录内的摘要也被替换，仅凭本地文件无法证明来源。完整的试验还需执行 `check_spa.py --recheck` 核对原版对照、故障、修复和客户端收据。

## 本地表单

适用于专门准备的本地 WSGI / ASGI 应用和隔离 SQLite 数据。从源码 CLI 创建和审核计划。连续验证也可登记后由桌面工作流执行。它不向公网或已有服务地址提交表单。常规 UI 节点仍执行原来的只读巡检。

## 先看一个反例

假设表中已有两条记录，分数为 2 和 3。要求新增一条值为 7 的记录。故障版本新增成功，却把原有两条的值互换了。页面、接口、记录数与合计都显示预期结果，按键核对发现原记录被改动。该检查会返回 BLOCK，保存原证据后恢复副本。

在仓库根目录、已安装项目依赖和 Chromium 的环境中，以下脚本仅创建并运行内置的隔离反例。最后的参数必须是新目录。它只批准脚本自行生成的公开样本，客户项目必须单独预览。

```powershell
uv run python scripts/check-form-write.py work/form-trial-01
```

查看输出目录的 `index.json`。其中有每次运行的 ID、摘要、核对结果和恢复状态。正常实现与首个失败使用同一计划，使用新的运行 ID。故障通过测试脚本切换，未调用外部 Agent。

## 接入自己的测试应用

1. 先准备没有真实账号或敏感数据、已经关闭写入进程的 SQLite 种子文件。使用普通回滚日志模式。每个项目独立创建副本。原数据库只读，应用只使用工作副本。
2. 参考[适配器示例](../testing/form_example/app.py)编写项目根目录下的 Python 文件。调用 `serve(make_app)` 或 `serve(make_app, asgi=True)`。工厂接收工作副本路径和角色名，返回应用实例。每次请求都会重新创建实例，提交时要完成事务。脚本通过标准输入输出交换请求，不能向标准输出打印日志。使用当前 TestOS Python 环境中已安装的应用包。
3. 适配器拥有当前用户的程序权限。只使用你已审核的入口和依赖，禁止指向真实系统、外部数据库、消息队列及不可恢复的文件。角色由适配器实现，不能凭角色字符串证明真实权限系统正常。
4. 按[示例计划](../testing/form_example/plan.json)填写规则。此单步格式每次只验证一个动作。多步格式见[连续验证](#form-sequence)。确认规则来源、合成输入和预期结果。预览不会运行应用。

以下变量分别代表本机项目路径、种子、副本编号、计划和适配器。每次批准都使用刚刚人工审核的对应预览结果。不要把批准值交给模型。后续回读需保持同一项目和历史目录。

```powershell
uv run testos fixture-copy $seed --project $project
uv run testos fixture-copy $seed --project $project --approve $copyDigest

uv run testos form-check $plan --project $project --adapter $adapter --fixture $fixture
uv run testos form-check $plan --project $project --adapter $adapter --fixture $fixture --approve $approval
uv run testos form-result $runId --sha $reportSha --project $project
```

计划需指定以下内容。

| 字段 | 作用 |
|---|---|
| source、role | 已确认的规则标识、测试角色，使用不含敏感信息的短标识 |
| page、submit、readback | 表单页面、提交端点、独立 JSON 回读路径，均为本地相对路径，以 / 开头 |
| form_id、output_id | 唯一表单的 id 和用于核对整数结果的可见元素 data-testid |
| fields | 1 至 8 个具名字段。值为整数或 synthetic-text、synthetic-email，支持普通文本、整数、单选下拉框等限定控件 |
| table、key、column | 选择普通数据表、唯一整数键及整数值列。最多 10,000 行 |
| metric、api_field | 页面和 JSON 核对行数 rows 或数值合计 total，api_field 是一至五级的键名数组 |
| operation、record、before、after | create 从不存在到指定值，update 从旧值到不同新值，reject 要求记录不变并且副本逻辑镜像不变。空值代表该键不存在 |
| expected_status | 成功支持 200、201、204，拒绝支持 400、409、422 |

默认原生模式下，表单必须有明确方法 POST、批准的 action、一个不带名称的显式 submit 控件，使用原生 URL 编码。隐藏字段、附加字段、任意跳转、文件、登录、脚本异步请求和多次提交不在默认模式支持范围内。默认不传原始页面、输入内容和数据库行给 Agent。报告会保留用户批准的公开计划与数值观察，请勿输入任何真实敏感数据。

## 可选的动态表单检查

如果输入框显示 7，前端却发出了 8，TestOS 会在调用写接口前阻止该请求。结果中 `request=MISMATCH`，`gate=BLOCK`，`business=NOT_RUN`。后者表示没有把请求传给应用执行。`REPEATED` 表示在观察窗口中发现了多次尝试。`MATCH` 只说明浏览器生成的请求与计划一致，仍需核对提交结果、界面、API、数据库和副本恢复。

### 复现 React 和 Vue 试验

需要本机已安装的 Python 项目环境与 Chromium、Node、`apps/desktop` 的 esbuild、`apps/web` 的 React 和 React DOM，并准备本地 Vue 2 运行时包。第二个参数指向 **Vue 包根目录**，其中有 `dist/vue.runtime.esm.js`。示例为本机已有目录。只使用可信依赖。脚本使用新目录并只批准其自建的合成应用，不会启动网络服务。

```powershell
uv run python scripts/check-form-clients.py work/form-clients-01 work/w4-samples/build/node_modules/vue
```

[React 客户端](../testing/form_example/react.jsx)和[Vue 客户端](../testing/form_example/vue.js)共用[测试适配器](../testing/form_example/client_app.py)和同一份业务计划。每种客户端依次检查错值、重复请求和提交后旧读数。每个失败都单独关联修正版，使用原计划重新批准和复测。查看新目录下的 `index.json` 与 `bundles/versions.json`。无需这两个框架也可参考[普通 JavaScript](../testing/form_example/client.js)接入。

### 接入已审查的客户端

在本地应用根目录放一个已打包的脚本，文件名以英文字母开头，主名最多 48 个字母、数字、下划线或短横线，以 `.js` 结尾，大小不超过 2 MiB。页面通过 `<script src="/_testos/client.js"></script>` 加载该文件。文件只由操作员选定。页面使用计划中的表单 id、字段名、显式提交按钮及可见的数值读数。JSON 模式可以省略 form 的 method 和 action，若指定则须与计划一致。加载所需初态须随 HTML 提供。

```powershell
uv run testos form-check $plan --project $project --adapter $adapter --fixture $fixture --client-script $bundle
uv run testos form-check $plan --project $project --adapter $adapter --fixture $fixture --client-script $bundle --approve $approval
```

核对预览中的 `scope.client`、`client_sha`、`adapter_sha` 与原计划，再使用本次批准值。前端应向计划路径发出单个 Fetch 或 XHR POST，正文为不超过 2048 字节的 ASCII JSON 对象。整数要用 JSON 数字，文本和邮箱使用约定合成值。浏览器等待首个请求约 2.5 秒，之后再观察 300 毫秒。只向受管应用派发核对通过的正文。浏览器不会收到写接口的响应，保存后的页面用全新上下文读取。无法验证依赖响应的反馈、窗口以外的重试、额外资源、真实登录或后台任务。不要使用不可信脚本。

## 判读和恢复

- `before` 是写入前的核对。初始状态无法确认、控件不匹配或请求越界时停止，未发起提交的业务状态为 NOT_RUN。
- `after` 是重新打开界面、读取 JSON、只读核对数据库的结果。keyed_sha 是按键排序的整数对摘要，能发现合计相同的错行变更。不覆盖未选中的列，也不证明所有业务行为正确。
- `business` 是选定业务判据的结果，`gate` 还会检查证据和恢复情况。退出码 0 对应该范围 PASS，1 为 BLOCK，2 表示缺证、未能执行或参数有误。发布决策保持 UNDECIDED。
- `RESTORED` 表示已从种子恢复并核对，`UNCHANGED` 表示工作副本逻辑镜像没有变化。恢复失败保留标记。先停止测试进程并核对副本，再用下面的命令。不能手动删除恢复标记。

```powershell
uv run testos fixture-reset $fixture --project $project
uv run testos fixture-reset $fixture --project $project --approve $resetDigest
```

## 修复后复测与 Agent 回读

修复后使用原计划、原副本和同名适配器，动态模式还须指定同名脚本，添加 `--original $failedId --original-sha $failedSha` 重新预览和批准。仅允许关联首个 BLOCK。修复前后的入口摘要、原始报告和复测结果分别保留。缺少原证据时不接受修复结论。

在可信 Git 根目录上可把以下命令配置为只读 MCP 服务。仅暴露 `get_form_result`，不会执行项目代码、批准或重新提交表单。Agent 可以根据失败项提出修复，操作员再核准复测。

```powershell
uv run testos mcp --project $project --local-only --measurement "form:${runId}:${reportSha}"
```

[原生表单](adr/0056-local-form.md) · [脚本模式与回退](adr/0057-local-form-client.md) · [本机验证](implementation-status.md#w4-form-client)

## 从入口进入表单，再独立查看汇总页

在普通表单计划里增加 [journey 示例](../testing/form_example/journey.json)中的同名对象。入口应有两个唯一可见的 `a` 元素，`data-testid` 分别为 `form_link` 和 `result_link`，`href` 精确指向原 `page` 和 `journey.result`。不接受额外窗口、下载、重定向或地址替换。结果页在 `journey.output_id` 标识的可见元素中显示同一整数指标。入口和结果页使用静态 HTML，表单页可用原生控件或已批准的脚本。

可把 `fields` 中的非敏感文本或邮箱指定为 `case-text` 或 `case-email`。相同 `journey.sample`、记录编号与字段名得到相同的合成值。邮箱使用保留域名 `example.invalid`。独立填写待提交的数值及业务预期，预览时检查 `sample_sha`。已有 `synthetic-text` 和 `synthetic-email` 继续生成原固定值。

仍用 `form-check` 预览并审批。提交前后都从入口点击两个链接。`before.ui_link`、`before.result_page_link` 或初始值证据缺失时不提交。`after.result_page` 显示汇总页核对结果。错误数值为 BLOCK，缺失读数保持 INCONCLUSIVE。`recovery` 单独说明受管 SQLite 副本是否恢复。该单步格式不跟随任意跳转，不支持连续写入或外部服务回滚。参见[复现实验](../scripts/oss_ui/README.md#控件效果与跨页回读)。

<a id="form-sequence"></a>

## 连续验证新增、修改、查询与可选删除

使用[三步计划](../testing/form_example/sequence.json)和[本机适配器](../testing/form_example/lifecycle.py)作为起点。每个步骤都通过入口访问表单和汇总页。查询由每次写入前后的独立回读完成。当前只支持同一角色、同一条新记录、同一整数合计，不能把这份计划直接用于公网地址或任意现有数据库。

1. 在专用测试工程根目录准备已审核的 `harness.py`、`sequence.json` 与无敏感数据的副本。示例种子为 `samples(id INTEGER PRIMARY KEY, score INTEGER)`，仅有两行 `(1,2)`、`(2,3)`。按上文 `fixture-copy` 的两步流程生成副本，将返回的 `fixture` 值赋给 `$fixture`。
2. 在工程根目录用安装了 TestOS 的环境登记计划。此操作只生成本机引用。

```powershell
testos form-check sequence.json --adapter harness.py --fixture $fixture --project . --workflow
```

3. 复制输出中的 `workflow` 值。在同一台电脑、同一用户和项目存储下打开桌面端，选择同一工程，进入 **新建测试 → 联合验证 → 配置方式 → 连续表单验证**。粘贴到“本机计划引用”，点击“核对并绑定计划”。网页端可保存引用，执行需要原电脑上的桌面端。改动适配器或更换副本后重新登记。
4. 保存版本后选择“预览并执行”。逐步核对角色、记录、提交位置、期望值及恢复范围。只在允许所有列明的操作时勾选确认并执行。示例合计依次为 5、12、9、5。查看每步结果、证据核验及恢复状态。命令行仍可按前文独立预览、批准和复测。
5. 绑定前可展开“用 AI 建议数值样本”，只输入公开需求及上下界。无需模型也可查看本机边界样本。模型建议需要人工核对和另行编入计划。不要在这里填写客户数据或访问凭据。

如需直接验证便携包，开发者可在项目仓库根目录运行 `uv run python apps/desktop/check_alpha.py <便携包目录> <新的输出目录> sequence`。此检查仅对自行创建的本机合成工程自动确认，保留界面截图与只读回读结果。

<a id="form-compiler"></a>

## 不手写 JSON 的连续验证

适用范围为本地受管 SQLite 副本、经过审核的适配器和公开原生 POST 表单。执行计划仍需单独批准。先在测试工程根目录准备 `harness.py`、已核对的独立业务规则和 `$fixture`。上文的 `fixture-copy` 步骤与数据要求不变。以下字段属于[演示适配器](../testing/form_example/lifecycle.py)，其他项目使用自己的声明，勿照搬业务判据。

### 1. 一次性核对来源

```powershell
$scanArgs = @(
  'form-discover', 'harness.py', '--project', '.', '--fixture', $fixture,
  '--source', 'approved_v1', '--role', 'editor', '--entry', '/home',
  '--result', '/overview', '--readback', '/summary', '--api-field', 'sum',
  '--metric', 'total', '--table', 'samples', '--key', 'id', '--column', 'score',
  '--create-page', '/new', '--update-page', '/edit', '--delete-page', '/remove'
)
testos @scanArgs
```

确认只允许列出的 GET，并检查脚本、角色、测试副本、预期来源和浏览器。仅在同意后将 `digest` 填入 `$scanDigest`，运行 `testos @scanArgs --approve $scanDigest`。此步骤会实际运行本机适配器，不能指向客户环境。要求返回 `UNCHANGED` 和新的 `profile`。可省略未授权的修改页及删除页。指标仅支持 `rows` 或 `total`。检查的来源独立于执行审批。

### 2. 生成步骤

- 桌面端打开该工程，选择 **新建测试 → 联合验证 → 连续表单验证**，刷新来源。选择已核对的规则，添加操作。编号 #1 和 #2 仅表示本次新建记录。边界样本遵守数值范围和步长，数字下拉使用真实可选项。生成公开文本和虚构邮件时按长度限制校验。生成并绑定后仍须检查完整计划。
- 如果用模型，只发送允许分享的公开需求、匿名控件类型和明确展示的数值上下限。按提示补充缺失指标后重新预览。匹配已核对规则才可采用，不能由模型决定删除或放行。模型服务不可用时仍可手工编排。Web 只生成本机命令和保存引用，替换 `PROFILE_SHA` 后在原电脑执行。
- 命令行运行 `testos form-plan --project .` 可查看来源列表。将所选来源的 `profile` 填入 `$profileId`。示例会新增两条记录，修改第一条并删除第一条，汇总读数应依次为 5 → 7 → 16 → 17 → 14。

```powershell
testos form-plan --project . --profile $profileId --step create:1:2 --step create:2:9 --step update:1:3 --step delete:1 --export draft.json
testos form-check draft.json --project . --adapter harness.py --fixture $fixture
```

第一条返回可绑定的 `workflow` 及预测值。输出文件必须是新文件。第二条仅预览。人工核对每一项后，才可在第二条命令末尾增加 `--approve $approval`，其中 `$approval` 是刚才预览返回的 `approve`。任何步骤失败都要保留原记录，检查恢复结果。

### 3. 只读 Agent

在同一 Git 工程根目录使用 `testos mcp --local-only --project . --measurement "source:$profileId"`。调用 `draft_form_actions` 时传空 `actions` 获取匿名约束，或传最多六个 `operation`、`slot`、`value` 组成的新增和修改动作。工具只检查草案。执行后通过已有 `form:ID:SHA` 读取原始结果。

### 限制

首次接入仍需准备适配器、测试角色、字段映射及独立预期，不能输入任意公网网址就执行写操作。当前自动编译要求数字键，一个有界整数或数字选项，其他可合成的文本或邮箱，以及入口、结果页上的可核对标识。未提供独立逐条预期时，预期提交状态为 HTTP 200。任意登录页、纯文字业务、脚本驱动表单、外部 API 及数据库回滚均未在这里承诺支持。

<a id="context-plan"></a>

### 根据已发现的表单自动生成步骤

沿用上面的 `form-discover`、`$profileId` 和本地受管副本。以下示例使用 [lifecycle.py](../testing/form_example/lifecycle.py) 的表单和明细结构。先选择计划的**最后一步**，查看样本与缺失条件。

```powershell
testos form-plan --project . --profile $profileId --generate delete
```

**Optional local review file.** Use a new filename to get the known bindings, step order, record slots and sample inputs without copying them by hand.

```powershell
testos form-plan --project . --profile $profileId --generate update --review-template review.json
```

Fill in the page table ID, zero-based key and value columns, and the API array path and fields. For every step, supply the expected HTTP status and the expected stored value from an independent requirement. Keep the expected value null for deletion. Never copy the application's observed result into the expectation. Keep this file local. The incomplete file cannot produce an executable plan. After review, use the existing importer.

```powershell
testos form-plan --project . --profile $profileId --expectations review.json --export reviewed.json
```

This only compiles the plan. Execution still needs a separate approval. The template option cannot be combined with direct mappings, explicit steps, a completed expectations file or plan export.

`create` 只新增。`update` 先新增再修改。只有明确选择 `delete` 才包含删除，且只操作本轮新建并修改过的记录。默认一条，最多两条。使用 `--updates 2` 让每条新记录连续修改两次。每条最多修改四次，整份计划最多六步。例如 `--generate delete --records 1 --updates 4` 正好六步。超出上限时拒绝生成。程序按已登记的操作、字段范围、步长和有效选项选择输入。未登记的动作或没有不同合法样本的修改会被拒绝。

缺少预期时会显示 `NEEDS_REVIEW`、拟用值及待回答的问题。此时没有生成可执行引用，也不会写出计划文件。只有独立规则明确要求原样保存时才能选 `same`。如果规则要求按顺序把 1、9 保存为 2、18，则使用 `--expected 2,18`。多个记录按草案中的新增和修改顺序填写，删除不占一项。不要根据被测程序的实际输出反推预期。

```powershell
testos form-plan --project . --profile $profileId --generate delete --expected same --page-rows entries:0:1 --api-rows items:ref:amount --rule-revision 1 --export auto.json
testos form-check auto.json --project . --adapter harness.py --fixture $fixture
```

`entries:0:1` 指结果页表格 ID 与从零起算的键列、值列。`items:ref:amount` 指接口数组路径、键字段、值字段。以上映射只适用于该示例。生成模式支持完整整数明细和预期 HTTP 200。其他受支持的响应请使用下节的独立声明。修改规则时更新 `--rule-revision` 并重新审查。

两条命令均未提交。核对每步、使用的副本和实际批准摘要后，才可按下节方式对 `auto.json` 使用 `form-check ... --approve $approval`。普通 `ui-explore` 的发现记录没有写入权限。

桌面端进入「新建测试 → 联合验证 → 配置方式 → 连续表单验证」。选择已核对的来源，展开「按字段约束生成步骤」，选择操作范围和数量，预览建议步骤。填写业务预期、页面与接口明细位置、判据版本后绑定。修改操作范围会清除原有步骤与预期。绑定后仍需预览并单独批准。Web 使用同一组操作参数生成本机命令，可保存 `form:` 引用，不读取本机工程或执行写入。

运行 `testos form-result RUN_ID --sha SHA --project .` 可离线复查明细。对同一计划下带原失败引用的连续表单复测，`comparison` 分别列出已转为通过、仍阻断、新阻断和未确认的原检查项。单项改善不能证明整份计划通过，仍须核对 `gate`、`recovery` 与缺失证据。

<a id="record-readback"></a>

## 总数对了，怎样核对每一条记录

只看总分 12，无法区分三条记录的分数是 2、3、7 还是 7、3、2。要检查结果页、接口和数据库是否把每个值配给了正确的记录，请使用逐条回读。此模式要求可复原的本机副本，带整数键和值的完整明细，不支持分页、虚拟列表、第三方服务或凭据。普通计划仍按原范围核对，不能由旧报告推断结果页明细正确。

### 准备预期

1. 沿用上面的本机副本和 `form-discover`。演示用最新的 [lifecycle.py](../testing/form_example/lifecycle.py) 放到隔离工程的 `harness.py`，示例种子为 `samples` 中的 (1, 2) 和 (2, 3)。脚本变更后需要重新核对来源。请勿修改已归档的原脚本。
2. 依据独立业务规则准备 [record-expectations.json](../testing/form_example/record-expectations.json)。示例中的 `source`、`role`、表名、主键、数值列须与来源相同，业务预期改变时更新 `revision`。每次新增分配一个新 `slot`，从 1 开始连续编号。修改和删除使用同一编号。只能删除本轮已新增且已修改的记录。每个计划 1 至 6 步。
3. `input` 指本次提交的整数，`expected` 指保存后应该读到的整数，两者可以不同。删除要求二者都为 `null`，读回时应找不到该键。逐步填写预期 HTTP `status`。规则文件不提供执行许可。请勿将系统当前输出、模型建议直接当作预期。
4. `result_table` 指结果页唯一可见的 HTML 表 ID。`key_index`、`value_index` 从 0 开始。表仅有一个 `tbody`，目标单元格是可见的纯整数文本，无嵌套、合并或隐藏。`api_rows` 是从已登记 JSON 根对象到完整明细数组的字段路径，`api_key` 和 `api_value` 选择每项的整数键和值。只支持至多 256 条记录。仅用公开的合成数据。

### 生成、核对和执行

在隔离工程中运行以下两条命令生成并预览。`$profileId` 和 `$fixture` 来自前面的来源与副本登记。

```powershell
testos form-plan --project . --profile $profileId --expectations record-expectations.json --export reviewed.json
testos form-check reviewed.json --project . --adapter harness.py --fixture $fixture
```

生成步骤时未执行提交。如果同时给出 `--step`，所有步骤、编号、输入都必须完全一致。核对计划、目标键、适配器、预期来源及每一步读写范围。仅在确认允许后，把本次预览的 `approve` 填入 `$approval` 再执行。

```powershell
testos form-check reviewed.json --project . --adapter harness.py --fixture $fixture --approve $approval
```

`result.checks` 以步骤号、读回时机、来源和指标命名。`1.after.page_records.target_sha` 为 `BLOCK` 表示第一次操作后结果页中目标记录不符合预期。`keyed_sha` 核对全部键值对，可发现其他行被误改。`present` 核对目标记录是否存在。已有工作流引用的 `record_review` 分开显示页面、接口和数据库的逐条核对结果，整体结论仍须查看 `gate` 和恢复状态。

起始状态无法核实时不提交。写入后若明细缺失、重复键或格式不明，结论为 `INCONCLUSIVE`，已确认的其他失败仍保留 `BLOCK`。后续未执行步骤为 `NOT_RUN`。再次验证需重审，修复后使用 `--original` 与 `--original-sha` 关联同范围的原始失败。详细边界见 [ADR 0068](adr/0068-record-readback.md)。

<a id="browser-case"></a>

## 检查文本保存与系统自动分配的编号

适用场景是本机可恢复的原生网页表单。开发者先登记**哪些页面能访问、什么数据允许改变、用哪些列核对保存结果**。系统查找真实控件、生成测试文本并核对页面与 SQLite。没有公开的可恢复副本或独立字段预期时，先做只读探索。

### 离线试跑

下面的 PowerShell 示例从仓库根目录开始，使用已安装 TestOS 和 Chromium 的环境。测试数据只在新目录中生成。先检查 [示例适配器](../testing/form_example/text.py)。适配器以当前系统用户身份运行，必须由项目方评审并确保没有外部副作用。恢复范围仅为 TestOS 的工作副本。

```powershell
$project = Join-Path (Resolve-Path .) ("work/notes-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $project
Copy-Item testing/form_example/text.py "$project/adapter.py"
$seed = Join-Path $project 'seed.sqlite'
$python = '.venv/Scripts/python.exe'
$cli = '.venv/Scripts/testos.exe'
# 本仓库若使用 work/browsers 中的 Chromium，请指定该目录
if (Test-Path work/browsers) { $env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path }
& $python -c "import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); db.executescript('CREATE TABLE notes(ref INTEGER PRIMARY KEY, content TEXT); INSERT INTO notes VALUES(5, 12345);'); db.close()" $seed
& $cli fixture-copy $seed --project $project
```

核对路径和摘要。每一步人工审批都只对本次预览有效。将下方占位文本换成实际输出，保留 ID 与摘要之间的冒号。

```powershell
& $cli fixture-copy $seed --project $project --approve '<digest>'
$survey = @('browser-survey','<fixture>','adapter.py','brief','writer','/notes','/add','/change/{id}','5','notes','ref','--field','memo=content','--project',$project)
& $cli @survey
& $cli @survey --approve '<survey.approve>'
$source = '<READY 的 ref>'
& $cli browser-result $source --project $project --export "$project/steps.py"
& $cli browser-run $source --project $project
& $cli browser-run $source --project $project --approve '<run.approve>'
& $cli browser-result '<运行 ref>' --project $project
& $cli browser-history --project $project
```

- 例子中 `brief` 是独立预期标识，`writer` 是适配器角色，`5` 是已知合成样本的编号，仅用于读取。`memo=content` 表示页面字段和存储列的对应关系。可重复给出 1–6 组。字段和路径不得包含凭据。数据为公开的短文本，适配器接受 `form_adapter` 的请求协议。
- 默认只新增并修改。演练删除时在第一次预览前给 `$survey` 追加 `--delete '/drop/{id}'`。只会删除本次创建并核对过的记录。若新建页需要经过菜单，重复使用 `--via '/menu'` 登记最多三个公开 GET。访问顺序从实际链接确定，遇到歧义停止。编辑页面通过列表上唯一对应记录的链接进入。
- 可选的 `--model` 使用现有 `TESTOS_VISION_URL`、`TESTOS_VISION_MODEL`、`TESTOS_VISION_KEY`。先看预览，再批准发送。最多两次，只包含固定说明、匿名可选动作和已观察的控件类型。模型只选检查顺序或停止。未启用时全程离线。检查与执行分别批准。当前仅核对了离线模型替身。
- `READY` 只表示生成了步骤。导出的 `submit(page, operation)` 为供评审和隔离夹具复用的 Playwright 提交函数，需要已完成页面加载、请求拦截和授权核对的浏览器。完整回放使用 `browser-run`。不执行模型或本地文件提供的任意 Python。结束码 0 还可能是预览或检查成功，必须同时读 `status`。运行结果 BLOCK 返回 1，未完成或证据不足返回 2。
- 同计划复测在预览与批准时都加 `--parent '<原运行 ref>'`。若返回 `review_layout`，用 `browser-repair '<原运行 ref>' --project $project` 预览只读重查，核对后追加 `--approve '<approve>'`。审查新位置，再用新来源单独预览和批准执行。旧报告不变。输入、数据或业务规则变更必须单独核对。
- 在真实 Git 工程根目录使用 `testos mcp --local-only --project . --measurement "browser:<运行 ref>"`，工具 `get_browser_result` 按固定摘要回读。中断后按本文 `fixture-reset` 流程处理。保留完整项目证据目录，包括源检查、步骤文件和工具审计。

仅支持无脚本、同路径提交的原生表单、正整数主键、可见且能定位到同一列表行的公开文本。GET 入口与服务端响应相互独立，忽略重定向位置。登录、异步保存、隐藏令牌、富文本、多租户以及未映射列不在本次结论内。[决策与回退](adr/0063-browser-case.md)

<a id="browser-setup"></a>

### 从页面生成配置

已有上节的受管副本和本机适配器时，可以省去手写 `memo=content` 和编辑路径模板。只接受受信任的本机适配器和公开合成样本。先核实 GET 无副作用，应用不能访问真实用户、外部服务或其他数据库。TestOS 只恢复自己的 SQLite 副本。

**先看入口。** 已知两条获准的链接时可以跳过这一步。以下命令沿用上节的变量。每次都先查看预览，再用这次返回的批准值执行。

```powershell
$spec = Join-Path $project 'read-scope.json'
$inspect = @('browser-setup',$spec,'<fixture>','adapter.py','--project',$project)
@{entry='/notes'; role='writer'} | ConvertTo-Json | Set-Content -LiteralPath $spec -Encoding utf8
& $cli @inspect
& $cli @inspect --approve '<入口预览的 approve>'
```

`REVIEW_LINKS` 只列出入口前 128 个链接中符合条件的本地路径。不会跟进链接。核对其中一条通向空白表单、另一条通向已知合成样本的编辑表单。无权限访问的链接不要加入范围。

**生成草案。** 两条路径的顺序不影响结果。填写独立预期标识、允许读取的表、键、列和样本编号。可选的 `captions` 只列出允许给 Agent 看的短标题，默认不公开页面文字。列名也会提供给 Agent，必须逐一审查。

```powershell
@{
    entry='/notes'; role='writer'; source='brief'; pages=@('/change/5','/add')
    table='notes'; key='ref'; columns=@('content'); sample=5
} | ConvertTo-Json | Set-Content -LiteralPath $spec -Encoding utf8
& $cli @inspect
& $cli @inspect --approve '<本次三个 GET 的 approve>'
```

核对 `DRAFT` 中的 `observed.rule`。系统以两页相同的控件名连接表单，以已知样本的独立列值验证字段。每列必须为非空且互不相同的文本。编辑链接只能有一个完整路径段等于样本编号。重名控件、隐藏字段、样本值不符、歧义或读取改库均停止。遇到 `INCOMPLETE` 先核对 `gap` 与恢复结果。检查失败不能直接继续执行。

**复核和执行。** 核对后生成标准的只读检查。拿到 `READY` 后才可以单独预览执行。运行只允许新增一条合成记录，再修改本次新增的记录。不会修改样本行或执行删除。

```powershell
$draft = '<DRAFT 的 ref>'
& $cli browser-bind $draft --project $project
& $cli browser-bind $draft --project $project --approve '<只读检查的 approve>'
$source = '<READY 的 ref>'
& $cli browser-run $source --project $project
& $cli browser-run $source --project $project --approve '<执行预览的 approve>'
```

**可选的 Agent 复核。** 在受信任的 Git 根目录用 `testos mcp --local-only --project . --measurement "setup:<DRAFT 的 ref>"`。只开放 `get_browser_forms` 和 `draft_browser_setup`。前者返回匿名页面和控件编号、是否已填、控件类型、必填状态、获准标题和列名。后者核对 `create`、`update` 两个页面编号和 `assignments` 中每个控件到列名的建议。不会调用应用或写入计划。可将建议的原始 JSON 对象作为 `--choice 文件` 交给 `browser-bind`，预览和批准都带上同一文件。只在证据足以独立确定唯一映射时允许继续。默认离线，不需要模型。

<a id="local-site"></a>

### 用配置接入本机服务

已有隔离服务的项目可在 `browser-setup` 的第三个参数使用项目根目录中的 `site.json`。沿用上节的范围文件、审批和 `browser-bind`、`browser-run`、`browser-result`。连接前先用 `fixture-copy` 建立副本，确认服务只使用返回的 `application_database`，无外部写入、后台任务、并发用户和其他存储。端口固定为本机 `127.0.0.1` 上的 HTTP 服务。操作人须核实端口所有者和数据库绑定。TestOS 无法由端口证明服务实际指向的数据库。

例如，有独立详情页的表格用以下配置。替换端口和副本编号，角色须与范围文件一致。完整样本见[三套公开页面配置](../scripts/oss_ui/local_sites.json)。

```json
{
  "port": 8123,
  "fixture": "<fixture-copy 返回的 32 位编号>",
  "role": "editor",
  "csrf": "csrfmiddlewaretoken",
  "detail": "/view/{id}",
  "listing": ["name", "identityNumber"],
  "require_labels": true
}
```

- 无隐藏防伪字段时省略 `csrf`。需要时只允许一个指名的隐藏防伪字段，随原表单与同一会话提交。其他隐藏字段均停止。
- 需要普通登录时指定 `login` 路径，仅向本次进程提供一次性合成账号的 `TESTOS_FIXTURE_USER` 和 `TESTOS_FIXTURE_PASSWORD`。每个获批阶段重新 GET 登录页并 POST 一次，仅接受自提交的单账号框、密码框、单提交按钮和可选防伪字段。要求 302 或 303 和更新的 Cookie，不跟随跳转。登录不应改库。预览的 `writes` 只计业务操作，登录单独列在 `effect`。会话建立不证明角色权限正确。
- 列表已显示所有值时省略 `detail` 和 `listing`。否则 `listing` 按可见顺序声明列表列名。详情链接与编辑链接必须在同一行，详情页须显示一行一个字段的标签和值，以冒号或制表符分隔。标签只忽略大小写、空白、连字符和下划线，必须与结果列一一对应。只读独立样本及本次新记录。
- 详情是标题、段落、表格或列表时，可以保留 `detail`，将 `listing` 替换为 `"learn_detail": true`。请核对预览中额外的样本详情 GET。样本各列须互异且非空，列表同一行至少能匹配一列，详情每一列恰好匹配一个完整可见文本块。检查草案 `observed.readback` 中的列表列名、标签顺序和字段位置后再批准。重复、缺失或布局变化时先检查样本与页面，再重新生成草案。旧配置的审批不包含这次额外读取。
- 用 `TESTOS_AXE_PATH` 指向经核验的 axe-core 4.10.3，默认使用 `work/ui-tools/node_modules/axe-core/axe.min.js`。设 `require_labels` 为 true 时，需在范围文件的 `captions` 中批准所有公开标题。名称缺失或与标题不符会阻断整体结论。未启用该判据时仍保留告警。
- Agent 可在 `draft_browser_setup` 增加 `order`，列出所有匿名字段编号各一次。保留每张表单内部的选择顺序，新增始终先于修改。将完整提议作为 `browser-bind --choice` 的输入。模型没有执行权。每次运行只允许新增一条再修改该条，实际输入前复核字段、标签告警、值和约束。业务回读检查声明的列及其他记录，验证结束后恢复副本。若中断，停止服务并按上节 `fixture-reset` 复核恢复。

<a id="model-directed-text"></a>

### Model-directed text submissions

Start with a trusted adapter, a disposable SQLite copy and an approved
`browser-survey` from the preceding example. For desktop use, set
`$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path "$desktop/modules/browsers").Path`
before surveying, where `$desktop` is the unpacked application directory.
Use the same Python and Playwright versions, project, evidence home and Chromium
path for execution. A moved executable requires a fresh survey.

On desktop, open **新建测试 → 联合验证**, choose the local project and select
**连续表单验证 → AI 文本表单**. Choose a reviewed survey and enter only a fictional
goal suitable for the configured model. Check the destination and outgoing fields.
Confirm once to draft, inspect the samples and bind the plan. Review each mapped
field, adapter, model limit and fixture under **预览并执行** before authorizing
writes. Use **重新核对证据** in the result to read back the saved checks.
Web can save the opaque `text:` reference. Execution requires the originating
project and matching model profile on desktop. Regenerate a draft if the profile
changes, including when switching between CLI and desktop profiles.

The CLI uses `TESTOS_VISION_URL`, `TESTOS_VISION_MODEL` and `TESTOS_VISION_KEY`.
Keep secrets out of commands, goals and evidence. Substitute each approval only
after reviewing its corresponding preview. A draft alone grants no write access.

```powershell
$goal = 'Create one fictional record, edit it once and check that both changes persist.'
& $cli browser-plan $source $goal --project $project
& $cli browser-plan $source $goal --project $project --approve '<proposal.approve>'
$plan = '<text:... from workflow>'
& $cli browser-run $plan --project $project
& $cli browser-run $plan --project $project --approve '<execution.approve>'
& $cli browser-result '<run ref>' --project $project
```

The model can propose creating one record and optionally editing it once. It can
choose pending fields or stop at any turn. Only the user can authorize execution.
The browser validates
each field and the entire form before offering submission. TestOS independently
checks the new server-assigned row and the listing before an edit can begin.
Only the managed SQLite file is restored. Use a disposable application without
external effects. Execution can use at most one call per field plus one per form.
Model failure stops the run. Use the existing `fixture-reset` procedure after an
interruption. Never reuse a consumed approval.

To recheck the two retained local trials without new calls or submissions, run
these commands from the original checkout with its original evidence directories.

```powershell
& $python scripts/oss_ui/check_directed.py --recheck work/w64/w84-first-upstream
& $python scripts/oss_ui/check_directed.py --recheck work/w64/w84-first-silent
```
