# 本地专业测试

适用于本机可信、可复位、只含公开样本的隔离服务。本轮只支持 `http://127.0.0.1` 加 1024–65535 端口。不要填写账号、私有网址、生产数据或真实客户内容。GET 也可能触发副作用。预览只核对配置和本机依赖，不访问被测服务。执行前请确认目标、读写影响、截图、负载、测试时间及恢复方式。

如需验证表单提交后的实际数据，见[本地表单验证](local-form.md)。这条专用 CLI 路径只运行经批准的本地测试适配器，沿用受管副本和恢复检查。

## 在桌面工作流中使用

打开本轮便携包中的 TestOS.exe，保留旁边的 runtime 和 modules 目录。先在「驱动中心」检查 Chromium 和 k6。浏览器随包提供，k6 需要本机可用的安装或已核验的驱动中心版本。以下操作只接入已启动的本机隔离服务。

### 单独测量延迟或稳定性

1. 在「新建测试」选择「性能测试」。填写具体 GET 地址和公开的响应关键字。要用 Agent 查阅结果，运行前展开「关联本地工程」，选择原 Git 根目录。
2. 选择恒定、阶梯、渐增、突发或稳定性。并发上限 5，变动负载至少 2。峰值 4–30 秒。稳定性单段最长 1800 秒，可选 1–4 段。审批页会列出过渡阶段和预计时长。每段重新启动 k6，不能把四段拼成一次无间断观测。
3. 不清楚指标时将 P95 留空。确认后在「执行日志」查看请求数、P95、响应检查和证据。有效采样、所有响应达标但未设置延迟目标时，延迟显示 NOT_ASSESSED，整项为 INCONCLUSIVE。失败或无效的样本需单独核对。此项不批准发布。
4. 测量期间保持应用打开。停止工作流可以阻止后续节点，已经派发的测量仍可能继续。旧版快速测量保留自定义失败率和必填 P95，团队回归仍沿用已审批场景。

### 在一次运行里核对页面、接口、负载与数据库

1. 选择「新建测试 → 联合验证」，选择工程根目录。引导配置适用于可复位控件、返回顶层数组字段的 JSON 接口和根目录内的小型 SQLite 测试库。使用可丢弃的隔离数据。普通测试库不会自动复位。
2. 填写本机服务地址、入口路径和必要的静态资源，点击「扫描工程并预览」。扫描不访问页面。发现唯一合适的 OpenAPI 数组字段时会建议路径与字段，请自行核对。点击「确认访问并发现控件」才会访问已列出的本机范围。遇到缺口时核实资源、修改入口或导入完整计划。候选动态文字默认参与核对。
3. 填写 GET 路径、数组字段、数据库文件、表名和预期行数，再填写负载路径、响应关键字和可选 P95。引导模式检查数组长度和表行数一致、前后行数不变，负载为 1 位虚拟用户、5 秒。若需多条 API、合计、按键比对、受管副本或进程观测，选择「导入或编辑计划」并载入经审查的 verify.json（最多 64 KiB）。受管副本需另填 TestOS 创建的编号，计划使用 working.sqlite。
4. 点击「保存到节点 → 预览并执行」。展开完整计划核对页面、资源、动作、请求、判据、负载和数据库影响后再确认。上游异常会阻止后续检查，NOT_RUN 不能解释成通过。执行日志会分开给出观测、阻断、未测和恢复状态。
5. 在执行日志展开「复核证据与 Agent 接入」，点击「重新核对证据」。只有工程、结果与摘要匹配，且运行前已选择可识别的 Git 根目录，才显示只读 MCP 启动参数。此功能需要同版本的 TestOS CLI 及 MCP 可选依赖。可使用开发工作区的绝对路径指向 .venv/Scripts/testos.exe，并在被测 Git 工程的根目录运行。

### Agent 的只读权限

以下配置各自只开放一个工具，不包含发起运行的权限。项目根和结果由操作者传给 MCP 服务，工具不接收模型指定的目录、编号或新目标。将命令及参数填写到支持标准输入输出的 MCP 客户端中。单独在终端启动时会等待客户端消息。

```powershell
testos mcp --project . --local-only
testos mcp --project . --local-only --verification <id> --verification-sha <sha>
testos mcp --project . --local-only --measurement load:<id>:<sha>
testos mcp --project . --local-only --measurement series:<id>:<sha>
```

第一种仅返回工程统计及规划缺口。另三种核对单次联合验证、单次负载或分段测量。使用同一系统账户与证据位置。需要复测原失败时按下文单次授权流程操作。桌面生成的原始计划绑定浏览器路径，在本机 CLI 与复测进程中将 PLAYWRIGHT_BROWSERS_PATH 指向原便携包的 modules/browsers，使用相同的 k6 可执行文件、服务地址和数据库。环境变化后无法匹配原审批时应重新审查。不得通过修改记录绕过检查。

## 从陌生项目开始

在项目根目录运行第一条命令即可。后续示例假定手头有获准的本机隔离服务。`--out` 只接受新建的目录。不提供它时仅显示 JSON。扫描不执行项目代码、不安装依赖、不发起网站请求。

```powershell
uv run testos plan-local .
uv run testos plan-local . --origin http://127.0.0.1:8200 --out draft1
uv run testos ui-tour --plan draft1/ui.json
```

- `inventory.module_types` 表示读到的模块清单。`languages` 和 `source_detected` 表示实际读到的源码类型。只带编译产物时可能有清单而没有源码。`tests` 是检测到的测试文件数，并非执行数量。`execution=NOT_RUN` 表示仍在规划。
- 初次自动查找 `openapi.json` 或 `swagger.json`，最多展开四份。多份文档用 `--openapi 文件名` 选择。只从 OpenAPI 3 内联字段生成最多八步 GET 草案。文档缺失或不适用时，可用 `--api api.json` 指定已审查的同源计划，示例见下方 API 一节。两个参数互斥。
- 按需调整 `ui.json` 的页面和静态资源白名单。看过预览并确认影响后，重复第三条命令加 `--approve <审批摘要>`。首次发现缺资源时先人工修正白名单再重新预览。下一步使用这次输出中的证据目录和**报告摘要**，不能用审批摘要代替。模型不会代替操作者确认。

```powershell
uv run testos plan-local . --origin http://127.0.0.1:8200 --tour <发现目录> --tour-sha <报告摘要> --api api.json --checks checks.json --out draft2
uv run testos verify-local draft2/verify.json --project .
```

只有已核验、没有缺口的同源发现记录才会建议可逆操作，每页最多一项，不自动提交表单或加入新资源。`checks.json` 须含 `load` 与 `unchanged`。有可用 UI 动作和 API 检查才会生成 `verify.json`。若缺失，先看 `gaps`、`discovery` 和实际生成的文件。`verify-local` 默认预览，在核对合并后的检查项和写入影响后再用其自身的 `--approve <digest>`。使用受管副本时，预览和执行都要加同一个 `--fixture`。

### 处理动态文字

`discovery.dynamic_candidates` 只标注位置和格式。核实确实是与验收无关的时钟、耗时或随机标识后，可在组合计划的 `ui` 或独立 UI 计划中添加下列字段。保存后重新预览审批。

```json
{"dynamic_text":[{"path":"/","tag":"footer","ordinal":0,"kind":"duration"}]}
```

`ordinal` 从 0 开始，按页面中的同名标签计数。支持 `time`、`small`、`span`、`footer`、`output` 上的唯一直接文本，格式限 `clock`、`duration`、`uuid`，每个计划至多六处。保持字段值、周围的业务数字和其他文字一致才可能确认复位。缺失或位置不明确时保留缺口。截图基线仍展示全部差异。订单时限、业务编号等需要验收的值请勿加入。

## 先测量

在仓库开发环境中使用 `uv run testos`，已安装命令的机器可直接用 `testos`。指定已安装的 k6，或让驱动使用已有引擎。以下示例假设本机 8200 端口已有测试服务。请把路径和标记换成自己的公开检查项。

```powershell
uv run testos performance http://127.0.0.1:8200/status --contains ready
```

检查预览后，重复原命令并附加 `--approve <digest>`。修改目标、负载或引擎后重新预览。检查标记按区分大小写的子串匹配。需要精确 JSON 语义时用下面的 API 检查。输出中 `id` 与 `sha` 用于以后核对记录。默认项目是当前目录，所有相关命令均可指定 `--project`。

| 参数 | 含义 |
| --- | --- |
| `--profile steady` | 固定负载，默认 1 名虚拟用户，峰值采样 6 秒 |
| `--profile step` | 逐级增加用户，在中间级别停留，随后降回 1 人 |
| `--profile stress` | 从 1 人逐渐增加到指定峰值，再降回 1 人 |
| `--profile spike` | 快速升到指定峰值，再降回 1 人 |
| `--profile soak` | 持续观测，须显式指定较长时长，最多 1800 秒 |
| `--users` 和 `--seconds` | 1–5 名虚拟用户，变负载至少 2 人。一般峰值窗口 4–30 秒。预览中另列全程时长。每轮 GET 后等待 1 秒 |
| `--p95-ms 500` | 可选，测量窗内 P95 必须小于 500 ms。示例值没有客户批准效力 |

每个测量窗内的成功响应须为 2xx 且含所选标记。没有延迟目标时，响应可以合格，延迟保持 NOT_ASSESSED，总体为 INCONCLUSIVE。错误响应仍能阻断。样本或参与者不足、负载发生器过载、证据冲突、取消或运行失败不能给出合格结论。磁盘可用空间低于 128 MiB 或采样文件超过 96 MiB 时请求停止。停止检查为轮询，短暂越限有可能发生。

```powershell
uv run testos performance-result <id> --sha <sha>
uv run testos performance-result <id> --sha <sha> --baseline <earlier-id> --baseline-sha <earlier-sha>
```

同计划可查看 P95 的毫秒变化与错误率的百分点变化。两个短窗口不适合推断容量或发布。虚拟用户数量也不能代表独立账号或同时在途请求数。

### 长时稳定性检查

沿用上面的 performance 参数，加上 `--profile soak --users 1 --seconds 1800` 可在确认后观察 30 分钟。运行前停止其它重负载任务。新报告的 `timeline.windows` 显示每分钟的请求数、完成检查数、失败数和 P95。最后不足 4 秒合并到前窗。检查完成时间可能晚于请求完成时间，跨窗时两者计数会不同。`max_gap_seconds` 含首尾空档。空窗标为缺证。没有延迟目标时不会据此判定性能达标。

`timeline.generator` 给出负载机 CPU 峰值、超过限制的最长连续时长和结束时刻。比如连续超过 80% 达 10 秒时，即使服务响应全部符合预期，这次测量仍无效。保留原件并换用空闲机器复跑。回查新记录需要完整的 `points.json` 和 `generator.json`。旧记录不补造采样。若要运行内置的临时回环服务，用下文的独立脚本。

### 分段观测和复核

```powershell
uv run testos performance http://127.0.0.1:8200/status --contains ready --profile soak --seconds 1800 --users 1 --segments 4
uv run testos performance-series --expected 2 --part <第1段ID>:<摘要> --part <第2段ID>:<摘要>
```

第一条仅预览。`--segments` 允许 2–4 段，整组摘要固定段数和单段计划。确认后用同一条命令加 `--approve <digest>`，每段重新启动 k6 并复核引擎和计划，遇到失败或无效测量停止。无性能目标但响应正确时可继续收集。进程退出后不自动续跑。

第二条示范核对两段，复核四段时用 `--expected 4` 并按时间顺序列出四个 `--part`。中断时保留原期望段数，不能缩小范围以获得通过。数据来自原始 k6 采样和负载机记录，只能证明所列记录的观测结果。`between_runs_seconds` 是执行记录间隔，`between_windows_seconds` 是采样窗口间隔，`between_requests_seconds` 是前段最后一个请求完成到下段第一个请求完成的间隔。间隔不计入观测时长。`complete` 表示按要求收齐有效记录，性能是否达到目标另看 `gate`。不要把四段各半小时写成无间断的两小时。

## 检查 API

`uv run testos api-check openapi.json --openapi` 只生成候选和缺口。当前读取 OpenAPI 3 JSON 的内联 GET 200 顶层必填字段类型。引用、鉴权、复杂参数和写入须另行处理。选择最多 8 步并写明本地源及预期。下面示例保存为 `api.json`。

```json
{
  "origin": "http://127.0.0.1:8200",
  "steps": [
    {"path": "/start", "fields": {"id": "integer"}, "expect": {"item": "green"}},
    {"path": "/item/{id}", "previous_id": "id", "allowed_ids": [6, 7], "same": ["id"]},
    {"path": "/none", "status": 404, "expect": {"present": false}}
  ]
}
```

运行 `uv run testos api-check api.json`，复核后追加 `--approve <digest>`。前一响应的数字 ID 必须在白名单内。失败或缺证时后续项标为 NOT_RUN。计划和结果留在本机，以相同摘要复测会生成新记录。检查不接收自定义请求头、查询串、登录会话或重定向，结果保留错误字段与响应状态，不保存原始响应正文。

## 同时验证行为和存储结果

`verify-local` 适合验证一组只读动作前后，数据库行数和某个整数列的总量保持不变。示例应用有可展开的 `details[data-testid=books]`，两个 API 均应返回包含 ready 的结果。`catalog.sqlite` 位于项目根，有两条记录，合计为 5。此业务规则来自本例的输入。

```json
{
  "ui": {
    "origin": "http://127.0.0.1:8200",
    "pages": ["/"],
    "views": ["desktop"],
    "pixels": true,
    "toggles": [{"path": "/", "test_id": "books"}]
  },
  "api": {
    "origin": "http://127.0.0.1:8200",
    "steps": [{"path": "/catalog", "expect": {"status": "ready"}}]
  },
  "load": {"path": "/available", "contains": "ready", "seconds": 4, "p95_ms": 2000},
  "unchanged": {"file": "catalog.sqlite", "table": "books", "rows": 2, "column": "copies", "total": 5}
}
```

1. 准备独立服务和可重置的数据副本，保存为 `verify.json`。确保已安装 Playwright、Chromium、k6 和相应驱动。可额外声明 `observe_pid` 为已知测试服务进程号，采集各步骤边界的 CPU 时间与驻留内存。
2. 运行 `uv run testos verify-local verify.json`，检查后附加 `--approve <digest>`。浏览器和 API 必须同源。只允许已列出的页面、资源和交互。组合检查使用固定负载，保留截图。确认测试页可截图。
3. 先检查数据初态，再按浏览器、API、负载的顺序执行。在各环节核对数据。初态不符不会发出测试请求。出现异常后保留原记录，在隔离环境复位后重试。数据库文件或进程更换需要重新批准。只读检查限普通 SQLite 表、回滚日志模式、单文件不超过 64 MiB。相同行数和总量不能排除行间抵消或延迟写入。
4. 运行 `uv run testos verification-result <id> --sha <sha>` 复核已保存的结果。若需通过 Agent 查阅，在受信任的 Git 项目根使用 `uv run testos mcp --project . --verification <id> --verification-sha <sha>`。新增工具 `get_local_verification` 仅返回本次摘要，不接受模型传入新目标。
5. 执行和回读退出码为 0、1、2，分别指范围内通过、阻断、无法判定。预览成功也返回 0，请检查 PREVIEW 标识。所有本机结论保留 `release=UNDECIDED`。报告目录在当前用户的 `.testos/projects` 下，或由 `TESTOS_PROJECT_HOME` 指定。复查时沿用原项目和证据根。

### 同时核对 API 数值和数据库

下面的 `checks.json` 用于演示两个不同的核对。假设第一个 GET 返回 `data.items` 列表，每项含整数 `units`。先确认该列表按业务约定应覆盖整张表。若返回的是分页数据，不能直接拿一页合计与全表对比。

```json
{
  "load": {"path":"/status","contains":"ready","seconds":5,"p95_ms":2000},
  "unchanged": {"file":"catalog.sqlite","table":"items","rows":2,"column":"units","total":5},
  "consistency": {
    "key_column":"id",
    "matches":[
      {"step":1,"path":["data","items"],"operation":"length","database":"rows"},
      {"step":1,"path":["data","items"],"operation":"sum","field":"units","database":"total"}
    ]
  }
}
```

`step` 从 1 开始。`operation` 可取 `integer`、`length`、`sum`。缺字段、错误类型、超出范围时保留 INCONCLUSIVE，确有数值偏差则 BLOCK，两种情况都会在负载前停止。只记录公开的数值及核对结果。可单独选择 `key_column` 或 `matches`。指定唯一整数键时，审批固定每行的键与值摘要，即使行数和总量没变，也能在检查点发现行间数值互换。仅适用于最多 10000 行的小表。受管副本请把文件名换为 `working.sqlite`。示例中的时延阈值仅用于演示。

## 让 TestOS 恢复测试副本

仅适用于可丢弃的 SQLite 测试环境。先停止所有写入，确保种子使用回滚日志、没有未处理的日志文件，只含可公开数据。确认测试服务不会访问真实数据或其它持久化系统。

```powershell
uv run testos fixture-copy .\catalog.sqlite --project .
uv run testos fixture-copy .\catalog.sqlite --project . --approve <copy-digest>
```

1. 将隔离服务的数据库设置为返回的 `application_database`。核对服务连接的是这个文件。TestOS 不会自动修改应用配置。服务还在使用原库时不要继续。
2. 将上述 verify.json 的 `unchanged.file` 改为 `working.sqlite`，其余行数、合计等按经确认的项目规则填写。执行 `uv run testos verify-local verify.json --project . --fixture <fixture>`，核对预览后附加 `--approve <digest>`。
3. 先看执行结果，再看 `recovery`。RESTORED 表示已恢复副本，UNCHANGED 表示镜像未变。即使恢复成功，原数据错误仍为 BLOCK。FAILED 或 NOT_STARTED 需要检查副本、占用和中断记录。未指定副本时沿用原只读统计路径，UNMANAGED 表示 TestOS 不负责复位。
4. 异常退出后先停写，再用 `uv run testos fixture-reset <fixture> --project .` 预览。认可丢弃副本上的变更后附加 `--approve <reset-digest>`。若出现新写入、文件替换或快照损坏，停止并查明原因。不要删除恢复标记。无法信任副本时保留原件、另建隔离环境并重新批准计划。

## 让开发助手复测一次

仅对证据完整、复位正常的 BLOCK 发放授权。未受管的项目仍由操作者复位。以下命令在同一个受信任的 Git 根目录执行。`id` 与 `sha` 均来自原失败记录。

```powershell
uv run testos approve-retest <id> --sha <sha> --project .
uv run testos approve-retest <id> --sha <sha> --project . --approve <approval_digest>
```

操作者应先审查完整计划、目标服务、浏览器交互、截图、负载、数据库和风险。第二条会生成有效期 10 分钟的一次授权。将返回的 `grant` 用在下面两种启动方式中的一种。保持项目目录、工具版本、`TESTOS_PROJECT_HOME` 和执行环境一致。不要把凭据或授权值发给模型。需要 MCP 时安装 testos-cli 的 mcp 可选依赖。

```powershell
uv run testos mcp --project . --verification <id> --verification-sha <sha> --retest-grant <grant>
```

在客户端中把这条命令作为本地 stdio 服务，使用只允许访问上述工具的会话。调用 `get_local_verification` 读取失败摘要，开发者或助手在允许的编辑范围内修复后调用 `retest_local_verification`。两者都没有参数。不能改计划、授权或目标。查询原失败仍返回原结果。复测结果有独立的 `id` 和 `sha`，可以用 `verification-result` 重新核对。

不使用 MCP 时，在修复后直接执行 `uv run testos retest-local <id> --sha <sha> --project . --grant <grant>`。两种方式共享消耗记录。重启客户端不能重用授权。若处理结果丢失，先查询回执。执行异常不自动重试，需单独审批。自动恢复范围和信任边界见 [ADR 0052](adr/0052-local-recovery-and-retest.md)。

### 复测中断后查结果

```powershell
uv run testos retest-status <原失败ID> --sha <原报告摘要> --project . --grant <一次授权>
```

带有单次授权的 MCP 服务继续调用 `get_local_verification` 即可。顶层 `gate` 始终描述原记录，`retest.state` 和 `retest.gate` 描述这次授权对应的复测。未绑定授权的只读工具不返回复测状态。离线读取不会消耗授权、重复测试或自动改判。

| 状态 | 如何处理 |
| --- | --- |
| AVAILABLE | 未见消耗记录，仍需在有效期内由执行器核对范围 |
| EXPIRED | 未消耗且已过期，操作者重新核对范围 |
| CLAIMED_UNKNOWN | 已领取但无完整回执，先等待并再查。确认进程和复位状态前不要另行运行 |
| FAILED | 已消耗，执行失败。先排查执行环境 |
| UNVERIFIED | 记录损坏、缺失或不匹配，保留证据复核 |
| COMPLETED | 查看复测自己的结论和复位状态。完成也可能是 BLOCK 或 INCONCLUSIVE |

[兼容和中断恢复](adr/0053-local-verification-evidence.md)涵盖上述五类变化。

## 在本机复现实验

仓库已安装依赖并设置 `K6_BIN` 和 `PLAYWRIGHT_BROWSERS_PATH` 后，下面的测试会自行启动临时服务和数据库，无需准备真实网站。

```powershell
$env:TESTOS_LOCAL_LOAD_E2E = '1'
$env:TESTOS_RUN_GUI_INTEGRATION = '1'
uv run python -m pytest -q tests/unit/test_local_api.py tests/unit/test_local_load.py tests/unit/test_local_observer.py tests/integration/test_local_load_e2e.py tests/integration/test_local_verification_e2e.py tests/unit/test_local_fixture.py tests/unit/test_local_retest.py tests/unit/test_local_soak.py tests/integration/test_local_retest_e2e.py
```

以下脚本要求使用已安装 TestOS、MCP、Playwright、psutil 和 k6 驱动的仓库虚拟环境。先将 K6_BIN、PLAYWRIGHT_BROWSERS_PATH 设为本机已有安装。每次运行使用新目录，两个脚本分开运行。默认不连接外部模型。

```powershell
.\.venv\Scripts\python.exe -I -B scripts/check-local-soak.py work/soak-trial
.\.venv\Scripts\python.exe -I -B scripts/check-local-agent.py work/agent-trial
.\.venv\Scripts\python.exe -I -B scripts/check-local-agent.py work/agent-trial --recheck
```

第一个脚本包含 30 分钟单用户测量和每 15 秒一次的临时服务进程采样。加 `--segments 4` 可让同一个临时服务依次接受四次独立测量。该采样脚本会保留无效段，结束后统一报错。实际产品的多段命令则在首个无效段停止。第二个脚本通过标准输入输出协议运行本机对照。第三条只复核既有记录。可对已存在的目录重复运行。仅在操作者另行允许付费会话后，第二个脚本才可在新目录加 `--codex` 调用一次真实客户端。另加 `--confirm-receipt` 时还要求客户端复测后再读取一次已保存的回执。脚本自动批准的范围只含本次新建的虚构测试，额外提供的单字段编辑工具不属于产品。`client_events=REVIEW` 时需继续复核，不能用复测通过抵消异常事件。

[验证记录](implementation-status.md#w4-professional) · [协议和回退](adr/0051-local-professional-testing.md) · [审计](professional-audit-20261220.md)

<a id="pilot-w58"></a>

## 复查本机客户端与开源应用预实验

以下命令使用本机已有的 `work/w58`，不启动外部会话，不发送请求。保留原目录位置，项目路径和副本身份参与指纹核对。记录留在本机，不随仓库分发。

```powershell
.\.venv\Scripts\python.exe -I -B scripts/check-local-agent.py work/w58/client1 --recheck
.\.venv\Scripts\python.exe -I -B scripts/check-local-agent.py work/w58/client2 --recheck
.\.venv\Scripts\python.exe -B scripts/logic_pilot/service_policy.py work/w58/policy
.\.venv\Scripts\python.exe -B scripts/logic_pilot/replay_datasette.py work/w58/oss4 --policy work/w58/policy
```

查看 `client_events` 和 `scope` 两项。REVIEW 表示客户端事件仍待复核，即使已证实原失败和同计划复测通过也要保留。额外事件仅记录类别和出现顺序，不推断具体工具内容。预实验中的 `read_gate` 只描述读取过程。查看 `write_coverage` 确认写操作是否实际执行。任何核对失败先保留记录，再检查环境、事件和证据。禁止把一次复测的 PASS 当作发布授权。

需要从已有冻结样本重新做本机验证时，在安装了驱动的环境中使用以下命令。指定全新输出目录，应用仅监听临时回环端口。脚本自动批准新建的虚构数据副本和固定读取计划，不能指定外部网址或业务库。它会产生本机截图、15 份验证记录和少量负载，结束后停止服务。重跑产生新指纹，不做跨轮性能比较。

```powershell
$env:K6_NO_USAGE_REPORT = 'true'
.\.venv\Scripts\python.exe -B scripts/logic_pilot/check_datasette.py work/w58/another-run --python work/w58/datasette-env/Scripts/python.exe --policy work/w58/policy
.\.venv\Scripts\python.exe -B scripts/logic_pilot/replay_datasette.py work/w58/another-run --policy work/w58/policy
```

准备环境需在单独的 Python 3.12 环境中安装 Datasette 0.65.1、setuptools 80.9.0、click 8.1.8、httpx 0.28.1，完整清单在本机 `work/w58/versions.txt`。本机的浏览器和 k6 路径沿用上节设置。该预实验只改动应用模板副本上的样式缓存参数与查询计时文本，故障只在回环适配器中注入。若只做一次正常对照可加 `--smoke`，不计作完整对照。`service_policy.py` 只有显式使用 `--codex` 并提供新目录才会调用一次付费客户端生成新样本，必须另获授权。既有授权已用完。

## W4.P10 同等工具对照的准备条件

**当前 NOT_RUN**。此前的三组逻辑补测、带答案的回放和本机故障注入均不计入本次对照。[正式盲测要求](benchmark.md)保持不变。

| 组 | 固定输入以外的条件 |
| --- | --- |
| A | Codex 原生工作方式和项目自带测试 |
| B | A 加通用测试方法说明 |
| C | B 加同版本的 Playwright、HTTP 客户端、k6、SQLite 只读统计和资源工具，由 Agent 直接组织 |
| D | 与 C 相同的工具、方法和机器，另提供 TestOS 的计划、执行、证据和复测入口 |

1. 样本保管人准备至少两个未参与开发的授权项目、干净对照、单缺陷版本与修复版本。保管标准答案，预先冻结业务要求、允许操作、数据隔离、复位检查和失败判据。已用的图书、Vuex、FastAPI、订单、Datasette 与库存策略示例排除。
2. 实验负责人在运行前固定 TestOS 提交、模型版本、每组工具集合、技能文本、最大费用、令牌、时限、每轮负载与人工干预规则。四组同预算，采用随机次序和全新会话与工作目录。预算和目标许可留空时不得启动。首轮计入环境配置、测试编写和接入时间。
3. 每组独立保留测试资产，统一重放三次，另记录下一版本复测耗时。不得给后续组看前组结果。超时、环境失败和授权不够单列，保留尝试费用。
4. 独立复核人按匿名证据确认缺陷。分别记录已知缺陷检出数与分母、独有检出、漏检、干净对照误拦、可复现次数、原始证据、复位结果、人工分钟、等待时间和费用。未知问题另行复核。仅比较已验证结果，报告双向差异，主要看 D 对 C 的差异。证据不足时保留未知。

进入条件为独立交接和新增会话预算都已确认。首轮不得复用旧模型授权。
