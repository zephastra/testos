# 验证表单是否真正保存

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
