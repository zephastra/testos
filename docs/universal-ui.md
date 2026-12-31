# TestOS 通用界面测试与独立验证

2026-12-21 · [总纲](../VISION.md) · [交付顺序](../ROADMAP.md) · [ADR 0055](adr/0055-universal-ui.md) · [实测与边界](implementation-status.md#w4-universal-ui)

<a id="web-check"></a>

## 已部署网站的无源码试测

本地开发版命令 `testos web-check` 只接入客户明确批准的单个 HTTPS 域名。使用可信测试站点、专用低权限角色和非敏感样例。先核实哪些菜单和 GET 请求可以读取。禁止把生产数据、凭据、含令牌的链接写入计划或聊天。单独核准登录，默认不允许创建、修改、删除业务数据。先检查登录页和一条关键流程。

### 1. 生成并审阅范围

需要 Python 环境中的 TestOS CLI、Playwright 和受支持的 Chromium。以下域名是占位符。路径和选择器要按实际页面核对。可以先把登录页作为普通页面做一次无账号观察，再创建独立的登录计划。

```text
testos web-check init https://app.example/signin public.json
testos web-check run public.json public-map --show-links
testos web-check run public.json public-map --show-links --approve APPROVAL
testos web-check init https://app.example/home plan.json --login-page /signin --login-post /session --ready "#signed-in" --manual
```

不带 `--approve` 只预览。检查计划中的每条路径、期待结果、时间和请求上限，用本次输出的 `approval` 替换 `APPROVAL`。每次实际执行都要使用全新目录。`--show-links` 仅在本机显示同站无查询串的候选路径，含链接、表单目标、被拦截的读取或跳转。路径仍可能包含内部信息，请勿共享终端记录。新增路径须确认后再写入草稿。

查询参数名称支持浏览器规范编码的多语言字母和数字，例如 `/items?%E7%B1%BB%E5%88%AB=&page=1`。路径和参数值的限制保持原样。审批与实际请求逐字匹配，不接受任意值、换序或解码后替换。更新执行器后原回执仍可离线核对，新执行须重新审阅计划。

### 2. 登录和功能核验

将已审阅的配置保存在本机私有目录。下例展示如何确认会话、检查面板能否打开、比较两页显示值，以及按确认的固定文本核验。界面选择器采用简单 CSS，页码从 1 开始。仅制作地图时去掉 `interactions` 和 `checks`。

```json
{
  "origin": "https://app.example",
  "login": {"mode":"manual","page":"/signin","post":"/session","ready":"#signed-in"},
  "views": [{"path":"/home","ready":"#summary"},{"path":"/detail","ready":"#detail"}],
  "reads": ["/favicon.ico","/api/summary"],
  "static_dirs": ["/assets/"],
  "interactions": [
    {"page":1,"action":"click","target":"#expand","appears":"#panel"}
  ],
  "checks": [
    {"source":{"page":1,"field":"#summary"},"other":{"page":2,"field":"#detail"}},
    {"source":{"page":2,"field":"#status"},"expected":"Ready"}
  ]
}
```

```text
testos web-check run plan.json first
testos web-check run plan.json first --approve APPROVAL
testos web-check verify plan.json first RECEIPT_SHA
```

Windows 手动登录优先使用安装在标准位置的 Edge，使用临时窗口，登录等待上限 120 秒，整个会话还受计划时限约束。只在确认测试站点后输入测试账号。普通账号密码表单可选 `mode=form`，从交互终端隐藏输入，必要时设置 `user_field`、`password_field`、`submit`。登录后每个受保护页面都应有同一个可见的 `ready` 标志。会话过期时停止。仅支持一次同站 JSON 或表单编码的登录提交。跨域单点登录、独立验证服务、多个登录提交、非标准端口、内网、第三方资源和依赖实时连接的页面需要单独评估，不能临时放宽范围。

### 3. 让助手选择操作

```text
testos web-check draft map.json map-folder RECEIPT_SHA draft.json
testos web-check draft map.json map-folder RECEIPT_SHA draft.json --choices selected.json
testos web-check run draft.json exercise
```

以证据完整、没有交互和写入的地图为起点。第一条命令只输出匿名候选和说明。助手返回纯 JSON，例如 `{"probes":[{"page":1,"control":3}]}`。只允许地图中已有的可用空文本框、搜索框、多行文本框、复选框或双选项下拉框。单份建议最多 8 项。空建议需要澄清。也可以配置现有模型连接并用 `--goal` 预览匿名内容，再用本次摘要单独批准一次模型调用。目标本身也会发送，只写可公开的需求。助手无法添加路径、登录或提交。审阅新草稿后再运行。控件结构不匹配会停止试填。控件能切换和恢复只证明所观测的行为。

### 4. 单独批准的合成数据试验

只在可丢弃、有恢复方案的测试副本中使用 `trial`。必须显式声明 `disposable` 和 `recovery_confirmed`，填写 `form`、`field`、`submit`、`create_post`、`listing`、`rows`、`remove`、`remove_post`、`marker_key`。列表页须设置数据加载完成的 `ready`。执行还需 `--approve-trial`。新增和清理各一次，仅允许单个合成字段。其他类型表单留待复核。若记录仍可见、响应丢失或执行中断，保留 `checkpoint.json`，核实合成标识和副本恢复情况后再测试，严禁盲目重发。

### 5. 查看报告和复测

查看本地 `report.html` 和 `receipt.json`。保留原始摘要。退出码 0 表示本次声明的判据通过，1 表示明确不符，2 表示参数、环境或运行异常，3 表示仅观察、待澄清或证据不足。分母只包括登记页面和声明的检查。未登记页面、后台落库与未验证业务规则不能算通过。

```text
testos web-check run plan.json retest --previous first --sha RECEIPT_SHA
testos web-check run plan.json retest --previous first --sha RECEIPT_SHA --approve NEW_APPROVAL
testos web-check focus plan.json retest RETEST_SHA focused.json
```

复测必须使用同一份计划和执行器。最后一条命令按前次失败或页面变化筛选要执行的检查，保留原地图，移除试验写入。它只生成待审草稿，不能抵消原始失败。[决策及恢复边界](adr/0102-approved-https-ui.md)

<a id="web-session"></a>

### 6. 用一次登录连续操作

`web-check session` 接受下列结构。以下为虚构工单系统的本地计划示例。按实际获准的地址、只读请求、页面标志和业务预期调整。不要把凭据、真实标识、敏感字段或业务内容填入计划。旧计划只取访问范围放入 `site`。入口不执行旧的试填、写入和断言。

```json
{
  "format": "web-session/1",
  "site": {
    "origin": "https://app.example",
    "login": {"mode":"form","page":"/sign-in","post":"/login","ready":"nav"},
    "views": [{"path":"/home"},{"path":"/tickets","ready":"#toolbar"}],
    "reads": ["/overview","/filters","/list?page=1"],
    "static_dirs": ["/assets/"],
    "seconds": 240
  },
  "steps": [
    {"title":"Open collection","page":1,"kind":"click","text":"Tickets","destination":2},
    {"title":"Default query","page":2,"kind":"click","target":"#query","appears":"tbody tr","after":[1]}
  ],
  "compare": {
    "page":2,"after":[2],"table":"table","key":"Reference","field":"Priority",
    "opener":"button.view","caption":"View","detail":"[role=dialog]",
    "detail_key":".reference","detail_field":".priority","detail_read":"/ticket/{id}"
  }
}
```

```text
testos web-check session session.json first
testos web-check session session.json first --approve APPROVAL
testos web-check session-verify session.json first RECEIPT_SHA
testos web-check session session.json repeat --previous first --sha RECEIPT_SHA
testos web-check session session.json repeat --previous first --sha RECEIPT_SHA --approve NEW_APPROVAL
```

预览后核对计划本身，目标、角色、读取清单、动作、时间和模型分享范围一起审核。账号通过本地隐藏输入、仅本进程环境变量或手动登录提供。手动登录需要完整浏览器。读取依然逐字匹配。仅在详情确实需要一次按行标识读取时设置 `detail_read`，标识仅支持字母、数字、下划线和短横线。若为已经登记的独立详情页，用 `destination` 指定页号。默认留在本页查找抽屉或弹窗。不能仅根据进度、图标或相近文案推断状态。必要时以 `part` 指定已确认的列内子元素。

默认从当前页依次选择首个可用动作，每项最多一次。必经操作必须写入 `after`，编号从 1 开始。只试填空白且支持约束的文本、搜索、数字框，可逆选择和勾选会立即还原。操作可用 `navigate`、`click`、`hover`、`scroll`、`wait`、`fill`、`select`、`check`。同页点击和悬停需要指定新出现的标志。滚动默认每页最多 6 次，首次进入时检查下方区域再回到原位。页面抽样上限 12000 个元素，匿名控件清单上限 100。长页面、嵌套滚动和虚拟列表仍可能有未观察区域。

希望助手逐步选择时，预览和执行两次都添加同一组选项。

- `--mode agent` 用标准输入输出逐行交换 JSON。每次收到 `AWAITING_CHOICE` 后可回传 `{"choose":1}` 这样的已提供编号。0 只在可核对时提供，会打开第一条可见记录并结束核对。字符串指令 `observe`、`list_controls`、`read_table`、`wait` 会再次取样，`pause` 后仅接受 `resume` 或 `stop`。人工可在同一通道接手选择。暂停仍占用总时间。进程结束无法恢复登录。
- `--mode model --goal "Compare ticket priority"` 使用本地配置的模型服务。先检查目标、所有步骤别名、发送结构、接收服务及轮次上限。每轮最多一次请求。默认模式不会调用外部模型。
- `--show-links` 仅供本地终端查看候选路径。不得把输出转给模型或公开保存。未登记请求不会自动放行。

离线校验使用原摘要，复测只接受完整的原始核对并按原动作编号重新执行。每次仍从第一条可见记录取样。回执不存标识，不能证明前后两次选中了同一条记录。[决策和恢复](adr/0103-read-session.md)

## 设计目标

用户只需要描述工作、确认范围、检查结果。系统应能回答“访问了哪里、动了什么、凭什么判断、哪些没测、修复后能否在相同条件下复现”。借鉴 TestSprite 从需求进入探索、产出可复用流程并交给开发工具的做法，以及 Testkube 将执行环境、专业工具和运行记录分开管理的思路。TestOS 在现有本机工作流上组合这些能力，重点保留独立规则、历史失败、环境指纹和跨驱动证据。这里记录的是产品选择，未进行竞品胜率测评。

业务名词只属于样本、模板或项目适配器。控制台表单、数据筛选器和设计工具的滑块都可以使用同一套观察和复测机制。确认库存是否正确、消息是否持久化、撤销连线后工作流是否仍可执行，则分别需要独立的业务事实。模型可以建议观测与操作顺序，判据由用户确认并通过现有审批固定。

另有[本地表单验证](local-form.md)，通过明确批准的测试适配器检查写入、重新打开后的读数及副本恢复。可选已审核的本地脚本，对照表单输入与浏览器实际生成的 JSON。该入口不扩大原巡检的网络权限。

## 在本机隔离应用中使用测试角色

当前入口仅限 CLI。先按[隔离应用示例](../scripts/oss_ui/README.md)准备操作者审核的本机测试适配器。它必须实现[会话契约](adr/0059-isolated-role-session.md)。没有适配器的普通网站不能直接使用这个模式。用户不需要在计划里填写登录凭据。

```json
{
  "origin": "http://127.0.0.1:8765",
  "pages": ["/"],
  "assets": ["/static/site.css"],
  "discover": true,
  "explore": "state-v1",
  "data_revision": "fixture-v1",
  "session": {"role":"reader","routes":["/","/list","/search"]}
}
```

```powershell
uv run testos ui-tour --plan role.json
# 确认适配器、页面、资源与角色后，使用本次预览的摘要
uv run testos ui-tour --plan role.json --approve $approval --test-session
uv run testos ui-map $folder --sha $sha --mode pages --draft next.json
```

`routes` 是已审核的允许范围。只有实际观察到的链接才能加入下一轮草案，`pages` 是本次运行范围。`next.json` 需重新预览和批准。角色中断时先检查适配器，禁止自动换身份继续。可逆检查增加原生单选组、日期和时间，暂不覆盖自定义日期弹窗、无初选项的单选组、跨午夜区间和任意步长。单次巡检不提交表单。

## 在桌面端或已配对的 Web 端使用

1. 在隔离环境启动待测 Web 项目，使用 `http://127.0.0.1:端口/路径`。只选可信的测试副本，先确认 GET 本身不会改变数据。若依赖脚本、样式或读接口，逐项审查同源资源。写入、登录、携带查询参数及跨域服务不在本模式内。
2. 从新建测试进入 UI 自动巡检节点。填写入口，勾选「状态地图」，点击「发现页面与控件」。查看预览、确认后才发起发现。Web 必须先配对本地执行器。
3. 查看已加载、计划外链接、采集缺口与未验证控件。用「加入候选页面并重新核对」或逐项选择路径，确认后再次发现。链接数会包含重复项和无法登记的路径。若有新的下级页面，可以重复此步。
4. 点击「加入可逆检查」选择系统能核对并还原的字段。按钮需单独审查，必要时绑定独立的期望结果。切换测试范围会使旧发现失效。可选的 AI 排序仅从候选中提议，默认不发截图、输入值或真实网址，分享短标签须逐项选择。
5. 「预览并执行」中核对最终计划，确认后运行。报告先看具体失败与缺口，再看交互数和剩余未核对项。HTML 表格可跳到页面记录，对照操作前、观察时和操作后的状态摘要。原始判据和观测以归档 JSON 为准。

## 用命令行或 Agent 接入

下面在 TestOS 源码目录运行，示例端口替换为自己的隔离服务。运行结果保存在默认的 `artifacts`。先预览，然后将该次预览给出的摘要用于同一个命令。以下代码中的变量表示对应步骤的输出，不要混用审批摘要和报告摘要。

```powershell
$entry = 'http://127.0.0.1:8080/'
uv run testos ui-tour --explore $entry
uv run testos ui-tour --explore $entry --approve $approval

# $folder 是本次 report.html 所在文件夹，$sha 是同次输出的 SHA256
uv run testos ui-map $folder --sha $sha
uv run testos ui-map $folder --sha $sha --draft pages.json --mode pages
uv run testos ui-tour --plan pages.json
uv run testos ui-tour --plan pages.json --approve $pagesApproval

# 用新的发现记录生成可逆动作计划，动作默认未执行
uv run testos ui-map $pagesFolder --sha $pagesSha --draft checks.json --mode checks
uv run testos ui-tour --plan checks.json
uv run testos ui-tour --plan checks.json --approve $checksApproval
```

没有额外页面时直接从入口发现生成 checks。页面和动作草案要求单环境、无动作且无采集缺口。受限资源可按[资源发现规则](adr/0058-observed-resources.md)单独处理。

<a id="page-accessibility"></a>

### 只给一个本机网址，查找缺失的标签和名称

使用已授权的隔离站点，确认打开页面和加载资源没有业务副作用。先按[本地工具说明](ui-testing.md)准备固定版本的 axe-core 4.10.3。以下命令不需要项目源码、数据库或字段映射。将预览输出的计划摘要填入 `$approval`，运行后使用档案目录和本次报告摘要离线复查。

```powershell
uv run testos ui-tour --explore $entry --accessibility
uv run testos ui-tour --explore $entry --accessibility --approve $approval
uv run testos ui-map $folder --sha $sha
# 同一地址修复后，用原计划复测
uv run testos ui-tour --explore $entry --accessibility --approve $approval --replay $folder --replay-sha $sha
```

只检查表单标签、按钮名称、图片替代文本和颜色对比度。问题进入 REVIEW。缺少工具、检查失败或有未决项时，查看 `accessibility.gaps`。未复现不代表业务通过。通过 `--plan` 读取已保存计划时，以计划内的 `axe` 为准。

`ui-map`、`agent.json` 和只读 MCP 的 `get_ui_map` 最多列出 32 个有告警的视图，每个视图最多 12 条位置提示。位置按同类 HTML 标签的文档顺序计算，排除隐藏类型的输入框。JSON 序号从 0 开始，报告从 1 开始。只提供前 500 个同类元素中的位置。无法定位时保留计数，旧记录不推测位置。

### 让 Agent 按告警选择试填字段

对上一步的完整单环境发现记录，可在本机预览一次试填。预览本身不访问站点。

```powershell
uv run testos ui-agent $folder --sha $sha --goal forms --context anonymous --limit 1
```

先核对候选动作、合成样本和共享内容，再按[一次性会话说明](../scripts/oss_ui/README.md#ui-agent)单独批准。旧发现记录如缺少控件关联信息，需重新巡检。缺少工具、页面加载不完整或缺少证据时先补齐，不自动补测。可向 Agent 提出这样的要求。

> 从可试填的字段中，优先检查有标签告警的那个。看看输入是否被意外改写，复查原值是否恢复。不要提交。

候选的 `finding=label` 表示该字段有标签告警。试填结果中的 `retained_trial_value` 表示文本是否保持，`recovered` 表示是否恢复。即使输入保持正常，仍需单独复查标签问题。若看到 `label_finding=CHANGED`，页面在发现后发生变化，需重新巡检并核准。页面预先填入内容的文本框不在此次试填范围内。

### 补充资源与复测

```powershell
# 仅有路径或来源拦截时，从记录中提议同源静态文件。此步骤不联网
uv run testos ui-map $folder --sha $sha --mode assets --draft assets.json
# 核对静态文件来源、内容和范围，预览并按新摘要批准
uv run testos ui-tour --plan assets.json
uv run testos ui-tour --plan assets.json --approve $assetsApproval
# 使用重新发现的无缺口记录，先筛选实际观察到的链接，再应用预算
uv run testos ui-map $fresh --sha $freshSha --mode pages --include-page /list --include-page /search --draft scoped.json
```

资源草案不能访问外域，不能自动执行。`--include-page` 只筛选新增链接，不能补入未见路径。旧记录若缺浏览器分类需重新发现。控件统计含隐藏和重复项，画布元素数不等于画布内部功能数。[三类应用验证](implementation-status.md#w4-oss-ui)。

无符合条件的动作、没有新增路径、输出文件已存在或证据不完整时停止。未选按钮不会被加入草案。浏览器运行时改变后需重新发现并批准。

```powershell
# 下一版用同一范围重新发现后，给出结构变动、缺失与历史失败页
uv run testos ui-map $now --sha $nowSha --previous $old --previous-sha $oldSha
uv run testos ui-map $now --sha $nowSha --previous $old --previous-sha $oldSha --mode changed --draft delta.json

# 原始结果须为 REVIEW，修复后保留原计划和同一服务地址
uv run testos ui-tour --plan checks.json --approve $checksApproval --replay $bad --replay-sha $badSha

# 在可信 Git 项目的 artifacts/tour-... 下读取指定的 CLI 运行
uv run testos mcp --project . --local-only --measurement "ui:${runId}:${reportSha}"
```

结构变化只用于排优先级。即使页面结构相同，按钮逻辑也可能变化。历史失败页的可逆操作可以重新起草，其他动作继续使用已批准的原计划。需验证原缺陷时用 replay，切勿以增量计划代替。MCP 的 `get_ui_map` 只读统计和匿名无障碍提示，不能批准、发起测试或修改判据。另有本机联合验证的单次授权复测接口，见 [ADR 0054](adr/0054-local-workflow-and-agent.md)。

## 能力与交付范围

| 工作项 | 本次可用 | 仍需验证或实现 |
|---|---|---|
| 1 界面感知 | 控件、可见性、禁用状态、约束与结构摘要 | 画布内部对象、跨框架嵌套、原生窗口 |
| 2 动作标准 | 填写、选择、切换、展开、激活和拖动等动作，浏览器负责定位 | 通用自由拖拽、触摸和其他平台的驱动 |
| 3 状态地图 | 按页面与环境记录初始状态、转换、链接及未达原因 | 隐藏状态、跨角色的完整路径图 |
| 4 探索策略 | 限额遍历、草案、已有模型辅助排序和人工审查 | 真实模型在新控件上的泛化效果、自动探索未知多步写流程 |
| 5 数据推导 | 由整数上下限、最短长度和必填限制生成边界检查 | 复杂格式、字段间关系、任意业务对象 |
| 6 隔离恢复 | 操作时断网、新浏览器会话复核、已有隔离数据库副本协议 | 任意外部服务的事务撤销 |
| 7 独立验证 | 浏览器原生约束、状态及已确认的结果观察，保留独立判据来源 | 无明确预期的业务正确性保持未知 |
| 8 联合验证 | 使用固定计划串联浏览器、GET、k6 和 SQLite，区分页面成功与数据异常 | 实际客户环境及容量目标 |
| 9 覆盖和证据 | 区分加载、操作、核验、失败、缺口，展示页面和状态证据 | 未登记业务总量未知，不给全站通过率 |
| 10 历史回归 | 计划、摘要、原始失败、结构差分、可逆增量草案和同计划复测 | 跨环境基线迁移、自动持续调度 |
| 11 Agent 接入 | 只读 MCP、脱敏交接、已有修复信号与限次复测 | 真实客户端处理本次新增地图并修复 |
| 12 通用性核验 | 三类上游软件的隔离页面、百页合成应用、正反例 | 未参与开发者的陌生项目验收 |

## 限制及如何读结果

- 只支持 Chromium 和明确登记的本机 HTTP 源。默认沿计划内的实际链接遍历，最多 128 页、深度 10、120 个交互或重复操作单位，每页至多 10 个交互、12 个重复操作单位。超过 20 页或 10 个交互须使用单环境。浏览器移动视口不提供手机系统测试。
- 每页最多观察前 500 个控件，展示前 30 个候选。只从前 150 个链接提取最多 127 条新路径建议。AI 辅助按已有上限只看前 30 个候选、最多 8 个页面分组，提议至多 10 项。配对请求仍受 32 KiB 限制，长路径或大计划需拆分。每一组到 540 秒停止扩展，600 秒为硬上限。超限、未达、被拦、不可比较和恢复失败要复核，不能算成通过。
- 数值要求原生空输入、有限整数上下界和单位步长。文本要求可推导的最短长度，最长推导到 128。滑块限原生水平控件。选项卡需要明确的活动项和可识别的 tablist。核对选中状态不等于核对对应内容。测试预设值保存在测试副本内，外部页面不得提供敏感数据。
- `verified` 表示已得到确定结果，包含失败。运行级 `OBSERVED` 表示范围内没有已记录的缺口或规则告警，`REVIEW` 要查看发现，`INCOMPLETE` 需要补证。MCP 的发布状态始终是 `UNDECIDED`。单次打开页面或脚本未报错不能证明业务正确。
- 导航边与动作分开统计。访问了 100 个链接指向的页面，不等价于真实点击了 100 个菜单，也不证明所有按钮、表单提交和跨页面事务都正常。

## 可复现实验

使用当前项目依赖和本机已安装的 Chromium。两个脚本只使用本机隔离内容，输出目录必须全新。

```powershell
uv run python scripts/check-ui-map-replay.py work/map-replay-new
uv run python scripts/check-ui-map-samples.py work/map-samples-new
```

第一个脚本建立一次性 HTTP 服务，按审批摘要运行发现、范围扩展、控件操作、故障和同计划复测。第二个脚本需要已有的 `work/w4-samples/admin-deps`、`work/w4-samples/storefront` 与 `work/w58/datasette-env`。它使用上游渲染后的内容和本机资源，Datasette 仅移除静态 CSS 查询缓存键。所有样本适配均留在脚本，未加入产品内核。具体版本、失败及复验结果见[状态页](implementation-status.md#w4-universal-ui)。

## 选择后自动复位的下拉框

普通选择应保持所选项，并可切回初始选择。如果业务要求选择后增加一个字段并复位，可参考[控件效果约定](adr/0060-control-effects.md)。当原检查出现选项复位、控件增加且重新加载恢复后，使用 `ui-map` 从原失败生成独立草稿。先查验页面的真实意图。用例里的 `path` 和 `test_id` 来自原计划，其余内容由审核人按公开需求填写。`option` 是原生选项的公开 value，`target` 是新控件的 name。以下是虚构示例。

```json
{
  "path": "/panel",
  "test_id": "select-4",
  "effect": {
    "source": "dimensions_v1",
    "option": "resize",
    "target": "width",
    "kind": "number"
  }
}
```

```powershell
uv run testos ui-map $folder --sha $sha --mode command --effect effect.json --draft followup.json
uv run testos ui-tour --plan followup.json
```

仅离线生成，须指定新文件。原计划需有单个环境、明确数据版本且证据无缺口。新草稿保留原访问范围，只检查指定动作。核对后使用新摘要执行。带角色的计划仍需 `--test-session`。目标字段必须原先不存在，新字段必须唯一、可见、可用并符合指定类型。选择后新增三个任意控件无法证明这个断言成立。新记录不能关闭旧计划的失败。
