# 用 Codex、WorkBuddy 或 OpenClaw 调用 TestOS

## 第一次使用

在已安装 TestOS 的本机，进入获准检查的项目目录。先用简报查看当前状态和可选操作。

```sh
testos assist --project . --brief
```

首次调用会创建本机连接并记录审计信息，不提出计划、不执行测试。使用 MCP 的助手可调用 `inspect_project` 并传入 `{"brief":true}`。已有连接也可在同一仓库子目录用 `testos assist --resume --brief`。

MCP 助手可以把选中操作的 `pick` 原样作为 `propose_test_plan` 的唯一参数。也可沿用之前的显式参数。需要补充流程步骤等信息时，先查看完整的 `guide`，用显式参数提交草案。选项变化或无法唯一匹配时重新发现。选项编号只用于定位草案，审批时仍需核对实际目标、文件、测试和业务预期。

若连接中断，先调用 `test_result`。看到 `CLAIMED_UNKNOWN` 时不要重试。`awaiting_receipt` 表示尚未取得审计回执，进程可能仍在执行。`unaudited_result` 表示已有结果文件但缺少对应审计，`missing_claim` 表示发现了后续文件但缺少授权使用记录。请保留目录，核实执行进程、实际写入和恢复状态。结果文件单独存在不能证明完成。

可在本机检查普通连接或 `relay` 返回的交接目录。下例的 `planner` 和目录应换成实际返回的 `next_role`、`profiles`。

```sh
testos check-connection --project .
testos check-connection --project . --client workbuddy --role planner --profiles "<profiles>"
```

`READY` 表示本机配置和工具列表匹配。交接配置缺工具、工具过多或角色对应的授权已变化时停止，重新运行 `relay`。本机检查不会登录客户端、调用模型或消费授权。

1. 先看 `focus.state`、`focus.action` 和 `focus.recovery`。上次执行状态未知时先核对副作用和恢复情况。已完成时先读 `test_result`。简报里的 `history.latest` 仅代表最近一份可核验的历史记录，`history.recurring` 最多列三项曾复发的故障，是否已修复要查对应回执。
2. 需要选测时，让助手按需求核对 `guide.actions` 的权限、成本、证据和恢复条件。简报最多给八项。`total_actions` 更大、需要填写步骤或缺少依据时，请用 `--describe` 或不带参数的 `inspect_project` 展开，不要猜。
3. 让助手用选项的 `pick` 申请草案。看到 `review-next` 后，由你执行 `testos review-next --resume --run`，核对范围后决定是否批准。修复后按下文使用原失败回执复测。简报、历史成功和助手建议都不会授权执行。

联合核验失败时，诊断中的 `sources` 指明出错环节，`positions` 按原因列出已批准操作在清单中的序号，从 1 开始。例如 `{"cache":{"mismatch":[2]}}` 表示缓存里第 2 项的结果不符。重复出现时序号只列一次，次数以原始计数为准。未知操作不分配序号，观测窗口不完整时不能推断丢失。旧回执可能只有分类，不据此推断具体位置。

### 少一次往返的复测

如果用户已经明确要跑默认项目测试，可直接调用 `propose_test_plan`，参数为 `{"objective":"project"}`。仍须检查本次实际选择和遗漏的范围。目标不明确时先用 `inspect_project`。本机审核并执行后，助手要读结果且有复测意图时可调用 `propose_retest`，传入 `{"include_result":true}`。

- `result` 是已核实的结果。只有 `BLOCK` 才附带原失败和复测建议。出现 `RECOVERY_REQUIRED` 要先核实恢复。助手无权批准、执行第二轮或代替用户授权。
- 修复后由操作人另行审核复测。用 `test_result` 核对 `parent` 和原始 `receipt`。只读复核始终使用 `test_result`。原来的无参调用仍可用。
- `analyze_changes` 中，`changed_failed_test` 表示有历史失败的同一份测试文件通过静态依赖或已记录的运行依赖关联到本次变更。`matched_tests` 使用本次清单中从 1 开始的序号。测试文件内容变化后原定位失效。未知依赖和无效历史仍需保守检查。

### 跨系统时序和事务重试

经确认，同一笔操作应当先写入数据库，再进入后台任务记录，且两次首次可见的间隔应不超过 1 秒时，可用以下命令预览新规则。示例使用 PowerShell 和虚构输入。

```powershell
testos delivery-plan --project . --operations '[[1,17],[2,23]]' --deadline-ms 5000 --handoffs '[{"source":"database","target":"worker","max_lag_ms":1000}]'
```

确认预期和预览后，原命令追加 `--approve <digest>` 只会新建规则包。执行和采集须单独批准。可选来源为 `database`、`message`、`cache`、`worker`。最多 6 条不同的有向规则，不允许循环，单条时限不能超过整体观察窗口。若还要限定不同操作的先后，使用 `--precedence '[[1,2]]'`。每路必须使用同一个相对时钟。无法区分先后时保留 `INCONCLUSIVE`，不得把轮询间隔作为真实服务延迟。

实时采集返回 `observation_gap` 时，`sample` 是出现过长间隔的采样序号，`gap_ms` 和 `limit_ms` 分别是实际间隔与原上限。先查观察器和本机负载。原窗口不能补点，需重新审核并采集完整的新窗口。

在 `recovery_trace` 的 `reference` 中设置 `"retry_workers":4`，并使用启用 `retry` 的候选策略，可在一次性 SQLite 副本上对每个断点重放同一笔事务。未指定时保持原有单次重试行为。先核对断点状态，再核对重试完成数、尝试重叠、余额、流水和清理。并发不足或证据缺失不能判为通过。

## 从项目中选择能力

在项目目录执行 `testos assist --project . --describe`，或通过 MCP 调用 `inspect_project`。由调用方模型根据用户目标选择 `guide.actions` 一项。先阅读依据、前置条件、所需输入、权限、资源、证据和恢复方式。成本描述的是资源类别和单次授权上限，实际时长和请求预算以审批预览为准。缺失方法说明时先核对具体计划。

- CLI 传 `testos assist --project . --pick <该项的 pick>`。选择令牌绑定当前连接和选项描述，选项变化后重新发现。MCP 将相同选项的 arguments 交给 `propose_test_plan`。两者都不能签发授权。
- 收到 `supply_recipe` 时，查阅 `guide.journey.inline` 的公开操作序号、类型、约束和候选顺序。候选链可能包含删除，按实际授权选择子集。仍需提供独立来源 spec.md 行号、预期与允许的数据库效果。CLI 的 `--request` 接收 JSON，MCP 的 recipe 为 JSON 字符串。
- 单步可以用 `values` 按 input_slots 顺序给值，或用 `sample_index`（1–1000）按约束生成整数和布尔输入。枚举、字符串或语义不清的字段需明确给出支持的值，不能猜测。输入顺序取自请求 schema 的 required，结果按字段名排序。用 `expect_at` 提供已确认的结果位置和预期，`source` 与 `id_slot` 引用先前已经断言的结果。位置从 1 开始。不能把样本或实际响应当成预期。仍支持按字段名提交。
- `analyze_changes` 的 defect_review 标出当前测试与既往失败、复发和选测范围的关系。测试内容变动后不再自动关联。历史报告按相同规则标出最近三次连续上升的延迟或内存指标，不自动决定放行。文件改名提示保留原增删差异，数据库行数相同仍核对键和值。

## 首次测试和本地报告

在已获准运行测试的项目根目录执行 `testos assist --project .`。首次只发现全量测试和按变更测试两种选择且无历史时，默认起草全量计划。仍可用 `--objective changes` 指定变更范围。其他选项由助手或用户按需求选择。仅需查看时使用 `--describe`。

1. 操作员在独立终端用 `testos review-next --resume --run` 核对计划、执行范围和风险，确认后立即运行一次。省略 `--run` 保持原有的仅授权流程。两种方式选一种，避免与其他客户端争用同一次授权。
2. 助手执行 `testos assist --resume` 或调用 `test_result` 取回结果。完成运行的返回码为 0（通过）、1（阻断）或 2（证据不足）。取消或参数错误也可能非零，须核对完成状态、判定和回执。未完成时先查本地状态，不自动重放。
3. 修复实现后依据当前 BLOCK 的 `after_fix.receipt` 运行 `testos assist --resume --after-fix <原失败回执>`，再由操作员重复第 1 步。恢复要求优先。不能用另一次无关联的通过关闭历史失败。
4. 在项目根目录运行 `testos project-history --project . --html ../history.html`，用浏览器离线查看失败分组与复测关系。文件名需未使用，输出 JSON 保持可用。报告含回执及批准时间，仅供本地查看。复核时重新读取原始记录。

## 从工作目录继续测试

首次在可信项目根目录执行 `testos assist --project . --describe` 建立本机连接。之后在同一仓库的项目子目录运行以下命令。助手仅在操作员另行批准后使用计划摘要执行。每次执行消耗一次授权。

```sh
testos assist --resume --describe
testos assist --resume
# 操作员回到项目根目录，在独立终端执行 testos review-next --project .
testos assist --resume --plan-pin <已批准计划摘要> --revision <完整HEAD提交ID>
# 如果收到 BLOCK，修复实现后指定原失败回执
testos assist --resume --after-fix <失败回执摘要>
# 再次审批并取得新摘要，按上方方式执行复测
```

`--resume` 寻找最近的用户级项目连接，在 Git 边界停止，不会创建新连接。使用命名连接的客户端沿用原启动配置。未提交的代码存在时，请先提交再使用版本约束。已有恢复要求、非当前失败或过期审批都不能自动重跑。CI 在可信的已连接项目根目录用 `testos ci-check --project . --base <基线提交ID> --history` 查影响分析、历史失败和已复核的修复回执。建议只用于选测，命令本身不执行测试。

### 组合独立步骤

助手检查项目时可见常见 Compose 镜像线索。已配置独立预期时，`guide.delivery_setup.draft` 提供草案编号和规模。操作员可在根目录用 `testos delivery-plan --project . --from-profiles` 查看实际规则。草案编号无法用于审批。根据业务要求显式加入 `--precedence '[[1,3],[2,3]]'` 可允许第 1 和第 2 步互换，要求第 3 步在两者之后。位置从 1 开始，按预期列表计算，与业务编号无关。不能与 `--sequential` 混用。消息消费者顺序仍为独立规则。核对本地预览后以相同选项加 `--approve <预览摘要>` 写入新规则包，不会覆盖现有文件。

### 扩展开发

在新的本地目录使用 `testos plugins scaffold <目录> --starter delivery_join`，再运行 `testos plugins test <目录>` 检查预设乱序样例。使用 `network_recovery` 模板时，`plugins review` 只审阅结构，必须经执行审批才能启动隔离 TCP 连接。两种异常分别为提交后断开连接、确认到达晚于超时。核对重复写入、重连探针和临时数据库清理。不能指定外部地址。

`sustained_trace` 支持 3–1440 组同配置、同请求数的采样。可指定 `max_slow_windows` 限制累计慢窗口数，与 `max_consecutive` 同时生效。采样数量不证明运行时长。`sweep_trace` 的 2–8 个场景可以包含带检查点、动态障碍、质量和执行延迟的路线，所有场景必须共享相同时间步数。

操作员在客户端之外批准一次测试。使用可信的本地环境，保护配置和凭据目录，助手不应获得审批终端、测试基准或记录目录的写权限。另见[JSON、CSV、受限 GET 与隔离脚本](extensions.md#data-agent)。

<a id="project-focus"></a>

### 从工程启动助手

`testos assist --project .` 首次建立项目专属连接，读取脱敏信息并生成可审核的提案。已有任务优先读取授权或结果。使用 `--objective retest` 请求复测，或从 choices 选择唯一匹配的 objective。缺少业务预期、存在多个同类候选或需要额外参数时，由助手通过 MCP 补充，不能代替本地审批。使用 `testos review-next --project .` 核实本次提案。获准后可通过 `testos assist --project . --plan-pin <计划摘要>` 消耗一次授权。成功、拦截、缺失证据分别退出 0、1、2。默认草稿退出 0 只表示命令成功。

支持标准输入输出的客户端可以把 TestOS 的启动命令设为 `testos`，参数设为 `["assist","--stdio","--project","工程绝对路径"]`。Windows 便携版可直接指定 runtime 下的 python.exe 并在参数前添加 `-I -B -m testos_cli.main`。使用受信的安装路径。已生成的固定连接继续有效。质量变化只按相同规则比较相邻两组已核对记录，每组最多 10 次。缺证、未运行、未核实分别计数。

### 不使用 MCP 的助手

先用 `testos assist --describe --project .` 读取 guide、proposal_schema 和 focus，检查现有审批和缺口。这一步不创建待批草案。focus.coverage 的分母仅是已声明检查，未声明时为 null。各组列出检查编号。missing 表示缺失、格式不符或版本不匹配，never_run 表示没有同规则记录，stale 表示观测或代码已变，unresolved 表示上次未通过或缺证，prior_pass 表示历史通过。后者不代表本次已测。

助手可以序列化一份 propose_test_plan 参数，通过管道交给 `testos assist --project . --request`。输入限 16 KiB UTF-8，不接受重复键。多步写操作使用 objective=journey 和 guide.journey.inline.asset，recipe 可以直接传对象，含 spec.md 行号 line 和 2–8 个 steps。按匿名 op 选择操作，独立需求提供 expect 和 effects。缺少预期先询问。不要把账号、密钥、真实输入值放进提案。缺少 recipe 时使用 --describe 核对当前目录。

例如，在 PowerShell 中选取本机已经登记的检查包，提交草案后仍需由操作员单独审核。

```powershell
$info = testos assist --describe --project . | ConvertFrom-Json
$pack = $info.guide.pack
if ($pack.checks.Count -gt 0) {
    @{ objective = 'pack'; asset = $pack.asset; operations = @(1) } |
        ConvertTo-Json -Compress | testos assist --project . --request
}
```

选择第 1 项时会保留全部必测项。核对实际 selected 与 omitted。执行出错时使用 result.diagnostic 找失败位置，修复后用 --objective retest 申请按原计划复测，核对 parent 和原 receipt。CLAIMED_UNKNOWN 表示已领取但结果未知，需先核对进程、写入及恢复记录，不能重新提交。

### 四路实时核对

**助手接入**　查看 `inspect_project.guide.delivery_setup` 的 observers、missing 和 checks。这里只提示可选的跨系统核验所需条件，不会自动安装插件或访问服务。仅有单个服务时可以直接选相应观察器。reusable_expectations 表示可用已绑定的独立预期生成规则。

**新建规则**　在没有 testos-checks.json 的项目中，使用 1 至 8 个公开合成编号和值。已有规则包请先人工审核合并，工具拒绝覆盖。下面的例子要求第一步四路可见后才出现第二步。用 --from-profiles 代替 --operations 和 --deadline-ms 可复用 setup-redis 的队列和缓存预期。两份配置时限和队列 limit_ms 必须一致，缓存 initial 为 []，expected 为与 submitted 编号顺序一致的整数对数组。生成时不连接服务。

```powershell
$argsPlan = @('delivery-plan','--connection',$link,'--from-profiles','--sequential')
$preview = testos @argsPlan | ConvertFrom-Json
$preview.plan | ConvertTo-Json -Depth 10
# 本机逐项核对预期后执行
testos @argsPlan --approve $preview.digest
```

手填形式为 `testos delivery-plan --connection $link --operations '[[1,17],[2,23]]' --deadline-ms 10000 --sequential`。按需要分别添加 `--retained rabbitmq,kafka`、`--consumers rabbitmq,kafka --ordered`。后者要求各自的消费导出依序出现。配置写入、采集授权和执行批准分开。对允许步骤重叠的业务省略 --sequential。采样同时首次看到相邻步骤时无法证明严格顺序。

**本地开发与审核**　用以下命令生成顺序异常样例并分发纯规则文件。实际执行前核对来源和独立预期。旧规则可用 `plugins review seq-demo --bundle-file previous.json` 比较。只有支持离线比较且包含 expectations.json 的规则可返回样例 MATCH，NOT_RUN 表示未验。导出摘要不代表官方签名。

```powershell
testos plugins scaffold seq-demo --starter delivery_sequence
testos plugins test seq-demo
$review = testos plugins review seq-demo | ConvertFrom-Json
$review
# 审核规则及样例后导出至新文件
testos plugins bundle seq-demo --bundle-file reviewed.json --digest $review.digest
```

在 outage_trace 的 faults 中可选择 parallel_retry，模拟确认丢失后的四路并发重试。演练仅使用本机线程和独立 SQLite 连接。见[兼容与回退](adr/0096-delivery-sequence.md)。

**可选的助手字段建议**　默认只给助手匿名位置。仅在表名、列名允许对同一连接的所有助手披露时，先在本机检查预览，再用本次摘要确认。许可最长 30 分钟。不要把连接文件或凭据发给助手。

```powershell
testos delivery-labels --connection $link
testos delivery-labels --connection $link --approve $labelDigest
# 助手调用 inspect_project，再以 delivery_sources 提交六个位置
testos delivery-labels --connection $link --revoke
testos draft-delivery $profilePath --connection $link --suggested
# 人工核对目标、表和列，单独批准写入新配置
testos draft-delivery $profilePath --connection $link --suggested --approve $draftDigest
```

撤回仅阻止后续读取名称。助手建议独立暂存 30 分钟，失效后重新提议或改用人工位置。写配置不启动测试。

**可选的逐条核验**　在下方 reference 中指定 `"consumers":["rabbitmq","kafka"],"ordered":true`。顺序按每个来源的 operations 编号首次出现顺序核对。仅在有独立有序导出时开启。capture-delivery 返回 AWAITING_CONSUMERS 时，用其 capture 摘要和专用消费者的完整记录构造导出文件。示例只演示一笔合成操作。

```json
{"capture":"<本次采集摘要>","logs":{"rabbitmq":{"closed":true,"events":[{"op":1,"value":17}]},"kafka":{"closed":true,"events":[{"op":1,"value":17}]}}}
```

保留重复事件。只有独立采集方确认窗口完整后才能标记 closed。用 `testos join-delivery $captureDir $exportFile $freshDir --index 1` 输出新样本，按下文流程核验。JOINED 仅说明合并完成。此操作不连接消息服务。可用 `testos plugins scaffold demo --starter delivery_consumers` 和 `testos plugins test demo` 离线练习。见[范围与回退](adr/0095-delivery-consumers.md)。

**从现有连接生成配置**　已通过 setup-observer 绑定两张表，且已用 setup-redis 分别注册 queue 和 eventual 两个只读端点时，可以省去手填 sources.json。Redis 数据仍须符合下述采集格式。请使用项目和连接目录之外的新私有文件。

```powershell
testos draft-delivery $profilePath --connection $link
testos draft-delivery $profilePath --connection $link --asset $asset --positions 1,1,2,2,2,3
testos draft-delivery $profilePath --connection $link --asset $asset --positions 1,1,2,2,2,3 --approve $draftDigest
```

第一次在本机列出表、字段和 catalog.asset。示例六个位置从 1 起算，分别对应业务表、操作编号、值及工作日志表、操作编号、值。依实际列顺序替换。第二次检查展开后的映射，将 digest 作为第三次的 draftDigest。该摘要不能用来批准采集。助手可从 inspect_project.guide.delivery_sources 取得匿名列数和指纹，在已确认位置后通过 propose_test_plan 的 objective=delivery_sources、asset 和 operations 预览。缺少语义时请助手追问。CONFIG_PREVIEW 只暂存建议，不生成采集配置，不替换待审测试。

**可选的保留消息计数**　在下述独立规则的 reference 内添加 `"retained":["rabbitmq","kafka"]`，也可只选其中一个。先在本机启用对应观察插件，并通过 setup-broker 绑定空的专用审计队列或分区。RabbitMQ 的 max_ready 设为预期操作数，max_unacked 和 min_consumers 设为 0，禁止实际消费者。Kafka 的 min_end_offset 设为预期操作数，不配置消费组。前后计数必须从零增至预期值。此检查不读取消息内容，不核对消费完成或单条身份。见[限制和回退](adr/0094-client-delivery.md)。

使用已绑定本机目标和 SQL 只读观察器的连接。每次仅在可恢复的隔离副本操作。通过 setup-observer 选择恰好两张表，包含主键、操作编号和整数值。例如业务表 stock.id、stock.qty，工作日志 events.id、events.item、events.amount。允许两表有不同主键。工作日志按每次实际提交追加记录，不能用成功提示充当日志。

在项目 testos-checks.json 中声明独立预期。示例只接受编号 1 的一次提交，期望值 17，最长 5500 毫秒。

```json
{"format":"testos-checks/1","checks":[{"method":"delivery_trace","limit":0,"reference":{"operations":[{"op":1,"value":17}],"deadline_ms":5500}}]}
```

将以下 sources.json 放到项目外私有目录，替换端口和私有凭据文件路径。Redis 账号仅允许对指定键执行 LRANGE 和 GETRANGE。列表每项为 [1,17] 这样的 JSON 整数对，缓存为 [[1,17]] 这样的 JSON 数组，最多 128 字节。消息必须保留，不能边读边删。

```json
{
  "format":"delivery-sources/1","interval_ms":100,
  "database":{"table":"stock","op":"id","value":"qty"},
  "worker":{"table":"events","op":"item","value":"amount"},
  "message":{"mode":"queue","port":6381,"key":"testos:jobs","user":"reader","password_file":"D:/TestOS-private/redis-reader"},
  "cache":{"mode":"eventual","port":6381,"key":"testos:cache","user":"reader","password_file":"D:/TestOS-private/redis-reader"}
}
```

```powershell
testos capture-delivery $profilePath $freshDirectory --connection $link --index 1
testos capture-delivery $profilePath $freshDirectory --connection $link --index 1 --approve $reviewedDigest
```

第一条预览，不读取服务数据。核对项目、两表、Redis 键、期限与新目录后使用预览中的 digest。四路数据初始必须为空。标准错误输出 READY 后，由单独获准的写入方启动测试操作。一次支持 1 至 8 个编号，期限 1 至 10 秒，采样间隔 50 至 500 毫秒。CAPTURED 后核对 capture.json 和 observation-1.json，再将审核过的样本放入检查包目录，按原流程审核执行。仅采集不会触发业务、清理环境或授予 PASS。中途退出时核对恢复情况，保留原目录，使用新目录重新采集。更多边界见[采集决策](adr/0093-live-delivery.md)。

本机复现使用已有 Podman 镜像和已安装 CLI、psycopg、redis 的 Python。输出目录必须不存在。参数为工作进程在第一次执行、重复投递时是否追加记录及是否刷新正确值。脚本仅创建一次性服务，自动触发中断并核实清理。

```powershell
python -I scripts/check-delivery.py work/fault $pgImage $redisImage '[[true,false],[true,false]]'
python -I scripts/check-delivery.py work/repaired $pgImage $redisImage '[[true,true],[false,true]]'
```

### 持续检查

在可信、独立的 Git 仓库根目录，用 `testos ci-check --project . --plan-pin <已审批摘要> --revision <完整提交ID>` 校验执行前后版本。扫描不完整或执行前版本不符会拒绝消耗授权。执行后才变化时回执不变，CI 保留 BLOCK 或返回 INCONCLUSIVE，退出 1 或 2。仅核对 HEAD、扫描器覆盖的文件和原计划绑定项，不保证所有忽略文件、外部服务或中途变化均未改变。

在 PR 合并预览检出目录执行 `testos ci-check --project . --base "$BASE_REVISION"`。BASE_REVISION 必须是已在本地的完整基线提交 ID。可指定单个子目录，范围仅限目录内，跨目录依赖须另做全库检查。输出为变更影响建议，不能据此放行。也可以在已有的 pre-commit 或 pre-push 脚本中调用此命令，比较基线与当前工作目录，包含未暂存内容。不会修改钩子。精确核验待推送的提交请使用独立检出目录。执行仍沿用 examples/ci 中的固定授权流程。

资源采样保留默认一小时上限。显式设置 `sample-process --budget-seconds 86400` 可把时间预算延长到一天，最多 4096 个读数。需指定 PID、输出路径、profile、间隔、数量并确认。实际间隔过大仍由原规则判为缺证，中断不会伪装成完整采样。

MuJoCo 路线参考可指定 latency_ticks（控制延迟）、drift_x_mn / drift_y_mn（恒定扰动力）及每个途经点的 dwell_ticks（连续停留），默认无延迟、无扰动、单次到达。物理方法版本变化需重新审核，旧证据不重写。

## 让助手按项目变化选测

`setup --quick` 和 `inspect_project` 返回 focus。先看 action，再根据 guide.pack.checks 中的 reasons 和 memory 选择编号。prior_failures 是曾经失败的项，impacted 是已观察到输入或关联源码变化的项，refresh 表示需要重采。未核实的回执单列。已授权或有结果时先检查当前任务。建议不能代替授权，返回 NOT_RUN 不代表通过。

每项历史按同一份清单与编号归集。可跨不同选测组合核对失败、通过、上次回执和失败后通过又失败的次数。清单变化后旧回执仍可读，不直接替新规则背书。sources 声明入口文件后，Python 及 JS/TS 静态本地导入会纳入修订摘要。无法确定的动态引用和不支持的语言会扩大到已扫描文件。超出扫描上限须缩小项目范围重采。不会执行被测项目的代码，无法保证扫描未纳入的服务或配置不受影响。

### 本机扩展目录与检查包

插件开发可先在空目录旁试用以下命令。检查用例不会被打进导出的规则包。

```text
testos plugins scaffold demo --starter delivery_trace
testos plugins test demo
testos plugins bundle demo --bundle-file baseline.json
testos plugins compare demo --bundle-file baseline.json
```

默认模板、transfer_trace 和 delivery_trace 附带 expectations.json。outcomes 数组按清单顺序填写预期判定。test 仅支持白名单中的纯计算方法，依次核对样例，不写测试回执。示例故意包含错误，看到 MATCH 且 actual 为 BLOCK 代表插件按预期拦截，不能作为项目通过的证据。需要工作线程、临时库或物理仿真的方法只能先 validate，再由操作员按正常流程审批执行。compare 按位置比较当前规则与历史包，报告有变化的字段名，出现 DRIFT 退出 2。运行时版本仍需用 plugins lock / verify 核对。

```text
testos plugins search recovery --kind template --project .
testos plugins scaffold new-checks --starter recovery_trace
testos plugins validate new-checks
testos plugins bundle new-checks --bundle-file rules.json
testos plugins import review-copy --bundle-file rules.json
testos plugins import review-copy --bundle-file rules.json --digest <审核后的摘要>
```

先通过 setup 建立搜索所用的项目连接。也可使用 transfer_trace、route_trace 作为 starter。模板带故障候选，便于核对检测效果。SDK 的 CheckPack、Bundle 类型在 testos_driver_sdk.check_pack。导出只包含清单，可含预期值和源码相对路径，分享前检查内容。不得携带账号或敏感业务值。导入先预览，再检查文件内容、来源与预期，核实摘要后只写入新目录。摘要用于绑定审核内容，不能证明作者身份。导入后需自己提供独立观测并重新审批。不会加载脚本或复用任何授权。

| 方法 | 最小输入 | 核验范围 |
| --- | --- | --- |
| delivery_trace | 预期 operations 为 op、value 整数对，另给 deadline_ms。候选含 database、message、cache、worker 四路窗口，每路有 closed、until_ms 和 events，事件含 op、value、at_ms、success。 | 1–128 个操作，每路最多 512 个事件，所有时刻以统一起点计毫秒。每个操作在各来源恰有一个成功效果。缺失来源或窗口过短返回 INCONCLUSIVE。完整窗口内检查遗漏、重复、意外操作、错值、失败与超时。只读导出，不主动采集，limit 为 0。 |
| outage_trace | faults 选择 offline、lost_ack、slow_ack，timeout_ms 为 1–100，delay_ms 大于超时且不超过 500。候选为 retry、deduplicate 两个布尔值。 | 每种故障最多一次。只在临时 SQLite 和本地工作线程验证重试、重复写入及重启后的新任务，结束后清理。limit 为 0。 |
| transfer_trace | 基准 opening 和 transfers。候选 closed、before、after 与 entries | 按 op 关联每笔借贷与账户，精确核对期初、期末、重复、遗漏和守恒。数值使用统一最小单位的整数，limit 为 0。 |
| recovery_trace | 同样的基准加 cuts 数组。候选策略 atomic、deduplicate、retry | 每个注入点新建临时 SQLite 库，在扣减后、提交前或提交后未获确认时关闭连接，独立重连验库再检查重试结果。最多 12 笔操作、8 个故障点，limit 为 0。只验证指定策略模型。 |
| route_trace | MuJoCo 场景另加 mass_g、barriers 和 checkpoints。候选 forces | 1 到 6 个随时间直线移动的障碍，1 到 12 个按顺序限时到达的途经点，逐步检查相对运动、碰撞、限速与停车。limit 为终点容差（毫米），需 MuJoCo 3.3.7。 |

在已有单项计划的项目中也可按 `testos trace-plan recovery 0 --project .` 的格式创建新草案，需先准备独立 reference.json 和候选 trace.json。未给出真实系统访问权限时，任何检查都不会向实际数据库注入故障。

<a id="local-pack"></a>

## 从现有能力组合项目检查

想把多个检查交给同一个助手时，先在本地新目录试用。下面的 `my-checks` 必须尚不存在。示例故意模拟一次重复扣款和补偿，最终余额仍正确。

```text
testos plugins scaffold my-checks
testos plugins validate my-checks
testos setup --quick --project my-checks --client codex
```

- 将返回的 profiles 中的配置加载到对应客户端。也可指定 workbuddy 或 openclaw。命令不会修改已有客户端设置。只使用可信的本机项目和独立审批终端。
- 让助手“只核验本次资金流水，忽略消息投递。先提出计划”。助手从 inspect_project 的 guide.pack 读取可用编号，使用 propose_test_plan 提交 objective 为 pack、asset 为清单摘要、operations 为编号数组的草案。
- 执行 `testos review-next --project my-checks`，查看基准、必测项和未选项，再决定是否批准。让助手调用 inspect_test、run_test、test_result。示例第 1 项应报告 BLOCK 和 event_sequence。只在示例中将 observation-1.json 的 events 改成 `[{"key":1,"change":2}]` 来模拟修复后的采集。让助手请求 propose_retest，重新审核并运行。核实新结果的 parent 等于原失败的 receipt。真实项目应修复程序并重新采集，保留原始失败材料。

### 编写检查包

脚手架生成清单、JSON Schema 和两份观测文件。把独立基准放在 testos-checks.json 的 checks 数组内，按 1 起始编号提供 observation-N.json。每个包 1 至 8 项。每项声明 method、version（默认 "1"）、required（默认 true）、limit、reference，允许额外声明 sources。仅支持已注册的本地记录核验方法，不执行包内代码。validate 检查格式、方法、版本、依赖文件与输入结构，返回 NOT_RUN。必测项缺失时退出码为 2，可选项单列 ready 和 next_step。结构有效不保证运行结果。

| 方法 | 独立基准和候选观测 | 规则 |
| --- | --- | --- |
| reconcile_trace | records 按数字 key 提供 before、after、movements；候选提供 closed、records（不含 movements）及有序 events（key、change） | limit 为 0，按键对账并核对每次变化，金额用最小单位的整数 |
| sustained_trace | baseline 含 profile、requests、failed、p95_us、valid，另给 windows 和 max_consecutive；候选含 closed 与 samples | limit 为允许的 P95 增长百分比，连续超限窗口过多或请求失败即拦截。同负载、等请求数，窗口不齐不通过 |
| endurance_trace | 使用下文资源基准，另给 high_rss_bytes 和 max_high_ms；候选来自 sample-process | limit 为 RSS 允许增长字节数，另核验持续高位、峰值、线程和句柄变化 |
| sweep_trace | cases 给出 2 至 8 组不同且等时长的 MuJoCo 场景；同一份 forces 输入用于每个场景 | limit 为终点允许误差（毫米），逐场景核对接触、速度、停止和时限，保留分项结果 |

声明 sources 时，仅可选项目扫描范围内的相对路径。例如 `["src/ledger.py"]`。先运行 validate 获取对应项的 revision，采集器在该修订下生成 `{"revision":"该摘要","data":{}}`，将 data 换成实际观测。代码变更后按提示重新采集，不要给旧记录换摘要。独立预期应来自已确认的业务规则，不能从被测结果反推。

### 跨客户端接续

`testos relay --project my-checks --client workbuddy` 返回下一角色的本机 profile 与 handoff。只给这个角色加载该配置。交接时使用 `--expect <上次的handoff>` 校验当前状态，已变更时重新读取。等待超时返回 timed_out 和退出码 3。该等待期限不强制终止已经运行的测试。若出现 verify_effects_no_replay，先核对真实副作用和恢复状态，勿重复提交。

## 项目快速连接与自动交接

在工程目录运行 `testos setup --quick`，从返回的 profiles 中选一份配置交给自己的客户端。重复调用复用当前项目连接，不覆盖客户端设置。助手调用 inspect_project，从 choices 选择合适的方案，先解决 gaps 和所选方案的 needs。连接只负责发现。服务地址、可恢复副本和独立预期仍由项目方提供。已有自定义连接时使用 `--connection <连接目录>` 代替以下命令中的 `--project .`。

若希望规划、执行、修复和复核分开，给每个客户端单独使用 relay 返回目录中的配置。不要同时加载常规连接。配置文件含本机路径，只交给本机可信客户端。

```text
testos relay --project .
testos review-next --project .
testos relay --project . --run-approved --max-retries 2
```

1. 首次 relay 为规划者生成 Codex、WorkBuddy 和 OpenClaw 的本机配置及 context.json。使用者在外部客户端加载对应文件，助手提出计划后再查 relay，出现 review_next 时在独立终端核对并批准。助手无批准工具。
2. 已批准时，普通 relay 准备执行角色。加 --run-approved 时由本机执行一次。可加 --wait-seconds 60 在本机等候一轮交接，最多 300 秒。逐行输出有变化的状态，不会启动助手或付费调用模型。
3. BLOCK 后只给修复者读证据及申请复测的工具。修复由外部开发工具完成。复测仍需 review-next，再执行已授权的检查。PASS 后交给只读复核者。默认最多沿同一证据链调度两次复测，可设 0 至 8。预算限制这次调度，不替代底层逐次授权。恢复未完成、状态不明或额度耗尽时交回操作者。
4. 中断后重新运行 relay。它会重读授权与回执，系统进程锁随进程退出释放。已领取但没有可核验回执的请求不能自动重放。不要删除领取记录。变更计划或连接后重新生成角色配置。

有并发需求时，journey 写步骤可带 `"workers": 2, "conflicts": 1`。预期一份成功与一次 HTTP 409。冲突为零也必须显式声明。必须独立声明最终数据变化，每步最多 4 份，整条最多 12 次请求。不重放 GET。关联独占 Redis 批次的步骤可加 `"stable_ms": 400`，批次关闭后继续抽样，确认回执和可选缓存未变。最长 3 秒，计入原 50 轮及截止时间。时间或采样不足时不通过。请求重叠只证明客户端间隔重叠，最终数据相同也不能排除未观测的外部副作用。

## 本机能力目录和可选方法

```text
testos plugins search --project . --kind template
testos plugins search --project . --kind method
testos plugins lock --project . --kind method --lockfile ../methods.json
testos plugins verify --project . --kind method --lockfile ../methods.json
```

可按 driver、observer、method 或 template 筛选。模板给出 trace-plan 草案格式和单位。锁文件仅比较同一筛选下的版本、声明、依赖可见性及安装状态。请独立保管锁文件及摘要。MATCH 只表示匹配，不表示依赖健康、已经授权或已验签。DRIFT 返回退出码 2。命令不会下载或运行第三方代码。

开发环境可在 TestOS 仓库用 `uv sync --locked --all-packages --dev --extra mcp --extra physics --extra sampling` 建立含可选依赖的环境，激活后从待测项目运行以下命令。此轮验证使用 Windows x64、CPython 3.12。建议给独立环境设置 UV_PROJECT_ENVIRONMENT，避免变动已有环境。MuJoCo 3.3.7 仅在支持的平台和 Python 版本安装。缺少运行时请检查 plugins search mujoco 的 compatible。

- 单进程采样使用 `testos sample-process <PID> trace.json <负载指纹> --samples 60 --interval-ms 200` 预览，确认 PID 后再加 --confirm。指定实际工作进程。发现子进程时中止，不能把启动器的内存当成整个服务的内存。只采集 RSS、线程数和句柄数或文件描述符数。最多 4096 个点和一小时。工作负载指纹为操作者提供的 64 位小写十六进制摘要，需另行确认负载一致。采样器不生成负载。准备独立 reference.json 后执行 `testos trace-plan resources 4194304 --project .`。下方基准中的 profile 需换成实际摘要。
- 物理仿真使用独立的空项目。下方第二段为 reference.json，第三段为故障候选 trace.json。运行 `testos trace-plan mujoco 2 --project .`，再由助手提出 objective=trace。批准后在两个全新物理世界分别执行一次。逐步核对接触、速度、到时误差和终速，2 表示允许的终点误差为 2 毫米。不接受任意模型文件、脚本或设备控制。每步 10 毫秒，质量 1 千克，半径 50 毫米，初始位置在原点附近，初速度为零。最多 100 段力、1000 个时间步。
- 两种方法都要审核基准和候选。复测只替换候选，规则、方法和环境指纹变化时需重新审核。历史 trends 给出同一规则下相对首次合格测量的变化，不产生新的通过判据。

```json
{"profile":"<负载指纹>","warmup_ms":1000,"min_duration_ms":8000,"max_gap_ms":500,"peak_rss_bytes":134217728,"thread_growth":2,"handle_growth":4}
```

```json
{"seed":37,"jitter_mm":1,"target_x_mm":1000,"target_y_mm":0,"obstacle_x_mm":500,"obstacle_y_mm":0,"radius_mm":100,"ticks":400,"max_speed_mm_s":1200,"stop_mm_s":5}
```

```json
{"forces":[{"ticks":100,"x_mn":1000,"y_mn":0},{"ticks":100,"x_mn":-1000,"y_mn":0},{"ticks":200,"x_mn":0,"y_mn":0}]}
```

## 本机分工和复测

在现有的可恢复测试副本上使用以下入口。将尖括号替换为本地路径。授权和角色配置保存在工程之外的私有目录。已连接时直接查看项目。

```text
testos setup --project <项目目录> --connection <连接目录>
testos project-profile --connection <连接目录>
testos plugins search --connection <连接目录>
testos handoff --connection <连接目录>
testos handoff --connection <连接目录> --review
testos handoff --connection <连接目录> --role planner --out <新的规划配置目录>
```

每次只将专用配置交给对应助手。输出目录中的 codex.toml、workbuddy.json、openclaw.json 是三种客户端的接入片段。不要同时暴露旧的全工具连接。配置不会自动写入客户端。可使用单个助手，也可分别启动多个客户端。

**只读复核**　已有结果时，运行 `testos handoff --project . --review`，或像上面那样指定连接。命令从当前回执沿父回执向前核对，按时间顺序返回最近八份同规则结果。首条还有父回执时 `truncated` 为真。无已完成的当前执行、证据不匹配或核对期间授权改变时停止。不能与 `--role` 或 `--out` 混用。省略 `--review` 仍显示下一角色。

复核摘要只含判定、类别、关联摘要及可核对的项目用例数。两次执行一致的一组测试只计一次，无法确认的组列入 `unverified_groups`。失败项数不能当作独立缺陷数。确认允许分享后，可把输出发给助手核对先后关系。文本可被改写，正式复核应在原连接上重新读取证据。此命令不启动客户端、不申请或使用执行授权、不批准发布。

**独立证据目录**　若操作员设置了 `TESTOS_PROJECT_HOME`，新生成的私有角色配置会携带这个目录的绝对路径。其他环境变量不会随配置导出。使用同一目录运行 `check-connection`。旧配置不自动修改，目录变化后应重新生成角色配置并重新检查。恢复时可切回原目录和对应配置，已有项目和回执格式不变。不要把配置文件发给模型。

**WorkBuddy 桌面端排查**　5.13.2 的一次实测中，选对项目后仍然找不到工具。若当前项目启动日志出现 `scope=project blocked by strict MCP config`，本次会话跳过了项目配置。无需退出账号或改动严格模式。进入 Experts · Skills · Connectors → Connectors → Custom connectors，核对列表中的 TestOS 服务。若为空，点 Add MCP Server，先看编辑器的 Configuration File Path。用户级配置会跨项目生效，须由使用者确认。仅合并指定角色的服务项，保留原有服务和参数边界。若只允许项目级访问，请停在这里。参考[官方连接器说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Connector)。

优先用 reviewer 配置做只读联调。若文件已存在而列表仍为空，在上面的编辑器中核对内容并保存，再点 Back to MCP List。列表出现 testos 且显示 0 enabled 时，确认配置来源、命令路径和角色无误后，由使用者点击该条目右侧的 Trust。如仍未启用，再点击 Enable。没有看到对应的服务名时不要信任其他条目。

在隔离任务里仅调用一次 `test_result`，核对 gate、receipt 和 parent，并检查本机审计是否确实记录该次成功调用。parent 是原回执编号，仅凭它不能还原原始故障。完成后撤销临时连接。内置精简包 `codebuddy-lite-wb.mjs` 无交互界面，不能用它启动交互式登录。

| 角色 | 工作 | 下一步 |
| --- | --- | --- |
| planner | 查项目、能力和变更，调用 propose_test_plan | 操作员运行 `testos review-next --connection <连接目录>` 核对原文和执行范围 |
| runner | 读取 inspect_test，再调用 run_test | 每份新授权只允许一次执行，失败保留证据 |
| repair | 读取 test_result 和变更影响，修复后用 propose_retest 请求复测 | 操作员独立核对改动和环境，重新批准，重新生成 runner 配置 |
| reviewer | 读取 inspect_test 和 test_result | 核对原失败、当前证据、实际执行和恢复范围，无执行或批准权 |

运行 handoff 查看当前交接状态。将 planner 换成下一角色并指定新目录来生成对应片段。新授权让旧角色配置失效。角色限制只作用于该连接的 MCP 工具，不能阻止有操作系统写权限的进程修改文件。禁止把审批目录、凭据或真实样本发给模型。

**免写草案文件的接口流程**。已有独立需求 spec.md、一个支持的 OpenAPI 文件、获准的本机服务和隔离数据副本时，使用 inspect_project.guide.journey.inline 返回的 asset 与操作编号。在 propose_test_plan 中传 objective=journey、asset 和 JSON 字符串 recipe。recipe 含原文行号 line 和 steps，每步含 op、expect，可有 body 和 effects。动态 ID 使用 source 和 id_field 引用之前的响应，编号均从 1 开始。目录只描述结构，字段名和真实预期需来自获准材料。仅使用公开字段、合成整数、布尔值、空值和受限数字文本。无法表达时保留原文件入口。[四步示例](../tests/unit/test_agent_handoff.py) 展示独立核对、拒绝过期契约和首次失败后的复测。

**离线方法**。在新项目中分别准备 reference.json、trace.json，执行 `testos trace-plan motion 0 --connection <连接目录>`，再由助手提议 objective=trace。已有 testos.json 时不会覆盖。可将 motion 换成以下其他方法。每次执行审查与复测都要使用相同的连接。

- motion 用 world-mm 坐标、起终点、步数、毫秒步长、速度上限、净距和障碍点构成独立场景，输入是逐步位移，阈值是终点允许偏差的毫米数。每次从起点重算，线段擦碰也会拦截。计时或步数不匹配时保留未决状态。
- idempotency 使用含重复键的 attempts 数组，以及独立取得的 requests、commits 和 closed。仅核对封闭批次的请求计数、同键结果一致性和每键一次提交。漏采请求与未结束的批次均不能判通过。阈值为 0。
- api_shape 对照两份有限的 OpenAPI 3 文件，核对路径、方法、200 或 201 状态、必要 JSON 字段名和类型。允许增加操作。范围不含所有约束、可选字段、授权语义或运行时业务正确性。阈值为 0。

[输入样例](../tests/unit/test_offline_methods.py) · [可复现的仿真交接检查](../scripts/check-offline-handoff.py)。在已安装开发环境下可用 `uv run --no-sync python scripts/check-offline-handoff.py`，Windows 加 `--package <便携目录>` 即可改用包内运行时。只使用脚本创建的合成项目。可用 `--output <新目录>` 留存私有证据。

## 开发分支 · 从项目直接接入助手

下面的入口尚未随公开版本交付。已安装的 alpha.3 仍可使用下文的 setup 向导。用本机开发环境时可以将 `testos` 换成 `uv run --no-sync testos`。以下操作都在可信项目副本中进行。

```powershell
testos link-client . --client codex
testos link-client . --client codex --apply
testos link-client . --client codex --undo
testos link-client . --client codex --undo --apply
testos project-profile --project .
```

- 先确认路径、项目和影响范围，再加 --apply。Codex 默认用 CODEX_HOME 或 ~/.codex 中的 config.toml，WorkBuddy 默认用 ~/.workbuddy/mcp.json，OpenClaw 默认用 ~/.openclaw/openclaw.json。请先核对客户端实际位置，自定义位置使用 --config。仅支持 TOML 或严格 JSON，JSON 会重新排版。项目外的用户配置对其他项目也生效。
- 桌面端打开本地项目，选择 Agent 集成 → 助手连接。添加、切换和撤销都需要确认。Git 自动检查独立管理。WorkBuddy 首次连接可能还需进入 Custom connectors 保存并信任。只需复核角色时应继续使用 handoff 生成的 reviewer 配置，避免把通用连接当作只读角色。
- WorkBuddy 若能对话却找不到 `test_result`，打开 Experts · Skills · Connectors → Connectors → Custom connectors。核对 [WorkBuddy 配置说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide)中的项目路径和用户路径。如果配置文件存在但列表仍为空，由使用者在 Add MCP Server 检查并保存本次复核配置，保留其他连接，亲自处理信任提示。确认状态可用后新建任务，只要求读取一次 `test_result`。核对回复中的回执、父回执及 TestOS 新增工具记录。桌面会话可用不代表命令行已登录。
- --undo 预览撤销，--undo --apply 只撤销最近一次变更。同目录的 .testos-link 和 .testos-undo 分别记录服务项指纹和单步恢复信息。若完整配置已变、旧连接已失效或没有备份，保留原文件并手工复核。撤销不等于撤销旧授权，旧服务进程需要单独关闭。不要向助手发送私有配置。
- 安装版沿用稳定启动器。便携版移动或更换解释器后请检查配置。启动失败请检查路径和依赖。已有连接内的片段不匹配时保留记录，使用 setup 复查安装目录。握手只说明本机可以列出工具。真实客户端须在重载后调用 inspect_project 验证。
- 默认按项目绝对路径分配 ~/.testos/links 下的独立目录。连接目录在命令结果的 connection 中。下文其他命令使用 `--connection <该目录>`。若在 link-client 手动指定了该选项，后续请始终使用相同目录，省略 `--project`。

### 从一句需求到多步业务核对

仅在已经运行的可恢复本机服务中使用。先让服务连接到已准备的受管 SQLite 副本，或配置只读 PostgreSQL / MySQL 观察范围。先确认项目存在一份受支持的 OpenAPI 3 内联 JSON 描述。开发助手必须获准读取相关公开文档和字段定义。

可以对助手说“请用 TestOS 验证 spec.md 第一条行为。先检查 guide.journey。按需求提出一条有写入、回读和独立数据库核对的最短流程，预期不明确就先问我。不要从现有实现抄答案，等我审核后再运行。”

1. 助手用自己的文件工具在项目根生成 `testos-journey.json`，调用 `propose_test_plan`，参数为 `{"objective":"journey"}`。仅返回步骤数量、缺口和摘要。没有绑定本机地址时先由操作员用 `testos review-next --project .` 绑定，再重新提案。
2. 操作员在相同命令中选择副本和可选目录，核实需求原文、方法、每个参数、记录 ID、期望响应和数据变化。可拒绝草案并要求重提。单副本且已绑定时的四次输入为目录选项、保存草案、确认独立预期、授权一次。它们不代表只需审核四个业务事实。
3. 助手调用 inspect_test、run_test、test_result。遇到 BLOCK 可由操作员用 `testos repair-context --project .` 核对失败步骤、期望、差异位置、未运行步骤及恢复情况。修复后由助手请求 propose_retest，重新审批。文档或接口变化时重新提案。已核验失败及复测可在 analyze_changes 中用于回归。
4. 需要跨组件观察时，在某步添加 `"observe":"websocket"`、`"mongodb"` 或 `"docker"`。须先安装对应内置观察器并通过 setup-monitor 审核本机配置。只读取该步之后的状态。WebSocket 仅检查接入后的第一条消息，不能推断之前的事件。附加源必须只读且独立，外部数据和目录不会自动恢复。

以下仅说明草稿结构。假设 spec.md 第一行独立规定创建样本后读取数量 3，允许写入编号 7，且项目确有对应的受管测试副本、接口和表。不要把示例规则套到其他项目。

```json
{
  "document": "spec.md",
  "line": 1,
  "steps": [
    {
      "method": "POST", "path": "/things", "body": {"qty": 3},
      "expect": {"id": 7},
      "effects": [{"table": "things", "change": "insert", "row": {"num": 7, "qty": 3}}]
    },
    {
      "method": "GET", "path": "/things/{id}",
      "source": 1, "id_field": "id", "allowed_id": 7,
      "expect": {"id": 7, "qty": 3}
    }
  ]
}
```

可加顶层 `sources` 数组，填写已获准的项目内源码相对路径，最多 16 个。代码改变后历史回归会优先提示。服务端数据库列沿用数据库文本表示。只支持已观察的公开成功操作和已知 ID，不支持任意写入脚本、身份凭据或跨系统自动回滚。

### 关联写入、异步回执与缓存

在上例第一步中，可与 `effects` 并列添加以下字段。需要独占的受管 SQLite 副本或已配置只读观察的可恢复 PostgreSQL / MySQL 副本、独立回执记录器和本机 Redis。操作员须先核实需求中确有这些预期。

```json
"correlate": {"response":"id","effect":1,"column":"num","cache_column":"qty"}
```

这里要求响应的 id 等于第一条变化记录的单列主键 num。记录器仅记录本批合成请求，每次处理都追加一条带编号的完成回执，全部结束后追加唯一的结束标记。若还需核对缓存，结束时的值应等于记录的 qty。每个计划最多关联一个新增或修改步骤。无需缓存时省略 cache_column。

1. 按下文“观察准备”安装 `redis_observer` 并用 `setup-redis` 绑定 queue。示例将 submitted 设为 `["7"]`。缓存另绑 eventual，使用不同的键，例如 initial 为 `empty`，expected 为 `3` 的字符串。两个配置使用相同 deadline_ms，queue 的 limit_ms 不得更大。只在操作员本机保存连接设置。
2. 按原流程提案与授权。TestOS 在写入前核对空批次和缓存起点，使用只读账号。服务或独立记录器按下文回执格式写入。最多轮询 50 次，另做起点和恢复核对。计时包括发起步骤及本机核验。批次结束后检查漏发、重复、额外编号、失败、迟到和缓存差异。没有完整证据时停止。缓存只检查批次结束时读取的值。
3. 完成后由获准服务或操作员清理 Redis 和额外文件。若出现 REQUIRED，先停写并恢复外部起点。服务端数据库由操作员恢复，在项目下执行 `testos confirm-recovery --project .` 同时核对登记的数据、目录、回执和缓存。恢复前不能更换观察配置。受管 SQLite 则运行 `testos fixture-reset <副本编号> --project .` 核对预览，确认后加 `--approve <预览摘要>`。不要手工删除恢复标记。恢复确认后让助手调用 `propose_retest` 并重新审核。
4. `test_result` 可见差异与耗时。用 `testos project-history --connection <连接目录>` 查看同规则首次通过基线、直接父记录对照和问题复发。未执行、新观察、未复查分别列出。历史不会改动独立判据。

助手通过 `inspect_project` 的 `guide.journey.configuration` 查看数据库模式、期望值表示方式和回执、缓存配置是否存在。这里只读本机配置，不能据此断言服务在线。每步可省略 `status` 或填与接口描述相同的成功状态码。服务器数据库的 `effects[].row` 使用精确文本或 null，接口的 `expect` 保持原类型。例如整数 7 对应服务端主键文本 `"7"`，不能写成 `"07"`。SQLite 继续按类型匹配。列名与对应关系须有独立依据。

当 `test_result` 显示回执异常时，先查看 `diagnostic.checks` 中的响应状态和数据库核对结果，再结合 `diagnostic.observations` 中的批次结束标记、缺失数、重复数和缓存核对结果决定排查方向。测试期间禁止更改判据。恢复确认只表示可申请复测，每次复测仍需重新审批。

### 导出与离线复核

仅适用于带新凭据的业务流程。保存时使用新文件。将运行返回的 receipt 摘要通过可信渠道单独交给复核人。不要用待验文件自身提供的值作为信任依据。

```powershell
testos export-journey result.json --connection <连接目录>
testos verify-journey result.json --receipt <运行时取得的摘要>
```

复核不需要连接被测服务。VERIFIED 表示回执及步骤记录与所给摘要一致，业务结论请看 gate 和 recovery。文件包含本次和直接上一次的脱敏观察、摘要及耗时，仍需按项目规则保管。原始要求、输入、数据库行和凭据不会导出。

### 缩小浏览器检查范围

discover 成功后，助手调用 expand 或 interact 获取匿名 catalog。可将其 source 作为 asset，再传入 operations 指定 1–8 个不重复编号。expand 只添加选中的新页面并保留先前页面，interact 只核对选中可恢复的控件。旧观测和额外路径不被接受。新计划仍需单独审核。

### 可选样本生成与 CI

- 在 TestOS 开发仓库中运行 `uv run --no-sync --with "schemathesis==4.36.5" testos schema-samples --project <项目路径> --operation 1 --limit 4`。编号来自 sequence 的 catalog。只生成正向整数、布尔或短字符串输入，最多 12 个候选。先核对本机输出的方法和路径，再选用样本。不会直接向服务发请求，不产生 PASS。
- `testos ci-check --connection <连接目录> --plan-pin <已审批计划摘要> --junit` 将单次授权结果以 XML 写入标准输出。只输出判定和回执摘要。可复制 [GitHub Actions 模板](../examples/ci/approved.github.yml) 或 [GitLab CI 模板](../examples/ci/approved.gitlab.yml)。只绑定受保护分支、可信操作员和专用隔离 Linux Bash 执行器。预装 TestOS，在执行器本地固定 TESTOS_CONNECTION。GitHub 配置受保护的 testos-reviewed 环境和 testos-isolated 标签。GitLab 仅向可信维护者开放手动流水线并设置 TESTOS_PLAN_PIN。禁止公开 PR 使用该执行器或传入任意连接目录。
- 模板不检出仓库，不部署服务，不创建批准。操作员须先核对执行器、已部署版本和副本，针对该版本审批。超时、授权已消费或证据不完整均不能放行。测试通过不代表当前提交已经部署或可以发布。

### 让助手从一条明确需求提出测试

先连接可信项目副本。可以告诉助手“只读我指定的公开说明，找出一个值得验证的边界。语义不清先问我。按 inspect_project 返回的 guide.contract 生成草稿并提出计划，等我核对。” 使用助手已有的文件权限。不要覆盖已有草稿，不要用实现推导应该返回什么。TestOS 不会为此另调一个模型。

例如 spec.md 第 2 行明确要求标签长度至少为两个字符时返回该标签。助手在项目根目录写入 `testos-rule.json`，再调用 `propose_test_plan`，参数为 `{"objective":"contract"}`。

```json
{
  "document": "spec.md",
  "line": 2,
  "check": {
    "kind": "cases",
    "source": "choice.py",
    "function": "pick",
    "samples": [{"args": [{"label":"ok"}, "missing"], "expected":"ok"}]
  }
}
```

只用公开合成样本。支持 1–32 条不同样本和受限表达式，Python 可用整型、字符串、布尔、列表、对象和 null，JS/TS 只用整数输入。核对 `testos review-next --project .` 展示的原文、位置、样本和预期。确认后助手才能通过原工具检查授权并执行。失败后在本机用 `testos repair-context --project .` 查看原始引用和观察到的最小失败样本。修复实现后请助手调用 `propose_retest`，重新审批。文档变化时要提新计划。

也可把 check 换成 `{"kind":"count","path":"/total","field":"total"}`。需要本机 OpenAPI 描述的必填整数、独立确定的预期数量、已启用的 mongodb_observer 及经 setup-monitor 确认的隔离普通集合。缺少本机目标时先在 review-next 绑定，再次提案。仅限无副作用 GET 和静止副本，顺序读取无法证明并发一致性。

```powershell
testos plugins install mongodb_observer --version 1 --project . --preview
testos ci-check --project .
testos ci-check --project . --plan-pin <已批准计划的完整摘要>
```

预览不安装。ci-check 无摘要时只显示影响分析。指定摘要时仅用于可信本机执行器，必须有尚未消费的一次授权。退出码 0 表示核对通过（分析模式只表示分析完成），1 表示 BLOCK，2 表示证据或授权不足等未完成情况。不要在不可信的拉取请求中提供审批目录。详见 [ADR 0083](adr/0083-cited-rules.md)。

### 从需求、样本到复测

可以对编程助手说“用 TestOS 检查当前项目中与本次修改相关的行为。先列出测试选择和缺口，等我审核后执行。发现失败先保留证据，再修复实现并申请原计划复测。”

1. 让助手读取 inspect_project 的 guide。根据需求选择 choices 中的 arguments 调用 propose_test_plan。开发助手使用自己的模型。TestOS 不会为此转发代码、调用默认模型或自动授权。
2. 找不到现有测试时，examples 提供匿名候选编号、语言、参数个数和探针数量。只有一个候选时可以直接提案。多个候选先在本地用 `testos project-profile --project . --details` 查看名称、文件和拟用输入，再提供目标编号。没有合适的目标时请提供可信测试或独立接口契约。
3. 用 `testos review-next --project .` 查看并确认。样本检查只解释受限的 Python、JavaScript、TypeScript 整数表达式。系统围绕比较常数和零值建议最多 12 个输入，操作者填写独立需求引用以及按顺序排列的 JSON 预期数组。也可提供完整样本，如 `[{"args":[3,4],"expected":7}]`。最多 32 组不重复的公开合成样本。预期仅限整数和布尔值。版本化计划保存在项目目录，禁止填入秘密或私人数据。
4. 由助手先 inspect_test，再 run_test 和 test_result。失败后助手看到样本编号、类型和数值偏差方向。本地 `testos repair-context --project .` 可查看失败的输入、预期、实际值、目标位置、相关凭据。修复实现后让助手调用 propose_retest，重新审核。reuse 使用当前连接里已核验通过的历史模板，regression 使用有失败和复测记录的资产。每次都要重新授权，修改判据或替换引擎需要新计划。

项目配置按需重建，不另存密钥、审批或整份源码。结果只适用于这些表达式和样本，不能证明应用运行时、所有分支或完整项目正确。多参数输入组合和复杂业务断言需要独立补充。

### 接口与文件

OpenAPI 草案可提取内联 JSON 对象中最多 4 层、共 24 个必填字段的类型，以及数值上下界、字符串长度、数组长度。仍需核对省略项。引用、正则、枚举、数组项、可选字段等不在自动验收范围内。文件快照比较仍覆盖全部获准文件。本地保留前 64 个内容差异的字节长度、首个不同偏移量（从 0 起）及追加、截断或修改类型。助手仅收到数量。不会追踪两次快照之间发生又撤销的修改。

### WebSocket、MongoDB 和 Docker 观察

在独立目录准备一份 JSON 配置，以下每行是一份单独的示例。将容器 ID 替换为本机获准的完整 ID。不要使用生产环境或凭据。

```jsonl
{"mode":"websocket","port":8090,"path":"/events","fields":{"count":"integer"},"bounds":{"count":{"minimum":1}}}
{"mode":"mongodb","port":27017,"database":"sample","collection":"items","expected_count":2}
{"mode":"docker","container":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","running":true,"max_restarts":0}
```

```powershell
testos plugins install websocket_observer --version 1 --connection $link
testos setup-monitor $profile --connection $link
testos plugins doctor websocket_observer --connection $link
```

将 `$link` 设为私有连接目录，`$profile` 设为项目外的配置文件。其余两个观察器为 mongodb_observer 和 docker_observer。由助手选择同名 mode 提案，走 review-next。配置、插件版本、依赖或执行器变化后要重新核对，不会自动扩权。源码版需要相应的 testos-cli 可选依赖。项目级 install 只激活已提供的受信代码，不联网下载。

- WebSocket 限 127.0.0.1 明文公开事件流。默认一次连接读取一个文本 JSON 对象。配置 connections 为 1–3，每次读取 messages_per_connection 为 1–8，可用 sequence_field 指定已登记的顶层整数列，要求跨连接逐条递增 1。合计预算 4 秒和 64 KiB，含握手。只核对收取到的有限窗口，缺帧时不给通过。无业务消息发送，不跟随跳转。握手及协议级 Pong 仍会触及服务。
- MongoDB 仅限本机隔离、无认证副本。核对已存在的普通集合总数，期望上限 10000，达到 10001 后只表示超限。无任意查询、无文档内容比对，不提供事务快照。
- Docker 只从本地默认管道或套接字读取指定容器的运行、重启次数及可选健康状态。可加 oom_killed 核对内存耗尽状态，exit_code 只用于已退出的容器。进程需已有守护进程访问权限。仅保留状态摘要，不采集日志。外部服务不可达、集合缺失或所需状态缺失均不通过。

### 主动核对一次 gRPC 响应

Windows 本地候选已包含 grpcio。源码环境可启用 CLI 的 grpc 可选依赖。操作员先确认目标是本机隔离副本、方法只读、请求为公开合成数据。TestOS 无法从方法名推断是否写入，也不会还原外部服务。禁止将凭据或业务记录编码进请求。

将以下示意配置放在项目外。示例发送空请求，独立协议预期为十六进制 `0801`。从已审核的规范或基准样本取得预期值，不能用被测服务当次返回生成判据。

```json
{
  "mode": "grpc",
  "isolated_read_only": true,
  "port": 50051,
  "method": "/check.Service/Read",
  "request_hex": "",
  "expected_sha256": "fb8da7eb5b1b399e7321179dac9e9f65773d7331e1e30554e3911e4325e1ef19",
  "deadline_ms": 2000
}
```

```powershell
testos plugins install grpc_observer --version 1 --connection $link
testos setup-monitor $profile --connection $link
testos plugins doctor grpc_observer --connection $link
```

助手用 `propose_test_plan` 提议 `objective=grpc`，操作员通过 `review-next --run` 核对后执行。使用现有 agent-plan/8 和项目外配置指纹，变动需重审。仅向 127.0.0.1 的 1024–65535 端口发一次明文 unary 调用，禁用代理和重试。每次调用限 50–5000 毫秒，发送最多 4096 字节，接收最多 65536 字节。按原始字节核验，等价但编码顺序不同也会不匹配。响应不符为 BLOCK，超时、缺证、超限或 RPC 异常为 INCONCLUSIVE。回执只保存长度、匹配结果及失败类别。停用时执行 `testos plugins disable grpc_observer --connection $link`。旧版不能执行新观察器，原始回执仍可留存。

### 导入 gRPC 和 JMeter 的实测结果

使用已审核的负载摘要、各方法的准确样本数及允许的 P95 增长百分比。以下命令使用现有转换入口，输出到尚不存在的目录。

```powershell
python scripts/jmeter_pack.py --source grpc-client --profile profile.json --baseline before.json --candidate after.json --output checks
testos assist --project checks --describe
```

profile.json 只含 workload（64 位小写十六进制摘要）、counts（按方法名或 JTL 标签登记的数量）和 growth_percent（0–100）。默认 jtl 为 CSV，每行必须对应一个样本。grpc-client 或 grpc-server 仅接受单一角色、单个 [OTLP/JSON](https://opentelemetry.io/docs/specs/otlp/) 导出对象，带十六进制标识、纳秒字符串、[gRPC 属性](https://opentelemetry.io/docs/specs/semconv/rpc/grpc/) rpc.method、rpc.system.name、rpc.status_code。请先在本机选择该范围，混合角色、重复标识、不足量、缺失状态和失败基线均拒绝导入。失败调用计入候选，不导出请求体或原始标识。输出是待审核的离线检查包，不能证明原始负载相同或服务端数据正确。


## alpha.4 清理版 · 从需求或改动选择测试

先用 `testos setup --project <可信项目目录>` 建立连接。以下命令默认使用该连接，独立连接需在每一步使用同一个 `--connection <目录>`。自定义 TESTOS_PROJECT_HOME 时还要给助手的本地服务进程配置同一路径，否则无法复核项目证据。

- 让助手调用 `inspect_project`。语言、模块、前后端、数据库和消息客户端的线索来自静态扫描。返回的 recommended_checks 分开列出推荐依据和运营人员仍需提供的条件。依赖名只是提示，实际服务、安装状态、读取权限都需另行核对。
- 运行 `testos plan-project` 在本机核对需求编号、来源和行号。可要求助手用 `propose_test_plan` 提交 `{"objective":"requirement","rule":1}`，再打开 TestOS Review。助手只收到编号、选中和未选数量及摘要。目标文字与源码留在本地。
- 没有编号时，可在本地执行 `testos plan-project --goal "credit"` 预览，再加 `--save` 生成新文件，使用 `testos approve --plan <文件路径> --confirm` 逐项审核。目标只做测试文件和直接依赖路径的标识符匹配，包含英文拆词及中文相邻双字。不会据此编造断言或声称已覆盖该业务。无匹配返回 NEEDS_INPUT，请补充现有可执行测试或调整目标。
- 改动后使用 `testos plan-project --changes` 或助手的 `{"objective":"changes"}`。优先对比本连接最近一次能核验且覆盖全部识别测试的 v5 通过记录。没有该记录时用 Git HEAD。结合依赖、运行观察与既往失败。删除、无法定位、未解析依赖或历史损坏时倾向全量，扫描不完整、历史失败用例已修改、缺少驱动或超过 64 个文件时不生成可运行草案。支持现有 pytest、Node test 和符合原有条件的 Django 组。
- 每次执行只使用审核过的集合，在临时副本重复两次。临时目录不能阻止项目进程访问本机或网络，请仅批准可信项目。BLOCK 后用 `testos repair-context` 核对本地失败文件、可解析的 pytest 顶层函数定义行和两次都观测到的依赖。这些线索不能单独证明根因。也可指定 `--receipt <原始失败摘要>`。修复后让助手申请复测并重新审核。复测固定原范围。要覆盖其他变化，另起 changes 计划。
- `testos project-history` 中 project_defects 按连接、测试路径和测试内容摘要归组。使用同一测试文件的不同断言可能合并。修复后再次失败会增加 reopened。regressions 中的 asset 可用于已有 regression 提案。独立运行通过不替代失败记录。

## 随包观察插件

安装是为当前项目启用随包提供的受信实现。不会下载代码或安装服务。状态保存在项目外。PostgreSQL、MySQL 和 Redis 延续原有默认启用状态。RabbitMQ、Kafka 按项目显式安装。配置和授权分别管理，卸载不删除配置或历史。

```text
testos plugins list
testos plugins install rabbitmq_observer --version 1
testos plugins install kafka_observer --version 1
testos setup-broker <项目外的配置文件>
testos plugins doctor kafka_observer
testos plugins disable kafka_observer
testos plugins enable kafka_observer
testos plugins remove kafka_observer
testos plugins rollback kafka_observer
```

doctor 只检查版本、依赖与本机配置，不连接服务。rollback 交换最近两个安装状态，不恢复业务环境。只支持 observer/1 与当前实现版本 1。禁用、缺依赖、损坏或不兼容时不能发起新观察。旧报告可继续复核。

每个服务单独准备一份私有 JSON。下面是两个独立的合成示例。仅支持 127.0.0.1 上的可销毁副本。仅在获得相应授权时使用。示例阈值需按独立业务预期改写。

```json
{"mode":"rabbitmq","port":15672,"vhost":"/","name":"fixture-queue","user":"reader","password_file":"C:/LocalOnly/reader.txt","max_ready":0,"max_unacked":0,"min_consumers":1}
```

RabbitMQ 需已启用管理 HTTP API，专用账号仅获准查看指定队列统计，口令文件在项目外。让助手提出 `{"objective":"rabbitmq"}`。核对待取、未确认和消费者计数，管理统计可能延迟。参见 [RabbitMQ HTTP API](https://www.rabbitmq.com/docs/http-api-reference)。

```json
{"mode":"kafka","port":9092,"name":"fixture-stream","partition":0,"group":"fixture-reader","max_lag":0,"min_end_offset":2}
```

Kafka 仅支持本机单节点隔离环境的明文监听端口，目标必须同时能回答该分区和消费组的请求。使用 [ListOffsets v1 和 OffsetFetch v2](https://kafka.apache.org/41/design/protocol/)。可仅检查最小末端偏移量，或成对给出 group 和 max_lag。让助手提出 `{"objective":"kafka"}`。缺少提交位置、位置越界或读不到指标都返回 INCONCLUSIVE。偏移量差不等于成功交付消息数。两种插件均不读取正文、不消费、不确认、不提交偏移量，统计值满足阈值不能证明逐条业务处理正确。

## alpha.4 本机候选 · 能力发现和 Redis 异步检查

在已经连接的项目里，可以直接对助手说「先列出 TestOS 能做的检查，结合项目和上次的失败告诉我值得跑什么，等我审核」。`list_capabilities` 按注册记录列出能力、对应的提案目标和依赖。依赖可见、项目已绑定、实际运行成功是三个不同状态。空值表示这项元数据未提供或不适用。清单不会连接数据库、启动服务或执行项目代码。

`inspect_project` 结合语言、模块、工具线索、项目测试、接口契约和本地绑定给出 `recommended_checks`，同时列出推荐依据。扫描不完整时检查 `signals.partial`。历史按已核对的计划和失败位置归组。每组保留首次、最近一次失败的凭据、出现次数和已关联的通过次数。另一个计划偶然通过不会覆盖原失败。完整历史可用 `testos project-history` 查看。接口查询按表序号定位，差异列从 1 开始，按所选列名排序。缺失、额外、方向错误的行变化单列。助手看不到行键、列名或值。

### 观察准备

源码安装使用 `uv sync --all-packages --dev --extra mcp --extra redis --locked --inexact`。Windows 便携目录中可将下面的 `testos` 替换为 `.\testos.cmd`。仅连接可恢复的本机隔离副本。准备专用非默认只读账号，限制为指定键和所需命令。TestOS 只会读取，不会检查或修改服务器角色权限。不要在对话中粘贴凭据。

先在项目外创建私有配置。下面的 `port`、用户名、密码文件路径和预期由操作者提供，示例仅含虚构数据。键名以 `testos:` 开头。密码单独放在项目外的普通文件中。配置也保留在本机项目历史目录，须防止不受信任的进程读写。

```json
{
  "mode": "queue",
  "port": 16379,
  "user": "reader",
  "key": "testos:batch01",
  "password_file": "D:/TestOS-private/reader.txt",
  "submitted": ["job-A", "job-B"],
  "limit_ms": 500,
  "deadline_ms": 5000
}
```

```powershell
testos setup-redis D:\TestOS-private\queue.json --connection D:\TestOS-private\link
```

每个项目的每种模式保留一份绑定。重新绑定不授权读取。配置变化需要重新审核。首次连接使用下节的 setup 命令，单独做 Redis 检查可省略 --origin。

### 操作与判定

1. 要求助手用 `propose_test_plan` 的 `queue` 目标检查已登记的合成消息。运行 `testos review-next --connection D:\TestOS-private\link`，确认键、预期、时限并批准一次。助手先检查授权，再调用 `run_test`。接入前由操作者准备好独立生产者及记录器，确保在第一次读取之后开始写入。
2. `queue` 只用 LRANGE 读取指定 Redis 列表，要求首次为空。独立记录器将每次完成的回执作为一条 JSON 字符串追加到列表。每条形如 `{"id":"job-A","success":true,"elapsed_ms":80}`。本批所有工作结束后追加唯一的 `{"closed":true}`，其后不得再追加。最多 64 个不同预期编号、128 条回执，每条不超过 1024 字节。不要连接包含真实业务载荷的队列。
3. 在闭合批次里，漏发、重复、意外编号、失败或超过 `limit_ms` 均为 BLOCK。耗时来自独立记录器。缺失与重复按预期编号顺序定位，失败与超时按回执顺序定位。缺少结束标记、初始状态过期、观察中断或数据异常为 INCONCLUSIVE。通过仅证明本批可见回执符合要求，不证明端到端业务正确或消息系统提供恰好一次投递。
4. 检查状态变化可另用 `eventual`。改为独立键，将上面的 `submitted` 和 `limit_ms` 换成 `"initial":"pending","expected":"done"`，重新绑定并请求该目标。只用 GETRANGE 核对初始值和后续期望值，单值上限 128 字节。首次就处于终态不能通过。两种模式都在 250–10000 毫秒窗口内最多采样 50 次，超出观察窗口的结果不计为成功。
5. 由外部生产者停止并清理合成数据、恢复起点。让助手通过 `propose_retest` 申请原计划复测，另行审批。读取历史凭据不会再次访问 Redis。观察器不会投递、消费、确认、删除或恢复消息。

## alpha.4 本机候选 · 多步业务与并发一致性

适用于已在本机运行的可恢复副本。一个连接可供三款助手共用。本轮含插件的 alpha.4 本机候选支持 sequence。源码安装在仓库根目录执行 `uv sync --all-packages --dev --extra mcp --extra postgres --extra mysql --locked --inexact`。测试服务及其读写账号由项目方管理。服务必须同步完成写入，只操作可恢复的合成数据，没有外部副作用或其他写入者。

### 1. 绑定本机服务与只读观察范围

下面用虚构的库存与明细表演示。请替换为获批的本机副本和私有目录。项目根目录需有一份可识别的 OpenAPI 3 文件。已有目标的连接可跳过第一条命令。

```powershell
$link = "D:\TestOS-private\link"
uv run --no-sync testos setup --project D:\Demo --connection $link --origin http://127.0.0.1:8080
uv run --no-sync testos setup-observer postgresql 54329 testos_lab monitor_test --connection $link --password-file D:\TestOS-private\reader.txt --column stock.id --column stock.qty --column stock.cost --column events.id --column events.item
```

- MySQL 使用 `mysql` 和实际的本地端口。仅支持 127.0.0.1、1024–65535 端口、名称以 `testos_` 开头的隔离库。PostgreSQL 观察 public 普通表，MySQL 观察 InnoDB 表。提供一次性 **只读** 角色，列清单必须包含每张表的完整主键。仅选择公开、可无损转为文本的测试字段。上限为 32 张表、每表 32 列、合计 128 列、5 万行和 16 MiB 结果。
- 密码由操作员放在项目外、仅受信任的本机运行账户可读的 UTF-8 单行文件中。请勿放到项目、助手对话、配置片段或报告里。观察器仅在本机记录文件位置。项目私有目录、审批及密码文件须与不受信任的进程隔离，同一账户的任意文件访问不受 MCP 保护。
- 同一项目共用一份观察配置。更新需重新确认，改变范围会使旧计划无法按原指纹重跑。仅用 SQLite 时沿用下方 fixture-copy 和 flow。没有绑定服务器观察器时 sequence 也可选择受管 SQLite。工具不会替你部署应用或改写服务器数据库。

### 2. 让助手发起提案

> 请用 TestOS 的 sequence 查看这个项目的接口清单，选择符合我的目标的操作。针对我指定的写入步骤提出同时提交两次的方案。先等我在本机核对预期，再执行。若出错，列出失败步骤、表序号、请求是否重叠、未执行的操作和恢复状态。修复后申请原计划复测。

助手先用 `propose_test_plan(objective="sequence")` 读取匿名编号、路由分组和可选序列。再用 `operations` 提交 2–8 个操作编号。可选 `parallel_step` 从 1 开始，表示**序列中的位置**，只接受写入步骤。候选来自同一路由组的操作，可能为空，需结合业务目标判断。缺乏语义信息时请向项目方确认。

用 `uv run --no-sync testos review-next --connection $link` 审核每一步。选择编号来源、允许的记录编号、合成参数与独立预期。并发步骤同时发送 2–4 个相同请求，全计划最多 12 次。可声明预期的 HTTP 409 次数，其他请求必须满足成功响应契约，至少成功一次。共享编号必须一致。

每一步填入**整组操作结束后的净变化**，多行用竖线分隔。例如初始数量 10，两笔记录各扣 1 时，填写

```text
update stock id=1 qty=8 | insert events id=1 item=1 | insert events id=2 item=1
```

服务器字段采用数据库文本表示，SQLite 整数列按整数核对。只接受受限的公开合成值。更新时未列入预期的已观测列也要保持不变。测试结果仅涵盖所选列和已登记的判断，无法证明未观察数据、异步操作、数据库锁或不同用户的实际并发行为。

### 3. 恢复与复测

- SQLite 自动还原受管副本。对于结果不明的写入先停止服务并按 fixture-reset 的恢复流程核查。文件只观察，不自动还原。
- 服务器观察器只读。建议在计划中显式包含经过批准的业务清理操作。任何失败都会停止后续请求，清理步骤也不会越过失败运行。若最终数据无法核对回基线，保留 REQUIRED，整条序列不能通过。
- 待恢复时，先停止写入，恢复该副本、监测目录以及其他副作用，再运行 `uv run --no-sync testos confirm-recovery --project D:\Demo`。命令会重新读取数据库、监测文件和原始绑定。它不负责回滚数据库。核对成功后由助手提出 `propose_retest`，重新审批，保留原始失败。旧的恢复记录不得用于另一次执行。

## alpha.4 候选 · 让助手提议，在本机审核

安装版的默认连接可在开始菜单打开 **TestOS Review**。便携版运行 TestOS-Review.cmd。指定了独立连接目录时使用下方命令。三个助手共用同一组测试工具。每次只审核当前连接最后一条成功记录的建议，30 分钟有效。在可信的操作员终端查看计划并单独确认一次授权，授权十分钟内领取。旧的 review-plan 和 recheck 仍可使用。

```powershell
uv run --no-sync testos review-next --connection $link
```

加 `--details` 可核对原始提案和完整预览。保存版本计划与批准执行是两个动作。只保存计划不会执行。建议变更、审计摘要不符或证据缺失时重新提出建议。不要向助手提供审批终端或授权目录的写权限。

可以直接发给已连接的开发助手

> 请用 TestOS 检查本次改动。先查看项目和变更，再提出一个合适的测试方案。等我在本机审核后，重新核对授权并执行。列出失败位置和没跑的步骤。修复后通过 propose_retest 申请原计划复测，保留原始失败。

### 选择测试方法

| 目标 | 助手如何使用 propose_test_plan | 操作员审核内容 |
| --- | --- | --- |
| 项目、接口或页面 | 通过 project、api、ui、web 或 auto 提议 | 查看具体检查范围。缺少地址时按提示补齐 |
| 数据、状态、负载、表单 | 选择 data、state、load、soak、form 或 verification | 补齐本地参考文件、候选、预算或已有计划引用。复杂快照选项仍用 draft-plan |
| 业务接口序列 | 先选 flow 读取候选，再给出 operations 编号列表 | 核对每步路由、合成参数、数据库副本及独立变更预期 |
| 页面探索 | 先 discover，按需 expand，再 interact | 每轮分别批准。只处理最近一次已验证的发现结果，最多 8 页和 10 个可恢复检查 |
| 历史回归 | 从 analyze_changes.regression_review.candidates 选择 asset，目标 regression | 复核原始失败和同规则通过的复测，重新授权。相关性只影响推荐顺序 |

示例。助手先调用 `propose_test_plan(objective="flow")`。假设第 1、2、3、4 项依次为新增、查询、修改和删除，再调用 `propose_test_plan(objective="flow", operations=[1,2,3,4])`。编号由本次观测确定，接口含义不明时先澄清。助手只能看到方法、操作编号、关联分组和类型。不会收到路径、请求值、表名、截图或响应正文。

### 受管 API 序列

仅在项目方提供的可丢弃环境使用。项目内需有一份可识别的 OpenAPI 3 JSON。支持内联、公开、返回 200 或 201 的 JSON 对象，要求有必填字段。只提议基础文本、整数或布尔请求字段，按约束给出合成值供修改。复杂参数、认证、引用、响应数组及异步写入不在向导范围内。只有受限的数字 {id} 可以引用上一步响应。不要使用真实账号、凭据或业务数据。

1. 用 `testos fixture-copy SEED --project PROJECT` 查看副本计划，确认后加 `--approve DIGEST` 建立受管副本。将隔离服务指向返回的 working.sqlite。仅支持已声明主键、可关闭写入且使用回滚日志的 SQLite。不要对线上服务运行。
2. 在 setup 中绑定该本机服务的回环地址，或按提示先在本机绑定并重新提议。只有操作员能确认实际服务使用该副本，且没有外部存储、投递等副作用。
3. 在本机审核合成输入和业务预期。以虚构表为例，填写 `insert things num=7 qty=3`、`update things num=7 qty=9`、`delete things num=7 qty=9`。预期由需求独立给出。每步每表最多一条变更，多个表用 `|` 分隔。删除核对删除前的行。读取必须不改变数据。未声明字段没有值判据。向导对响应检查状态和必填类型，精确值需计划中的 expect。
4. 可选监测项目内一个应保持不变的子目录。每步自动比对文件和 SQLite 行，发现异常停止后续请求，保留未执行标记。在安全结束后自动复原数据库并核对。不会自动删除文件或恢复外部副作用。传输结果不明确时先停写并核实现场，再使用 `testos fixture-reset` 预览和确认恢复。

当前版本不会部署应用或验证外部服务身份。回退到 alpha.3 前请结束当前任务并保留原始连接，新格式的记录需回到支持版本查阅。[兼容与恢复说明](adr/0078-agent-handoff.md)

## 连接自检（dev/next）

已发布的 alpha.3 可用 `setup` 和 `TestOS-Connect.cmd`。下列自检和指定助手选项在开发分支提供。先把 `$project` 指向本机项目副本，`$link` 指向项目之外的专用新目录。把 `codex` 换成 `workbuddy` 或 `openclaw` 即可切换客户端。

```powershell
uv run --no-sync testos setup --wizard --client codex --project $project --connection $link
uv run --no-sync testos check-connection --connection $link
```

向导先核对生成的配置并通过本机连接列出必需工具。项目还没有默认计划时，会提供向助手请求草案的提示。已有计划仍需另行确认执行。自检默认核对三份配置，可添加 `--client codex` 只检查一份。它只启动 TestOS 自己计算的命令，不执行配置文件中提供的任意命令，不读取客户端个人设置，不调用付费模型，不消耗执行授权。

- `READY` 表示本机接口可用。客户端登录和模型操作仍为 `NOT_RUN`，请导入配置并在客户端调用 `inspect_project`。
- `PROFILE_MISMATCH` 或 `CHECK_SETUP` 时先核对项目、安装位置和连接目录，保留旧凭据。安装版从旧路径迁移时，请重新运行向导获取固定入口。
- `START_FAILED`、`TOOLS_MISSING` 或 `MCP_MISSING` 时检查当前版本、快捷方式和 MCP 依赖。请勿将完整配置粘贴到聊天中。

## 从助手建议到可复测的计划

以下命令从 alpha.3 开始提供。alpha.2 保留原来的 `draft-plan`、`approve` 和 `recheck`。授权人先给本机服务地址。地址与项目连接绑定，换地址请新建连接。

```powershell
uv run --no-sync testos setup --project $project --connection $link --origin http://127.0.0.1:8765
```

在任一已配置的助手中，请它调用 `inspect_project` 和 `propose_test_plan`。助手根据用户目标选择 project、api、ui、web 及已观察到的 GET 序号。无歧义时可用 auto。条件足够时返回 `selection`，只包含选择和摘要。缺少预期、负载约束等输入时继续使用下方的 `draft-plan`。模型无需读取数据库连接、具体 URL 或响应数据。

```powershell
$selection = Read-Host "助手返回的 selection"
uv run --no-sync testos review-plan $selection --connection $link
uv run --no-sync testos review-plan $selection --connection $link --confirm
```

第一条预览命令无写入。第二条重新生成并核对选择，分别确认保存版本文件和一次执行授权。范围变化会拒绝旧选择。计划文件按内容摘要命名，不覆盖 testos.json。接口类型来自项目自己的 OpenAPI 声明，无法凭类型核对业务金额。需要精确判据时保留独立计划。

助手先调用 `inspect_test`，再调用 `run_test`。修正后由操作员执行 `testos recheck --connection $link --confirm` 批准原计划复测。切换客户端时导入同一连接目录的配置。通过 `inspect_project.history` 查看近期结果，也可在本机使用下列命令。

```powershell
uv run --no-sync testos project-history --connection $link
$id = Read-Host "从 regressions 选择一个 id"
uv run --no-sync testos run-regression $id --connection $link
uv run --no-sync testos run-regression $id --connection $link --confirm
```

历史由本机授权和证据重建。只有关联的 BLOCK 和同判据 PASS 才形成回归项。篡改、丢失、未完成或未恢复的记录不能产生可复用授权。历史中的负载变化率是观察值，明确的退化判据见下方独立记录检查。切换项目、删除旧计划或变更判据后必须重新审查。

## 数据库、队列与资源记录

`snapshot-sql` 只输出一条有范围限制的 SELECT。由项目方以只读角色在隔离副本中运行，保存查询返回的单个 JSON 值。请固定字符集、时区和列类型，限定无敏感内容的文本可逆列。该检查只验证指定列的文本值和空值，不声称覆盖数据库的所有表、类型、外键或事务。

```powershell
uv run --no-sync testos snapshot-sql postgresql --column orders.id --column orders.amount
uv run --no-sync testos snapshot-sql mysql --column orders.id --column orders.amount
uv run --no-sync testos draft-plan state --reference expected --candidate first --repeated replay --database rows.testos-db.json --table-key orders.id --connection $link
```

分别把同一种数据库的独立预期、操作后和重复操作后的导出放到三个对应目录。每个目录的文件名必须相同。相同键按值比较，行序不影响结论。缺列、重复键、无效投影或超过 5 万行不能通过。可选的 `--workers` 仍需本机重叠证据。用 `testos approve` 审查并授权一次，助手才能核验。

`testos trace-plan <类型> <上限> --connection $link` 在新项目创建草案。默认文件是独立的 reference.json 与待核查的 trace.json。使用真实独立采集器提供的记录，勿让实现方自行声明通过。审批与复测方式相同。以下方法均离线检查，不操作宿主进程、不投递消息、不额外发压。

| 类型与上限 | 独立预期 | 观测记录 |
| --- | --- | --- |
| queue 5000 | submitted 为不重复的匿名请求 ID 列表 | closed 表明观察期已结束。deliveries 各行有 id、elapsed_ms、success。检查超时、缺失、重复、额外和失败 |
| process 268435456 | exit_code、max_gap_ms、min_duration_ms | samples 为从零开始的 elapsed_ms 与 rss_bytes，另有 complete、exit_code、survivors。核对采样峰值字节数、退出码与残留数量 |
| latency 10 | profile 为独立场景摘要，requests、failed、p95_us、valid | 同结构。只在有效、同摘要、同请求数时比较。示例允许 P95 上升最多 10%，错误请求阻断 |

### 分组顺序核验（dev/next）

使用 `testos trace-plan sequence 500 --connection $link` 建立顺序草案。两个文件位于同一项目目录下，随后仍需独立批准。以下例子允许不同组相互交错，每条事件的时限是 500 毫秒。reference.json 由独立预期提供，最多 2000 个非空且全局唯一的匿名事件 ID，每组非空且至少一组有两个事件。

```json
{"streams":[["a1","a2"],["b1","b2"]]}
```

trace.json 按独立采集器记录的实际交付顺序排列。elapsed_ms 仅表示该事件耗时。只有能够确认顺序且观测期结束时才填写两个 true。

```json
{"closed":true,"ordered":true,"deliveries":[
  {"id":"a1","elapsed_ms":40,"success":true},
  {"id":"b1","elapsed_ms":15,"success":true},
  {"id":"b2","elapsed_ms":45,"success":true},
  {"id":"a2","elapsed_ms":23,"success":true}
]}
```

交换 a1 与 a2 会使一组乱序，结果为 BLOCK。缺少可靠顺序或观察尚未完成时为 INCONCLUSIVE。普通 queue 计划保留原有无序语义。旧客户端不能执行 sequence，回退前请保留原计划和凭据，重回支持版本后再复查。

以上均为示例阈值。缺失数据和不完整采集不能判定通过。

## 持续连接

本节对应 dev/next 源码。Windows 安装版按[个人版说明](alpha.md)使用。下面的命令假设已在仓库执行 `uv sync --locked --all-packages --extra mcp`。先选一份可信、可丢弃的项目副本。所有示例只访问本机回环服务，服务启动、权限和业务预期由项目方提供。

```powershell
$project = "D:\sample"
$link = "D:\approvals\sample"
uv run --no-sync testos setup --project $project --connection $link
```

把连接目录里的一份配置导入助手。对应文件为 `codex.toml`、`workbuddy.json` 或 `openclaw.json`。一个项目只需配置一次。开发助手使用自己的模型理解用户意图。以下工具不调用 TestOS 配置的模型。

| 工具 | 助手能做的事 |
| --- | --- |
| `inspect_project` | 查看项目、测试、接口候选数 |
| `list_capabilities` | 查看可选方法、已检测的依赖和上限。运行前重新核对实际引擎 |
| `analyze_changes` | 优先对比同一连接最近可核实的完整 v5 通过记录，没有时对比 HEAD。读取依赖、历史失败和运行观察。无法可靠定位、扫描不全或存在删除时扩大到已识别的全部测试。最多返回 64 条匿名索引，执行选择不按此截断 |
| `propose_test_plan` | 从受限目标和可选 GET 序号生成建议，列出缺项。只读，不写文件 |
| `inspect_test` | 核对当前审批、方法、有效期和上一轮凭据 |
| `run_test` | 检查后领取一次授权，再次请求只读结果 |
| `test_result` | 重读原生证据。显示检查位置、差异数量、未执行步骤和失败类型 |
| `propose_retest` | 引用前一次凭据并给出复测建议。不能签发授权或自动重跑 |

给助手的一句话示例

> 用 TestOS 检查本次修改。先看影响范围和可用工具，再提出计划。缺少依据时说明缺什么。若有授权就执行一次，核对证据并告诉我哪个步骤失败、哪些没跑。只改实现，保留基准和测试。复测等我批准。

### 生成和审核计划

在操作员终端选下面一项。每次生成都新建项目根目录的 `testos.json`，已有文件会保留。助手可用 `objective` 和可选的 `get_step` 指定候选。目标、目录、字段、负载上限和审批仍由操作员在本机填写。未指定目标时只在项目测试和接口候选中有唯一选项时自动选择。

| 目标 | `uv run --no-sync testos draft-plan` 后附加的参数 |
| --- | --- |
| 项目回归 | `project --connection $link` |
| 第一条可用的 OpenAPI 3 GET | `api --get-step 1 --origin http://127.0.0.1:8765 --connection $link` |
| 固定页面检查 | `ui --origin http://127.0.0.1:8765 --page / --connection $link` |
| 接口后查页面 | `web --origin http://127.0.0.1:8765 --connection $link` |
| 负载观测 | `load --origin http://127.0.0.1:8765 --page /health --marker ready --users 1 --seconds 4 --connection $link` |
| CSV 对照 | `data --reference expected.csv --candidate actual.csv --key id --connection $link` |
| 重复操作后的状态 | `state --reference expected --candidate once --repeated again --database store.db --table-key ledger.id --connection $link` |
| 已登记受管表单或组合计划 | `form --ref $formRef --connection $link` 或 `verification --ref $planRef --connection $link` |

```powershell
uv run --no-sync testos approve --connection $link --confirm
# Ask the assistant to inspect, run and read the evidence. Review the fix first.
uv run --no-sync testos recheck --connection $link --confirm
```

首次领取限十分钟内。每次更换审批都要重新调用 `inspect_test`。复测会核对上次的原始凭据，保持检查条件、测试文件和引擎约束。变更测试范围需另行审批。项目测试会实际运行代码，临时目录无法隔离不可信脚本。浏览器要求本机 Chromium，负载还需要 k6。客户端进程和操作员终端必须能访问同一套引擎及证据目录。

### 方法与证据边界

- `agent-plan/1` 依次运行选定的项目测试、GET、固定页面和负载。第一个非 PASS 之后标记 NOT_RUN。表单序列和已有组合验证各自单独使用。页面检查只覆盖指定范围，发现可疑现象或证据不全时保留 INCONCLUSIVE。接口文档草案只检查允许的 GET、状态及必填类型，不推断业务值。未给 `--p95-ms` 时不作性能通过判定。稳态和分段稳定性使用原有预算，`soak` 可在文件中设 2–4 段，段间不计覆盖。
- 下例的 `records` 使用现有 JSON 记录插件，比较两次 GET 中指定列的类型、唯一键和每行内容。键顺序变化不算失败。响应体只在本地内存处理。失败信息包含步骤、按字段名排序的检查位置或行列差异。两次读取一致不能证明写入幂等。
- `json-lines` 插件每行接受一个 JSON 对象，可用 `file-check` 或数据计划核对日志导出。无需 `path`。示例规则为 `{"kind":"json-lines","columns":{"id":"integer","ok":"boolean"},"unique":["id"]}`。
- `state-check/2` 将首次操作、重复操作后的两个快照分别与独立基准核对。目录和关闭的 SQLite 副本由调用方准备，工具不会替用户重复提交。选用 `--workers 2` 时，下面的 `record_batch` 应绑定到重复操作的最终目录。重叠记录缺失不能判通过。

```json
{
  "format": "agent-plan/1",
  "api": {
    "origin": "http://127.0.0.1:8765",
    "steps": [
      {"path": "/items", "fields": {"items": "array"}},
      {"path": "/items", "fields": {"items": "array"}}
    ]
  },
  "records": [
    {"step": 1, "rules": {"kind": "json-records", "path": ["items"], "columns": {"n": "integer"}, "unique": ["n"]}},
    {"step": 2, "same_as": 1, "rules": {"kind": "json-records", "path": ["items"], "columns": {"n": "integer"}, "unique": ["n"]}}
  ]
}
```

以下章节仍适用于只开放三项工具的单次会话。

## 第一次试用

请在本机的 TestOS 仓库根目录运行以下命令。需要 Python 3.12、uv 和一个尚不存在的会话目录。首次获取开发版可运行 `git clone --branch dev/next https://github.com/zephastra/testos.git`，然后进入 testos 目录。安装依赖后，示例仅比较两份本机 CSV。使用客户端里的模型时可能消耗其额度。

```powershell
uv sync --locked --all-packages --extra mcp
New-Item -ItemType Directory -Path testos-results -Force | Out-Null
uv run --no-sync testos agent-kit examples/data-checks/export.json testos-results/first
```

核对两个文件、字段、唯一键和授权内容。示例特意让两行的金额互换，合计保持不变。确认后在本机把 APPROVAL_DIGEST 替换为上一步的 approval_digest。也可以用已经安装的 testos 直接运行。

```powershell
uv run --no-sync testos agent-kit examples/data-checks/export.json testos-results/first --approve APPROVAL_DIGEST
```

选择一个客户端。仅合并生成文件中的 testos 条目，保留现有服务器配置。检查客户端信任提示并重载连接。文件包含本机绝对路径和单次授权信息，请勿发给他人、提交到 Git 或粘贴进模型对话。远程托管的客户端需要能在运行 TestOS 的同一台机器启动标准输入输出进程。

| 客户端 | 取用的文件 | 配置位置 |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | codex.toml | config.toml 中的 `[mcp_servers.testos]`，用 `codex mcp list` 核对 |
| [WorkBuddy](https://open.workbuddy.cn/docs/connector) | workbuddy.json | 本地 MCP 配置的 `mcpServers.testos`。仅支持手动填表时选 stdio，复制 command 和 args 数组，保留每个参数的边界 |
| [OpenClaw](https://docs.openclaw.ai/tools/mcp) | openclaw.json | openclaw.json 中的 `mcp.servers.testos`，用 `openclaw mcp probe testos --json` 核对 |

在助手中发送下面这句话。客户端可能给工具名称加上 testos 前缀。

> 请用 TestOS 查看我已批准的测试。可以运行就运行一次，然后取回结果。告诉我失败位置和建议修复。不要修改预期、授权或测试记录。

| 工具 | 作用 |
| --- | --- |
| inspect_test | 查询本次计划摘要、可用状态、有效期和上一次结果摘要 |
| run_test | 执行唯一一次获批的测试。完成后再次调用会核对并返回缓存凭据 |
| test_result | 断线后重读已核对的结果，不会发起测试 |

本例应得到 **BLOCK**，变化位置为第 1、2 条数据。三个配置共用一次机会，首次执行需在批准后 10 分钟内开始。过期须新建目录并重新批准。若出现 CLAIMED_UNKNOWN，原进程可能尚在运行或中断，先用 test_result 核实，排除待清理状态后再决定是否重新授权。INCONCLUSIVE 无法证明通过。工具不接受外部地址、命令、路径或输入值。默认结果包含计数、差异位置和摘要，详细文件名只保留在本机。

## 修复并复测

开发助手可根据差异在其已有权限内提出修复。对于带源码清单的隔离任务，也可用 [data-agent](extensions.md#data-agent) 单独审核可分享的公开源码。先预览具体内容，再在带有 `--offer` 的同一命令上追加 `--clients testos-results/proposal-config`，把生成的同名 testos 条目临时替换到所选客户端。提议会话只接受一次编辑草案。使用 `--patch` 导出供人审查的补丁，无自动应用权限。普通导出与状态检查无源码读取或补丁能力。

在工作副本修正程序并重新产生候选输出，保留原始失败和独立基准。重新核实授权时请将预览中的 parent 与原来的 receipt 比对。两次调用均使用相同的尚未创建的新目录。

```powershell
uv run --no-sync testos agent-retest testos-results/first testos-results/second
uv run --no-sync testos agent-retest testos-results/first testos-results/second --approve APPROVAL_DIGEST
```

替换客户端中的 testos 条目并重载。原连接仍只指向旧结果。用 `testos data-result testos-results/first/result RECEIPT` 可在本机离线核对原数据凭据。状态检查使用 `testos state-result`。移除 testos 条目即可断开，保留原凭据与已消耗标记。

## 目录、数据库与并发检查

将以下内容保存为 plan.json。expected 是独立准备的预期树，actual 是受测工具产生的实际树，两者是 plan.json 旁不同的目录。仅检查文件时去掉 database 和 keys。每个目录最多 512 项、16 MiB、12 层子目录。比较相对路径、空目录和文件内容，忽略时间与权限，拒绝链接、多硬链接及空基准。结果只涉及最终状态，过程中创建又删除的文件不在覆盖范围内。

```json
{
  "format": "state-check/1",
  "reference": "expected",
  "candidate": "actual",
  "database": "output.sqlite",
  "keys": {"accounts": ["id"], "operations": ["id"]}
}
```

指定数据库时，两侧都应有已关闭、无旁路日志的 SQLite 回滚日志格式副本。逐表声明非空唯一键，可用复合键。最多 32 张普通表、总计 5 万行。内存副本中检查完整性、外键、结构、每个键的所有列值及类型。未声明的表、重复键、不可读或变化的副本均不能获得通过。其他文件仍按内容检查。可用 `testos state-check plan.json testos-results/result` 预览，再用 `--approve DIGEST` 本机检查，或将该计划交给 agent-kit。

并发检查在计划中增加 `"workers": 2`。由项目方在获准的隔离测试程序中调用以下接口，独立准备正确的最终状态，在两个操作后分别核对业务记录和操作流水。先用全新的测试目录，待检查完成后按项目环境管理约定恢复副本。

```python
from pathlib import Path
from testos_cli.state_check import record_batch

# submit_once(worker_id) is supplied by the trusted local test harness.
# Return after completion. Raise on a failed operation. Set a timeout in the client.
record_batch(Path("actual"), 2, submit_once, Path("batch.json"))
```

该函数会实际并发调用传入的函数 2–8 次，必须自行确认目标、写权限和复位方案。助手不能从 MCP 提交函数。观测器使用同一进程高精度时钟，记录每次调用起止、完成状态和最终目录摘要。操作未真正重叠、证据缺失、操作异常或目录摘要不匹配均不能判通过。重叠表示客户端调用窗口有交集，数据库内部可能串行。该检查不推断容量、不同用户身份或全机无副作用。历史轨迹由可信测试人员单独保留，复测时须为新一批操作保留新的 batch.json。
