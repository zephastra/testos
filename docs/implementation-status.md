# TestOS 实现状态

<a id="w4-exact-lookup"></a>

### 2027-01-01 · Phase 4 · W4.P4 / P5 / P7 / P9 · 精确查询与空结果复核

Windows、Python 3.12、Chromium。精确查询从审批模板按本轮标识生成，独立核对响应。可选空提示需要可见数据行为空、响应为空且页面提示与基线一致。旧意图摘要兼容，执行器改变后重新审批。见 [兼容与恢复](adr/0108-paged-form.md)。

- 隔离浏览器验证见本机 `work/w151/forms.xml`。授权开发副本以未使用标识为对照，两条既往已清理记录的精确查询均为空，提示摘要一致。仅复查当前可见范围，保留历史失败。见 `work/w151/order-preview.json` 的前三项。
- 明细表单预演首次缺少联动读取，保留该中断。核对查询范围后复查，待提交请求可携带非正数。请求在本机拦截，服务端是否接受、独立业务规则、联动和恢复均未验。材料留在本机 `work/w151/preflight4.json`，不据此判定业务通过或失败。

<a id="w4-linked-observation"></a>

### 2027-01-01 · Phase 4 · W4.P4 / P5 / P7 / P9 · 跨页选择和异常复查

Windows、Python 3.12、Chromium，授权可恢复副本。本机计划使用已审核的草案和现有浏览器驱动，验证跨页选择、字段联动、明细行编辑、必填校验与重置。未提交下游业务单据，未验库。

- 本机证据 `work/w150/first.json`、`second.json`。保留网络模拟中断及独立复查。故障时的输入保留和重置语义待维护方确认。
- `work/w150/linked/receipt.json`、`linked2/receipt.json`。首次读取范围不足，原结论保留。复查用新合成记录，校验双标识和联动字段。删除后观察曾将搜索词回显计为候选，独立读取及未使用编号对照均无结果。见 `work/w150/absence.json`。
- `work/w150/history/receipt.json`、`verified.json`。同执行器、同计划复现上一轮文本不一致。保留阻断、删除后刷新异常和未重复删除的独立清理复核结果。各记录均已确认查无匹配。原始材料仅存本机。

<a id="w4-mixed-form"></a>

### 2027-01-01 · Phase 4 · W4.P4 / P5 / P7 / P9 · 分页混合表单和历史失败复测

Windows、Python 3.12、Chromium。助手选择已审核的页面、控件、请求范围、样本及预期。[通用命令](universal-ui.md#mixed-form)拦截预演请求，按样本类型和值唯一关联。实际执行另行绑定计划和草案。[兼容性与恢复](adr/0108-paged-form.md)。

- `work/w149/forms.log`、`forms2.log`。保留准备时按钮文本差异与确认框文字相连造成的本地失败，修正后 4 项通过。`suite.xml` 相关回归 82 项通过，`types2.log` 类型检查通过。
- `work/w149/draft2/receipt.json`、`live/receipt.json`。预演未发送业务写入。新样本经新增、修改、删除后分别用新上下文核对查询结果及重开的表单，包含下拉选择和数值比较。最终确认不存在。
- `work/w149/regression.json`、`retest/receipt.json`、`verified.json`。保留原失败和后续独立清理证明。执行器变化后相同症状仍复现，BLOCK / REPRODUCED。未验证独立配置模型、全站自主规划、数据库或其他分页无变化。

<a id="w4-boundaries"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 单记录文本表单边界验证

Windows、Python 3.12、Chromium。助手选择字段、样本和检查条件，[通用命令](universal-ui.md#boundary-flow)处理请求范围、新上下文观察、独立判定和清理。[范围与兼容性](adr/0107-web-boundary-trial.md)。

- `work/w148/first/receipt.json`。空值与纯空格在前端拦截，重复编号被拒绝，模拟修改失败后原值保留。超长样本提交后不能完整读回，保留 BLOCK。
- `work/w148/readback.json`、`reconcile.json`。缺少邻行对照时停止，重新核对原回执和恢复标记后才允许清理。原文前缀只用于核实清理资格。
- `work/w148/verified.json`、`absence.json`。同执行器按相邻长度对照，短样本完整读回，长样本出现不一致。保留删除确认后刷新中断和后续独立查无匹配的证据。维护方仍须确认业务上限，提供修复版本后复查。

<a id="w4-single-replay"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 标准入口单次执行与自动复测

Windows、Python 3.12、Chromium。使用项目方确认可恢复的开发副本与既有测试角色。[计划声明](universal-ui.md#json-flow) · [数据范围及兼容](adr/0106-json-ui-flow.md)。新增可选的完整列表响应核验。助手选择动作和测试样本，通用执行器在新上下文重新加载列表、触发精确查询、核对界面和页面响应，再重开表单。界面和查询均不能代替数据库证据。

| 本地证据 | 观察 |
| --- | --- |
| `work/w147/shape.py` | 只读准备时拦截列表及其写入请求，用本机虚拟行确认控件与路径。第一次在保存后等待行操作超时，重新进入列表后完成定位。虚拟响应不计验收。字段、路径、样本和授权仅存放在本地项目资产。 |
| `work/w147/first/receipt.json` | 由当前助手在标准 `web-check flow --sign-in` 会话中选择动作。一次登录，15 步，587.40 秒。通过，未切换执行器。 |
| `work/w147/repeat/receipt.json` | 使用 `--previous` 与首轮摘要自动复测。一次登录，15 步，80.73 秒。无新选步，使用新编号。通过。 |
| `work/w147/verified.json` | 两次离线核验，确认复测父摘要、登录计划、执行器、操作计划和全部动作一致。两轮各发出 3 次写入，新增与修改均重新查询并核对 5 项，删除后查询无匹配，完整列表增加一条后恢复基线。各轮原有行和列表响应未发生可观察变化。 |
| `work/w147/list.log`、`types.log` | 隔离预约服务与相关检查 26 项通过。列表错值、查询独有的错值均判 BLOCK，计数不完整为 INCONCLUSIVE，缺少查询证据不能通过。388 个源文件类型检查通过。 |
| `work/w147/compatibility.json` | 以原计划和摘要离线复核旧版原生表单一份、未声明列表响应核验的旧版 JSON 首测和复测两份。三份原结论均保留，没有重新发送业务请求。 |
| `work/w147/suite.xml`、`suite.log` | 相关隔离回归覆盖 Chromium、Edge、登录与会话、原生表单、JSON、浏览器探索、受管副本与中断恢复。240 项通过，无跳过，包含上述 26 项。19 个相关文件格式和静态检查通过。 |

正式运行没有依赖客户专用脚本。项目计划事先准备，未把初次接入时间计入执行耗时。TestOS 自身未调用配置模型，无外发客户页面。结果仅限当次可见字段和同源页面响应，不涵盖数据库、后台联动、权限矩阵、其他模块或独立业务预期。旧有指定字段核对仍为 0/1。下一项为独立规则下的边界与异常输入检查，分开记录浏览器阻止与服务端拒绝。

<a id="w4-json-flow"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 单页应用与一次分段实测

Windows、Python 3.12、Playwright、Chromium。[使用方式](universal-ui.md#json-flow) · [范围、审批及恢复](adr/0106-json-ui-flow.md)。在 `web-check flow` 新增 `web-flow/2`，支持 JSON 表单、同源表单登录、弹窗、审批过的自然键和原地查询。助手选控件和样本，执行器检查实际载荷、记录归属及新上下文的回读。限定为单条、可见、可重开的合成记录。多页列表、批量写入、自动重新登录、文件上传、后台副作用及数据库恢复未验收。

| 本地证据 | 实际范围 |
| --- | --- |
| `work/w146/json.log`、`json2.log`、`json3.log` | 起初搜索页面的对话框路径不一致，修正后又发现空结果页不可见。保留空白反例，只有可见结果容器能确认查无记录。第三轮 18 项通过。 |
| `work/w146/suite.log`、`flowfinal.log` | 首次较大范围 232 项通过，跳过带窗口的登录。随后在独立 Edge 窗口补测该项，含其他回归共 43 项通过。结果有重叠，不相加。 |
| `work/w146/clientkey.log`、`previous.json` | 虚构预约应用，241 行基线包含两个空显示编号。新增、按编号查询、锁定编号改其他字段、删除及同路径回放。错编号与 HTTP 200 但业务拒绝的反例均未通过。旧版 Django 回执离线复核成功。 |
| `work/w146/complete.log`、`complete.xml`、`types5.log` | 加入原地查询后，设置 `TESTOS_RUN_GUI_INTEGRATION=1` 和 `TESTOS_WEB_HEADED=1`，在 Chromium 与 Edge 重跑 web-check、会话、受管副本、界面流程、浏览器探索等相关检查，237 项全部通过，无跳过。预约流程和重放各 15 步。388 个源文件类型检查通过，19 个相关文件格式和静态检查通过。 |

项目方确认现有开发副本可恢复并授权写入。助手选择一个低影响列表，使用 TestOS 登录、浏览器请求边界、字段投影和逐行比对，另有本地隔离的场景脚本处理业务入口与操作。前置尝试出现初始化异常和原有空编号，未写入。改用完整行及出现次数比对，保留新增编号唯一要求。仅一条合成记录实际写入。创建后查询仅返回一行。编辑时编号被禁用，首次读取遗漏此字段，自定义删除确认未完成。原回执保留未完成和待清理。续测重新确认编号及全部五个值，修改一项后核对五项，确认删除后恢复原行数。每段内原有可见行和列表响应比对一致，未保留客户原始行，不能跨中断证明全量连续性。

详见本机 `work/w146/customer-summary.md` 及其两份分段记录。客户站实测不能计为无干预自动通过。后续通用执行器改动只在本地隔离站验证，未重复创建客户记录。未调用外部配置模型分析客户页面，未核对数据库或执行备份还原。原指定字段对照仍为 0/1。下一步在获准副本验证无需项目脚本的单次完整执行与复测，具体业务规则需项目方独立确认。

<a id="w4-ui-only-flow"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 界面写入和独立回读

Windows、Python 3.12、Playwright、Chromium，隔离回环服务。[命令和输入格式](universal-ui.md#ui-only-flow) · [适用条件](adr/0105-ui-only-flow.md)。复用助手动作和确定性阶段控制。新增独立审批的 `web-check flow`，在新浏览器上下文中复用同一短期会话，按合成标记、稳定链接及原有行核对界面。无数据库访问。只适用于明确授权的可恢复部署、服务端原生表单和可完整核对的列表。尚未覆盖 JSON 提交、跨页批量数据、后台副作用、重新登录或数据库恢复。

| 本地证据 | 结果 |
| --- | --- |
| `work/w145/run1`、`plan-initial.json` | 首次 Django 新增后，搜索链接携带保留条件，无法绑定记录。INCONCLUSIVE，未尝试猜测删除，原回执保留 REQUIRED。已停止服务并处置临时数据库。 |
| `work/w145/run2` 至 `run4` | 只从主列表绑定精确路径，搜索结果仅佐证。另行批准 1200 请求上限。run2 通过，执行器修改后另建 run3 基线，run4 按其回执复测通过。 |
| `work/w145/run5` 和 `run6` | Django 5.2.20 自带管理页。按助手先前选择的 12 个动作建立新基线，再按摘要自动复测。各 576 次请求，新增、修改、删除各一次，三次搜索、两次重开表单、三次原有可见行核对，均为 UI_ONLY PASS。两轮各记 26 条含 unload 的控制台错误，采用审批时指定的记录模式。测试服务已退出，合成副本已清理。 |
| `work/w145/offline.json` | 六份回执与各自原计划离线核对，复测父摘要一致。原只读回执和两份受管副本回执也已复核，原结论不变。 |
| `work/w145/focus.log`、`second.log`、`third.log` | 首次自动复测遇到新主键后拒绝。其后加强标记边界时，紧邻的按钮文字使五项检查失败。调整为可见元素内匹配，增加近似名称反例，21 项通过。 |
| `work/w145/final.log`、`dynamic.log` | 本轮大范围检查 213 项通过。随后把明细行改为实际插入、移除和再添加。单独并行验证时 20 项通过、1 项失败。回读已证实字段不匹配，后续异常却覆盖了原始失败，记录为 INCONCLUSIVE。未确定后续异常的具体来源。 |
| `work/w145/failure-review.json`、`confirmed.log` | 保留原始错值回执，按实际回读证据离线重评为 BLOCK。修正后单独跑 22 项全部通过，含主动制造收尾异常并保留首次失败、动态行 22 步重放。最终类型检查 386 个源文件无误。两组测试有重叠，未合计。 |
| `work/w145/run7`、`run8`、`verified.json` | 修复判定逻辑后重建 Django 副本和基线，12 步原路径及自动复测均为 UI_ONLY PASS。各 576 次请求和 26 条 unload 控制台错误，三次搜索和三次原有可见行复查成功。两份回执离线复核成功，父摘要一致。服务已停，临时数据库已清理。 |

本地 HTTPS 测试站点用浏览器提交多字段表单，含日期、数字、单选下拉联动、复选框、文本和明细行。服务端故意存错字段、删除后仍保留记录均拦截。歧义、中断、预算不足和无清理授权都不能通过。调用方可直接逐步选控件，另可显式批准模型接收脱敏结构和目标。测试中使用会话助手及模拟模型，未向外部服务发送项目数据。未接入客户写操作。客户站仍需可见的同字段与只读详情入口，未重复登录。

<a id="w4-web-pilot-5"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 客户只读复测

按用户要求在完成本机验证后使用第四轮相同计划复测。下表每行对应一次独立会话，浏览器凭据仅经隐藏输入使用。未调用外部模型，未尝试写入、流转、导出或猜测详情地址。

| 本机回执目录 | 登录与请求 | 实际到达 | 结论 |
| --- | --- | --- | --- |
| `work/w144/live` | 1 次登录、13 个请求 | 首页 | 菜单在确认前发生变化，未进入列表 |
| `work/w144/retest` | 1 次登录、17 个请求 | 首页 | 原链接脱离页面，相同入口再次确认时又发生变化，停止 |
| `work/w144/ordered` | 1 次登录、21 个请求 | 首页与列表 | 2/2 登记页面，1/1 导航步骤，0/1 业务核验 |

交互模式对唯一且特征和地址完全一致的重绘菜单允许重新选择一次，不自动执行原选择。预先审批的顺序模式完成默认读取。未找到唯一的目标字段和获准详情入口，未打开详情，核对 0/1。保留 INCONCLUSIVE，交互模式对持续重绘的导航仍有限制。

<a id="w4-managed-exercise"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 单记录操作与独立核验

Windows、本地命令行、Python 3.12、Playwright 1.65.3、Chrome for Testing 159.0.8154.6。[使用方法](universal-ui.md#managed-exercise)与[决策](adr/0104-managed-web-exercise.md)。受管空表、整数主键、一个短文本投影、表单 POST、精确读取范围。主键从独立查询获得。每次写入后再加载列表，并复核新旧值和数据库。原有 HTTPS 入口没有新增写权限。

本轮助手根据两个公开界面的实时控件编号和标签选择操作，再由本机终端把选过的动作交给定版执行器。没有向其他模型发送页面。环境准备、路由、存储列、会话和控制台策略由操作者配置。应用采用公开发行包，本轮没有修改上游源码或在通用引擎写入应用名称、业务文字、按钮位置和字段映射。

| 公开副本 | 定版基线与自动回放 | 核验与恢复 |
| --- | --- | --- |
| Django 5.2.20 管理后台，受限临时角色 | `work/w144/django3/run7` 与 `run8`，各 12 步、245 次请求 | 新增、修改、删除各一次，3 次列表和数据库核对通过，副本已还原。每次另记 11 条控制台事件 |
| sqlite-web 0.8.2，空白本地表 | `work/w144/sqlite2/run7` 与 `run8`，各 12 步、73 次请求 | 相同核验通过，副本已还原，无控制台错误 |

保留原始中止记录。Django 初始严格模式因浏览器卸载策略控制台告警而停止，后续计划明确将控制台事件单列，PASS 仅对应数据流程。sqlite-web 初始插入后跳转未获批准，拦截并还原。加入确切只读分页地址后又因主键表达方式未匹配而停止并还原，随后显式声明键编码。两套副本均以最终执行器重新建立基线、核对摘要、原路径和父回执，未将不同执行器的结果算作同计划修复。所有临时服务已停止。

本机 `work/w144/full.xml` 192 项通过，含存储错值判定 BLOCK、助手中断后恢复、回执变化、越权路径、重复提交、重绘链接、受限 HTTPS 和旧浏览器流程。`work/w144/types-final.log` 覆盖 382 个源文件。没有验证任意陌生网站、多字段关联、远程写入、外部副作用恢复、独立用户或桌面交付。尚未推送或发版。

<a id="w4-web-pilot-4"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 按标签核对与第四轮只读试测

Windows、Playwright 1.65.3、Chrome for Testing 159.0.8154.6。[引导式会话](universal-ui.md#web-session)新增按标签核对单条记录的入口。给定已审核的站点范围、列表页、菜单、标识、业务字段和只读按钮名称后，预览前生成受限步骤。无需为该模式指定表格、按钮、弹窗和详情字段的 CSS。选择入口仍要求确切名称，支持单个可见弹窗及明确标签和值的关联，不能据此推断任意页面的业务行为。

本机隔离验证包含列取值、行内标签、值不一致、身份变化、筛选标签、按钮提示冲突、重复字段和拒绝越权提案。相关测试 129 项全部通过，类型检查覆盖 378 个源文件，上一轮的原始回执仍可离线复核。模型通道的自动化测试使用替身，客户现场使用本次对话助手通过 `--mode agent` 分两次提出检查组合，未调用其他模型或共享原始页面。记录位于本机 `work/w143/suite.xml` 和 `work/w143/types.log`。

第四轮按原范围比较同一业务字段和入口。登录后默认查询，未执行业务写入。可见表、标签和工具栏证据均未确认同字段详情入口。未打开详情，核对 0/1，保留 INCONCLUSIVE。

本机 `work/w143/live/report.html` 和 `receipt.json` 已以结束时返回的摘要执行 `web-check session-verify` 复核。此次使用新计划与执行器，不作为原计划修复成功的证据。真实验收仍需项目方确认当前角色可见的字段和只读入口，或另行提供获准的可恢复环境。没有新线索时不重复发起同一业务测试。未推送、未发布。

<a id="w4-web-pilot-3"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 引导式会话与第三轮只读复测

在 Windows 上用 Playwright 1.65.3 与 Chrome for Testing 159.0.8154.6 运行[引导式会话](universal-ui.md#web-session)。使用经审核的本地配置，当前助手通过标准 `--mode agent` 选择已登记链接及暂停、恢复、停止。未加载客户专用 Python 脚本，未向其他模型发送数据。站点配置仍需预先核对。此次执行器和计划均有变化，不计为原计划复测通过。

正式复测前首次隔离验证中，六个场景因样站的就绪标记为空而超时。修正样站、保留可见性要求后六项复跑通过。最终相关回归 119 项通过，含隐藏密码框、异步菜单、两个隐藏表格、排序图标、可疑入口、重名与近似字段、登录页变化、链接改向、显示值不匹配及同计划复测。377 个源文件类型检查通过。记录在本机 `work/w142/guided.log`、`guided2.log`、`suite.xml`、`types2.log`。

在同一会话内登录一次、默认查询一次。两张登记页面均到达，唯一 POST 为登录，未见请求拦截或页面异常。暂停和恢复前后可见表格结构相同，标识列唯一，目标字段未匹配。未点击含义未确认的按钮，未打开详情。核对 0/1，INCONCLUSIVE。

本机证据 `work/w142/live/report.html` 和 `receipt.json`，已用运行结束时的原始摘要执行 `web-check session-verify` 复核。项目方确认列表上的业务字段位置及无副作用的详情入口后，在同一业务预期下重新审核计划。客户地址、账号、选择器和业务值不入库。

<a id="w4-web-pilot-2"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 第二轮真实只读试测

Windows、Chromium、开发版 `77b9ccf`。已在原授权范围运行。使用 TestOS 会话驱动和本地监督脚本，脚本绑定页面实际发出的已批准读取并选择操作。未调用额外外部模型，未修改测试内核，不能算纯 CLI 自动接入。六次独立会话各登录一次。前两次未确认登录后的页面，第三次进入列表后定位中断。后续三次均读取到可见列表。没有打开详情或提交业务变更。未将原始页面内容、账号、客户路径或业务值写入仓库。

工具暴露出页面就绪条件、隐藏表格和含装饰标记的表头匹配问题。登录页消失后仍可能留有隐藏密码框，首页也可能没有可见的导航标签。限定可见表格并复查首行控件后仍无法确认目标状态字段或只读详情入口。用户明确拒绝用进度代替状态，结果为 INCONCLUSIVE，未确认客户应用缺陷。由业务方确认状态的展示位置和入口是否只读后恢复。仅本机留存 `work/w141/report.html` 及六份回执，`work/w141/review.py` 已离线核对摘要并复算判定。各次绑定有调整，不作为同计划修复对照。

<a id="w4-web-session"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 单次登录连续只读核对

本机开发版 [web-check session](universal-ui.md#web-session) 复用原 HTTPS 传输和浏览器，支持逐轮匿名选择、同进程暂停与继续、有限滚动、表单试填后立即还原、原生表格或 ARIA 网格的首行详情核对、离线校验及按原动作复测。[ADR 0103](adr/0103-read-session.md) 说明边界。保持 [首轮试测](#w4-web-pilot) 的原始缺口。第二轮尚未访问客户网站。待用户启动，仍需确认真实业务字段和可读入口。未接入桌面或 Web 交互界面，未发版。

Windows 本机临时 HTTPS 服务与合成数据。浏览器场景覆盖 Chromium 和原入口的 Edge 人工登录模拟。延迟出现的下方卡片、切页、标签页、可逆输入与默认查询在一次登录中连续完成。详情读取只为首行标识开放一次。另一种界面在独立详情页故意显示不符，判为 BLOCK，恢复显示后原操作重放 PASS，绑定原回执。字段、入口、身份不明确，目标发生变化，登录过期或出现意外写请求时不判通过。未验证后端、客户数据或全站覆盖。

真实 Codex CLI 两轮独立选择，使用同一浏览器会话、虚构目标与匿名选项。先选 2 打开集合，跳过帮助项，再选 0 核对首行。初版 `work/w140/assistant-6n6kthgq/result.json` 和最终版 `work/w140/assistant-e8o16vbn/result.json` 均为一次登录、两次选择、PASS。已核对后者执行器摘要。客户端退出码均为 0，标准错误流出现 timeout、failed 字样，未归因。仅确认有效选择与浏览器结果。使用本机测试桥接选择回调，未验证完整 MCP 客户端交接。内置模型服务使用替身验证。

首次本机测试新增代码位置错误导致旧断言找不到变量，修正后原用例及新用例重跑。初次类型检查的三个类型错误已修复。`work/w140/final.xml` 记录 109 项通过，`work/w140/final-types.log` 记录 377 个源文件类型检查通过，Ruff 通过。配置本机 Chromium、Edge，设置 `TESTOS_RUN_GUI_INTEGRATION=1` 和 `TESTOS_WEB_HEADED=1` 后执行以下命令。

```text
python -B -m pytest -q tests/unit/test_web_check_browser.py tests/unit/test_web_check.py tests/unit/test_ui_explore_rules.py drivers/gui/tests/test_remote_browser.py drivers/gui/tests/test_ui_inspect.py drivers/gui/tests/test_ui_tour.py tests/unit/test_web_session.py
```

<a id="w4-web-pilot"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 无源码只读试测

Windows、Chromium、单个已批准的 HTTPS 网站与测试角色。实际登录、首页下方的业务菜单和同一默认列表已观察。初次观察因范围与配置限制缺少首页数据，另行确认正常读取后看到了业务分组。初次列表观察只见占位行。通用校验器只接受 ASCII 查询字段名，拦下了界面正常发出的本地化筛选请求。现支持规范 UTF-8 百分号编码的字母和数字字段名，审批和请求仍用原始字符串逐字核对，未改变参数值、路径、域名和提交限制。原回执保留，执行器变化后独立运行，未作为原计划复测。

本机 `work/w139/` 中 `contract.xml` 的 71 项检查和 `localized.xml` 的 13 项浏览器验证通过。类型检查 372 个文件通过。试测依赖临时人工监督脚本和 TestOS 浏览器传输层，未接入一键自动探索。原始失败和各次运行分别保留在本机，未提交客户信息。两次正常列表读取之间有一次会话观察到 HTTP 401，后续未重现，未确认为被测应用缺陷。列表缺少明确对应的状态列，候选详情控件未能确认只读，未点击。详情一致性保持未核验。需项目方指出只读详情入口与对应字段后继续。

<a id="w4-web-check"></a>

### 2026-12-31 · Phase 4 · W4.P4 / P5 / P7 / P9 · 无源码的网站功能试测

开发机 Windows x64、Python 3.12、Playwright 1.65.3、Chromium headless shell 和 Edge。入口为本地 CLI [web-check](universal-ui.md#web-check)，参见 [ADR 0102](adr/0102-approved-https-ui.md)。未更改旧的回环地址规则，未打包或上线。使用本机临时 HTTPS 服务、测试证书和合成身份，测试夹具单独替换解析与连接以接入隔离站点。未对客户站点发起请求，未验证其公网 DNS、证书、登录方式、业务规则或授权范围。

**可复查的结果**　`work/w138/final.xml` 记录 83 项通过，含 13 项新浏览器场景、22 项新规则测试和 48 项相关回归。类型检查 372 个源文件通过，改动文件通过 Ruff。项目虚拟环境配置 Chromium 后，启用 `TESTOS_RUN_GUI_INTEGRATION=1` 和 `TESTOS_WEB_HEADED=1`，在有桌面的测试机运行以下命令。完整回执保存在开发机，测试使用模拟操作者，不算真人试用。

```text
python -B -m pytest -q tests/unit/test_web_check_browser.py tests/unit/test_web_check.py tests/unit/test_ui_explore_rules.py drivers/gui/tests/test_remote_browser.py drivers/gui/tests/test_ui_inspect.py drivers/gui/tests/test_ui_tour.py
```

- 临时登录涵盖普通表单和可见 Edge 窗口。第一次 Edge 登录因未授权的图标请求而停下（`headed2.log`），仅给样站声明该条读取后通过。登录失败未重试。会话失效、越界跳转、额外提交、页面变化和清理失败均保留缺口。单条合成记录只确认了重新加载后的可见性和清理后不可见，未检查数据库。
- 两次独立 Codex CLI 试验只提供虚构目标和匿名控件。首次导入失败，未据此认定模型选错。第二次把返回的 JSON 提取为独立文件，助手从两个候选中选择第 1 页第 3 项搜索框，随后在独立窗口流程中完成试填和还原。见 `work/w138/assistant-rqvs40v3/summary.json`。客户端标准错误包含超时、失败相关词，未做完整事件归因。后续版本用相同匿名候选复用已保存的选择，未重发模型。未测试外部模型直连模式。
- `work/w138/recheck-432y_4b6/` 保存模拟业务预期和独立重跑结果。两页分别显示 12、16 时，面板操作符合预期，跨页核对不符，结果为 BLOCK。仅改正样站数据后同计划复测两项通过，PASS 回执可离线校验并指回原失败。只收集地图时结论为 INCONCLUSIVE。由原失败和页面变化生成的精简计划需要重新批准，不能替代完整复测。

**待接入**　项目方提供允许测试的域名、只读范围、测试角色和关键预期后，先核实客户登录与一条业务流程。暂不承诺跨域单点登录、多次认证提交、未注册的动态接口、后台持久化、全站覆盖及任意增删改。此轮没有客户试测、远端 CI、桌面发版或三端交接。

<a id="w4-calendar"></a>

### 2026-12-30 · Phase 4 · W4.P3 / P5 / P7 / P9 · 日历复发检查与跨客户端复核

Windows x64、Python 3.12、本机已安装的 python-dateutil 4.0.0、tzdata 2026.6。证据只保存在开发机 `work/w137/`，用项目虚拟环境运行 `python -B work/w137/summarize.py` 可重新核对回执、检查摘要、修复副本及客户端回复，汇总见 `overview.json`。

**盲测范围**　没有查阅缺陷记录或植入故障。根据 [RFC 5545 第 3.3.10 节](https://www.rfc-editor.org/rfc/rfc5545#section-3.3.10)和[公开接口](https://dateutil.readthedocs.io/en/stable/rrule.html)，事先写下八种日程预期和一项导入来源检查。复制安装目录的 21 个 Python 文件。纽约按小时和按天、柏林按天、豪勋爵岛半小时跳变共四个场景返回了不存在的时间，占用一次计数。纽约每小时场景中三条记录只对应两个 UTC 时刻。另以标准库逐分钟枚举 UTC 再转回本地时间，修复前 4/8 有偏差，修复后 0/8。见 `test_calendar.py`、`first/frozen.json`、`first/before.json` 和 `first/after.json`。只确认本机副本中的行为，未判断上游是否已知。

**修复和复发**　真实 Codex 读取失败回执，并获得公开源码片段及独立核对结果，提出跳过无效时间和按有效候选计算位置，调用工具提请复测。经本地审阅只修改隔离副本。沿用同一规则，四次回执依次为 `ab84caa3 BLOCK → 589b01a2 PASS → 94173c5a BLOCK → 7bc74a5a PASS`。每轮 9 项，失败数依次为 4、0、4、0。第三轮恢复原版复用历史检查。文件级记录一次复发、两次通过。另测八项位置选择、截止时间和无时区对照，未纳入四轮统计。详见 `first/candidate.patch`、`first/controls.json` 与 `first/history-final.json`。未修改安装目录或提交上游。

**接入成本**　从选定项目并查完标准后开始计时，编写检查、准备副本至首次失败共 72.8 秒。检查就绪至 TestOS 读回结果 5.7 秒。没有专用驱动和手写计划，助手编写了测试文件及试验脚本，选择项目测试并由脚本代答两次已授权确认。未计安装、选题、标准检索、模型和人员等待。见 `first/timing.json`。项目方提供可恢复的陌生业务副本、独立预期及首次使用者后再验收十分钟目标。

**交接**　[只读摘要与私有角色配置](agent-kit.md)沿用已有授权和原始回执。协议对照中旧角色配置可列工具，但在独立进程中找不到自定义项目证据。手动补目录后成功。新配置不靠脚本补目录即可读到相同回执，仅提供检查和读取权限。见 `mcp-original.json`、`mcp-ready.json`。三次真实 Codex 会话共四次成功调用，包含用新配置复核最终回执和父回执。各有一条尚未归因的客户端错误，严格验收保持 REVIEW。见 `first/fix1.json`、`first/review.json`、`first/reviewer-final.json`。

WorkBuddy 5.14.2 桌面端读取脱敏摘要，正确返回四次顺序、测试数、失败数、判据一致、最终通过及未批准发布。命令行两次要求登录，均无 TestOS 调用。摘要核对仅证明文本可移交。见 `workbuddy-desktop.json`、`cli-first.json`、`cli-calendar.json`。未写入用户配置。待使用者完成客户端登录或启用只读连接，再核对真实调用和审计。OpenClaw 按用户决定暂缓。

**回归**　角色配置改动前 174 项通过。扩大到客户端配置管理、项目测试与独立 MCP 进程后，210 项通过，无失败、错误或跳过。含本机浏览器与短时 k6。测试启动有 pytest-asyncio 配置提示，汇总有一条 Starlette 依赖弃用警告。Ruff、格式检查通过，mypy 检查 367 个源文件通过。见 `verified.xml`、`verified.log` 和 `mypy-final.log`。

<a id="w4-oscar"></a>

### 2026-12-29 至 30 · Phase 4 · W4.P3 / P5 / P7 / P9 · 执行用时与购物车复发

Windows x64、Python 3.12.11。证据只保存在开发机 `work/w136/`。运行 `python work/w136/summarize.py` 从现有记录复核计时和回执，汇总见 `overview.json`。本轮没有更新安装包或发布。

**执行用时**。沿用[上轮](#w4-local-recovery)三份公开副本与受控故障，按版本轮换顺序执行一批，再反转版本顺序执行一批。每个版本每个项目共六轮，共 54 轮。从创建副本与绑定到读出复测回执，包含 MCP 启动、三次工具调用、两次本机审批命令及初测和复测各两次隔离执行。计时脚本代答已核准的本机操作，不含模型推理与人的等待。每轮都核对 BLOCK、PASS 和父回执。

| 耗时中位数 | 原基线 04a14d7 | 上轮 6bfdd65 | 本轮 | 较原基线缩短 |
| --- | ---: | ---: | ---: | ---: |
| TinyDB | 7.668 秒 | 7.100 秒 | 5.740 秒 | 25.1% |
| httpbin | 11.198 秒 | 10.037 秒 | 7.594 秒 | 32.2% |
| Preact TodoMVC | 11.657 秒 | 10.724 秒 | 9.083 秒 | 22.1% |
| 各版本 18 轮合并 | 11.198 秒 | 10.037 秒 | 7.594 秒 | 32.2% |

两批相对原基线分别缩短 32.4% 和 32.3%。合并后对上轮缩短 24.3%。预定的合并中位数目标达到，逐对计算降幅再取中位数为 25.9%。两次审批执行命令合计的中位数从 9.071 秒降至 5.656 秒，项目绑定从 0.844 秒变为 0.859 秒。缺少各项目普遍提速 30% 的证据。

纯 Python 套件跳过 Node 探测。复核保留完整计划、运行环境、输入快照、历史优先级及受管驱动比较。pytest 使用隔离的配置与根目录，避免上层选项过滤测试和随机路径改变用例标识。源模块先查同路径再回退到解析别名。按[兼容约定](adr/0101-resume-and-project-evidence.md)减少重复的库函数调用采集，并对比普通调用、生成器恢复、异常和 SQLite 的新旧结果。初次计时中断的记录在 `paired.log`。调整期间的 46.8% 和 14.5% 对应不同中间版本，未并入结果。两批最终计时见 `monitor-bench/timing.json` 与 `reverse-bench/timing.json`。计时快照后只补了执行器局部变量的类型标注，按指纹重新建立业务基线。

**公开项目的已知缺陷**。在 Django Oscar 3.2、Django 3.2.25 的本机内存 SQLite 副本复现[上游 #4102](https://github.com/django-oscar/django-oscar/pull/4102)。单品价格 20，变体价格 30，符合条件的商品减 10%。从数据库另读单价、数量、父子商品折扣资格并计算预期，与购物车的税前金额对照。原版在父商品禁止折扣时应收 48、实算 45，反向条件应收 45、实算 48。单品对照始终为 18。两种偏差来自同一原因。测试在本机执行了购物车和优惠逻辑，没有下单、付款或对外提供服务。

Codex 通过 TestOS 读取失败并提出复测，建议用已有的折扣资格方法读取父商品的规则。审核后只改本机候选副本。最初四份回执依次为 `9ffce783 BLOCK → 72ea2818 PASS → ed1ae035 BLOCK → 509dd4d3 PASS`。复用历史检查时恢复原版触发复发，再应用相同补丁。最终执行器独立基线 `dee1c213` 下的回执为 `045b0a5d → 3cfbbe62 → 3bdc9e80 → 0460e8bc`，顺序相同。每组都只有一套规则、一个缺陷、一次复发、两次已验证复测。未跨执行器指纹拼接回执。没有 Git 基线，变更分析选了全量检查。见 `retail/{before,after,initial,history-final}.json`、`retail/oscar.patch` 和 `verified-copy/verified.json`。

**接入计时**。从准备依赖到首次 BLOCK 共 928.5 秒。从本机环境就绪算起 288.9 秒，其中检查文件准备好后 TestOS 用时 50.0 秒。已知缺陷、手写的隔离测试与运行配置、预先给出的预期均有人工介入。十分钟陌生业务验收仍需项目方的获准副本、独立预期和首次使用者。

**跨客户端复核**。Codex 两次真实会话共三条成功工具记录，第二次准确返回最终通过和上次失败的回执前缀。各有一条额外客户端错误事件尚未归因，严格验收仍为 REVIEW。WorkBuddy 5.13.2 命令行要求登录。桌面端项目配置与临时用户级配置的两次对话均报告工具不可用，TestOS 没有新增对应调用。独立协议检查可读取结果。临时用户文件已核对并恢复为不存在。另一次桌面会话仅接收打乱顺序的四份脱敏回执文本，正确还原顺序、一次复发与未授权发布。仅验证文本复核。待操作者启用只读连接后复查真实工具调用和审计。OpenClaw 按用户决定暂缓。见 `retail/fix1.json`、`retail/review-current.json`、`buddy-final.json`、`workbuddy-desktop.json`。

**回归**。初跑 15 失败、148 通过、5 跳过，保留 `checks.log`。修正 pytest 继承问题与混合驱动测试的变更范围后，连同新增观测对照，最终 170 项通过、无跳过，含本机浏览器与 k6。FastAPI 测试客户端有一条依赖弃用警告。Ruff 检查和格式检查通过，仓库 mypy 检查 367 个源文件通过。见 `checks-typed.xml`、`checks-typed.log` 和 `mypy-ok.log`。

<a id="w4-local-recovery"></a>

### 2026-12-29 · Phase 4 · W4.P3 / P5 / P7 / P9 · 执行恢复和跨会话复测

Windows x64、Python 3.12，本机基线 `04a14d7`。本地证据在 `work/w135/`，仅保存在开发机。见[接入说明](agent-kit.md#第一次使用)与[恢复决策](adr/0101-resume-and-project-evidence.md)。未改变阶段、执行器指纹或已批准的业务预期。

**计时**。复用上轮的 TinyDB、httpbin、Preact TodoMVC 隔离副本与同样的受控变更。每个版本每题三轮，每轮从生成副本和绑定项目到读到复测结果，含 MCP 启动、三次工具调用、两次操作人命令与两轮隔离重复检查，脚本代答已核定的本机操作，不含模型思考时间。每轮独立目录与回执。沿用同一套检查内容，不跨项目目录复用授权。核实原始 BLOCK、复测 PASS 和父回执。一次剖析发现 22 次可执行文件路径查找用时 3.216 秒。审查期间重建套件不再探测无关工具或刷新概览；仍复核项目文件、历史、选中驱动和测试内容。

| 交替执行的中位数 | 基线 | 调整后 | 降幅 |
| --- | ---: | ---: | ---: |
| TinyDB | 13.256 秒 | 11.776 秒 | 11.2% |
| httpbin | 15.256 秒 | 14.307 秒 | 6.2% |
| Preact TodoMVC | 15.365 秒 | 12.869 秒 | 16.2% |
| 九次合并 | 14.814 秒 | 12.869 秒 | 13.1% |

连续先旧后新测得 39.7%，有预热和系统负载影响。以交替对照为准，未达到 30%。核对脚本 `python work/w135/measure.py`，见 `profile1.log`、`base-summary.json`、`orig-summary.json`。交替计时使用当时保存的两份 CLI 源码，后面的恢复和交接改动不计入这组性能数字。

调整后九次交替计时中，初测与复测的两次 `review-next --run` 合计占总时长 78.9%。另对 TinyDB 初测复查调用次数，项目概览从 4 次降至 1 次，工具路径查找从 22 次降至 9 次。后者仍有 7 次来自 Node.js 探测，其中 5 次由套件准备触发。仅含 Python 测试时也会进入这条路径。见 `prof1/stats`、`prof2/stats`。第二份剖析与安装包校验同时运行，仅用于定位调用来源，不纳入计时。调整套件执行器会改变规则指纹，必须重建对照基线。

**可靠性**。同一四步 HTTP / SQLite 流程轮流执行正确写入和错误写入。最初第 15 次替换活动授权指针发生 WinError 5，保留 `durable.log` 与前 14 份结果。修复后 `regular20/rows.json` 中 20 次均有可核验回执，错误写入 10 次 BLOCK，正确写入 10 次 PASS。另一组 `journey20b/rows.json` 在第 20 次保存结果后、写入调用审计前主动退出，得到 10 次 BLOCK、9 次 PASS 和 1 次 CLAIMED_UNKNOWN / INCONCLUSIVE。两组各观察 60 次预期 HTTP 请求，重复读取未增加写入，40 次均核对数据库恢复。退出点在恢复之后，不能证明任意写入中途崩溃能自动恢复。

**真实客户端，合成故障**。提供虚构需求、预写独立检查与脱敏结果。Codex 通过 MCP 选测与申请复测，本机桥接仅执行预先限定的隔离套件。确认失败后提供对应的虚构函数，人工审核步骤由开发助手检查修复内容，再将模型给出的代码用于一次性副本，原测试保留。每个场景用另一个只读会话核对父回执和新结果。

| 故障 | 失败回执前缀 | 同规则复测前缀 |
| --- | --- | --- |
| HTTP 返回正确，SQLite 对奇数少存一单位 | d0cf855f | aa82ef74 |
| 四个并发提交重复扣减 | 05f421c9 | 7827b8d2 |
| 扣减和去重标记分两次提交，崩溃重放后再次扣减 | da06f8b7 | 2e5e909d |

第三个场景首个客户端在 260 秒超时，保留原始 BLOCK，由新会话读取已有回执、定位并申请复测。六个完成的客户端会话各有一个未归因错误事件，严格客户端归因保持 REVIEW。三个结果可用 `python work/w135/verify.py` 在原本机证据目录重读，见 `verified.json`。没有证明自然缺陷检出优势，也没有由模型批准执行。

**首次接入与回归**。MCP 与 CLI 共用选项匹配，`setup --quick` 返回可选择的操作。已有 TinyDB 测试副本从准备到两次 MCP 调用生成待审核草案耗时 4.63 秒，见 `intake1/intake.json`。没有计入陌生项目准备和人工审核。默认套件与限定套件共用原回执中的项目证据，按项目、文件和测试内容关联历史失败与复发，组合测试无法定位到文件时不分摊失败。三种配置可检查基础工具和交接角色的实际工具集合，工具多于授权角色也会拒绝。真实 WorkBuddy 和 OpenClaw 交接待登录及模型可用后验证。

**检查**。针对性回归首轮 307 通过、1 失败、1 跳过。原中断测试拦截了不再使用的 `Path.replace`，改在实际原子替换处模拟中断，保留原断言。该组 14 项复测通过。跳过的一项在临时 Redis 容器补测通过，已恢复 Podman 关闭状态。见 `regression.xml`、`checkpack.xml`、`redis.xml`。

按测试名称核对三份记录，309 项均有通过结果，含补测。Ruff 检查、格式检查和 mypy 通过。汇总见 `work/w135/overview.json`。

**本地候选**。代码提交 `fbfd0db`，版本 `0.2.0-alpha.5`，构建编号 `1798533102720371400`。便携包 163 个 CLI 源文件与工作区逐个比对一致，未带三个开发样例目录。三种配置的标准输入输出连接均通过，基础工具 8 个、规划角色 4 个，旧角色配置被拒绝。第一次读取回执时，验证脚本用 UTF-8 解码了本机代码页输出。显式指定 `-X utf8` 后，从原失败 `39b5f620` 继续，复测 `6a7079a6` 通过。详见 `work/w135/packaged/build-check.json`。未上传、未发布，干净 Windows 机器验收待完成。

安装器 `work/TestOS-Setup-1798533102720371400.exe` 校验通过。SHA-256 `a571abe5354abdac9f3994131a294fdfbbe801bf2bb8676f7f79d1c7a4a77c06`。在本机临时目录用同一包模拟两个安装位置，核对重复安装、双向切换、拒绝回退到已改动的版本、卸载和保留用户文件。整套自检超过 40 分钟，包含多次解压和逐文件核验，未测单次用户安装耗时。另用两个版本的便携包运行 `scripts/check-portable-upgrade.py`，从 alpha.4 创建失败，再由 alpha.5、alpha.4、alpha.5 依次重读。三次均为原始 BLOCK `1c2d4878`，包含三个客户端配置的 14 个文件均未改变。见 `work/w135/setup.log`、`work/w135/upgrade.log`。不包括在线升级、真实跨客户端任务或用户已有的全部项目数据。

<a id="w4-verified-retry"></a>

### 2026-12-29 · Phase 4 · W4.P3 / P5 / P7 / P9 · 复测往返、时序和历史定位

Windows x64、Python 3.12，基线 `54355f1`。操作入口见[助手调用说明](agent-kit.md#少一次往返的复测)，兼容与回退见[决策 0100](adr/0100-observation-and-replay.md)。本机资料位于 `work/w134/`。

**助手调用**。复用上一轮 TinyDB、httpbin、Preact TodoMVC 的隔离故障与上游修复。每题两条路径均从绑定项目开始，脚本模拟助手选择和操作人确认，实际通过 MCP stdio 与 CLI 执行。原路径依次为发现、提案、读取失败、申请复测、读取复测。已指定默认项目检查时可直接提案，并在一次调用中读取失败和申请复测。6 条路径均核实 BLOCK、原规则、父回执和复测 PASS。运行 `python work/w134/verify.py` 可重新核对，详见 `comparison.json`。这次未调用外部模型，也未计入原有真实客户端对照。

| 三题合计 | 含发现和分步复测 | 明确目标并合并复测 |
| --- | ---: | ---: |
| TestOS MCP 调用 | 15 | 9 |
| 响应正文 UTF-8 字节 | 12,459 | 7,074 |
| 工具调用耗时 | 1.072 秒 | 0.503 秒 |
| 加上绑定和两次审核执行命令的计时总和 | 69.508 秒 | 93.221 秒 |

每题的绑定命令及两次审核执行命令不算 MCP 调用。计入后各为 8、6 步。若仍需发现，单独合并复测只节省 1 次调用。每题每路径只跑一次，含服务启动与进程调度波动，未证明整体提速。未测自然缺陷和首用成本。目录发现从 2 或 3 次降至 1 次，变更分析读取 4 份回执从 12 次降至 4 次，见 `before.json`、`after.json` 和 `profile_run.py`。后续请求重新核对。

**交付时序**。运行 `python work/w134/replay.py <新目录名>` 可重新核对 w129 的三个隔离采集摘要和恢复标记，再生成新回执。第 3 步依赖前两步。要求数据库先于工作记录可见且间隔不超过 1000 毫秒时，过早执行第 3 步被拦截，正序按同规则复核通过，交换两个独立前置步骤仍通过。正序样本的三个间隔为 656、828、719 毫秒。另立 100 毫秒规则被拦截。数据库和消息同次可见时无法判定顺序。见 `evidence/summary.json`，保留原始采集结论，未将离线对照算作修复应用。

**实时数据**。脚本 `scripts/check-delivery.py` 使用本机一次性 PostgreSQL 18、Redis 7 和三笔合成操作。设置 `TESTOS_TEST_HANDOFF_MS=3000`，`TESTOS_TEST_SEQUENCE` 分别取 `join` 和 `early`，两种状态的策略均为 `[[true,true],[false,true]]`。首个工作进程提交后退出 47，等待 150 毫秒再启动，随后三次退出码均为 0。使用同一份业务规则，10 秒采集窗口，750 毫秒采样间隔上限。正序 87 次采样，首次可见间隔为 484、453、328 毫秒，PASS。第 3 步抢在第 2 步前时采样 52 次，四路最终内容和数量均正确，仍因第二条依赖被违反判为 BLOCK。另设 `TESTOS_TEST_STANDBY=1` 验证已就绪进程接手，41 次采样通过。这三份独立采集不作同版本修复声明。见 `live-cold-app`、`live-early`、`live-window` 及 `live-comparison.json`。运行 `python work/w134/verify_live.py` 可核对采集摘要、评估和恢复。未实测本轮 MySQL 路径。

**保留异常**。八次实时试验中有五次没有完整观测。原冷启动分别遇到一次工作进程超时、两次窗口内缺记录，其中一次四路均为空。备用进程也有两次无法判定，首次原因未细分，另一次第 5 个采样间隔 1125 毫秒。每个试验目录均有成功恢复记录。对首次超时未确认唯一原因。采集器改为窗口内共享连接、每次使用新的只读事务，试验生产端改用已连接的应用角色写入，冷启动和备用进程采用相同的写入方式。保留原时间限制。不能据一次成功推算稳定性。

**并发恢复**。隔离 SQLite 分别在扣款后、提交前、提交后丢失响应，4 个连接同时重试。缺少原子性和去重时多出 7、7、8 条流水，前两个断点的状态错误。启用原子性和去重后，同一计划下各多出 0 条，三个断点均核实 4 次尝试完成且时间重叠，清理已确认。见 `evidence/sqlite/` 下的原失败 `ec843d4a` 和复测 `dfc9a39d`。仅验证声明的策略，不代表客户应用或分布式事务通过。

**历史定位**。用同一套项目检查分别制造两份测试文件的失败、修复和复测。仅改动其中一个依赖，优先返回正确的关联用例，另一个保留。更改测试内容后旧匹配失效。此定位依赖已核实的测试文件身份，目前适用于提供失败序号的 `agent-plan/5`。缺失依赖和失效历史仍保守处理，没有把推荐当作授权。

**验证范围**。对 26 个相关测试文件执行回归，首轮 273 项通过，4 项因集成条件跳过。用本机 Chromium 和 k6、Schemathesis、一次性 Redis 7 分别补跑通过，见 `regression.xml`、`engines.xml`、`schema.xml`、`redis.xml`。复查源码关联检查包 29 项，见 `fresh.xml`。调整采集事务后复查 90 项，含额外本机观察器与连接关闭检查，见 `final.xml`。本轮全部 XML 按类名和用例名去重共 291 项通过。Ruff 与 mypy 通过。未执行完整仓库 CI。独立用户与陌生业务接入仍待项目方提供已运行的可恢复副本、授权边界和独立预期。

<a id="w4-compare-local"></a>

### 2026-12-29 · Phase 4 · W4.P3 / P5 / P7 / P9 · 本机对照及复测

Windows x64、Python 3.12，基线 `c54e6b7`。取 [Preact TodoMVC](https://github.com/developit/preact-todomvc)、[httpbin 0.10.2](https://pypi.org/project/httpbin/0.10.2/) 和 [TinyDB 4.8.2](https://pypi.org/project/tinydb/4.8.2/) 公开源包。本机 `work/w133/` 的 `*.source.json` 记录下载来源及归档 SHA-256。检查包括浏览器完成项刷新丢失、相对重定向跳数、批量更新遗漏末行。原版三项均满足选定预期，分别植入一处故障后三项均失败。网页只核对勾选、存储及刷新，不把样式差异计入。HTTP 使用 Flask 进程内客户端，数据用临时 JSON 文件。

三组各一轮三题，每题独立 Codex CLI 会话，调用超时 240 秒。均可只读查阅公开代码、调用同一固定行为检查，未提供故障行或补丁。B 加一段测试方法清单。C 加 TestOS 工具，并要求先申请整套项目检查，收到结果后申请复测。检查、构建和数据准备由实验方预先编写，限定一行替换，须能精确还原上游源码才复测。根据已授权的隔离范围由脚本完成确认，无独立试用者。C 的两次完整流程分别有三个确认提示，失败样本有两个，A/B 没有 TestOS 审批。计时含会话和工具调用，C 含项目绑定和额外检查，不含公共环境准备和会话结束后的复测。

| 修正实验工具后 | 补丁正确 | 取得故障观测并完成复测 | 平均会话秒数 | 工具调用总数 | 复测耗时范围 |
| --- | --- | --- | --- | --- | --- |
| A · Codex | 3/3 | 3/3 | 147.44 | 13 | 0.64–1.98 秒 |
| B · Codex 加清单 | 3/3 | 3/3 | 140.61 | 15 | 0.50–2.33 秒 |
| C · Codex 加 TestOS | 3/3 | 2/3 | 173.57 | 24 | 12.00–13.28 秒 |

原始轮 `pilot/` 中八个会话未取得有效观测，直接调用实验 MCP 复现两个 40 秒超时。隔离子进程标准输入后重新跑全组，记录见 `balanced/`。共 18 次真实会话。两轮脚本哈希见 `frozen.json`、`locked.json`。本机使用同一环境运行 `python work/w133/score.py` 可从留存记录复核 `comparison.json`，无需调用模型。每个重跑会话各有一条未归因客户端错误，严格归因仍待核实。未计费率，缓存输入及输出用量保留在汇总。没有让模型判断干净对照，不能计算误报率。样本小且全为人为故障，未证明额外检出或节省时间，也不替代正式盲审。

**失败与恢复**。C 的 TinyDB、网页复测均核对了父回执。httpbin 提交一次授权后发生 PermissionError，项目索引临时文件仍在，未获得回执，具体占用者未知。新版本只对 Windows 短暂的文件替换错误有限重试，不会重放执行。另开副本用 CLI 重做，原故障 `eb3d1483` → 关联通过 `b2337c44`，见 `fresh.log`。该补测不计入表格。Git 影响分析也隔离子进程输入。未修改历史回执或判定标准。

**复用与接入**。在另三份独立副本上，每份都经历阻断、修复通过、通过已验证资产再测复发、再次恢复通过。每份只有一套判据，第一次复发时均识别出一次复发。选取历史资产申请加审核执行耗时 14.8–17.9 秒，见 `preflight*/reuse.json`、`post.log`。详见[助手接入指南](agent-kit.md)。每份四条历史下，简报与完整视图前八个选择保持一致，紧凑 JSON 字节数 MCP 10838 → 3348，CLI 8022 → 3348，见 `sizes.json`。这里测的是发现结果大小，未测模型实际节约的费用。原有无参数接口继续返回完整内容。

**定位与兼容**。数据库、消息、缓存、后台任务以及消费记录共用计数逻辑，按已批准的操作序号定位异常，不公开值或业务标识。故障模式按环节、类型及可用的位置区分。旧记录缺位置时保留较粗分类，可能与新记录分组不同。历史摘要可从原始回执重新生成。统一四类本地观察器的提案、复核和诊断类型判断。未扩大动作权限。

**本机回归**。主批 155 项通过，4 项因缺少 MuJoCo 跳过。用离线 MuJoCo 3.3.7 环境补跑及复查简报，按测试名和参数去重后 159/159 通过，记录在 `regression.xml`、`updated.xml`、`progress.xml`。包括真实 MCP 标准输入输出调用、历史复发分组、短时占用和持续失败两种索引写入检查。Ruff 通过，mypy 检查 367 个文件通过。未跑完整仓库或真实多服务部署。

**待验**。独立开发者首次接入陌生业务系统的十分钟目标仍缺可恢复副本和独立预期。WorkBuddy、OpenClaw 真实交接仍需可用客户端。未推送、未执行远端 CI、未重新打包或发布。

<a id="w4-local-alpha5"></a>

### 2026-12-28 · Phase 4 · W4.P3 / P5 / P7 / P9 / EXT 本地验收

Windows x64、Python 3.12、本地证据目录 `work/w132/`，不随版本分发。沿用现有审批、复测和回执协议。未上传 GitHub，未执行远端 CI，未发布。

- **首次接入**。首次使用上游 pytimeparse 1.1.8 源码包，无专用适配、无新增测试。下载校验、发现、审批至首次 PASS 用时约 325 秒（cold-start.txt 至 cold-debug.log，源码校验见 source.sha256）。首次尝试遇到用户目录权限和审批状态错误，切换隔离目录后直接调用同一审核函数完成。另一个空白副本通过标准 assist / review-next --run 复核，见 stdreview.log。样本是已有测试的 Python 库，不能据此接受陌生业务系统的十分钟目标。
- **真实 Codex**。在隔离副本将每分钟秒数改为 61。独立 pytest 为 27 失败、22 通过（oracle.log）。首轮被 TestOS 判为 INCONCLUSIVE，见 badreview.log。修复 doctest 示例结果不符的分类，异常退出或证据缺失仍不通过。新副本由真实 Codex 选择 project，读 BLOCK 后从提供的换算代码片段提出改回 60 并请求复测。试验脚本核对上游原文、应用补丁并在隔离范围内确认运行。原测试文件摘要相同，代码变化重新固定执行指纹。复核会话校验 PASS 回执 ea1446f5 指向原 BLOCK e7fa7138。见 v2/ 下的三份 *-events.json、badreview.log、recheck.log。保留客户端 error 事件，未证明整库自主定位或无人工边界修复。
- **交接**。v2/profiles-verified.json 记录三份 reviewer 配置经 stdio MCP 读回同一对回执，仅暴露 inspect_test 和 test_result。WorkBuddy CLI 要求登录且无调用（v2/buddy-review.json），OpenClaw 没有可用模型。真实三端交接待使用者准备好客户端后从同一轮回执恢复，不以配置自检代替。
- **专业观察器**。新增[主动 gRPC 只读核对](agent-kit.md#主动核对一次-grpc-响应)，验证错误响应、正确复测、超限及服务异常。Docker 兼容 API 1.44，对 400 尝试 1.41，拒绝重定向。WSL Ubuntu 的独立 Docker 29.1.3 实例在禁网只读容器运行自建程序。非特权 TestOS 通过只转发该容器两次 inspect 的本地套接字读取 exit_code=17、restarts=0、oom_killed=false，预期 17 匹配，预期 0 精确报 exit_code。见 docker.log，镜像和容器已移除，临时守护进程已停止。未验真实 OOM、Windows Docker 管道。
- **安装与回退**。本地候选 TestOS-Setup-1798471594378437200.exe，校验见 sha.json。两台禁网 Windows Sandbox。第一台使用已校验的 alpha.4 安装器和 alpha.5 候选实际升级并回退，检查用户文件、快捷方式和注册版本。另以 alpha.4 ZIP 执行 --verify-upgrade 成功。第二台单独安装 alpha.5，确认三个样例目录未出现、CLI 可用、自带运行时执行 gRPC 正反例，启动桌面并读到导航项。见 ws-out/gui.txt、ws-out/verify.txt、fresh/gui.txt、fresh/smoke.txt、fresh/ui.txt。两台临时系统已关闭。未验证在线更新、客户项目迁移或长期使用。
- **回归**。final.xml 中 100 项通过（含 Chromium），docker-checks.xml 另 4 项通过。types.log 覆盖 367 个源文件，ruff-final.log 覆盖 13 个 Python 改动文件。早期临时目录及格式检查失败记录保留，不把重复执行累计为新增用例。

<a id="w4-observed-actions"></a>

### 2026-12-28 · Phase 4 · 项目能力选择、业务复测与专业扩展

Windows x64、Python 3.12。此前积压改动已分两批推送到 dev/next，[基线 07e9133 的 CI](https://github.com/zephastra/testos/actions/runs/52259321740) 七项成功。下列新增范围见[使用说明](agent-kit.md#从项目中选择能力)和[兼容与回退](adr/0099-observed-choices.md)。本机 work/w131 未推送。

- CLI 和 MCP 展示项目选项、输入、资源、权限、证据和恢复要求。模型可按已发现选项提案，无自然语言关键词分流。内联草案从 OpenAPI 获取候选顺序、字段位置和部分合成输入。业务效果、独立预期和写入权限仍由项目方确认。
- tests/unit/test_guided_choices.py 在本机 HTTP 和 SQLite 副本中复现第 2 步 HTTP 200 但落库不符。先 BLOCK，切换测试服务的受控故障开关，再按原回执审批复测，新增、修改、查询、删除完成且恢复。保留 results.html。tests/unit/test_agent_handoff.py 验证 MCP 分角色交接。未用真实客户端自主编写补丁。
- 变更分析关联精确测试版本的历史失败、修复及复发。不同内容不复用。HTML 报告显示步骤及数据库排查方向，趋势只作观察。Chromium 检查 1280 深色及 390 浅色无横向溢出，四处引用均存在，见 report-check.json。
- WebSocket 回环重连与漏号、重复、消息不足，Docker 退出及 OOM 状态解析，文件移动提示、等行数数据差异、JTL 汇总行拒绝均有检查。gRPC 回环从 OK 到 UNAVAILABLE，输出经转换后由原 latency_trace 阻断。closing.xml 保留首次导出器误用普通 Protobuf 字节编码的问题，改用 OTLP 十六进制标识后见 current.xml。未连真实 Docker 守护进程，未启动 JMeter，未验证第三方采集器。
- 扩展市场使用本地已签名目录和模拟网络。修复测试缓存命中导致错误包未实际下载的问题，验证拒绝旧索引、坏包、单包补取及保留安装记录。共享 UI 检查、桌面前端构建、Web 类型检查及构建、check_web_models.py 通过。未部署官网或发布新包。
- 相关测试按类和测试名对 regression、physics、schema、last、current 的 XML 去重，合计 290 项通过。主环境缺失的七项 MuJoCo 和一项 Schemathesis 已在可选环境补跑。Ruff 和 mypy 通过。未核验陌生项目十分钟接入、真人使用或三端真实交接。上一候选早于本轮改动，不能沿用其打包验收。

<a id="w4-reviewed-run"></a>

### 2026-12-27 · Phase 4 · 首次接入、批准后执行和复测记录

Windows x64、Python 3.12。见[操作步骤](agent-kit.md#首次测试和本地报告)、[兼容与回退](adr/0098-reviewed-run.md)。本机证据位于 work/w130，未纳入公开仓库。审批输入由本机隔离试验脚本提供，不计作独立用户验收。

- Colorama 0.4.6 安装包的 5 个上游测试文件，原版 4 通过，1 个含终端条件跳过。将颜色值 31 改为 32 后 1 个阻断，修复并核对源文件与上游一致后恢复原基线。control.json、negative.json、repaired.json 和 colorama.html 保留 INCONCLUSIVE，未登记为已验证修复。
- [Roman 5.1 源码包](https://pypi.org/project/roman/5.1/#files) 校验摘要后取 src 下的 roman.py 和 tests.py。首次自动发现并起草，执行为 INCONCLUSIVE。测试改写命令行参数导致 TestOS 核对加载文件时目标变化。修复执行器后另建基线，原版通过。将 900 改为 910 得到 BLOCK，恢复原值并确认两个文件与上游逐字节一致，按原失败回执重新审批，复测 PASS。见 roman-control.json、roman-baseline.json、roman-fault.json、roman-repaired.json 和 roman.html。只计最后一对。两个故障均为注入，未声称发现上游真实业务缺陷。由当前助手和本机 CLI 完成，不计独立客户端自动修复。
- 修复 Windows 深目录审计文件读写和 TCP 延迟 70 ms 在低精度时钟下被记录为 62–63 ms 的问题。保留原下限。core.xml 留存初次失败。core2、optional、physics、additional、more、physics2、engines 的 JUnit XML 按类和测试名去重共 187 项通过，含本机 Chromium、单用户短时 k6、MuJoCo 3.3.7。可运行 pytest tests/unit/test_continuous_flow.py tests/unit/test_runtime_review.py tests/unit/test_jmeter_pack.py 复核主要变更。使用本机 Chromium 复核两份历史报告的锚点、回执和横向溢出，浅色 1280、深色 375 像素。未修改桌面和 Web 页面。
- 运行 scripts/package-desk.py 和 scripts/build-installer.ps1，在临时目录执行安装器验证与 --verify-upgrade，使用本机 alpha.4 发布 ZIP。安装、回退、卸载、保留额外文件及拒绝被修改的版本通过。scripts/check-portable-upgrade.py 往返 4 → 5 → 4 → 5，14 个文件与失败回执不变。见 install.txt、install-upgrade.txt、upgrade.jsonl、candidate/SHA256SUMS.txt。候选包未包含三个示例目录。便携包单独运行原版 Roman 通过。未实测在线升级、干净 Windows 和用户实际设置，未发布。
- [外部 JMeter JTL 转换器](jmeter-pack.md) 只生成现有延迟核验包。每组 20 条合成记录，基线 100 ms，允许增加 10%。便携包对 125 ms 阻断、另一组不变，复测 110 ms 通过，原回执保留。见 jtl/verified.json。未启动 JMeter 或验证真实负载来源。
- 待项目方提供陌生业务系统副本与独立预期后恢复首次接入计时。WorkBuddy 登录及 OpenClaw 模型可用后，再由实际客户端复核交接。

<a id="w4-continuous"></a>

### 2026-12-27 · Phase 4 · 项目续测、并行分支与扩展复核

Windows x64，Python 3.12，Node 24，Podman。见[使用说明](agent-kit.md#从工作目录继续测试)和[兼容与回退](adr/0097-continuous-flow.md)。本机证据在 work/w129。分支基线 8450914 的 [GitHub Actions](https://github.com/zephastra/testos/actions/runs/52078886464) 七项通过。后续变更以对应提交的 Actions 为准。未合并 main，未更新安装包。

- 助手在已连接的项目中从子目录继续测试，修复后绑定当前失败申请复测，已核验的失败和复测可用于 Git 影响复核。首次测试多读一次超过工具预算，见 p0.xml。改用原复测提案中的已核验回执，保留两次读取上限。验证错误版本、旧回执、重复执行和嵌套项目拒绝。Compose 仅识别少量公开镜像声明，不启动服务。已有预期可生成草案，审批摘要仅在本机确认。first.xml 为 81 项相关检查，调整草案标识及 Git 版本绑定后 final.xml 复查其中 20 项。
- 复现 scripts/check-delivery.py。临时 PostgreSQL 18 和 Redis 7，沿用上轮已审核的合成列位置。TESTOS_TEST_SEQUENCE 分别取 join、early、swapped。独立配置要求前两步均早于第三步。使用同一策略 [[true,true],[false,true]]，三份 testos-checks.json SHA-256 均为 d117b3c5c080e6d57a68f26abd961161439a1efe41651692fb537ef2fdbbced5。各采样 48、48、45 次，工作进程各退出 47、0、0、0。四路观测分别 PASS、BLOCK（第二条依赖提前）、PASS。见各目录的 assessment.json、capture.json、restoration.json。均已恢复，未启用可选 RabbitMQ 或 Kafka 导出。相同时间无法判先后，单独验证 INCONCLUSIVE。
- 新增回环 TCP 提交后断线和延迟确认。隔离数据库中未去重各写入两次被拦截，去重各写入一次通过，未重试则不放行。仅为受控工作进程演练。SDK 新增并行前置步骤和网络恢复样例。在线目录的只读副本经 audit 验证序号 2、五个签名包，见 catalog.log。缓存版本下降和同版本换包会拒绝。Web 和桌面前端构建、共享页面与模型检查通过。未签署或部署新目录。
- 1440 个合成窗口中 15 次分散变慢，增加累计预算 14 后拦截，缺一组证据不放行。未实跑 24 小时。MuJoCo 3.3.7 多场景复测，检查点超时与质量变化的场景均被拦截。未连接真实设备。真实三端交接由用户完成 WorkBuddy CLI 登录并为 OpenClaw 提供模型后恢复。本轮没有启动外部 AI 会话。

<a id="w4-sequence"></a>

### 2026-12-27 · Phase 4 · 跨步骤核验、历史失败复用与本地插件审核

Windows x64、Python 3.12、Podman。复现步骤见[助手接入](agent-kit.md#四路实时核对)，兼容和回退见[0096](adr/0096-delivery-sequence.md)。证据均在本机 work/w128。上一轮 59 项变更按已验证的完整文件树提交到本地 dev/next。此次代码晚于原 alpha.5 候选安装包，未发布。

- 接入。inspect_project 展示依赖线索、已注册观察器、缺失的本地配置和可复用预期。delivery-plan 可从已绑定的两份预期配置生成待审规则，也可由操作人提供编号和值。保留独立审核，不从被测输出推导预期。字段位置沿用上轮核对过的合成映射，未重新调用外部模型。
- 双步骤实测。使用 scripts/check-delivery.py，设置 TESTOS_AUDIT_BROKERS=1、TESTOS_CONSUME_AUDIT=1、TESTOS_FIXTURE_MAPPING 指向上轮 map1-mapping.json，TESTOS_TEST_SEQUENCE 依次为 ordered、reversed、ordered。策略参数为 [[true,true],[false,true]]。临时 PostgreSQL 18、Redis 7、RabbitMQ 4 和 Kafka 3.9.1，各运行两笔合成操作。每次工作进程提交后异常退出 47，重启并完成两次正常退出。三份 testos-checks.json 内容相同，10 秒窗口，分别采样 58、57、57 次。见 interval-1-ordered、interval-2-reversed、interval-3-ordered 的 assessment.json、capture.json、restoration.json。均确认数据库、缓存已恢复。专用队列和分区随临时容器销毁。
- 正序通过，倒序时两个消费者各发现一次逆序，四路首次可见顺序发现第二步提前，恢复正序后通过。使用本地助手协议测试夹具重放后两组证据，原失败 0bc3da29、复测 5a9edde3 的父子回执核对成功，见 blocked.json、retested.json 和 replay.log。仅验证同一预期下的采样与复测流程，未自动修复真实项目。
- 保留失败。verified-ordered.log、batch-1-ordered/queue-gap.json 记录两次管理计数和实际消费不一致，其中一次管理接口为 1、消费者为 2，未计为通过。只在隔离测试夹具中改为批量启动 Kafka 生产者并将临时 RabbitMQ 统计刷新间隔调到 500 毫秒。三轮成功复现预期，未证明全部根因，也未对实际服务进行调参。多分区、真实业务消费者与并发业务流仍待验证。
- 回归。唯一规则完整摘要匹配时，跨规则包排序变化提示同连接过往失败及已验证复测，规则变更、重复或无摘要时不跨包复用。新增并发重试场景在临时 SQLite 模拟丢失确认后四线程重放，不去重时 5 次写入被拦截，去重后 1 次通过。新趋势算法重读上轮 30 分钟记录，末尾 30 个完整分钟无响应检查失败，首尾区段 P95 中位数变化约 −7.15%，没有性能验收目标，见 trend.json。本轮未另跑长测。
- 插件。delivery_sequence 提供顺序异常样例和模式文件。plugins review 提示条件、范围和必选项变化，支持按待审规则摘要导出。未新增可执行第三方代码，未发布在线市场更新。
  参见 review.json、bundle.json、seq-import 和 registry.log。compat.log 复核上轮回执 470445c2 → 1b76d903。三端真实交接继续待验。
- 专项回归。两套环境共 258 个不同用例均有通过记录。final.xml 中 255 项通过，缺少浏览器驱动的 3 项失败。integrated.xml 中 252 项通过，缺少 MuJoCo 的 6 项跳过，另有 browser.xml 单跑浏览器与 k6 三项通过。按用例类名和名称核对，见 coverage.txt。类型检查 367 个文件和 Ruff 通过。未执行全仓集成、外部客户端或发版验收。

<a id="w4-consumers"></a>

### 2026-12-27 · Phase 4 · 逐条消息、字段建议与候选包

已另用本机保存的已发布 alpha.4 ZIP 核对 SHA256SUMS，运行候选安装器 --verify-upgrade。隔离升级、回退、切回、篡改拒绝及卸载保留检查退出 0，见 work/w127/upgrade-setup.json、candidate/SHA256SUMS.txt。候选 CLI 帮助见 package-commands.txt。补测授权超时、列顺序变化和写入路径替换，focused-final.txt 二十项通过，属于上述回归范围的复查。

Windows x64、Python 3.12、Podman。见[操作方法](agent-kit.md#四路实时核对)和[授权与回退](adr/0095-delivery-consumers.md)。以下证据位于本机 work/w127，未上传。仅使用合成数据。

- 字段建议。两次真实 Codex 会话在许可范围内读取表列名称，按业务目标选择两个投影的六个位置。表和列倒序后由 1,1,2,2,2,3 变为 2,2,1,1,3,1，均与独立配置匹配。见 map1-mapping.json、reverse-mapping.json。人工仍负责授权与审核。这里只验证了两个顺序，未测陌生项目。
- 本机服务。scripts/check-delivery.py 使用 TESTOS_AUDIT_BROKERS=1、TESTOS_CONSUME_AUDIT=1 及 TESTOS_FIXTURE_MAPPING 指向已核对的配置。临时 PostgreSQL 18、Redis 7、RabbitMQ 4、Kafka 3.9.1，每轮一笔操作、37 次采样，提交后工作进程退出 47，延迟 150 毫秒重启，重放延迟 250 毫秒后退出 0。两路各保留一条消息，原策略仍被查出两处消息值错误、重复提交和缓存不符，修复后同一预期通过。见 before、after 的 assessment.json 与 capture.json，均已核对数据库和缓存恢复。仅在临时专用队列和单分区读取审计消息，未测客户消费者、集群或并发重放。多条漏发、重复及乱序用离线样例核对。
- 修复与复核。真实 Codex 读原失败并提出修复与复测。经本机核对后以合成策略复跑，另一次 Codex 读取复测回执。failure.json、fixed.json 和 verify-result.json 保留 BLOCK 470445c2 → PASS 1b76d903 的关系。含字段建议共四次会话，七次 MCP 调用完成，各会话仍有一个未归因 error 事件，见各 *-events.json，严格客户端验收待复核。
- 三端。OpenClaw 本机客户端与模拟模型调用 test_result，审计和回执一致，见 openclaw-exec.json。WorkBuddy CLI 未登录，无本次调用证据，见 buddy-isolated.json。用户选择暂缓真实交接。待用户侧登录及 OpenClaw 可用模型后，核对同一连接的父子回执和实际工具审计。旧桌面记录不可替代。
- 稳定性。单虚拟用户访问本机回环服务 30 分钟，共 1781 次请求，响应检查失败 0，缺失分钟 0。前后各十分钟的每分钟 P95 中位数约 9.37 和 8.70 毫秒。见 soak/result.json 和 trend.json。没有性能阈值，性能 NOT_ASSESSED，总结论 INCONCLUSIVE。未证明容量或长期无泄漏。
- 开发验证。verification.txt 记录 257 项通过、4 项另跑。browser.txt 和 schema.txt 分别为浏览器与 k6 三项、可选 schema 插件一项。types.log 记录 366 个文件，registry.txt 记录签名和发布者检查，未发布新目录。
- alpha.5 仅为本机候选。初次打包遗漏未跟踪模块，见 build.log。保留原打包白名单，使用临时 Git 索引纳入 extra-modules.txt 中的六个新增模块后重建，见 build3.log。后续从干净分支构建前须将这些模块与其依赖一并纳入版本控制。setup.log、distribution.jsonl 显示隔离安装、回退、卸载和数据保留自检通过，安装包和便携包 5354 个条目一致，无三个示例目录。upgrade.log 记录 alpha.4 创建的失败回执及 14 个文件经过 alpha.5、alpha.4、alpha.5 依次读取后不变。plugin.log 记录候选 CLI 生成并核对 delivery_consumers 示例，预期 BLOCK，实际 BLOCK。未做在线升级或更改用户安装。

<a id="w4-client-delivery"></a>

### 2026-12-27 · Phase 4 · 本机连接与消息核对

Windows / Edge / Podman，本机开发分支。范围及回退见 [0094](adr/0094-client-delivery.md)，用法见[助手接入](agent-kit.md)。未发布。

- 桌面端分开显示助手 MCP 连接和 Git 检查。支持 Codex、WorkBuddy、OpenClaw 配置预览、本机握手、切换、单步撤销与外部改动拒绝。实际 Web 端仅保留原配对功能。临时用户目录内，Edge 加载 AgentCenter 和桌面样式，通过真实 bridge 取消、写入、自检和撤销 WorkBuddy 配置。见 work/w126/view.log、light.png、dark.png。未在已安装 EXE 中变更用户设置。
- 此前 WorkBuddy 5.13.2 桌面端经用户信任后成功调用一次 test_result，返还 PASS 75c08487、父回执 2f64dac4，对应原 BLOCK。保留旧失败记录及 work/w125/workbuddy-desktop.json。此次使用 MCP Python SDK 读取新的隔离复测，reviewer 只列出 inspect_test 和 test_result，返回原失败、缓存不符和工作日志重复，见 work/w126/mcp-review.json。此项没有调用外部模型，不能代替 OpenClaw 真实模型或三端验收。
- inspect_project 和 propose_test_plan 提供匿名列目录与配置预览。draft-delivery 经本机确认展开配置，复用两个 SQL 投影与 Redis 两个只读端点。字段位置由试验明确给出。回归建议标注历史失败、缺证、关联变化和复发，展示优先级不改变执行顺序。插件本机预检可显示保留计数和目标数。
- scripts/check-delivery.py 设置 TESTOS_AUDIT_BROKERS=1，使用本机 PostgreSQL 18、Redis 7、RabbitMQ 4 management、Kafka 3.9.1 镜像，10 秒窗口，固定一次合成操作。每次工作进程提交后退出 47，重启退出 0。work/w126 下 before 为手填采集配置，57 次采样捕获缓存不符及重复提交，判 BLOCK。after 用生成配置，55 次采样，修改合成重试策略后 PASS。另用 TESTOS_OMIT_AUDIT=kafka 或 rabbitmq 各跳过一次审计发送，omitted 和 omitted-rabbit 分别采样 59 和 57 次，四路正常仍各判 BLOCK。各目录保留 assessment.json 和 capture.json。四次均核对数据库、Redis 恢复，临时消息服务随试验销毁。未验证线上集群、消费端逐条身份或多分区。
- 相关测试首轮 216 通过、1 项夹具重复创建清单失败。更正夹具后 work/w126/final.xml 共 217 通过，另跑 browser.xml 3 和 schema.xml 1。修复英文重复键后两端构建、shared-ui、check_web_models、目录签名与规则包核对通过。Ruff 全仓与 mypy 366 文件通过。首次页面自检超时及页面结构变化后的旧测试选择器失败均已复查。独立试用和陌生项目冷启动仍待外部条件。

<a id="w4-live-delivery"></a>

2026-12-27 · W4.P9 续测。经用户确认，临时配置用户级 reviewer。WorkBuddy 5.13.2 编辑器可加载文件，在编辑器中保存后列表显示 testos 和首次信任按钮。初始为 0 enabled，尚未据此认定调用成功。

2026-12-27 · W4.P9 补测。WorkBuddy 桌面端 5.13.2 已登录，选中隔离复核目录。客户端项目启动日志显示 `scope=project blocked by strict MCP config`，自定义连接器列表为空，TestOS 未收到对应调用。相同目录的 MCP 独立握手可以列出 inspect_test 和 test_result。仅验证工具可发现性，桌面会话交接仍待验。详见[接入说明](agent-kit.md)。

### 2026-12-27 · Phase 4 · W4.P3 / P5 / P7 / P9、W4.EXT · 受控联调

- Windows x64、Python 3.12、Podman、PostgreSQL 18 和 Redis 7 临时容器。见[采集与复现](agent-kit.md#四路实时核对)和[决策与回退](adr/0093-live-delivery.md)。单笔合成操作，库、保留消息列表、缓存、工作日志共用一个 5500 毫秒观测期限。后台进程提交后立即退出 47，等待 150 毫秒再启动，重放时注入 250 毫秒延迟，退出 0。原策略导致写两次且缓存为 0，修复后仅写一次且缓存为 17。未中断数据库或 Redis 本身，未验证并发重放、真实分布式集群或客户业务。
- 本机 work/w125/ 的 before 和 after 分别采集 27、32 轮。首次真实 Codex 通过 MCP 读取 test_result 并 propose_retest，针对给定合成函数提出按已提交状态去重、重建缓存。审核后将布尔决策应用到隔离工作进程，测试工具在受控环境模拟操作员批准，原规则复测。failure.json 的 BLOCK 回执 2f64dac4 为 fixed.json 中 PASS 回执 75c08487 的 parent。另一真实 Codex 会话核对完整两项编号，见 verify-result.json。3 次 MCP 调用均完成，start-events.json 和 verify-events.json 各有一条未归因 error。未验证无人审批、陌生仓库自主排错或真实客户修复。
- 加入采集方法摘要、截止后末次读取后，通过完整 CLI 预览和批准流程在新容器复跑。cli-bad、cli-control 各 33、25 轮，同规则分别 BLOCK、PASS。4 次演练的 capture.json 均记录 recovered=true，临时容器已清理。数据库与日志同库，消息和缓存同 Redis 实例。采集本身不产生裁决。
- OpenClaw 首次跨系统管道超时，修复临时转发后，实际客户端和本机模拟模型先发现工具再读取回执，TestOS 审计 test_result 成功，两个编号匹配，见 openclaw-exec.json。WorkBuddy 5.13.2 内置命令行两次均无 TestOS 调用，退出码 0 但明确要求登录，见 buddy-confirm.json。由用户在客户端登录后再接同一只读复核角色。OpenClaw 真实模型与三端完整交接仍待验证。
- [市场维护工具](../registry/README.md)支持从签名基线生成候选与审核变动。Node 24 本地验签目录 2、5 个包、6 个历史包版本，生成目录 3 草稿并校验，见 market-review.json。官网只读刷新验证序号 2。未使用发布密钥、部署或发版。
- 本机 verification.xml 204 项通过，browser.xml 3 项、schema.xml 1 项通过。调整截止边界后 final.xml 14 项通过，包含重复覆盖。Ruff 通过，mypy 364 文件通过。客户端验证与协议回归分开计，不作 Phase 4 总验收。

<a id="w4-agent-checks"></a>

### 2026-12-27 · Phase 4 · W4.P3 / P5 / P7 / P9、W4.EXT · 本机验证

- [决策和兼容](adr/0092-agent-checks-and-rehearsal.md) · [助手及扩展操作](agent-kit.md#project-focus)。Windows x64、Python 3.12。assist 从标准输入接受经审核的提案参数，复用原有工具审计及本机批准。支持查看匿名操作目录、已登记检查分母、缺证与过期项。已领取但中断的任务须核对副作用，过期未领取可重新提案。ci-check --revision 在授权执行前后核验 HEAD 和已扫描源码。
- 在一次性 HTTP + SQLite 副本运行新增、修改、查询、删除。受控错误在第 2 步 BLOCK，切换已修复的样例行为后按原计划 PASS，两次验库及恢复。首次 CLI 缺少失败位置，错误版本响应重复输出，均已修复。未测真实客户端自主修复。
- 新增本机目录 delivery_trace、outage_trace。验证跨操作误配、缓存旧值、缺证和超时，隔离线程断连及延迟应答下发现重复写入，开启去重后按原计划复测通过，6 个临时副本均清理。plugins test 只核对纯计算样例，compare 报告规则漂移。线上目录未更新。
- work/w124/verification.xml 共 200 项通过。初次未配齐可选依赖，补用 Chromium、k6 和独立安装的 Schemathesis 4，另见 browser.xml 3 项、schema.xml 1 项。最终修订 Git 版本变化时的兼容输出后，final.txt 相关 17 项通过，属于前述范围。Ruff 通过，mypy 363 个源文件通过。仅本地回归，未发版。独立用户、陌生应用、WorkBuddy / OpenClaw 实机、真实分布式故障和在线市场审核待外部条件。

<a id="w4-assisted-preview"></a>

### 2026-12-27 · Phase 4 · W4.P3 / P5 / P7 / P9、W4.EXT · alpha.4 开发验证

- [操作说明](agent-kit.md#project-focus) · [入口与兼容](adr/0091-assisted-preview.md)。Windows x64、Python 3.12。新增 assist 共用本机审核、单次执行、原计划复测和 MCP。ci-check --base 读取完整提交与工作目录差异，PR 仅显示建议。相同判据下比较两个历史窗口，未核验和未运行分列。
- 在 examples/payment 的一次性 Git 副本上复现已知通知去重缺陷。收到 200 时库存 8、发货 2，独立预期为 9、1。由编程助手按证据修改副本，以同一计划重跑四个 SQLite 场景，BLOCK → PASS。原样例不变。没有在客户系统操作或宣称新发现的真实缺陷。
- 本机 work/w123/recheck.xml 75 项通过，另跑 extra.log 40 项通过（含前一次跳过的 Chromium）。首次短间隔采样过早中断，错误计划摘要导致 CLI 混入非 JSON 输出，均已修正。MuJoCo 3.3.7 实测延迟、扰动与连续停留，未接设备。生成 5010 个模块，扫描到 5000 时标记截断。首次误选启动器被中止，改用独立工作进程采得 121 个读数；一天为显式预算上限，未做一整天耐久验收。
- 共享界面检查、Web 构建、桌面构建及官方 SDK 1 目录在线验签通过。node scripts/check-market-cache.mjs 检查增量取包、缓存破坏、降级拒绝；附加 --online 在隔离缓存中核对线上序列 2。Windows 包内运行离线失败与复测、assist 转账检查、旧回执跨版本读取通过，见 work/w123/handoff.log、packaged/result.json 和 compat.log。正式试用包以 GitHub 预发布附件和校验值为准。保持真实用户、陌生副本及第三方客户端的独立验收条件。

<a id="w4-project-focus"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 项目选测、交易一致性与恢复

- [操作说明](agent-kit.md#project-focus) 和 [ADR 0090](adr/0090-project-checks.md)。本机 CLI、MCP 的 focus 按项目提供下一动作、受影响编号和重采缺口。已核对回执按相同清单与编号重建历史。通过 Python、TypeScript 二级导入变化、无关文件不扩大范围、动态导入保守处理和复发回归测试。没有承诺完整依赖分析。
- 新增转账双边记录检查，能发现总额及所有期末余额正确、操作归属错误的合成故障。独立 SQLite 副本在扣减后、提交前、提交后丢失确认三处实际关闭连接再重连，检查事务边界、重试和清理。受测对象为声明式写入策略，未向真实数据库或任意外部服务注入故障。
- 两次真实 Codex CLI 隔离会话，使用虚构输入和脱敏结果。规划者选择必测转账和可选中断恢复，排除消息投递。首次两种提交前故障各多出一笔单边扣减，第三种多出两条分录。修复者基于证据选择原子写、去重、重试，本机夹具确认、应用策略并复测，同规则摘要 c1b773f4 从 BLOCK 到 PASS。work/w122/one/live/summary.json 保留证据。四次工具调用与四条成功审计按名称核对相符。两会话各有一条未归因 error，保留严格验收。未验证第三方助手原生应用，未把演示当成自动修复实际业务代码。
- 本机能力目录支持按模板创建初始检查，SDK 支持清单包导出、预览、校验后导入。拒绝摘要变化、额外命令和覆盖既有目录。MuJoCo 3.3.7 在开发环境核验载荷、移动障碍、途经点时限与未完成轨迹。未验证真机、外部插件分发或设备安全。
- Windows x64、Python 3.12。work/w122/final.xml 有 259 项相关回归通过，project.xml 再跑项目模块 12 项，其中新增 4 项，去重 263 项。Ruff 和 mypy 通过。首批提交 043ab19 已同步，[分支 CI](https://github.com/zephastra/testos/actions/runs/51964393634) 七项成功。
- 本机 alpha.4 个人版，便携程序运行离线轨迹、故障策略拦截及复测通过。用官方 alpha.3 ZIP（SHA-256 c06b7569e91f5c6da1efbf633d90a79f1cb334d9401139881f791fc5ba6777b0）创建合成项目，再以 alpha.4、alpha.3、alpha.4 依次读原失败。13 个项目、连接和回执文件摘要不变。可用 scripts/check-portable-upgrade.py --previous <旧版目录> --candidate <新版目录> --output <新目录> 复核。安装器、回退与包内容验证记录见 work/w122。未更新真实用户安装，未发布、未合并 main，未对外推送更新清单。外部验收保留 W4.P7 / P9。

<a id="w4-check-pack"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 组合核验与跨客户端交接

- [使用说明](agent-kit.md#local-pack) · [ADR 0089](adr/0089-check-packs.md)。本机 Python CLI 和 MCP 接入。setup --quick 可按客户端给出配置。插件作者通过 scaffold、validate 和 SDK 清单组合已注册的方法。规划角色按需求选择编号，必测项不可跳过，省略项明示。代码关联和上次结果用于推荐重采与复测，绑定源码修订后拒绝旧观测。限显式声明的依赖，不能推断任意工程的全部影响。使用独立基准和离线快照，尚未验证采集源可信性或联网分发第三方代码。
- 两轮真实 Codex CLI，各 3 个独立会话，仅使用合成任务。每轮由规划者选择 1、3 两项，对账必测、P95 可选，略过消息投递。余额正确但有重复扣减后补偿，对账检查 BLOCK。修复者读失败后在两个已给方案中选 B 去重，本地夹具模拟操作者确认、应用选择并执行复测。原规则未变，复测 PASS。此实验不代表助手独立编写补丁、真实账户交易或真实用户审核。
- 首轮复核者把新回执误报为原始回执。常规连接 test_result 现在一起返回 receipt 和经核对的 parent，两者用途写入工具说明。第二轮失败 52da4903、复测 5a141911，复核者准确返回原回执和两项通过编号。两轮中每轮六次 MCP 调用和六条成功审计按名称与数量一致。保留各会话一条未归因 error，严格客户端验收仍待复核。见本机 work/w121/{one,two}/live/summary.json、reviewer-reply.txt 和 link/agent-audit。
- Windows，Python 3.12。两个隔离 Python 进程各采集 610 个样本，预热后各 600 个点、319.828 秒。事后设置 22 MiB 持续 30 秒的演示门槛，峰值上限 64 MiB，增长上限 32 MiB。保留分配的进程持续超标 136.406 秒，单看峰值与增长量均未超限，判 BLOCK。释放分配的对照为 0 秒，判 PASS。性能窗口用合成 P95 检验连续退化、恢复和缺测。不能据此确认实际应用泄漏或多小时稳定性。
- MuJoCo 3.3.7，三组不同障碍位置和种子，每组 400 步、两次重建。上次单场景合格的施力序列在第 2 组出现 19 个接触时间步。换用已知对照序列后 3 组均无接触，最大终点误差 1 毫米，阈值仍为 2 毫米。仅本机双轴小车仿真。见 work/w121/confirmed/{endurance,sweep}/summary.json。保留早期脚本用相对路径被拒的记录，重试时改用受检绝对路径。
- 本机 251 项相关检查通过，含 tests/unit/test_check_pack.py，见 work/w121/verified.xml。覆盖配置片段启动独立 MCP 进程、角色越权限制、过期交接、授权指针更新中断、领取后进程异常退出不重放。首次超时误归为参数错误，已修正退出码为 3。首次执行角色跳过 inspect_test 被拦截，后续按协议先查看授权。Ruff 通过，mypy 检查 357 个文件通过。未运行真实 WorkBuddy、OpenClaw 客户端或外部陌生应用，保留 W4.P7 / P9 条件。未上传或发布。

<a id="w4-local-relay"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 受控交接、并发与物理仿真

Windows x64，CPython 3.12，dev/next 本地。见 [ADR 0088](adr/0088-local-relay.md)、[命令和示例](agent-kit.md)、[本机回归](../tests/unit/test_agent_progress.py) 和 [关联核验](../tests/unit/test_correlation.py)。

- setup --quick 输出可复用的本机连接、候选、缺口和下一工具，不写客户端配置。共享 SDK 及目录列出 49 条能力声明、9 类轨迹模板。按角色交接、筛选、锁定和检查变化仅在本机。未发布插件或启动远程市场。设备和模型的选择仍由操作者或外部助手负责。
- 在本机 HTTP、SQLite 与 Redis 上验证重叠更新、一次预期冲突、冲突数不符、关闭后重复投递以及离线证据复核。预期 1 次 HTTP 409 实际全成功仍 BLOCK。复查可恢复数据库样本和外部恢复边界。额外测试覆盖本机 PostgreSQL 18、MySQL 8.4 和 Redis 7 隔离容器。未证明分布式事务或所有外部副作用。
- 真实 Codex CLI 使用两个独立副本共 6 次隔离会话。每轮分规划、修复、复核。第一次规划客户端 90 秒超时，服务端却有成功审计，保留 work/w120/one。调整为预览只读运行时文件和元数据，未确定超时根因。第二轮 5 次 MCP 调用完成，与 5 条成功工具审计按名称、次数核对一致。3 个客户端各有 1 条未归因 error 事件，严格客户端验收待复核。未启用真实 WorkBuddy、OpenClaw。角色配置和等待机制不会自己启动外部客户端。
- MuJoCo 3.3.7 双轴小车合成任务，每次 400 个时间步、两次独立重建。故障候选在第 84 步首次碰撞，6 个碰撞时间步，误差 3,237,130 微米。Codex 读回执后提出 4 段新施力值。第二轮复测零碰撞、终速 0、终点误差 1 毫米，2 毫米阈值未变。原回执 6ac051cb 与复测 8f259c89 对应。任务、模型和独立预期来自夹具，本地程序负责审核输入、应用数字序列和运行。仅证明合成控制序列修正，不证明自动修复任意控制器、机械臂、ROS 或真机。见 work/w120/two/live/summary.json。
- psutil 7.2.2 实际进程试验首次误测 Windows 启动器，误判 PASS，保留 work/w120/performance.log。已改为遇到子进程即中止，缺少单进程依据不放行。核对工作进程 PID 后，同负载三次各 172 点，预热后分别约 21 秒。RSS 增长 36,990,976、0、36,728,832 字节，4 MiB 预算下 BLOCK → PASS → BLOCK。回执重建后识别复发。证据见 work/w120/worker/summary.json。只验证短时受控增长，不推断长期泄漏或进程树总量。
- 本机分批回归去重 316 项通过。work/w120 下 combined.xml、dbfinal.xml、rest.xml、final.xml 和 results.json 对应 170、20、125、10 项，末组含修正采样后的 9 项重跑和 1 项新增。Ruff、mypy、uv lock 检查通过。未运行远程 CI、重新打包或发布。独立用户及陌生项目首接仍待项目方提供可恢复服务、授权范围和独立预期，条件具备后恢复 W4.P7 / P9。以上仅为本机范围。

<a id="w4-local-handoff"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 助手交接与离线扩展

Windows x64、本机 dev/next、0.2.0-alpha.4 候选。见 [ADR 0087](adr/0087-local-handoff.md)、[接入说明](agent-kit.md)、[角色与计划](../tests/unit/test_agent_handoff.py) 和 [离线方法](../tests/unit/test_offline_methods.py)。

- 编程助手可按本机发现的接口编号和目录指纹提交草案。项目方提供可信需求文件、目标、副本和独立预期，助手无需另存接口路径清单。角色配置沿用 Codex、WorkBuddy 和 OpenClaw 的接入格式。独立 MCP 进程验证四个工具集合、未检查先运行被拒、复核角色不能执行、旧授权失效、原失败保留和复测差异。
- 本轮使用获准的三次真实 Codex CLI 隔离会话。规划助手依据给定的虚构需求、匿名接口编号和字段约束调用 propose_test_plan，一次生成与独立预期一致的四步草案。第二步接口成功，受控故障却将更新数量固定为 1，数据库差异使执行 BLOCK 并恢复。修复助手调用 test_result 和 propose_retest，提出保存实际数量。本地程序只接受预先允许的合成函数语法，未执行任意模型代码。重新批准并复测，新增、修改、查询、删除共四步 PASS，再次恢复。第三位助手调用 inspect_test 和 test_result，正确复核两次判定、四步和恢复状态，发布仍未决。五次 MCP 调用完成。三个客户端退出码均为 0，各有一条未归因 error 事件，保留严格客户端验收待复核。故障由夹具注入，批准、启动、应用修复和重跑由本地程序完成。见 work/w119/live 下 summary.json、failed.json、fixed.json 和各角色的事件摘要。
- 本机在隔离目录复制当时的 JUnit 生成模块，用独立 CSV 核对五种结果。缺失和格式错误的回执原来均显示成功，原输出 BLOCK，修复后按原预期 PASS。原执行命令有独立回执验证，未证明已有真实执行误报成功。保留 work/w119/self 下的原始实现、回执和复测结果，持续验证放在 test_independent_junit_oracle。
- 扩展中心新增测试能力筛选和 Quality Toolkit，全部六个内置包共 17 个模板，个人版隐藏团队专用内容。命令行可按能力、依赖安装状态或中英文标签查询已注册条目。增加离线记录幂等、OpenAPI 必填结构变化和二维运动检查。历史排序区分候选变化和基准变化。Windows 便携包内 146 个 CLI 模块逐一与本机来源一致。包内及开发环境运行 [离线交接脚本](../scripts/check-offline-handoff.py)，同一终点直线路径穿越障碍 BLOCK，绕行 PASS，重复消费授权返回未决。见 work/w119/sim、sim.log 和 ci.log。无物理引擎、设备动作、真实消息生产或整份 API 兼容承诺。
- 回归共 302 个不同用例通过。work/w119 下 checks.xml、rest.xml、db.xml、offline.xml、roles.xml 按用例去重。包含一次性 PostgreSQL 18、MySQL 8.4、Redis 7、浏览器、k6 相关检查及 Schemathesis 离线样本。Ruff、mypy、双端构建、共享组件、目录签名和扩展生命周期检查通过。首次配对巡检等待超时，指定缓存浏览器路径后通过，见 checkui.log 和 ui2.log。桌面首次按全部六包断言失败，改为精确检查个人模式下的五个编号，深浅主题和三种窗口宽度通过，见 market.log 和 market2.log。未以这些检查代替干净 Windows 安装升级。
- 本机保留候选目录和证据，未提交产物到版本库。未上传、触发远端 CI、发布版本或变更官网。P7 / P9 的陌生应用冷启动计时、独立试用仍需项目方提供可恢复副本、角色和独立业务预期。真实 WorkBuddy 和 OpenClaw 客户端尚未执行。

<a id="w4-server-receipts"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 助手复测与服务端数据核对

Windows 本机 dev/next。见 [ADR 0086](adr/0086-server-receipts.md)、[助手接入](agent-kit.md)、[隔离回归](../tests/unit/test_linked_server.py)。基线 5a504e6 的 [GitHub CI](https://github.com/zephastra/testos/actions/runs/51864931775) 七项通过。本轮沿用已有插件和审批链，助手可查看数据库表示方式及本地观察配置是否存在。需求、接口契约、观察范围和源文件变化分别参与复测建议，不能替代授权。

- 一条四步合成业务流，使用真实 HTTP、PostgreSQL 18 或 MySQL 8.4 两张表、Redis 7 独立批次和缓存键。接口返回 200、数据库变化正确时，重复、漏投、缓存错误各为 BLOCK。清理残留为 INCONCLUSIVE。分别确认仅恢复数据库、更换待恢复的配置或删除恢复标记中的关联字段无法放行。环境由夹具或获准接口恢复，观察插件只读。两个后端共八组，恢复、重审后按各自原计划 PASS。只有重复投递这一类使用了助手修复，其余为撤销注入的对照。
- 真实 Codex CLI 两次隔离会话。首次根据给定合成需求及详细公开字段、接口顺序与效果约束生成草案，草案额外声明了 HTTP 成功码。新增与 OpenAPI 严格比对后原稿与独立预期一致。第二次通过 MCP 调用一次 `test_result` 读取 PostgreSQL 失败结果，指出重试导致多发并返回修复。隔离程序核对语法树后应用同一修复并复测两个数据库。提案转交、审核应答、环境复原、应用改动及重跑均由本机试验程序完成。两个客户端进程均正常退出，各有一条未归因 error 事件。保留客户端严格验收待复核。未让助手访问真实项目、地址、输入记录或凭据。
- 本机记录 `work/w118/plan.json`、`client-events.json`、`repair.json`、`live.log`。最终代码复用这两份助手输出，未追加模型调用。按 `work/w118/recheck/replay.log` 独立留存的回执摘要在新进程复核八份证据包，见同目录 `offline.json`。GitHub 数据库作业增加两种服务端联测，可用 `TESTOS_LINKED_POSTGRESQL`、`TESTOS_LINKED_MYSQL` 和 `TESTOS_CORRELATION_IMAGE` 指向已缓存镜像，运行 `pytest tests/unit/test_linked_server.py`。默认 Podman，Docker 设置 `TESTOS_CHECK_DOCKER=1`。
- 首轮 159 项中一次本机回执首见 750 ms 超过 650 ms，按原判据拦截。将证书环境初始化移至每个计划一次，逐请求隔离客户端，原阈值复测首见 188 ms。扩展至 163 项后，162 项通过，一次临时目录 git init 返回 128，原始测试未记录错误详情，单独复跑通过。保留两次原始日志 `work/w118/verified.log`、`work/w118/recheck/verified.log` 和复跑 `selection.log`。整组独立目录复测（`work/w118/final/verified.log`）复现。单独对照发现还原整个环境会在 Windows 子进程丢失 Git 依赖的空值，导致 git init 报缺少配置值。已改为仅还原夹具设置的 TESTOS_PROJECT_HOME，修复后整组日志见 `work/w118/isolated/verified.log`。Ruff、mypy 344 个源文件通过。
- 未验证生产消息系统、独立第三方观察者、完整自主接入或跨库原子性。演示服务与记录器同属合成夹具，不将注入故障计作真实缺陷。项目方尚无获准的陌生应用副本，首次接入时间、人工准备量及独立用户结论待 W4.P7 / P9，未发包。

<a id="w4-linked-receipts"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 关联写入与闭合回执

Windows 本机 dev/next。见 [ADR 0085](adr/0085-linked-receipts.md)、[接入说明](agent-kit.md)、[隔离回归](../tests/unit/test_correlation.py)。沿用有独立出处的 journey、受管 SQLite、Redis 只读插件及一次性审核。项目助手可建议关联字段，但不决定预期、权限和最终结果。

- 一条流程选一次写入，按单列主键核对响应、数据库、合成完成回执及可选缓存。通过条件包括本机时限、完整批次、预期记录和恢复。拦截了 HTTP 200 漏写、已结束批次漏回执、额外编号、重复回执、缓存偏差和可确认的迟到。初始批次过期时无请求发出。无消息、无结束标记和恢复残留保留 INCONCLUSIVE。关联操作尚未确认结束时保留现场，停写并清理后才能人工复核恢复。Redis 不自动清理。
- 项目历史按原规则保留首次合格基线、直接父记录和复发次数。MCP 返回脱敏差异，区分变化、首次观察、未复查及耗时。单独验证了已声明源码变化，不能据此推断部署变化。离线导出仅含当前及直接父回执和步骤观察，需另取可信摘要。旧格式样本读取、修改原失败记录和错误摘要等兼容及拒绝路径有回归覆盖。
- 真实本机 HTTP、受管 SQLite、Podman 临时 Redis 7、独立 MCP stdio 子进程。合成生产者重复写入回执，第一步 BLOCK，其余三步 NOT_RUN。独立恢复确认后切换生产者故障开关、重新审批，原计划四步 PASS，RESTORED。该次源码摘要不变。未调用付费模型，未验证真实助手自主修改代码，未发现或声称真实客户缺陷。
- 本机 `work/w117/verified.log`、`checks.xml` 记录最终 159 项通过，含可选浏览器、k6、离线样本和 Redis。Ruff、344 个 Python 文件的 mypy 通过。初次组合运行有一项条件跳过，首次全配置命令日志选项错误，修正后全量执行本轮选定集合。可用缓存镜像设置 `TESTOS_CORRELATION_IMAGE` 后运行 `pytest tests/unit/test_correlation.py` 复查。最终合成证据包 `work/w117/verified.json` 已在独立进程用测试日志中的回执 `3de0009e3e52ca1b72a215f9cd00d67439dd68d9c02bea72b8849937c111f1e2` 复核。运行记录只保留本机。
- 该检查依赖项目方提供独占可恢复副本、可信独立记录器和明确收尾信号，不覆盖共享业务流、复合主键、多次异步写入、服务端数据库联动或跨系统原子性。下一项为 P7 / P9，待项目方提供获准的陌生副本、角色和独立需求后，记录接入耗时、人工准备、定制代码及恢复。未发布新包。

<a id="w4-journeys"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 多步业务提案

Windows 本机开发分支。见 [ADR 0084](adr/0084-cited-journeys.md)、[接入示例](agent-kit.md) 和 [可复查用例](../tests/unit/test_journey.py)。证据在本机 work/w116，不提交原始会话和运行目录。

- 使用授权的两次 Codex CLI 独立只读会话。第一份 JSON 未经手改，依照合成需求提出新增、修改、查询、删除。隔离 HTTP 返回 200，SQLite 在第二步记录了错误数值，后两步未执行，已恢复。第二次会话根据虚构函数与脱敏差异给出修复，人工核对后本地应用。原判据复测四步通过，副本恢复。见 plan.json、redacted.json、repair.json、before.json、after.json、clienttest.log。两个会话各有一个未归因的 error 事件，均返回可用答案。运行由测试脚本衔接，未证明客户端独立找出真实缺陷或自行完成审核。
- 另用本机 MCP 子进程测试提案、一次审核、运行、结果、复测。首次未向进程传递隔离历史目录，导致无法核验，修正测试环境后通过（mcp-initial.log、mcp.log）。实际 HTTP、SQLite、WebSocket 串联检查分别验证额外观察不符、通过和缺证。仅使用合成第一条消息，无业务因果保证。新流程未重验远程数据库、MongoDB 与 Docker 组合。
- Chromium 根据匿名编号选择发现的页面和控件，拒绝旧摘要和重复编号。更换需求需重新提案，已声明源码变更可提升历史回归优先级。Schemathesis 4.36.5 仅离线生成有限正向输入。JUnit 覆盖通过、失败和未授权。两种 CI 模板已解析，未实际部署到用户执行器。
- 本机最终组合检查 110 项通过，包含可选 Schemathesis、Chromium 和 k6 环境，见 work/w116/final.log。Ruff 和 341 个 Python 源文件的类型检查通过。
- 首次接入耗时、审核负担和零项目定制目标仍待独立项目实测。未发布新包。

<a id="w4-cited-rules"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT、W4.UI · 可追溯的提案与首次使用

开发分支，Windows 本地。见[接入与复测](agent-kit.md)和 [ADR 0083](adr/0083-cited-rules.md)。助手自行理解获准阅读的需求、选择样本并提案，TestOS 固定出处和审核范围。受限 Python 表达式能核对结构化输入，JS/TS 限整数输入。修改实现后沿用原判据，改需求需重新审核。核对两字符边界的失败、修复、复发与历史优先级。repair-context 提供原始引用和实际观察到的最小失败输入。ci-check 验证一次性执行，修复 BLOCK 退出被误记为证据不足的问题。内置观察器可预览安装变化和检查版本。

- [本机协议检查](../scripts/check-project-agent.py)用三类客户端配置驱动独立 stdio 进程，核对调用、失败和复测。本机日志 `work/w115/stdio2.log`。未调用外部模型或实际客户端。
- [隔离计数检查](../scripts/check-monitors.py)用本机 HTTP 和 Podman 中的 MongoDB 7.0，接口为 2、数据库为 1 得 BLOCK，数据库补齐后 PASS，集合缺失时 INCONCLUSIVE。仅在静止副本上顺序观察。见 `work/w115/live2.log`。另用[回归用例](../tests/unit/test_rule_check.py)核对两端同错、没有采集值、旧授权不可重用。最后一轮开启本机浏览器和 k6 的专项检查 144 项通过，见 `work/w115/focus3.log`。较早默认套件 1142 通过、232 跳过、1 警告，见 `work/w115/full.log`，未覆盖最终全部改动。
- [桌面首次操作](../apps/desktop/check_settings.py)使用构建产物、Edge 和模拟本机通信。首页、新建测试与助手在没有可选模型时给出提示。保留手动路径，配置后返回原需求，无自动发送。桌面设置拆分模型连接、关于与更新，顶栏更新提示直接打开后者。深色 1152 和浅色 900 像素，已修复侧栏标签换行。截图 `work/settings-dark.png`、`work/settings-light.png` 中的更新为模拟数据。Web 保留团队设置，未增加 Windows 更新入口。两端构建、共享样式检查和 Web 模型检查通过。

未发布。尚需在获准的真实客户端验证从原文自主提出草稿、修复和复测。实际新装与独立试用由用户另行安排。未接入托管 CI，未验证外部插件。

<a id="w4-guide"></a>

### 2026-12-26 · W4.P3 / P5 / P7 / P9、W4.EXT · 从项目到独立核对

Windows x64，Python 3.12.11，本地 dev/next。见[操作步骤](agent-kit.md)、[决策与回退](adr/0082-agent-project-guide.md)。本轮证据在工作区 work/w114，不纳入 Git。未推送、发布、部署，未改真实客户端配置。

- 接入和规划。link-client 在三份隔离的客户端配置中走通预览、握手、安装和项目切换，保留其他配置，阻止未知或手改条目。最初在捕获标准流的测试进程里握手失败（link.log、link2.log），改成独立进程调用后成功（link3.log）。project-profile 由当前能力、清单、缺口和已核验历史重建。助手决定采用哪项已观察方案，所有执行仍需本地单次授权。
- 无测试文件。test_agent_examples.py 以 Python、JavaScript、TypeScript 的受限单函数样本核对严格边界。生成 6 个输入，按独立预期定位第 2 项不符，修正后同计划 PASS，重新引入错误后模板复用 BLOCK。多目标歧义停下，目标改变拒绝旧提案。仅解释整数样本，无任意代码生成或导入。repair-context 在本机核对预期、实际、目标和关联历史。
- 接口与文件。test_extended_contracts.py 检查内联对象嵌套类型、数值与长度上下界、字段位置脱敏、旧序列化及三类文件差异。只核对声明范围，临时写入未捕获。
- 插件。test_agent_monitors.py 通过本机真实 WebSocket 分片、字段越界、满足契约和断连。scripts/check-monitors.py 使用新建一次性容器。MongoDB 7.0 预期两条，实测一条 BLOCK，两条 PASS，缺失集合 INCONCLUSIVE。Podman 的 Docker 兼容接口对停止的 Redis 临时容器返回 BLOCK，启动同一容器后 PASS。证据见 mongo-final.log 和 docker-final.log。容器已移除，虚拟机已停止。未实测原生 Docker 守护进程、外部认证和客户数据。
- 单独组装 Windows CLI 运行目录，首次复用旧目录缺少 anyio，按交付脚本的基础依赖清单重新构建后通过。scripts/check-project-agent.py 在该目录与三个 stdio 配置间切换，列出 8 个工具，核对已有测试失败、原计划复测、增量测试，另以无测试文件项目核对失败、复测和复用（stdio.log）。没有生成新版安装包。未调用真实模型、Codex、WorkBuddy 或 OpenClaw 客户端。
- 默认回归 final.log 为 1136 通过、232 跳过、1 条 Starlette 弃用警告。补充启用隔离 Chromium、k6 的 focus-final.log 为 136 通过，与默认回归部分重合。Ruff、mypy 336 个源文件、离线依赖锁检查通过。初次类型检查的标注冲突已修正。当前阶段不变，W4.P7 / P9 等待获准的真实客户端和独立试用者完成接入耗时、干预及复测记录。

<a id="w4-scoped-checks"></a>

### 2026-12-26 · W4.UI / P3 / P5 / P7 / P9、W4.EXT · 项目回归和观察插件

本机 Windows x64，Python 3.12，WebView2，Podman。见 [决策和回退](adr/0081-project-scope.md)、[操作说明](agent-kit.md)。仅为 dev/next 本地开发候选，未发布或部署。下列 work/w113 证据保存在本机，不随 Git 分发。

- 清理前后便携 ZIP 从 221558521 到 217676624 字节，安装器从 221640704 到 217759232 字节。ZIP 从 4921 到 4797 项。离线 Chromium 约 133.44 MB，Python 运行环境约 79.76 MB，保留。移除了 PythonWin IDE 与帮助文件，保留许可。三组开发样例改由维护脚本在临时目录生成。启动入口和说明保留在根目录，内部文件移至 resources。
- 安装器内嵌归档与便携 ZIP 的清单和文件内容由 `scripts/check-distribution.py` 核对。参考 `work/w113/final/payload.log`、`candidate/SHA256SUMS.txt`、`installer.log` 和 `upgrade.log`。隔离新装、与既有 alpha.3 ZIP 升级回退、拒绝已修改旧版、卸载保留额外文件均通过。解压后运行 check_native、check_agent_link、check_personal 与 check_alpha 的 code/missing 分支，启动、项目报告、重启和缺依赖提示通过。早期临时样例缩进错误、个人模式自检引用已移除的路径已修复。实际用户目录、线上更新、干净机器和原生选择器未验。
- `scripts/check-project-agent.py` 用打包解释器、本机生成数据和三个 stdio 配置验证。两模块按一条需求选中一个，错误结果 BLOCK，定位到定义行，修正实现后原计划 PASS。另批准全量通过后修改另一个模块，只选中第 2 项并得到 BLOCK。初次独立进程没有继承自定义历史目录，读取不到失败凭据。明确传递同一个临时目录后通过。记录在 `work/w113/final/project.log`、`project3.log`。单测还覆盖未命中、跨计划再现和改动已失败测试后拒绝复测。匹配局限于标识符，未验证任意自然语言生成新测试或 AI 自动改代码。
- 现有助手八项工具可发现能力与本地状态。可管理五种随包观察器。Redis、PostgreSQL 18、MySQL 8.4 的隔离检查与旧 CSV 回归由打包环境再次跑通。两库均发现并发后的库存偏差，恢复后按原计划通过。见 `work/w113/final/` 的 package、pg、mysql 和 redis 日志。
- `scripts/check-brokers.py` 在一次性 RabbitMQ 4 管理版与 Kafka 3.9.1 上验证。RabbitMQ 待取 1 条，分别在上限 0 和 1 的两次独立计划得到 BLOCK 和 PASS，队列未消耗。缺失队列为 INCONCLUSIVE。初次一次性队列创建被拒，改用持久队列。测试中缺失队列名称与错误类别子串重叠，改用独立合成标识后复测。Kafka 连续两次观察末端 2、提交 1、积压 1，均 BLOCK。独立推进至 2 后 PASS。未知分区为 INCONCLUSIVE。仅限队列计数或单机单分区偏移量，见 `work/w113/final/rabbitmq.log` 和 `kafka.log`。
- 默认 pytest 1113 通过，232 按条件跳过，1 项既有 FastAPI/Starlette 弃用提示。另开 Chromium 与 k6 的相关选择集 84 通过，与默认集有重叠。Ruff、mypy 和离线锁文件核对通过。见 `work/w113/default.log`、`focused.log`、`types.log`。没有调用付费模型、外部开发助手客户端或客户环境。W4.P7 / P9 仍等用户提供独立试用记录和已授权的复现实例，Phase 4 未结项。

<a id="w4-observer-plugins"></a>

### 2026-12-25 · W4.P3 / P5 / P7 / P9、W4.EXT · 内置能力与异步回执

[接入与边界](agent-kit.md) · [决策与回退](adr/0080-observer-plugins.md) · [关系库演练](../scripts/check-flow-db.py) · [Redis 演练](../scripts/check-redis.py) · [回归](../tests/unit/test_capability_plugins.py)

- 在 Windows x64 固定改造前的 dd20776 和改造后的 8c9c59d 两份本机 alpha.4 候选。供本轮试用的是后者，文件在 `work/w112/plugins/candidate`。两份均已做安装器隔离验证及用原 alpha.3 压缩包的升级回退检查。安装器检查快捷入口、回切、拒绝被改写的版本、卸载和保留额外用户文件。未验证真实用户配置迁移或在线更新。安装包及便携 ZIP 已逐一复核 SHA-256。
- 内置能力目录列出 31 条记录，包括旧方法说明和 3 个既有文件驱动，不能解读为 31 个可独立安装的插件。观察器和方法由受信工厂提供。助手读取已注册能力、本地依赖和项目绑定，保留原 8 项工具。语言、模块和工具提示来自已有静态扫描，结合契约、绑定和历史提出检查建议。位置证据保留表序号、列序号和变化类别，历史仅从可复核的记录派生。
- Podman 的本机一次性 PostgreSQL 18 和 MySQL 8.4 均拒绝写账号作为观察者，检出高精度变化。两条并发请求均成功但库存预期 8、实得 9，两库均 BLOCK，差异定位到排序后第 3 列。恢复、确认及原计划复测 PASS。原有 CSV 失败、修正、历史重跑也在打包环境通过。
- 本机 Redis 7 独立写入合成完成记录。测试观察器只读指定键。第 1 个编号重复，第 2 个遗漏，第 2 条回执失败且超时。首次 BLOCK，确认记忆中的关联复测 PASS，恢复后状态变化另测 PASS。读取历史不重读 Redis。未闭合、过期起点、畸形和缺失证据等负例见单测。此处无 Kafka、RabbitMQ、交易提交、实际业务消费或通用队列清理的验收结论。
- 用改造前的包分别生成 agent-plan/1、/2、/3 失败凭据，由最终候选按原指纹复核并关联复测 PASS。三套配置均使用本机 stdio 协议客户端，未启动真实 Codex、WorkBuddy、OpenClaw 模型决策。未更改桌面画布或网站，未发布、未签发公开更新。
- 本机证据在 `work/w112/plugins` 的 package、pg、mysql、redis、compat、installer、upgrade、default 日志。默认回归 1107 通过、232 跳过、1 条 Starlette 弃用警告。另启用 Chromium 和 k6，专项 84 通过，和默认集合有重叠。类型检查 327 个文件，代码规则及离线依赖锁检查通过。初次 Podman 启动尚未就绪，Docker Hub 拉取超时，服务就绪后使用镜像源重试。复现时准备好本机镜像，运行 `python scripts/check-flow-db.py postgresql <镜像>`、`python scripts/check-flow-db.py mysql <镜像>` 和 `python scripts/check-redis.py <镜像>`。

<a id="w4-live-sequence"></a>

### 2026-12-25 · W4.P3 / P5 / P7、W4.EXT · 接口并发与关系库只读核验

[本地配置](agent-kit.md) · [决策及回退](adr/0079-live-sequence.md) · [实库脚本](../scripts/check-flow-db.py)

- 新增 agent-plan/3。项目方在测试连接之外绑定独立只读角色、指定列与本机副本。服务地址来自原连接。保留 agent-plan/1 和 /2 范围及原有 8 个助手工具。支持早期步骤编号、同表多行和多表净变化、更新时意外更改其他字段、已声明的 409 冲突数，以及并发调用的共同重叠区间。2–8 步，每个并发写入步骤 2–4 次相同请求，全计划上限 12 次。未发生重叠、响应歧义或缺少证据均不能通过。
- Windows x64、Podman、PostgreSQL 18 与 MySQL 8.4 两个一次性容器。均识别第 19 位小数变化，拒绝应用写账号充当观察者。使用合成 HTTP 服务注入丢失更新，两次 PATCH 都返回 200，两笔明细都存在，库存 10 应变成 8，实际为 9。两库均 BLOCK，剩余两步 NOT_RUN。数据未恢复时拒绝确认，演练脚本按隔离库所有者身份复原数据，TestOS 独立核对通过。修正示例服务后重新授权原计划并关联复测 PASS，批准的最后一步把数据恢复到初始状态。未使用客户代码、线上数据库或真实账号。这是受控缺陷。
- 开发分支的独立助手运行时在两个数据库上各完成一次跨配置 stdio 流程。Codex 配置读取接口目录并选择顺序，本机审核后通过 WorkBuddy 配置执行，OpenClaw 配置重连读取同一凭据。脚本模拟客户端选择，未调用外部模型。未替代三款产品登录、真人试用或首次接入计时。未重新生成或发布 alpha.4 安装包。
- 本机日志在 `work/w111`。最终实库记录 pg4.log 和 mysql4.log，运行时 bundle.log。默认回归 default-final.log 1079 通过、232 跳过、1 条 Starlette 弃用警告。另启用本机 Chromium 与 k6 的 focused.log 56 通过，和默认集有重叠。lint.log、types-all.log 分别记录 Ruff 全仓通过和 mypy 317 个源文件通过。早期仅指定 CLI 的类型检查缺少工作区模块上下文，首轮专项命令还引用了不存在的文件。已改用完整工作区和实际测试文件复核。
- 复现需本机已缓存可信的两个镜像及开发环境。运行 `python scripts/check-flow-db.py postgresql <本机 PostgreSQL 镜像>` 与 `python scripts/check-flow-db.py mysql <本机 MySQL 镜像>`。脚本默认用 Podman，容器仅映射回环端口。等待项目方提供已授权副本和外部试用记录后恢复独立验收。服务器数据库不自动回写恢复，列范围以外的状态、真实事务并行度及异步提交未验。

<a id="w4-alpha4"></a>

### 2026-12-25 · W4.P3 / P4 / P5 / P7 / P9 / EXT · alpha.4 本机候选

[使用步骤](agent-kit.md) · [兼容和恢复](adr/0078-agent-handoff.md)

- 复用原有 8 个助手工具。建议与执行分开，操作员通过 review-next 或 TestOS Review 核对最新审计建议，无需手抄选择摘要。版本计划、一次审批、复测与历史凭据仍分别绑定。变更分析按已验证规则去重并推荐历史回归项，未知依赖不据此排除检查。
- agent-plan/2 支持 2–8 步受管回环接口序列。按 OpenAPI 3 的有限内联声明提议操作，提供基本合成值并约束上一步数字编号。发请求之前须由项目方核对独立预期、受管 SQLite 工作副本和无其他写入。逐步核对 HTTP、表数据、主键及可选目录变动。演练中第 3 步返回成功但写错数值，记录 BLOCK、未运行删除并自动恢复。修正隔离服务后按原判据复测 PASS，从历史回归重跑 PASS。拒绝额外编号、变更的文件基线和伪造的审计摘要。文件仅观测，无自动恢复。未扩展至任意数据库、异步服务或外部写入。
- Chromium 在合成站点完成发现、基于已见链接扩页和受审可逆操作。每轮独立审批，最多 8 页或 10 项操作。早期实现放开 v1 发现导致既有拒绝用例失败，改为新版本显式选择，保留 v1 限制。早期合成预期将数字写为文本，已改按声明的 SQLite 整数列解析。不会由浏览成功推断业务通过。
- Windows x64。开发机默认回归 1070 通过、232 跳过、1 条第三方弃用警告。另启用本地 Chromium 和 k6 后专项 43 通过，和默认集有重叠。Ruff 全仓检查及 mypy 315 个源文件通过。打包运行时用 Codex、WorkBuddy、OpenClaw 三份配置建立本机 stdio 连接并三次单独授权，复现合成 CSV 错误、修正复测和历史回归。上述过程没有使用外部助手账号或收费模型，未代替试用者验收。

本机记录在 `work/w110`，包括 focus.log、focus2.log、default.log、types-final.log、lint.log、package.log、installer.log、upgrade.log、candidate/SHA256SUMS.txt。复查方式见 tests/unit/test_agent_review.py，浏览器检查须启用 TESTOS_RUN_GUI_INTEGRATION 并提供本机 Chromium。安装器演练使用 --verify 与 --verify-upgrade 及本机 alpha.3 归档。两项本机安装演练均通过，覆盖升级、回退、再次切换、审核入口、改动保护与卸载保留。安装包与便携包的 SHA-256 均已逐项核对。仅本地候选，未签名发布，未改官网或推送。在线升级须等正式发布，实际客户端接入与外部试用由用户另行组织。

<a id="w4-alpha3"></a>

### 2026-12-25 · W4.UI / P7 / P9 / EXT · alpha.3 与连接自检

Windows x64 个人版 [alpha.3](https://github.com/zephastra/testos/releases/tag/v0.2.0-alpha.3) 在 [PR #6 检查](https://github.com/zephastra/testos/actions/runs/51768103732)和[主分支检查](https://github.com/zephastra/testos/actions/runs/51768684966)各 7 项通过后发布。候选 79813e5 与发布提交 5e5b3bd 的文件树一致。四项公开附件的大小和摘要与本地一致。开发机用 alpha.2 原更新模块从公开地址下载 217660416 字节并验签。旧包隔离演练完成升级、回退、再次升级、改动文件保护和卸载保留。官网未改，签名范围仍见 [ADR 0076](adr/0076-desktop-updates.md)。

Windows Sandbox 内从已发布的 alpha.2 安装程序首次安装，使用默认 WebView2，建立本机项目和固定助手入口，核对 CSV 出现两处差异后保留原始 BLOCK。更新页从公网识别了 alpha.3。一次传输在接近 15 分钟时已记录 186646528 字节，随后显示校验失败。采集脚本随后也因缺少状态函数退出。修正采集后，重试未完成下载。备用 API 在该环境的传输过慢，已主动停止。开发机用 alpha.2 原模块从 GitHub 完整下载后，通过专用只读目录将同一文件交给隔离机缓存。隔离机原版独立验签并核对摘要，从「设置」确认安装，重启至 alpha.3。**同一台机器从网络下载到自动重启仍待复验**，缓存接续与在线下载分别计证。需维护者在可持续访问 GitHub 的干净 Windows 上以空缓存重跑。

同一固定入口重连后读回原始失败。只修正合成候选文件，经单独批准复测 PASS。在更新设置展开「已安装的版本」后实际回退至 alpha.2，读回新凭据，再切至 alpha.3。核对两份凭据父子关系、相同判据、一个回归项、快捷方式、项目计划、预期文件、三种连接配置及两项更新偏好。范围是该合成项目和 MCP 记录，未覆盖所有桌面工作流历史及真实客户端登录。日志见本机 `work/w109/guest/out` 下的 install、run2、run4 至 run16，保留中间失败。

开发版区分下载总时限与文件大小错误，慢连接超时归为暂时不可用。开发期间默认回归统计 1059 通过、231 条按环境跳过、1 条警告，随后对最终改动重跑 40 项专项通过，类型检查和静态检查通过。两组结果有重叠。

**发布后仅在 dev/next** 的[连接自检及分组事件](agent-kit.md)。连接向导和 `check-connection` 核对三种配置的结构和本机命令，只请求 MCP 工具清单，未消费执行授权。空项目先提示请求草案。配置信息有改动时自检不会执行其中的命令。三种标准输入输出配置分别连到 8 个工具，使用两组交错的合成记录，在三次单独批准下复现组内乱序 BLOCK、修复后 PASS 和证据不足 INCONCLUSIVE。未连接外部队列或第三方助手账号。

隔离机对 github.com 出现连接和读取超时。开发版在原下载地址发生传输异常时可另试一次相同发布的 GitHub 附件 API。清单已实际回读验签。备用安装包路径使用受控响应测试。签名异常与摘要不符仍拒绝。未获得独立试用反馈，实际客户端、首次接入计时和外部项目仍待试用者提供脱敏记录。

本机记录在 `work/w109`，包括 `upgrade-result.txt`、`public.log`、`package.log`、`real-link.log`、`fallback.log`、`final-target.log` 和 `guest/out`。复测命令见 [Windows 试用](alpha.md) 和 [Agent 接入](agent-kit.md)。

<a id="w4-project-history"></a>

### 2026-12-25 · W4.P3 / P5 / P7 / P9 与 W4.EXT · 受审选择和历史复用

仅开发分支，见[使用说明](agent-kit.md)与[兼容边界](adr/0077-verifiable-project-history.md)。在 Windows x64 上用一个本机接口、两份客户端配置与实际 stdio 连接，核对生成草案、操作员确认、类型失败、独立批准复测、重新连接读取历史。按项目连接派生回归项，重用前复核原始证据和规则。没有启动收费模型或真实 WorkBuddy、OpenClaw 账户会话。

在断网容器中分别验证 PostgreSQL 18 和 MySQL 8.4 的两表导出。相同数据两次一致，改变一行高精度小数，两次实库试验各识别一条变化。验证范围为声明的列。离线检查队列时限、重复结果、进程采样、退出码、残留数量和性能基线，未接管主机进程或消息队列。测试记录位于 `work/w108` 的 postgres.log、mysql.log、combined.log、alltarget.log、mypy.log、default.log。默认套件 1045 通过、231 跳过、1 条警告，另跑包含 Chromium、k6 的 30 项专项全部通过，两组有重叠。

<a id="w4-desktop-updates"></a>

### 2026-12-25 · W4.UI / P7 · Windows 个人版更新

[alpha.2](https://github.com/zephastra/testos/releases/tag/v0.2.0-alpha.2) 已按合并点 d273b83 发布，主分支六项 CI 通过。以校验过的 alpha.1 原 ZIP 演练安装、切换至 alpha.2、回退、再次切换和保留用户文件。公开安装包 217651712 字节已回下载并验签核对。见 `work/w107/upgrade-result.txt` 和 `work/w107/live.log`。按用户选择不更改官网，已发布客户端从官网 404 转到 GitHub，后续开发版直接使用 GitHub。

alpha.2 候选版沿用现有安装器，[更新与回退](adr/0076-desktop-updates.md)只在安装版切换。alpha.1 首次需要手动安装。连接向导保留旧配置，提供固定入口片段。设置支持每日检查、手动检查、稍后提醒、可选后台下载与确认后安装。仅 Alpha。官网清单需要独立运维发布，GitHub 预发布清单为后备来源。

Windows x64 下 `work/w107` 保存构建、离线更新测试、安装演练及 MCP 输出。更新用例覆盖签名、通道、文件篡改、忙时拒绝、断网、延后、配置迁移。便携包内一条实际 stdio 连接两次独立授权，CSV 首次 BLOCK，修正后 PASS。共享检查和 Web / 桌面模型检查通过。独立试用、干净机器、真实助手更新重连和后续新版本的在线安装仍需单独验证。

<a id="w4-agent-plans"></a>

### 2026-12-25 · W4.P3 / P4 / P5 / P7 / P9 与 W4.EXT · 本机助手计划

本机源码限定验证。持续连接[使用说明](agent-kit.md)和[兼容与回退](adr/0052-local-recovery-and-retest.md)。

1. 复用既有审批、单次领取、证据和复测机制，支持项目回归、回环 GET、固定 Chromium 页面、k6、分段稳定性、已登记表单与组合核验。单次连接保持三个工具，持续连接八个。未对客户端发放任意执行权限。
2. 按 HEAD 变更、静态与运行时依赖和历史失败选择测试。隔离 Git 项目修改一个模块选中两份测试中的一份，删除依赖后扩大到两份。详情保留在本机。
3. 助手只提议目标和匿名 GET 序号。操作员用 draft-plan 结合本地地址、接口文件、受管计划引用或独立快照生成草案，缺输入时不落盘。首次 CLI 检查发现目标被当作选项，已修复并复测。
4. 接口值不符返回 BLOCK，改动判据被拒绝。保留原始凭据、修正候选后另行批准，复测 PASS。项目修改测试文件不能作为等价复测。原生截图或接口证据损坏后拒绝读取。浏览器和负载用真实本机 MCP 子进程核对，单用户 4 秒带目标样例通过，两段各 4 秒未指定延迟目标只作观测。受管表单执行后恢复；另一个未受管的组合核验显式报告 UNMANAGED。
5. 复用记录插件对比两个 GET 的指定列，发现差异即停止后续请求。新增 JSON Lines 插件和 state-check/2。两名并发执行者重放时重复累加被拦下，按唯一键去重后同一预期复测通过。轨迹只证明调用时间重叠，快照仅证明所观察的最终状态。未证明所有重试均无副作用。

Windows 11、Python 3.12.11、Playwright 1.65.3、MCP 1.30.0。默认回归 1032 通过、231 跳过、1 个第三方弃用警告。另开本机浏览器和负载开关运行 55 项相关检查全部通过，统计与默认集重叠。组合核验首次因缺少负载开关跳过，补开后通过。Ruff 通过，mypy 检查 306 个源文件通过。本机日志保留于 `work/w106/final-default.log`、`final-local.log`、`final-types.log`，示例凭据在同目录 `event-check.json`。

以下专项命令需要已安装的 Chromium 和本机 k6，并设置 `PLAYWRIGHT_BROWSERS_PATH`、`K6_BIN`。使用自建隔离服务、虚构记录和临时目录。

```powershell
python -m pytest -q --tb=short
$env:TESTOS_RUN_GUI_INTEGRATION="1"
$env:TESTOS_LOCAL_LOAD_E2E="1"
python -m pytest -q tests/unit/test_agent_plan.py tests/unit/test_agent_kit.py tests/unit/test_file_checks.py tests/integration/test_form_sequence.py::test_approved_agent_lifecycle tests/integration/test_professional_workflow.py::test_composite_and_readback
```

没有使用外部模型、客户数据或真实助手账号。未验收真实 Codex、WorkBuddy、OpenClaw 操作，未重新打包 Windows，未运行要求独立 PostgreSQL 或团队服务等环境的全部集成。下一项仍为 W4.P7 / P9，试用方提供独立首次接入时间、干预和失败复测记录后复核。

<a id="w4-alpha"></a>

### 2026-12-25 · W4.P3 / P5 / P7、W4.UI · 个人实验版 v0.2.0-alpha.1

[下载及试用流程](alpha.md) · [持续连接与回退](adr/0052-local-recovery-and-retest.md) · [客户端测试](../tests/unit/test_agent_kit.py)。Windows x64、Python 3.12.11。桌面默认隐藏团队登录、同步、服务、授权场景和相应模板，Web 团队服务及旧计划保留。运行两端 build、`node scripts/check-shared-ui.cjs` 和 `python apps/desktop/check_web_models.py`，两个主题的页面与本机入口检查通过。首轮仍出现团队性能说明，已在节点库修复。打包自检曾发现缺少 site_forms，已补入表单依赖和导入检查。

本机 `setup` 生成三种客户端配置，可选 `draft-export` 从独立 CSV 表头与用户指定的键生成草案，`approve` 和 `recheck` 分别授权。连接只提供项目统计和数据、状态计划的核验。16 项 agent-kit 测试通过。初次检测发现重复查询受一次读取限制，已为持续连接单独限定查询预算。打包运行时通过同一 MCP 连接完成两次独立授权，先检出两条错误数据，再复测通过，原凭据保留。未调用外部模型，未修改现有助手设置。协议通过不代表三款真实客户端已完成独立验收。

发布定位为开发者试用。真实 WorkBuddy、OpenClaw 自主决策、干净 Windows、独立用户和第三个陌生项目冷启动计时仍待复核。下一步由独立试用者记录首次接入、复测和遇到的阻碍，继续 W4.P7 / P9。

<a id="w4-agent-kit"></a>

### 2026-12-25 · W4.P3 / P5 / P7、W4.EXT · 共用的本机测试与复测

[试用入口](agent-kit.md) · [回归样例](../tests/unit/test_agent_kit.py) · [授权与回退](adr/0052-local-recovery-and-retest.md)。Windows、Python 3.12.11、MCP stdio。运行 `testos agent-kit` 生成三份客户端配置，共享一次授权。核对首次失败后用 `agent-retest` 在新目录重新预览并批准。原有命令及凭据仍可使用。

| 范围 | 实际结果 | 验收边界 |
| --- | --- | --- |
| Codex CLI 0.180.0-alpha.5.1 | 实际调用 inspect_test、run_test、test_result，三组请求及响应摘要与本机核对一致。两行金额互换得到 BLOCK | 客户端有五条连接错误事件及三条附带工具事件，严格客户端验收 REVIEW |
| OpenClaw 2026.12.20 | 本机客户端发现并调用三个工具，核实同一两行异常与只执行一次 | 本机脚本提供工具选择，外部模型决策 NOT_RUN。临时安装报告原生文件监控不可用，使用轮询 |
| WorkBuddy | 用生成的配置启动真实 MCP stdio 服务，测试任务可调用，重连复读原结果 | 未操作个人配置或桌面会话，客户端实机 NOT_RUN |
| 隔离脚本与复测 | 本机 WSL Ubuntu 与 rootless Podman，Python MCP 客户端依次读取三种配置。原版 jsonexport 跨块样例首行文本变化，BLOCK。单独导出草案，核对并应用到副本后原判据复测 PASS。两次清理 VERIFIED | 复用已审核的上轮修改，无新模型修复或新缺陷 |
| 状态一致性 | 检出合计不变的行值变动、外键异常、目录和文件增删改。两个线程实际重叠写 SQLite，过期读后写导致丢失一次更新为 BLOCK，原子更新 PASS。无重叠或证据不匹配为 INCONCLUSIVE | 首次 Windows 低精度计时使两个对照均未能确认，改用高精度计时后复验。仅限受信测试程序和静态副本 |

默认回归 1010 通过、228 跳过，含 Chromium 的定向检查另外 329 项通过，两次运行有重叠。Ruff 与 mypy 通过。脱敏汇总保存在本机 work/w104 下，含 client1/client.json、oc1.log、trial1/summary.json、fast.log、fast-2.log、final.log 和 browser-final.log。无生产数据、外部客户环境或全机监控验收。W4.P4 / P9 首次接入总量与第三套环境的前提仍未满足。

<a id="w4-cli-repair"></a>

### 2026-12-25 · W4.P3 / P5 / P7、W4.EXT、W4.P4 / P9 · 未修改的开源命令行程序与真实助手提案

**一处实际缺陷，三个触发输入**。Windows、WSL Ubuntu、rootless Podman、Node 18.16.0。用 [jsonexport 3.2.0](https://registry.npmjs.org/jsonexport/3.2.0) 发布包，npm SHA-512 与 [准备脚本](../scripts/prepare-jsonexport.py) 一致。隔离任务使用原版入口和八个原版库文件，无依赖安装和故障注入。样例根据代码检查设计，独立预期要求 JSON 转 CSV 保留原文本，不属于盲测。无需部署网站、连接数据库或改动通用判定逻辑。

| 文件中第一个长文本 | 原版退出码 | TestOS 原版判定 | 本地修复后 |
| --- | ---: | --- | --- |
| 两个 ASCII 对照和一个完整落在读取边界内的三字节字符 | 0 | 3 PASS | 3 PASS |
| 跨越 64 KiB 读取边界的二、三、四字节字符 | 0 | 3 BLOCK | 3 PASS |

每次输出均有两条记录。三次失败都只改变第一行的文本列。对原始字节分别按块解码并重建 CSV，三个异常输出的 SHA-256 均完全匹配，分别产生 2、3、3 个替代字符。按完整文本重建后与全部修复输出匹配。各输入的原始失败和复测以独立摘要关联，判据、预期、输入、启动脚本、文件列表和镜像固定。十二次均核实清理。结果只覆盖此版本、运行环境与六个样本。

**修复分工**。TestOS 在本机执行与比较。一次真实 Codex CLI 会话通过 `inspect_data_failure` 读取一份失败摘要与五个已审核的公开源文件，通过 `propose_data_fix` 提出四处替换。仅涉及 lib/core/stream.js，将逐块解码改为跨块保留未完成字符。复核后在本机副本应用，单独核对新摘要后再由 TestOS 执行。两个工具请求、返回及审计均匹配，原始客户端含重连、超时及三条未完整归因的附加事件，严格客户端验收为 REVIEW。没有对外提交，也未验证端到端无人审批自动修复。

**可复用入口**。[多文件任务和助手](extensions.md#data-agent) 仅接收已批准的文件清单。九组本机合成数据对照包括输出完全正确、目录条目数相同但覆盖自身源文件的任务。源文件指纹变化触发 BLOCK，修复后 PASS。五次隔离任务均已核实清理，宿主样本不受容器内改写影响。额外复查 W102 全部七份数据凭据，三个首轮样例审批指纹与旧版本一致。

**网页首次准备**。[浏览器记录导入](local-form.md#spa-scope) 在真实 Chromium 生成的合成记录上复核两次文档导航并移除一次查询。两套开源试验使用同源精简请求记录，复用 W101 既有模型提议，分别显式审核静态前缀。Grafana 和 Directus 环境方声明非空值从 11、15 减为 10、14，GET 范围仍为 4、18 条。两组各自保持原计划，正常、注入、复测为 PASS / BLOCK / PASS，六次恢复均核对。没有把环境声明个数当成人工操作次数。缺少独立操作人员总量测量和第三套已授权可恢复环境。5–8 项硬门槛仍开放，第三个网页项目计时 NOT_RUN。

**本机记录**。`work/w103/assessment.json`、`backend.json`、`original`、`patched`、`agent1`、`jsonexport.patch`、`isolation`、`org1` 和 `edit1`。默认回归 997 通过、228 跳过（含未就绪的浏览器、PostgreSQL 和 k6 条件），一条已有的 Starlette 接口弃用警告。另启浏览器的相关回归 298 通过，与默认测试有重叠。Ruff、mypy 通过。继续在 Phase 4 核算首次录制、角色权限、基线、审核和干预的实际成本。系统级全机观测和工业设备未执行。

<a id="w4-scope-data"></a>

### 2026-12-25 · W4.P4 / P9、W4.P3 / P5 / P7、W4.EXT · 权限准备与无界面数据核验

**单条编辑**。Windows、Chromium、WSL Ubuntu、Podman、PostgreSQL。使用独立的一次性本机副本。环境方在原授权内记录一次登录和一个目标页，去掉正文、头和查询参数。[spa-scope](local-form.md#spa-scope) 离线提出权限草案。试验逐项检查写入边界不变且读权限不扩大后生成新文件。原有模型候选包与本轮一致，回放 W101 已保存的真实 Codex 选择，没有新的模型调用。申请范围与业务执行分别审核。

| 样本 | 环境方声明非空值 | 自动提议的路径项 | 原 GET → 本轮 GET | 展开后授权非空值 | 原版 / 注入 / 复测 |
| --- | ---: | ---: | ---: | ---: | --- |
| Grafana 11.6.0 | 11 | 7 | 4 → 4 | 24 → 24 | PASS / BLOCK / PASS |
| Directus 9.26.0 | 15 | 21 | 22 → 18 | 46 → 42 | PASS / BLOCK / PASS |

路径项包括登录页、登录请求、实际读取与阻止的后台请求。每组业务计划、选择和事件顺序保持一致，执行分别审批。六次提交均返回 200。受控故障分别命中受保护数据和关联版本记录检查。六次恢复前复核均拒绝，恢复后均已核对。收紧元数据格式并绑定事件顺序后，离线重新导出的两份权限与实测完全一致。没有发现新的上游缺陷。

**首次接入总量仍未达标**。11、15 是试验从已有配置提供的值数，不能当作人工操作次数。已有环境中的 7、8 项未包含首次录制、权限与基线准备、披露检查。下一项仍是与环境方实测并减少这部分工作量，不让页面或模型批准自己的权限。合计未验证在 5–8 项内，且尚无第三个已授权、可恢复的陌生副本，十分钟计时 NOT_RUN。

**无界面核验**。[data-check 与 data-result](extensions.md#data-check) 复用现有 JSON、CSV 驱动和只读 GET。示例含两个分组，交换数值后总和仍为 45。CSV、HTTP 200、退出码 0 的脚本均检测出两条错配，按原预期复测均通过。另一次脚本返回了正确结果但多留一个文件，已阻断。共七份独立凭据均已复核。三个 rootless Podman 任务均已确认清理。首次试跑所用的临时目录参数不受本机支持，移除该参数后完成以上两轮检查。这里只验证可信合成任务的最终文件状态。全机行为、工业协议、真实硬件和客户应用均未测。

本机记录位于 `work/w102/assessment.json`、`org1`、`edit1` 和 `data2` 子目录。浏览器复现使用 `scripts/oss_ui/check_attachment.py --policy-trial scope --replay`，分别提供原 W101 的 org4、edit7 证据目录、organization 或 task 及全新输出目录。无界面复现见[使用说明](extensions.md#data-check)。默认测试 980 通过、228 跳过，含浏览器、PostgreSQL 和 k6 等环境条件。另启浏览器的相关回归 281 通过，两轮有重叠。Ruff 和 mypy 通过。

<a id="w4-spa-start"></a>

### 2026-12-25 · W4.P4 / P9 · 从实际控件到单次编辑

Windows、Chromium、WSL Ubuntu、Podman、PostgreSQL。已有的一次性开源副本，各测试一个指定编辑目标。按[使用说明](local-form.md#spa-start)，`spa-start` 在环境方的授权内采集控件、实际请求和候选关联。真实 Codex CLI 通过 `inspect_goal`、`propose_rules` 选择字段和操作，提议事件断言。规则与已独立审定的测试预期逐项比对，拦截试演后另行核准一次请求。公开合成数据，使用预置试验审批，未开展独立用户试用。

| 本机副本 | 实际候选字段 / 按钮 | 观察 / 获准 GET 路径 | 输入 + 审核 + 提交 | 授权文件非空值 | 首轮含恢复 | 注入故障时唯一失败项 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Grafana 11.6.0 | 1 / 8 | 4 / 4 | 3 + 3 + 1 | 24 | 365.17 秒 | after.db.preserved |
| Directus 9.26.0 | 3 / 9 | 18 / 22 | 3 + 4 + 1 | 46 | 274.16 秒 | after.db.revisions |

两次最终客户端会话各有两组工具请求与返回对应，原提议未人工修改。耗时分别为 259.953、142.844 秒，含连接重试。客户端各有三项附带事件，严格归因仍为 REVIEW。两组分别完成正常、故障、复测，同一业务计划和选择，审批摘要各异。六次提交均返回 200，两个受控故障均由独立检查阻断，移除故障后原计划通过。恢复前复核拒绝，六次恢复后复核成功。这里未发现或声称上游真实缺陷。

**首次接入门槛仍未通过**。7 和 8 只表示已有授权环境中的操作设计，包含地址、边界、目标、审核规则和写入确认。没有测量独立操作人员的总工作量。授权文件值数包含系统填入项、既有许可与环境引用，不能等同手填次数。配置角色权限、核对独立基线、披露元数据及处理异常需要单独计量。授权中仍包含精确 GET 范围及单一写入路径。第三个项目的十分钟计时为 NOT_RUN。

复现入口为 `scripts/oss_ui/check_attachment.py --policy-trial start --approved-codex` 加 `organization` 或 `task` 和新目录。仅限有客户端与隔离实验许可时使用。证据保存在本机 `work/w101/assessment.json`，最终在线提议与执行见 `org4`、`edit7` 的 original/start/receipt.json、original/review.json 和 summary.json。原先的参数解析、字符编码、悬停提示变化、缺少提交候选及日志数组比较失败保留在 org1–2、edit1–5。曾缺少保存按钮的轮次未生成提议，也未写入。独立回放 org5、edit6 和旧版 W100 两组证据复算通过。MCP 入口另用本机客户端核对顺序、重复提议拦截与草案摘要。

<a id="w4-file-plugins"></a>

### 2026-12-25 · W4.EXT · 文件检查和可导入模板

[本地插件](extensions.md) 通过现有 DriverRegistry 注册 json-records、csv-export，仅对用户指定的离线样本负责。两份有效样本 VERIFIED，类型错误和重复键各 BLOCK，两正两反均用保留摘要重算。Release Smoke、Interaction Audit 两个 SDK 1 本地模板包含四条工作流。打包校验、SDK 安装、编译、移除和既有扩展回归通过。未修改公共目录，未实测两端界面，文件插件未注册为远程执行器。

本轮最终验证记录在 `work/w101/final.log` 和 `targeted.log`。默认测试 962 通过、228 跳过、1 条弃用警告。另开浏览器开关的定向回归 237 通过，包含默认用例，不累计。未执行全部可选浏览器、k6、独立数据库集成。Ruff、mypy、依赖锁检查和 `node apps/desktop/check_extensions.cjs` 通过。

<a id="w4-policy-assist"></a>

### 2026-12-25 · W4.P4 / P9 · 由编程助手匹配编辑和日志

[本机接入](local-form.md#spa-assist) · [决策与回退](adr/0075-single-flow.md) · [副本试验](../scripts/oss_ui/check_attachment.py) · [独立事件目标](../scripts/oss_ui/event_goals.json)。沿用 `9f73fdf` 的驱动、执行入口、审批和裁决。新增可选的 `spa-policy --goal --controls`，从已公开控件、获准表列和独立目标生成候选。模型选择控件、保存按钮、业务列和事件列。样本及事件值在本机展开，完整映射须复核。只支持一次编辑、最多两个各一行且有关联的事件。

| 已有本机副本 | 空白组补填 → 本轮补填 | 观测 / 显式声明 / 模型选择 / 本地展开 | 初始范围 / 目标值 / 日志表数 | 控件素材值 | 首轮含恢复 | 故障 / 复测含恢复 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Grafana 11.6.0 | 17 → 11 | 15 / 7 / 1 / 0 | 5 / 2 / 0 | 5 | 292.41 秒 | 106.11 / 104.12 秒 |
| Directus 9.26.0 | 59 → 17 | 31 / 9 / 13 / 18 | 4 / 15 / 2 | 12 | 316.86 秒 | 113.98 / 114.00 秒 |

对照为 W99 不预填日志的空白组。本轮两套副本均未向生成器传入旧日志策略。按非空值计，初始范围、目标、日志表名和补填合计分别为 18 和 38 项，对照为 22 和 63 项。若控件清单也需从头录入，本轮合计为 23 和 50 项。没有计入键名、连接设置、录制、账号、建立只读权限与审核成本。测试脚本在已有许可下采集控件、自动补齐剩余权限并核对原有独立预期。测试时仍使用旧标签许可筛选控件，尚未证明首次使用能省下多少人工时间。模型选择仅计写入策略的值，不含另存的控件编号。Grafana 导出与空白组完全一致。Directus 仅标签排列不同，策略摘要不同，重新审阅，未复用旧审批。

Windows Chromium、WSL Ubuntu、Podman 和 PostgreSQL 本机一次性副本。两个独立 Codex CLI 会话分别耗时 141.016 和 145.719 秒，含客户端重连。试验仅向模型提供公开标签、编号、表列名和检查结构。每次两组请求、响应和审计均匹配。每次有三条未完全归因的额外记录，严格客户端结论保留 REVIEW。两套均按同一计划完成 PASS / BLOCK / PASS。六次提交均返回 HTTP 200。Grafana 关联表误改仅触发 `after.db.preserved`，Directus 漏记变更仅触发 `after.db.revisions`。均为受控注入，未发现新自然缺陷。六次复位均通过，恢复前均未放行。Directus 早前提交前停摆未复现，原因仍未知。

本机 `work/w100/org1` 与 `edit1` 首次未指定仓库的浏览器目录，启动浏览器失败，未提交，已复位。为当前进程指定 `PLAYWRIGHT_BROWSERS_PATH` 为仓库 `work/browsers` 后使用新目录。核验记录为 `work/w100/assessment.json`、`org2` 和 `edit2`。用 `scripts/oss_ui/check_attachment.py --policy-trial assist --replay work/w100/org2 organization <新目录>` 复用已有建议，另一套用 `--replay work/w100/edit2 task`。需内部临时副本和完全相同的候选。获准使用真实客户端时以 `--approved-codex` 代替 `--replay 路径`。六份新证据及 W99 十二份旧证据已离线核对。

核对最终版本时用已保存的权限元数据、记录和原始客户端响应，在本机重新生成两套策略，导出与当轮实际使用的策略完全一致。试验后无 TestOS 容器或孤立卷。含 Chromium 的专项回归 205 项通过。默认 pytest 930 项通过、228 项跳过、1 条警告，见本机 `work/w100/default.log`。两组有重叠。全仓 Ruff、293 个源文件的类型检查通过。未运行全套服务集成或独立用户试用。新应用接入计时仍需环境负责人提供已运行的可恢复副本、测试角色、授权与独立预期。

<a id="w4-policy"></a>

### 2026-12-24 · W4.P4 / P9 · 首次准备策略的工作量

[操作说明](local-form.md#spa-policy) · [接入试验](../scripts/oss_ui/check_attachment.py) · [决策与回退](adr/0075-single-flow.md)。保留 `f6c591b` 的执行入口、驱动、计划、审批与判据。新增 `testos spa-policy` 作为执行前的独立准备工具。命令不重放请求。候选读取路径来自已脱敏的单页请求记录，可选的候选列来自本机 PostgreSQL 列级权限元数据。没有外部模型调用。

| 已有副本 | 策略值总数 | 观测保留（路径 + 列） | 显式范围 | 复用日志规则 | 复用后补填 | 不预填规则时补填 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Grafana 11.6.0 | 34 | 12（3 + 9） | 5 | 0 | 17 | 17 |
| Directus 9.26.0 | 88 | 25（18 + 7） | 4 | 30 | 29 | 59 |

计数按最终策略的非空标量，显式范围是页面、静态目录和表名，未计连接设置、录制和准备只读角色。两种方式均保留全部建议，无改写或移除，分别补填了 1 和 4 个读取路径。日志明细包括业务预期，未预填时必须另行提供。没有现成资产时，观测以外的值分别是 22 和 63 项。两种方式各自导出的策略摘要在同一应用上完全一致。数字不能换算为独立用户手写次数或耗时。

Windows 本机 Chromium，WSL Ubuntu / Podman 临时副本。环境方按已有授权打开指定页面，用实际浏览器请求的同源方法与路径构造最小 HAR，未使用真实客户 HAR。生成命令不读取旧执行配置。试验脚本用固定授权清单补齐未观测的字段并核对范围，控件选择回放 W98 的记录。空白对照把独立的日志规则留到审阅时填入，故障和复测沿用导出策略，仅更新审定的版本摘要。从服务就绪到首次核验并复位，Grafana 复用组用时 157.95 秒，空白组 166.92 秒。Directus 分别用时 179.89 秒和 187.12 秒。未计人工准备授权的时间，不能替代陌生应用十分钟验收。

四组都为 PASS / BLOCK / PASS。12 次写入均返回 HTTP 200，恢复前均不放行，恢复后核对获准投影及负责人完整数据库快照。组织改名时关联表被误改只触发 `after.db.preserved`，任务修改时日志漏记只触发 `after.db.revisions`。都是注入故障。Directus 上轮选择复核阶段的单次中断本次未重现，保留原始失败及原因未知状态，未调整控件复核规则。

本机 `work/w99/assessment.json`、`org1` 与 `edit1`（复用），`org2` 与 `edit2`（空白）。复现用 `scripts/oss_ui/check_attachment.py --policy-trial reuse --replay work/w98/org1 organization <新目录>`。空白对照将 `reuse` 改成 `blank`。第二套使用 `--replay work/w98/edit1 task`。这些参数限内部已批准的临时容器试验，产品入口不部署或复位服务。本轮的 12 份新证据与 W98 的 12 份旧证据均离线复核通过。试验后未见 TestOS 容器或孤立卷。

相关回归 192 项通过。另跑默认 pytest，917 项通过，228 项跳过，详见本机 `work/w99/default.log`。两组测试有重叠。全仓 Ruff 和 292 个源文件类型检查通过。未运行整套服务集成，未做新的真实客户端、第三个陌生应用或独立用户验收。用户确认当前无新副本，继续等待环境负责人提供已运行的可恢复隔离环境、测试角色、授权与独立预期。

<a id="w4-attach"></a>

### 2026-12-24 · W4.P4 / P9 · 从命令行接入已运行的单页应用

[接入说明](local-form.md#spa-attach) · [决策与回退](adr/0075-single-flow.md) · [内部复现实验](../scripts/oss_ui/check_attachment.py)。Windows 本机 Chromium，环境方使用 WSL Ubuntu、Podman 和 PostgreSQL 的一次性副本。测试入口不启动、停止或复原应用。只给网址可观察控件和被阻止的请求，业务结果为 NOT_RUN。已授权登录可观察指定表单，单次编辑还需独立预期、只读数据库和外部恢复。未经确认的保护列摘要只产生 REVIEW_BASELINE。

| 已有合成副本 | 真实客户端首次草案 / 含执行与恢复 | 复用选择的故障轮 / 复测轮总耗时 | 唯一失败检查 | 连接设置 / 策略非空值 |
| --- | ---: | ---: | --- | ---: |
| Grafana 11.6.0 | 128.80 / 170.16 秒 | 85.30 / 91.28 秒 | `after.db.preserved` | 5 / 34 |
| Directus 9.26.0 | 136.16 / 181.81 秒 | 104.30 / 94.47 秒 | `after.db.revisions` | 5 / 88 |

计时从服务可用开始。环境方准备另计 64.11 和 86.22 秒，已有权限、独立初值、日志规则和测试账号准备不计入上表。按非空标量路径计，策略中范围占 21 和 47 项，含已有的读路径及公开标签。复用既有审批资产并补充 Directus 两张表的列清单。两份模型建议均无人工改动。复测只切换负责人核定的版本摘要，未手改控件选择或测试逻辑，每轮重新审查并签发独立指纹。实验脚本按既有授权自动核对边界，无独立用户耗时样本。不能据此声称五行完成陌生应用授权或达到十分钟首次接入。

两次真实 Codex 会话各完成选控件和提出映射，工具请求与回执共 4/4 对应，另有 8 条未完整归因事件，严格客户端验收保留 REVIEW。另用原选择回放两组，在未配置保护摘要的模式下先读取候选，与独立资产一致。四组均为 PASS / BLOCK / PASS，十二次单次写入均返回 HTTP 200。组织改名时关联表被误改、任务变更时日志漏记均为人工注入。恢复前不放行，恢复后分别核对授权列、日志和负责人完整数据库快照。新入口不接管完整复位，也未验证真实部署版本、表外副作用、自然缺陷或智能修复。

本机证据 `work/w98/assessment.json`、`org1`、`edit1`、`org2`、`edit3`。另保留 `edit2`，Directus 回放首次在选择复核阶段抛出 ValueError，未进入提交，已复位。原材料不足以确定触发原因。复用既有控件核对逻辑后，允许未选按钮提示延迟出现，仍核对同编号语义、唯一提交、字段与存储证明。新副本重跑成功，不能由此断言已复现原失败。12 组新记录与 W97 的 12 组旧记录离线复查通过。试验结束未发现遗留 TestOS 容器或孤立卷。

开发中默认回归 906 通过、228 跳过，后续针对性回归 183 通过，启用 Chromium 的 GUI 和接入相关检查 179 通过，组间有重叠。全仓 Ruff、291 个源码文件类型检查通过。未跑完整服务集成、客户环境和独立用户验收。下一项仍是新应用首次接入，需环境负责人提供已运行的陌生可恢复副本、测试角色、授权与独立预期。按冻结版本从首次整理策略开始计时，记录手写量、修订及重试，不将部署纳入产品。

<a id="w4-intake"></a>

### 2026-12-24 · W4.P4 / P9 · 无预填执行配置的单条编辑

Windows 本机 Chromium、WSL Ubuntu 和 Podman 一次性副本，使用 W96 的同一批固定镜像与业务判据。四次真实 Codex 会话均先选择公开控件、表和列。TestOS 通过被拦截的合成登录请求识别字段名，通过页面、接口和数据库定位唯一合成样本，检查模型建议并拦截保存请求。准备阶段零业务写入。编辑前后分别在同一 PostgreSQL 快照内核对表结构、受保护记录和声明的日志。另用独立 PostgreSQL 副本复验七种字段变化。

| 样本与模式 | 观测重建 | 模型选择 | 补充值 | 重建与选择合计 | 初始清单以外的推导与选择 | 准备 + 执行（秒） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Grafana 11.6.0 兼容 | 18 | 4 | 5 | 22/27 | 7/27 | 198.75 + 208.64 |
| Grafana 精简 | 18 | 4 | 4 | 22/26（84.62%） | 7/26（26.92%） | 197.44 + 204.92 |
| Directus 9.26.0 兼容 | 41 | 6 | 7 | 47/54 | 10/54 | 219.97 + 236.14 |
| Directus 精简 | 40 | 6 | 5 | 46/51（90.20%） | 10/51（19.61%） | 198.11 + 218.25 |

分母按配置和选择的非空标量路径计。重建包含已授权后又观测到的值，不能据此宣称首次自动配置超过 80%。精简模式只需补充角色、页面、预期状态码及变更内容，两个变更字段计两个值。初始清单之外新增的设置包括两个登录字段名、记录编号和 Directus 保留字段，另计模型选择。减少分母不会增加模型能力。两份权限清单分别提供 20 和 44 个值。试验资产另有 24 和 39 个值，含合成初值、列范围、独立预期、恢复和异常对照所需信息，存在重复，不能当作人工操作次数。已有部署、初始化和故障注入脚本仍需维护，未计新项目冷启动。

四组都为 PASS / BLOCK / PASS。12 次提交均返回 HTTP 200，12 次恢复核验通过。组织改名的受控故障只触发 `after.db.preserved`，任务变更漏记只触发 `after.db.revisions`。精简模式分别移除未选择的 Save、Back 和 Delete 标签以及未使用的 `/items/projects/2` 读取，保留 W96 的写目标、字段、独立预期、关联和恢复检查。未发现上游自然缺陷，未做模型修复，发布状态 UNDECIDED。8 次工具调用与回执对齐，另有 13 条客户端事件未归因，严格客户端验收仍为 REVIEW。

本机证据 `work/w97/assessment.json`、`work/w97/{org1,org2,edit1,edit2}` 与对应的 `blind-*`。四份独立导出均重建出相同摘要，禁读两个旧执行配置后仍能离线核验。W94 至 W96 旧记录复查通过。默认 Python 测试 900 通过、227 跳过，单独启用 Chromium 后 GUI 测试 156 通过，相关回归 174 通过，结果有重叠。全仓 Ruff 和 289 个源文件类型检查通过。没有执行整套服务集成、外部独立试用或真实客户测试。[复现与兼容](local-form.md#single-flow) · [决策与回退](adr/0075-single-flow.md)。

<a id="w4-single-flow"></a>

### 2026-12-24 · W4.P4 / P9 · 一次编辑的配置重建与故障对照

Windows、Chromium、WSL Ubuntu、Podman、PostgreSQL 15.20。两份本机一次性副本各只选一条已有业务流。通用执行脚本调用同一套登录、页面操作、接口回读、数据库快照与声明式日志核对逻辑。沿用已有应用部署、初始化、故障注入和恢复脚本。核验范围与上一轮的保留数据、活动及版本摘要一致。

| 业务流 | 观测 | 真实模型 | 仍需提供 | 合计可重建 | 原版 / 注入 / 复测 |
| --- | ---: | ---: | ---: | ---: | --- |
| Grafana 11.6.0 组织改名 | 18 | 4 | 5 | 22/27，81.48% | PASS / BLOCK / PASS |
| Directus 9.26.0 任务编辑 | 41 | 6 | 7 | 47/54，87.04% | PASS / BLOCK / PASS |

按旧口径计非空配置路径及模型选择，模型单独分别占 14.81% 和 11.11%。只计算配置本身时，可从观测重建 18/23 和 41/48。脚本化离线选择不计入模型贡献。授权、独立业务预期、恢复及环境配置另计。采集使用已审核配置，单独导出后可用 `spa-config` 在无原配置的目录重建一致摘要。尚未证明仅凭地址、全新环境或不依赖项目脚本能达到相同比例。暂不计新应用冷启动。

Grafana 注入后仅 `after.db.preserved` 阻断，团队名称异常摘要命中。Directus 注入后仅 `after.db.revisions` 阻断。三个独立票据对应每组各三次 HTTP 200，恢复 6/6，复测保留失败引用。未发现上游自然缺陷，未进行 AI 修复，发布状态 UNDECIDED。两组最终会话的四次工具调用均可核对，另各四条客户端事件待归因，严格验收 REVIEW。

保留 Directus 的三次中间结果。首次版本标识被重复计算摘要，部署后停止。第二次页面观测变化触发停手，原记录不足以确定变化内容。第三次试演捕获到未选择按钮的提示差异，保留记录，配置重建为 42/54，未实际提交。最终加入已准许的关联读取核对及登录选项观测。所有中间结果均无业务写入且已恢复。

本机 `work/w96/assessment.json` 逐份复核新旧计划，将读路径、标签和拦截清单按集合排序后与 W95 组织、W94 任务计划一致。另计本轮试验资产中的非空标量，组织 25 项、任务 41 项。含履行环境授权、指定投影、独立预期、异常对照与日志检查所需的值，也含配置引用和重复项，不等同于用户填写次数。真实客户端共启动 4 次，包括 2 次未转入执行的会话。8 次工具调用对齐，16 条附加事件待归因。

本机证据位于 `work/w96/org1`、`work/w96/edit1` 至 `edit4` 和 `work/w96/blind-{org1,edit4}`。两组正式结果、旧 W94/W95 记录已离线复核。真实 PostgreSQL 验证了 UUID、数组下界、高精度数值、JSON null、时区时间戳、可空文本和布尔值七种变化。169 项相关测试、全仓静态检查和 288 个源文件类型检查通过。[复现方式](local-form.md#single-flow) · [兼容与回退](adr/0075-single-flow.md)。独立项目仍等待项目方提供授权的可恢复副本、角色和业务预期。

<a id="w4-grafana"></a>

### 2026-12-24 · W4.P4 / P9 · 冻结引擎接入 Grafana

**跨技术栈核验通过，首次接入十分钟目标未达成。** Windows Chromium 与 WSL Ubuntu 一次性 Grafana 11.6.0、PostgreSQL 15.20，测试已登录用户修改组织名称并保留成员、角色和团队信息。三个副本各提交一次，页面、API 和目标记录都显示成功。独立查询识别了中间副本受控注入的团队名误改。原版、故障、恢复后复测分别为 PASS、BLOCK、PASS，三次恢复摘要一致。保留原失败，无上游缺陷或模型修复声明。

从首次检查工作区到首次提交核验并恢复 1,882.309 秒，至完整报告 1,953.697 秒。模型原样采纳 4/27 项，外部配置 23 项，其中补充 1 项上报拦截路径。整表读取受列类型限制，额外编写部署、显式列查询与对照脚本共 479 行，原有 556 个文件指纹未变。真实 Codex 两次工具调用均可复查，3 条附加事件未完整归因，严格验收 REVIEW。离线复核及错误摘要拒绝验证通过，162 项相关单测通过。

[指标口径、失败与复现](grafana-trial.md) · 本机计量 `work/w95/assessment.json` · 原始记录 `work/w95/third/run/`。下一项仍属 W4，重点是减少授权列读回所需的项目代码。独立项目验收仍等待项目方授权的可恢复副本、角色和独立预期。

<a id="w4-spa-setup"></a>

### 2026-12-24 · W4.P4 / P9 · 自动生成单页应用读回配置

本机范围通过。沿用下节 Directus 9.26.0 与 PostgreSQL 15.20 一次性副本、Windows Chromium 和 WSL Ubuntu。两套关联数据、三个操作、同一应用。使用 [JSON 配置](../scripts/oss_ui/directus_setup.json) 声明登录字段名、角色、可读范围、记录和预期变更。TestOS 从接口和授权表中定位唯一的响应对象、主键、外键及字段关系。模型根据公开结构提出对应控件、按钮、表与列。匹配失败、草案指纹不符、重新部署后选中控件或基线漂移均停止。部署、合成数据、变更历史的业务要求和恢复仍由试验提供。[复现步骤](../scripts/oss_ui/README.md#spa-setup) · [草案与结果复核](local-form.md#spa-edit)。

| 本机目录 | 操作 | 草案秒数 | 重新部署及三次执行秒数 | 原版 / 故障 / 复测 |
| --- | --- | ---: | ---: | --- |
| `work/w94/shelf` | 更改书名和分类，保留备注 | 182.88 | 268.11 | PASS / BLOCK / PASS |
| `work/w94/tasks` | 更改标题和阶段，保留备注 | 209.53 | 253.08 | PASS / BLOCK / PASS |
| `work/w94/note` | 只更改另一本书的备注，保留书名和分类 | 138.91 | 270.31 | PASS / BLOCK / PASS |

每组的 `study.json`、`draft.json`、`setup/receipt.json`、`run/summary.json` 和失败原件保存在本机。3 次真实 Codex 会话，6 次 TestOS 请求与工具结果均可复核。另有 9 条客户端事件缺完整归因，严格验收 REVIEW。仅发送获准的公开结构和匿名控件，不发送样本值或凭据。每次生成草案均无业务写入。各组均在本次授权范围内核对一次摘要后执行，未手改模型选择。

9 次业务写入均返回 200。重新开页、单独 API 读回、目标记录和保留内容一致，三次受控故障均仅因变更历史缺字段阻断。9 次恢复摘要均通过。本轮复测使用已固定的上游原版，不计为新一轮模型修复或新发现的上游缺陷。所有临时容器已回收。另验证错误摘要在部署前被拒绝，162 项相关单测、类型及静态检查通过，旧单页应用及表单记录可离线复核。

表中为程序报告时间，不包含两次命令之间的审核和等待。第三组另外记录了从开始补充 JSON 前到完整报告落盘的墙钟时间，含配置、工具等待、草案核对和三轮执行。UTC 09:35:59.044 至 09:44:44.037，524.99 秒。程序与建库文件前后指纹相同，见 `work/w94/assessment.json`。沿用已下载镜像和已接入的测试环境。此计时只说明同一系统增加任务的成本，尚无新应用首次接入或独立用户计时。

仍在 W4。下一项是对另一应用衡量通用配置能复用的比例与首次接入时间。独立项目验收等待项目方提供授权副本、测试角色和独立验收预期。

<a id="w4-spa"></a>

### 2026-12-24 · W4.P4 / P9 · 单页应用与 PostgreSQL 关联记录核验

Windows、Chromium、WSL Ubuntu、无特权 Podman。[Directus 9.26.0](https://github.com/directus/directus/tree/v9.26.0) 同一镜像提供管理界面和独立请求的 JSON API，数据放在 PostgreSQL 15.20 容器中。仅本机临时副本。首次排查从本机时间 14:07:30 开始，15:04:33 留下首个实际保存记录 `work/w93/ed4c6e/trace.json`，15:39:05 首轮真实客户端全部完成。约 92 分钟包含开发、下载、排错和重试，不能用热启动时间代表陌生项目接入成本。

操作人为本机试验预设合成任务、角色、标签范围、目标变更、请求边界、关联表预期、故障和修复审查规则。[专用环境脚本](../scripts/oss_ui/directus_lab.py)仍处理部署、登录、读回与恢复。Codex 从实际观测的三个文本框中选定标题和阶段，跳过备注，选择保存按钮。两轮均无需人手填控件编号或中途操作。样本值、登录凭据、数据库和裁决权限不交给模型。按钮提示存在抖动，两轮分别识别 3 和 2 个允许显示的按钮，保存按钮均已单独复核。未测全站覆盖率。

| 最终核验记录 `work/w93/confirmed/` | 业务写入 | 重新开页、API、任务表 | 变更历史 | 整体 | 恢复 |
| --- | --- | --- | --- | --- | --- |
| `original.json` | 1 次 PATCH，200 | 一致 | 符合 | PASS | RESTORED |
| `fault.json` | 1 次 PATCH，200 | 一致 | 漏记变更字段 | BLOCK | RESTORED |
| `retest.json` | 1 次 PATCH，200 | 一致 | 符合 | PASS | RESTORED |

三次都检查了项目关系、另一条任务、项目表及活动。页面跟踪写入被单独拦截，未放行额外业务写入。每次停止应用后从原始模板重建数据库，比较规范化逻辑导出摘要。复测引用原失败，三次共用计划 `fde857898b6ab74183220c5d8f770feeb687a35b3f79dcfb6606b700f4544f82`。故障是试验注入的变更历史空增量。Codex 根据检查结果与预选 65 行公开服务代码提出修复，只有能精确还原锁定版本的补丁才允许在副本内运行。未验证全库自主定位，也没有发现上游自然缺陷。

两轮带模型试验分别见本机 `work/w93/live/summary.json` 与 `work/w93/confirmed/summary.json`。镜像已缓存，耗时 300.33 和 323.86 秒。共 4 次 Codex 会话，8 次 TestOS 工具请求与对应结果均可复核，另有 7 和 8 条无法独立归因的客户端附带事件。严格客户端验收仍为 REVIEW，发布决定 UNDECIDED。离线对照 `work/w93/final3` 用脚本选择和修复，也得到 PASS、BLOCK、PASS，不计真实模型成绩。

保留早期失败。首次环境启动遇到临时配置传递问题，随后修正了请求未结束时关页和故障摘要核对顺序。`work/w93/final` 的故障轮和 `work/w93/final2` 的探索未确认保存提示，均没有发出该步写入。新增限时观测等待，缺失时不提交，不重试写入。[复现与边界](../scripts/oss_ui/README.md#directus-9260-and-postgresql-15-on-a-disposable-local-pod) · [记录复核](local-form.md#spa-edit)。

首轮 209 项回归中有 1 项旧删除样例在执行前缺少页面和结果页证据，第三步未提交，返回 INCONCLUSIVE，副本已恢复。临时记录未保留具体浏览器异常，原因未完全定位。保持断言和执行范围，以两组重跑同一批 36 + 173 项，均通过。另复核了两轮真实试验的原失败与复测记录、四份历史表单证据。静态检查通过。

仅通过单次受控编辑验证。阶段保持 W4。下一项是降低新项目的登录和独立读回配置成本，独立验收仍等待项目方提供可写隔离副本、测试角色和独立业务预期。

<a id="w4-notes"></a>

### 2026-12-24 · W4.P4 / P9 · 第三套开源副本的配置生成、故障定位与复测

Windows 本机，Chromium、Django 5.1.15、Codex CLI 0.180.0-alpha.5.1。[Notes 1156292](https://github.com/ahmad-mirzaei/notes-app/tree/11562925d2bc33d82b36f24ebc87ae3f1518ca2a) 使用固定的上游模块和模板、本机精简配置及两个合成样本。[准备与复查](../scripts/oss_ui/README.md#notes) · [操作说明](local-form.md#local-site) · [兼容与回退](adr/0063-browser-case.md)。

首次 `work/w92/first/records.json` 有 9 次 GET、零提交。原有标签值解析不能确认标题和段落，停在 INCONCLUSIVE，数据库未变。改用明确获批的样本详情读取，从同一行的链接和完整可见样本文本生成列表列名与详情位置。`work/w92/learned/summary.json` 在原版上完成新增、修改和恢复。从本机归档落盘到首次离线成功约 12 分钟，包含开发和等待，按本机文件时间估计。仍需准备服务、数据库、测试角色、路由、获准公开的标题、结果列、样本及独立预期。未手填控件映射、页面位置或编写专用读回函数。

| 本机证据 `work/w92/live/` | 实际提交 | 结果 | 恢复 |
| --- | --- | --- | --- |
| `control.json` 原版 | 新增及修改同一条记录 | PASS | RESTORED |
| `diagnosis/failure.json` 指向保留的受控故障 | 新增一次，停止修改 | HTTP 302，存储与页面结果均 BLOCK | RESTORED |
| `repair.json` 指向原计划复测 | 新增及修改同一条记录 | PASS | RESTORED |

两次真实会话分别完成 4/4 处字段选择和诊断。第二次只读脱敏检查结果及五份公开应用模块或模板。Codex 在 `diagnosis/proposal.json` 提议移除正文截断。复测前仅接受预审的原版或保留正文的等价改动，结束后应用文件恢复。故障由试验注入，没有发现新的上游存储错误。摘要 `summary.json` 核对 39 次本机请求、4 组 TestOS 工具请求和回复。两次各有 4 条未归因的附加事件，严格客户端状态仍为 REVIEW。全流程约 95 秒，按副本创建到摘要落盘估计，发布决策仍为 UNDECIDED。

最终代码用 `work/w92/final` 离线重复相同三阶段结果。两次真实会话记录只离线复核。W91 的 Flaskr 仍通过，Django 的原标签失败仍阻断。未推广到任意页面、登录授权、前端脚本、删除或外部客户系统。独立验收等待项目方授权可恢复副本、测试角色和独立业务预期。

<a id="w4-local-site"></a>

### 2026-12-24 · W4.P4 / P9 · 本机真实表单的统一提交与回读

[用户入口](local-form.md#local-site) · [试验与复查](../scripts/oss_ui/README.md#local-site) · [声明的应用范围](../scripts/oss_ui/local_sites.json) · [兼容与回退](adr/0063-browser-case.md)

Windows 本机，Chromium、axe-core 4.10.3、Codex CLI 0.180.0-alpha.5.1。Flaskr 22d9247 与 Django CRUD SQLite f610a77 均以原版应用模块在隔离服务中运行。Django 使用 5.2.20 和精简的本机设置。应用部署与合成种子仍需单独准备。测试入口只读 JSON 配置、获准的页面以及独立声明的 SQLite 列，不调用历史的专用登录、传输或详情核验函数。

| 真实客户端本机记录 | 字段位置 | 实际业务提交 | 页面与数据库 | 标签检查 | 整体 | 恢复 | 总耗时 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `work/w64/w91-live1/summary.json` | 4/4 | 新增及修改同一记录 3 | PASS | PASS | PASS | RESTORED | 55.06 秒 |
| `work/w87/w91-live1/summary.json` | 8/8 | 新增及修改同一记录 8 | PASS | BLOCK | BLOCK | RESTORED | 56.25 秒 |

两次客户端只接收匿名表单结构、获准的标题、列名和标签告警。各自提出字段对应和填入顺序，Django 两页均与页面排列顺序不同。独立样本核对映射，试验程序只按限定范围批准本机操作，实际填入顺序与计划一致。四组 TestOS 工具请求和回复均与存档相符。Flaskr 三个阶段分别完成一次登录，Django 通过原生防伪校验并回读五次详情。服务端分别记录 20、19 次请求，与检查记录逐项相符。两套副本均核对目标行、其他行及最终恢复。Django 两页各四个标签问题源于此前同一处模板缺陷。未发现新的保存错误。没有验证角色权限、删除、脚本驱动页面或完整部署。

首次离线检查 `work/{w64,w87}/w91-offline1` 只单列标签告警。其后明确启用原有标签验收条件，`w91-offline2` 验证正确阻断。真实客户端后收紧列表顺序和恢复校验，分离部署与配置，`w91-offline3` 使用最终代码复测，两套应用结论不变。真实记录仅离线复核，没有追加调用。对证据的内存副本分别修改列值摘要、移除会话或详情请求、反转字段顺序、取消恢复、移除名称检查，均无法取得相应通过结论。47 项相关测试通过，281 个文件类型检查通过，10 个 Python 文件通过静态与格式检查。

严格客户端验收仍为 REVIEW，每次会话各有四个未归因事件。停止主动排查，待客户端提供可核对的归属和完成信息。两次业务验证可独立复查，发布决定均为 UNDECIDED。未运行完整 CI、Web/EXE 验收或客户环境。下一项独立项目复验待项目方提供可恢复副本、测试角色和独立业务预期。

<a id="w4-issue-trial"></a>

### 2026-12-24 · W4.P4 / P9 · 从页面告警到可恢复试填

[用法](universal-ui.md#page-accessibility) · [复查](../scripts/oss_ui/README.md#ui-agent) · [边界与兼容](adr/0071-ui-agent-session.md)

在 Windows 本机 Chromium 上，匿名表单试填可复用已完成的无障碍巡检。仅向客户端标记原授权范围内、可恢复的空控件。实际输入前再次核对控件与标签告警的关联。页面变化时停止，未执行的占位记录不计操作。试填检查输入是否保留并核对恢复结果，标签问题仍需独立复核。W80 离线记录和 W89 四份旧报告均可复查。缺少关联证据的旧报告需重新巡检才能取得新试填授权。

在两个同类型匿名输入框中，要求优先检查有告警的字段，每轮只允许试填一个。离线故障页将输入改为 `0`，保值检查 FAIL。保留相同标签问题的正常对照为 PASS，两次均恢复。两轮真实 Codex CLI 0.180.0-alpha.5.1 测试只使用合成故障页。交换控件位置后分别选中 c2、c1，均发现改写并恢复，另一个控件均未核验。四份记录见 `work/w90/{offline1,control1,live1,live2}/proof.json`。

两轮共六组 TestOS 工具请求与回复均可核对，但每轮各有五条 `exec` 事件缺少父调用与完成状态。第二轮调整子进程传输和工具加载方式后仍未解决归因。严格验收 0/2，均为 REVIEW。待客户端提供可核对的事件关联及结果后重新验收，保留原始失败和未知项。

另用本机脚本 `work/w90/rendered.py` 复查 W89 同源的 Django 静态渲染副本。原版和修复版新增页各四个空字段，关联标签告警各四个和零个。八次试填均保值并恢复。两个编辑页已有值，均未授权试填。共 20 次 GET，零提交。记录见 `work/w90/cf97d66f406f4d788d26084ccc7d1bb3/summary.json`。未向模型传输 Django 页面，未验证业务写入或新客户缺陷。

相关回归 127 项通过，后续针对性复跑 45 项通过，范围重叠。类型检查 279 个文件通过，十个相关文件的静态检查与格式检查通过。全量 CI、Web 与 EXE 界面验收未运行。独立项目验收仍需项目方提供获准的可恢复副本、测试角色和业务预期。

<a id="w4-browser-accessibility"></a>

### 2026-12-24 · W4.P4 / P9 · 仅从页面定位无障碍问题

[使用说明](universal-ui.md#page-accessibility) · [兼容与回退](adr/0019-ui-tour.md) · [自动检查](../tests/integration/test_ui_map.py)

在 Windows、Chromium 159.0.8154.6 和本地 axe-core 4.10.3 下复核。用 W87 原版和已修复副本在临时环境渲染新增页、编辑页，去除 CSRF 隐藏字段后只在回环地址提供页面。准备环境使用了公开源码和合成数据。巡检端只获得本机网址，未拿到项目代码、数据库、字段映射或专用脚本。两个页面分别预览并固定计划，修复前后只执行相应页面的 GET。

原版两页各有 4 个输入框触发标签规则，均为 REVIEW，来自同一个已知模板缺陷。两份原计划的复测均为 NOT_REPRODUCED_IN_SCOPE。最终对照共 4 个 GET、0 次提交。未验证焦点行为、保存结果、完整无障碍合规或全站覆盖。首轮准备副本时连接占用导致临时文件清理失败，关闭连接并核对清理后重跑成功。首组共用入口的试跑记录单独保留。

本机证据位于 `work/w89/b104d307cf654e28878cafcce40744a5/summary.json`。同机可用 `work/w89/check.py` 复跑以上两组渲染页面。49 项相关测试通过，包含本机 MCP 读取、无效定位信息拒绝、旧记录兼容、未批准访问和缺少检查工具时的复测。类型检查通过。未运行全量 CI、外部模型、Web 或 EXE 验收。真实客户端事件归因仍待复核，独立项目方的授权范围、角色与业务预期待提供。

<a id="w4-browser-setup"></a>

### 2026-12-24 · W4.P4 / P9 · 从已核对的页面生成测试配置

[使用说明](local-form.md#browser-setup) · [决策与回退](adr/0063-browser-case.md) · [复核程序](../scripts/oss_ui/check_browser_setup.py)

新增 `browser-setup` 和 `browser-bind`。已有受管副本和本地适配器时，先用入口和角色列出候选路径。核准两条具体链接、独立样本及公开结果列后，识别空表单和编辑表单，按样本核对每列并生成路径模板。可选的只读 MCP 工具让 Agent 根据匿名表单作出独立选择。自动匹配与模型选择不一致时，拒绝该建议。仍需单独审批原生检查和运行。未改变内核判据。

Windows，离线 Chromium，本地合成记录。每次均用新的隔离副本。下表统计同一字段在不同页面出现的次数，耗时包含副本准备和执行，未计原来准备应用、适配器和人工审查的时间。

| 本机记录 | 字段位置 | 保存与回读 | 整体验证 | 恢复 | 耗时 |
| --- | --- | --- | --- | --- | --- |
| `work/w64/w88-flaskr1` | 4/4 | PASS | PASS | RESTORED | 18.34 秒 |
| `work/w87/w88-django1` | 8/8 | PASS | 原版标签 BLOCK | RESTORED | 5.42 秒 |
| `work/w87/w88-client1` | 8/8 | PASS | 原版标签 BLOCK | RESTORED | 41.42 秒 |

Flaskr 通过 CLI 共用实现执行。Django 复用相同的表单扫描和配置校验，并保留已有测试客户端、CSRF 处理、详情回读与标签检查。三轮共 6 次提交，均执行新增和对新记录的修改。Django 标签问题沿用此前发现的同一缺陷。未验证删除或完整生产部署。

真实 Codex 在 Django 上调用 `get_browser_forms` 和 `draft_browser_setup`。两次请求和结果摘要均匹配，未传入映射答案。客户端用时 31.42 秒。3 条额外 exec 事件缺少归属与完成状态，严格结论 REVIEW，发布 UNDECIDED。客户端版本记录为 unknown，事后本机显示 0.180.0-alpha.5.1，已修正后续解析，原始记录保留。

63 项相关检查通过，包含错误建议、样本不符、未获准链接、读取改库、隐藏字段、表单漂移、替换适配器和证据改动。类型检查和静态检查通过。复核了两份 Django 新记录、Flaskr 新报告、三份早期 Flaskr 记录及 Django 原始修复记录。未运行全量 CI、Web 或桌面。下一项待核对由客户端提供可归属的事件，独立客户验证仍需获准副本、测试角色、独立预期与复核人。

<a id="w4-django-blind"></a>

### 2026-12-23 · W4.P4 / P9 · 第二个开源应用的原版表单与修复

Windows，Codex CLI 0.180.0-alpha.5，HTTP，Playwright 1.65.3，Chrome for Testing 159.0.8154.6，axe-core 4.10.3。[应用与复查说明](../scripts/oss_ui/README.md#django-blind)。取 [django-crud-sqlite 的固定版本](https://github.com/piinalpin/django-crud-sqlite/tree/f610a77511b98965cbf483aad8697917703fad5a) 的原始应用模块和模板，未注入故障。使用 Django 5.2.20 本机测试客户端及 CSRF 校验、离线 Chromium 和一次性 SQLite 副本。上游依赖指定 Django 2.1.5，未验证完整原始部署。

人工审查应用时已注意到表单标签问题。试验预设了保存结果、其他记录不变、输入框可访问名称与可见标题一致等要求。项目适配器负责路由、表格标题提取、公开列、种子、详情回读和传输。未给客户端字段对应表、故障文件或补丁。客户端收到匿名控件、可见标题、类型、必填状态和允许的列名，在读取源码前完成两页共 8 个对应关系，提交前由已知编辑样本独立核对。沿用 Flaskr 的字段校验、业务判定、工具审计与恢复机制。

| 本机记录 | 结果 |
| --- | --- |
| `work/w87/control1`、`control2` | 脚本对照使用已知映射，两次均确认原版业务 PASS、标签 BLOCK |
| `work/w87/live1` | 47.17 秒，字段核对完成。隔离工作目录找不到 axe 文件，执行 FAILED，未生成业务结论。保留失败记录和原适配器，改为从仓库路径读取并核验摘要 |
| `work/w87/live2` | 214.45 秒，含本地补丁审核。原版 BLOCK，修复后 PASS。两次新增、两次修改均返回 302，列表、详情、SQLite 及无关记录均核对通过，两轮均 RESTORED |

两个页面共用[同一模板](https://github.com/piinalpin/django-crud-sqlite/blob/f610a77511b98965cbf483aad8697917703fad5a/app/templates/app/student_form.html#L9-L32)。每页 4 个文本框都缺少可访问名称。客户端在 BLOCK 后选择模板，为 4 个标题添加与控件关联的 label。只在审核通过的测试副本中应用。复测保留首测引用、计划指纹和提交内容摘要。另用浏览器在原版与修复副本逐项点击标题，正确聚焦从 0/8 到 8/8，均未写库。计为一处模板缺陷，未发现保存逻辑错误。

本机 `work/w87/summary.json` 和 `student-labels.patch` 保留结果及本地补丁。9 份副本均与基线一致、无待恢复标记。49 项相关回归通过，旧 Flaskr 两条修复记录仍可复查。第二次会话的 5 组 MCP 请求和回复均匹配，另有 7 个 exec / wait 事件缺少父调用和完成状态，严格验收仍为 REVIEW，发布 UNDECIDED。待客户端提供可关联事件后复核。未验证零配置接入、陌生客户项目、独立用户或 Web / EXE。

<a id="w4-flaskr-blind"></a>

### 2026-12-23 · W4.P4 / P9 · 无预填字段映射的 Flaskr 定位与复测

Windows，Codex CLI 0.180.0-alpha.5，HTTP，Flaskr `22d924701a6a`。[复查说明](../scripts/oss_ui/README.md#flaskr-blind)。同一提示、四份隔离副本。模型读取打乱顺序的匿名控件、公开标签、类型、必填状态与允许的结果列名，逐页选择对应关系。TestOS 在提交前用已知样本的编辑页和独立数据库投影核对选择，生成合成值并通过 Chromium 和 Flask 测试客户端提交。保留既有角色、路径、业务预期和受管 SQLite 副本，不删除记录。

| work/w64 下的记录 | 首测 | 客户端选定的修改 | 同计划复测 | 耗时 |
| --- | --- | --- | --- | --- |
| w86-clean2 | 新增、修改通过 | 无，未读取源码 | 不需要 | 57.69 秒 |
| w86-save1 | 修改后存储和列表均不符 | 提议修复 blog.py，等待本地审核超时 | NOT_RUN | 142.14 秒 |
| w86-save2 | 修改后存储和列表均不符 | blog.py 保存本次提交的正文 | PASS | 73.41 秒 |
| w86-view1 | 新增后存储正确、列表截断。未继续修改 | templates/blog/index.html 展示完整正文 | PASS | 74.22 秒 |

仅在 BLOCK 后提供完整示例文件清单，客户端自行选择文件，未指定故障位置或改法。两次执行的补丁均由客户端提出，完整应用与已审核的上游包逐字节一致，允许执行。其他候选需独立审核。判定依据仍为业务结果。三个脚本对照分别为原版通过、错误修复仍 BLOCK、与上游写法不同的有效修复通过。首次超时未补写审批或重放，后续另用新副本。

真实客户端共 6 次运行、11 次表单提交，全部返回 302，6 次均核验恢复。17 组 MCP 请求和回复摘要与本地证据一致。另有 20 个缺少父调用和完成状态的事件，四次严格验收均为 REVIEW，发布保持 UNDECIDED。离线复查 7 组记录，12 项证据改动或越界尝试被拒绝。49 项相关测试通过。摘要在本机 `work/w86/summary.json`，原记录保留在各试验目录中。

两处故障均为人为注入。该验证限于受控原生文本表单，字段有明确可见标签和可区分的独立样本。通用绑定核对可复用，试验工具仅在本机脚本中开放。未验证任意陌生项目、生产环境、Web 或 EXE。此前严格验收缺口不变。

<a id="w4-flaskr-repair"></a>

### 2026-12-23 · W4.P4 / P9 · 真实 Codex 在隔离 Flaskr 副本上修复与复测

Windows，Codex CLI 0.180.0-alpha.5，HTTP，固定 Flaskr 版本 `22d924701a6a`。[脚本与复查方法](../scripts/oss_ui/README.md#flaskr-repair)。在独立副本中故意让编辑保存旧正文。操作和判据沿用已有浏览器测试契约，缩小到新增和修改，禁止删除。Chromium 生成表单请求，本机 Flask 测试客户端提交。每次写后重读列表和 SQLite。既有测试角色、路由、字段和业务预期由试验提供。未访问公网业务系统。

| 本地记录（work/w64 下） | 首测 | 复测 | 客户端记录 |
| --- | --- | --- | --- |
| w85-control1 | BLOCK | PASS | 脚本正确修复 |
| w85-wrong1 | BLOCK | BLOCK | 脚本错误修复 |
| w85-live1 | BLOCK | PASS | 4 份回复匹配，5 个额外事件 |
| w85-metadata1 | BLOCK | PASS | 4 份请求和 4 份回复匹配，6 个额外事件和 1 条警告 |

两次真实会话中，客户端先发起测试。失败后工具只公开注入的错误表达式及变量含义。Codex 提交替换元组，受限工具只修改副本内这一处，每次复测保留父记录。两次修复后的应用文件均与上游一致。两轮编辑都返回 302，实际结果由数据库和页面独立核验。四组共八次运行均恢复数据库，每组样本、表单、判据及浏览器绑定一致。拒绝提前修改、错误回执、改主键和重复使用。没有发现上游新缺陷，不代表能在陌生仓库自主定位源码。

本机 `work/w85/summary.json` 汇总原始记录和六项内存篡改复核。33 项相关单测通过。两次真实会话的 `--strict` 均返回 2。额外 `exec` 只有名称，没有可核验的父调用和完成状态。第二次仅对该子进程启用执行元数据，仍缺归因。保持两组历史 0/4 不变，严格客户端验收待有可关联事件或直接调用模式后再试。发布决定保持 UNDECIDED。

<a id="w4-site-isolation"></a>

### 2026-12-23 · W4 生产维护 · 官网与 TestOS 网络隔离

生产主机使用非 root Podman 5.8 和 podman-compose 1.5，TestOS 应用版本保持在 `b1e198143bcb`。迁移前两个 Web 都在官网网络注册了 `web`。官网已指定 `zephastra_web`。TestOS 改用[独立网络与专用代理入口](operations.zh-CN.md#zephastra-ingress)，修正旧镜像内 favicon 的读取权限。更新了两侧 Compose、开机启动及发布脚本。没有运行数据库迁移。

用临时副本验证新入口后再切换。重建 TestOS Web 后地址改变，代理解析到新容器。期间官网 Web、公共 Nginx 以及 TestOS 后端的容器标识和启动时间均未改变。移除临时副本后，专用入口仅有 Nginx 和 TestOS Web，官网网络只有一个 `web`。主机回源连续 5 轮通过，外部 HTTPS 连续 3 轮核对两站标题、原图、48 和 96 像素图片、两站 favicon、API 和扩展索引。旧空闲 worker 在 40 秒后被强制停止，无运行中任务，新 worker 可读取两条已完成记录。

主机私有备份 `~/deploy/testos/backups/network-isolation-20261223` 保存迁移前配置、数据库备份、证据归档和核对记录。数据库实例标识、数据导出摘要和证据文件摘要一致。官网按现有生产组合配置模拟单独重建 Web，仅命中官网 Web。未重启整套官网，未执行新业务版本发布。两站仍共用公共代理，停用代理会同时中断两站。恢复 W4.P4 / P9 原有范围，未变更产品验收状态。

<a id="w4-professional"></a>

<a id="w4-directed-submissions"></a>

### 2026-12-23 · W4.P4 / P9 · Live model decisions and independent write checks

Windows, CPython 3.12.11, Chrome for Testing 159.0.8154.6.
[Workflow and replay](local-form.md#model-directed-text) · [Trial](../scripts/oss_ui/check_directed.py).

Both fresh copies used the same fictional create-and-edit goal. The default model used
five calls per copy, ten of twelve authorized. One call proposed the operations and
distinct inputs. Four calls chose fill, submit, fill, submit after browser observations.
Chromium generated each native form request offline. The existing local transport
delivered the checked body to the application. Every submission triggered a fresh
listing read and an independent SQLite projection. The model received no input
values, page content, paths, project files, account data or screenshots.

| Isolated target | Create | Edit | Recovery | Decision |
| --- | --- | --- | --- | --- |
| Flaskr at `22d924701a6a`, two controls per form | 302, page and database matched | 302, both matched | RESTORED | PASS |
| TestOS text fixture with silent edit fault, one control per form | 303, both matched | 303, both stale | RESTORED | BLOCK |

No new upstream defect was confirmed. The local trials used an existing trusted
adapter, predefined test role, public routes, field mapping, record key and persistence
expectation. The survey was offline. This check does not establish autonomous
onboarding, login, scripted forms, deletion or arbitrary business rule inference.
The original Django Admin and Datasette views were untouched. Coverage remains
45/108 with 63 gaps. Strict Codex attribution, external P9 and clean Windows remain open.

Local evidence is under `work/w84`. See `summary.json`, the two `first-*-live.log`
files, `budget/attempt-*.json` and the two `first-*-offline.log` files. All ten
outbound observation fingerprints matched the two runs, whose original snapshots
remain under `work/w64/w84-first-{upstream,silent}`. Both verdicts and restored
fixtures were checked offline. No release decision was made.

The focused local suite recorded 80 passed and three optional k6 skips in `core.log`.
Eight of those cases passed again after the final comparison guard in `directed-final.log`.
The early-submit negative control initially expected a restore. No POST occurred,
so the correct evidence was UNCHANGED. Packaging initially missed menu_probe and
view_context. Both are now included. Shared UI checks, both builds, desktop types
and `check_web_models.py` passed. The built desktop frontend with packaged Python
bridge used a loopback model simulator in Edge at 1220×800. The test invalidated
a changed goal, reviewed actual samples, required confirmation, observed BLOCK,
restored and reopened the result. Both themes were checked on desktop and Web.
Web accepts a pinned reference only. The EXE startup and local team window were
smoke-tested separately. No paid model call came from the native EXE.
See `desktop-final.log`, `web-check-final.log`, `pack3.log` and `native-final.log`.

<a id="w4-view-conditions"></a>

### 2026-12-23 · W4.P4 / P9 · Conditions for hidden menu entries and disabled commands

Windows, CPython 3.12.11, Chromium 159.0.8154.6, desktop light profile.
[Decision and rollback](adr/0074-view-conditions.md) · [Reproduction](../scripts/oss_ui/README.md#verify-view-conditions).

The CLI and local agent tool can bind a reversible list selection or menu opening to
anonymous counts in one reviewed view. The browser checks the counts again before
acting and after restoration. The only extra page and presentation parameter were
approved for disposable local copies. The fixture prepared an unattached group and
synthetic data before serving read-only requests. The adapter used the first offered
ID in each round. These results measure the tools, without a model choosing actions.

| Local state | Recovered gestures per run | Observed effect |
| --- | ---: | --- |
| Datasette 0.65.1, two populated columns | 2 | Four distinct links visible across two menus, matching the saved first steps |
| Same columns, one blank cell | 2 | Five links visible, including the filter for nonblank rows |
| One column hidden | 1 | Three links visible, including the command to show all columns |
| Django Admin 5.2.20, empty destination list | 1 | Selecting a source option enabled the add button. Both removal commands stayed disabled |
| Same edit page, one assigned item | 2 | Remove all was enabled at load. Remove became enabled after selecting that item |

The two edit views started with zero highlighted options. An assigned item and an
active selection are different conditions. A separate DOM read identified the controls.
The edit page and the original add page have different ordinals. Only the paired-list
structure and first selection effect were compared. The edit-page observations give
no execution credit on the add page. The six catalog links appeared across different
states. None was followed. No form command was clicked or submitted.

Local evidence under `work/w83/` includes the earlier `first` and `second` trials
and the final `final1` and `final2` trials. The final offline comparison in `final.log`
checked both fresh runs against each other and the neutral controls against
`work/w82/menus2`. Each final run had eight successful gestures with recovery.
`original-dashboard.log` and `original-catalog.log` rechecked the earlier histories.
The baseline remains **29/62 + 16/46 = 45/108** with 63 unverified controls.
Supplemental openers, declared theme checks and PyDoc remain separate.

Both dashboard states retain `REVIEW`. Each has two possible clipping findings
and one console error. A read-only follow-up in `review2.log` found background icons
and a negative text indent on both 24 px buttons. The console error matched browser
policy terms. These observations do not confirm a defect or justify suppressing the
findings. The initial diagnostic stopped during browser setup (`review.log`).

The first changed-view test blocked the action but lost the inventory needed for
offline explanation (`focus.xml`). The fix preserves the changed inventory and records
`view_changed` with zero operations (`drift.xml`). Tests also covered changed counts
after a gesture, private cells, parameter mismatches and offline replay without the
parameter. The scoped regression suite passed 151 tests with zero skips
(`regression.xml`). Ruff passed and mypy checked 275 files (`types2.log`).

Business submissions remain `NOT_RUN` and business results `INCONCLUSIVE`.
No external AI, live client, customer site or Web/EXE acceptance was run.
The strict client gate remains open. The next check is whether anonymous context
helps an agent choose an action or ask for clarification under the same permissions.

<a id="w4-menu-prerequisites"></a>

### 2026-12-23 · W4.P4 / P9 · Hidden menus and first-step comparisons

Windows, CPython 3.12.11 and Chromium. Local evidence in `work/w82/`.
[Decision and rollback](adr/0073-menu-prerequisites.md) · [Replay instructions](../scripts/oss_ui/README.md#verify-menu-prerequisites).

The CLI and anonymous agent tool now support an opt-in check for standalone column-header
icons on isolated copies. The browser measures which original links appear, dismisses the
menu with a synthetic body click and verifies the restored state in a fresh context.
The offline coverage report lists disabled commands with the paths that enabled them.
It can compare first-level effects across independently verified histories with matching
plans and environments. It does not replay checks or transfer prior results.

| Read-only fixture | Original controls verified in each trial | Additional openers | Distinct links revealed | Repeated first-step checks |
| --- | ---: | ---: | ---: | ---: |
| Django Admin | 29/62 | 0 | 0 | 6 |
| Datasette | 16/46 | 2 | 4 | 5 |

The script used the local agent interface, with the first offered action chosen at each turn.
Both `menus1` and `menus2` reproduced the original 45/108 after comparison with
`work/w81/context2`. See `final-dashboard.log` and `final-catalog.log`. On catalog page 2,
icon 0 exposed links 23 and 24. Icon 1 exposed 23 through 26. Links 27 and 28 stayed
hidden. Six observed pairs describe four distinct links. No link in the menu was followed.
On dashboard page 2, selecting options at control 17 enabled command 19. Commands 20 and
23 had no observed enabling path. An empty list in the same form does not establish a
cause. All three commands remained outside the grant.

The first catalog session (`first.log`) stopped without a receipt because the new gesture
was missing from the transition map. The first isolated test (`first.xml`) also found a
missing offline action type. Both original failures were retained. After registering the
gesture, the focused tests and local copy runs succeeded. A separate synthetic trial
detected a missing menu entry despite identical initial controls. Earlier `work/w80/third`
and `work/w81/context1` and `context2` reports still replayed. No paid model, live client,
public site, business submission or Web/EXE acceptance was run. Business results remain
inconclusive. The separate strict client gate remains open.

**Failure history.** The wider regression run (`regression.xml`) had 142 passes and one
incomplete nested-dialog interaction. The original browser record had no exception category.
The cause remains unknown. New exercise records retain a bounded interruption category,
phase and depth without exception text. The original case and an intentionally obstructed
opener passed their checks (`dialog.xml`). The obstruction recorded a timeout with zero
coverage credit. No timeout, retry policy or success criterion changed. Offline replay of
the earlier `work/w81/offline-path` and `offline-batch` trials verified both pairs of restored
checks and detected the injected mismatch. The final rerun passed all 144 checks
(`final-regression.xml`). It covered UI exploration, maps, role sessions, asset drafts,
browser tours, form agent rules and client event checks. Ruff and mypy passed
(274 files checked by mypy).

<a id="w4-client-replies"></a>

### 2026-12-23 · W4.P4 / P9 · Client evidence, control context and review templates

Windows, CPython 3.12.11, Chromium, k6 and Codex CLI 0.180.0-alpha.5. Local evidence is under `work/w81/`. [Decision and rollback](adr/0072-guided-ui-and-form-checks.md) · [Replay instructions](../scripts/oss_ui/README.md#recheck-client-replies-and-control-context) · [Review file](local-form.md#根据已发现的表单自动生成步骤).

**Strict client result remains 0/4.** Six isolated Codex CLI attempts used only synthetic tasks and anonymous controls. The first HTTP read probe (`read-http`) had no connection errors and two extra tool events. The direct-model probe (`read-direct`) stopped before any TestOS call with an unclassified error. The bundled and account catalogs differed. The account listed only code-mode clients. No application default or user configuration was changed.

In four subsequent HTTP sessions the harness reconstructed the expected replies from the approved local check. The CLI reply digests matched in order. Each client emitted additional `exec` events with a name but no status or parent reference. The [CLI event schema](https://github.com/openai/codex/blob/main/codex-rs/exec/src/exec_events.rs) distinguishes generic attempts from command and MCP events. Their purpose remains unverified. No exceptions were added to the gate.

| Independent trial | Saved stage | Matching replies | Connection errors | Extra events |
| --- | --- | ---: | ---: | ---: |
| Initial exploration | `initial/0` | 3/3 | 0 | 5 |
| Approved prerequisite after a scripted first stage | `handoff/1` | 3/3 | 0 | 5 |
| Resume after a scripted budget stop | `resume` | 3/3 | 0 | 5 |
| Read after the fixture stopped | `read-receipts` | 1/1 | 0 | 3 |

The first stage stopped at the strict gate. There was no successful two-live-session chain. Resume detected the deliberately rewritten field, retained the failure and verified recovery. Offline trials `offline-path` and `offline-batch` passed. The original `work/w80` trials retain 20 connection errors and lack reply digests. Two older path prompts also differ from the current prompts. The first offline comparison failed on that difference. The final `verified-replay.json` separates both prompt mismatches from the remaining event failures. All eight strict failures reproduced. The [HTTP setting](https://developers.openai.com/codex/config-reference/) was confined to the harness. This comparison does not establish a general network fix.

**Control review.** The scripted local Django Admin and Datasette runs in `context1` and `context2` were compared with `work/w80/third` using `scripts/oss_ui/compare_control_context.py`. Only the opt-in context flag changed in the plans. Both runs reproduced 29/62 and 16/46, respectively. See `compare-dashboard.log` and `compare-catalog.log`. No upstream submissions or paid semantic decisions were made. Of 11 hidden controls, eight shared three blocking containers of sizes 1, 1 and 6. Three disabled buttons were form commands in a form with one empty list. Only one enabling event was observed. The list does not prove causation. The verified total remains **45/108**, leaving 63 gaps.

**Local business review.** With `form-plan --generate`, the optional `--review-template` writes a new local JSON file with known mappings and sample inputs. A reviewer supplies independent HTTP status codes, stored values and page/API mappings. The existing expectations importer rejected incomplete files and accepted the completed transformed-value example without executing it. No inference of business correctness or approval is implied.

**Regression evidence.** `browser.xml` (80), `forms.xml` (91) and `retest.xml` (11) contain 182 distinct passing tests. The first client subset skipped the load fixture until the local k6 flags were supplied. The rerun included the bounded loopback test. The final client subset in `client-replay.xml` repeats 10 tests and is excluded from the total. Ruff passed and mypy checked 272 files. No Web/EXE integration of the new options, independent customer trial, public ERP run or WorkBuddy session was attempted. Phase 4 remains active. See [open tasks](../TASKS.md).

<a id="w4-guided-ui"></a>

### 2026-12-22 至 23 · W4.P4 / P9 · 控件配对、分批续测和连续明细检查

Windows 本机，CPython 3.12.11、Chromium、WebView2。沿用 Phase 4 顺序。[范围、兼容与回退](adr/0072-guided-ui-and-form-checks.md) · [脚本](../scripts/oss_ui/README.md#配对导航与续测复现) · [表单用法](local-form.md#根据已发现的表单自动生成步骤)。以下路径相对于本机仓库，受管副本和原始证据留在本地。

**原清单。** 用相同七个页面、视口、控件结构和静态资源，在新发现计划中明确启用导航配对。脚本选择授权候选，无模型决策、无主题声明。首轮动作缺少状态类型映射，中途停止，保留 `work/w80/first.log` 和 `first/`。修正后 `second/` 与 `third/` 均为 Django Admin 5.2.20 的 29/62 和 Datasette 0.65.1 的 16/46，合计 **45/108（41.7%）**。相对旧 43 项保留原核验，新增两项均实测了导航折叠与重新展开。历史上含单独声明的 46 项另列，不相加。复核见 `work/w80/recheck.py`、`final-comparison.log` 和 `legacy.log`。

- 63 项未核验中，19 项页面未登记、13 项表单动作、11 项隐藏、7 项查询、4 项外部链接、3 项禁用、3 项按钮缺独立预期、2 项链接效果不明、1 项无可选项。禁用项中只观察到 1 项启用，未提交。纯结构覆盖达到本机 40% 检查点。结果不代表业务通过。
- 新会话能提示检查目的、同组字段、可用用途依据和需澄清的地方。缩短合成姓名以适应 6 字符上限的浏览器试填与还原已核对。原清单 14 个表单控件中，本轮脚本不提供用途建议，仅 1 个记录为已识别，13 个仍需澄清。未进行另一轮付费语义模型对照，不据此宣称原模型的 3/14 有改善。

**独立应用。** 在未改动的 Flaskr 副本中两次核对服务端分配的同一记录、修改、删除、复原和种子数据，见 `work/w64/w80-repeat/index.json` 与 `work/w80/flaskr.log`。另用 CPython 自带 PyDoc 的固定渲染页面验证迁移。首轮深度为零且清单含无直接链接的模块，仅 1/3 页，第二轮脚本从错误的报告类型读取提交状态，两次均保留为未完成。换用明确相连的数学模块、主题和关键词页及既有会话报告后，`work/w80/pydoc3/` 两轮均载入 3/3 页，独立浏览器清点与 TestOS 均为 142 个控件。两轮各核验 12 个，未测 108 个带查询链接、12 个目标不明、6 个表单动作、4 个超范围链接。仅允许固定的本机 GET，未开放通用文档服务器。约 4 秒为启动及盘点耗时，不含适配开发，不能视为首次接入总成本。

**连续表单。** 明确选择操作范围后，可为一条新记录安排多次不同值修改，或对两条新记录交错操作。每份计划最多六步。页面、接口与受管 SQLite 明细分开核对。同计划复测离线比对原失败，保留缺失证据和未执行步骤。EXE 与 CLI 共用生成和注册，缺独立预期或映射不签发可运行引用。Web 提供相同操作范围、命令生成和引用保存，仅桌面或本机命令能访问副本。实际 EXE 在合成副本上执行新增、两次修改、删除，四步均通过三处核对，数据恢复并经只读工具回查。未接入任意网站写入。

**客户端仍待复核。** `work/w80/path-offline3/` 及 `offline-final/` 通过离线握手、分批、恢复和注入错误检查。首次离线脚本将有长度约束的控件误作普通文本，保留 `path-offline.log`，后续要求核对必填、短值、合法长度及恢复。真实 Codex 使用四场独立虚构任务，每场仅有匿名控件和合成结果。首轮、由脚本首轮交接的前置条件复放、由脚本首轮交接的预算续测、停服后的只读复查，记录分别为 `path-client/0`、`handoff/1`、`approved-after`、`approved-read` 下的 `client.json`。10 次预期 MCP 调用均完成，预算续测识别了故意改写输入的故障，恢复成功。每场均出现 5 条连接错误和额外的 `tool:exec` 事件，**严格客户端检查 0/4 通过**。首个双会话脚本在首轮失败后即停止，无连续两次真实客户端通过的结论。不能用工具完成记录代替完整事件核验。无需继续消耗额度重试同一环境。

**本机回归。** `work/w80/{nav,controls,forms,fit,ret}.xml` 按测试类与名称去重 224 项通过。仓库 Ruff 与 272 个 Python 源文件类型检查通过。共享界面检查、两端构建、桌面类型检查、深浅主题及本机安装、回退和卸载保留数据通过。见 `work/w80/` 下 `web1.log`、`native1/sequence.json`、`native1/draft-*.png`、`setup.log` 和 `package.txt`，本机构建 1797954344446090600。测试并非全仓集成，未覆盖干净 Windows、真实 ERP、独立用户或 WorkBuddy。独立试用条件及下一项仍见 [任务清单](../TASKS.md#w4-professional)。

<a id="w4-brand-t"></a>

### 2026-12-22 · W4 维护 · 层叠 T 与桌面打包

采用用户选定的[层叠 T](../packages/ui/testos.svg)。官网首页、登录页、Web 与桌面工作台共用一个标志组件，中英文 README 引用同一源文件。装好 Web 依赖后运行 `node scripts/build-icons.cjs` 更新网页标签和 Windows ICO。主程序、安装器与维护工具共用 16 至 256 像素的 10 档图标。保留运行状态和业务操作图标。

Windows 本机验证记录位于 `work/brand-t/`。两端构建、共享检查和深浅主题标题栏图标比对通过，见 `web-final.log`、`clients.log`、`index.png`、`login.png`。首次打包因缺失 `testos_gui.affordance` 失败。补齐六个运行依赖并增加导入检查。构建 1797950309292664500 已核对三份程序的嵌入图标、隔离安装与回退、卸载保留数据、原生启动、模拟团队窗口及本机模拟模型，见 `icons.log`、`setup.log`、`native.log`、`release-personal.log` 与 `release-ui.log`。仅本机验证，未覆盖用户现有安装或发布线上版本。

<a id="w4-gap-review"></a>

### 2026-12-22 · W4.P4 / P9 · 未验证控件的原因复查

Windows 本机，Python 3.12、Chromium。新增 [`ui-explore --coverage … --review-gaps`](../scripts/oss_ui/README.md#离线核对未验证的控件)，按原始控件关联已核对的操作与状态变化。新增原因只用于解释。旧发现记录缺少细分原因时显示 `unknown`，不传入该选项时保持原覆盖报告。旧记录、批准范围与执行条件未变。

- 同一组 7 个登记页面复跑。Django Admin 27/62，Datasette 16/46，原清单与本轮未验证控件逐项相同。11 个隐藏控件中 8 个由上级元素隐藏、2 个自身隐藏、1 个被容器裁切。3 个禁用控件都有原生禁用属性。勾选一个复选框后观察到其中 1 个变为可用，因属于表单操作未触发。
- 5 个按钮在本轮均缺少预期。另核对历史上同结构页面的独立声明，3 个位置有主题切换的操作及复原记录，另 2 个仍缺预期。没有跨批次沿用授权或增加分数。仅结构自动核验 43/108，未核验 65。未提交表单，业务结论仍为 INCONCLUSIVE。
- 本机 `work/w79/` 的 `dashboard/gap-review.json` 和 `catalog/gap-review.json` 由 `recheck.py` 离线重算。`previous.py` 核对历史主题切换，`legacy.log` 记录旧批次复核。`review-tests.xml` 为 23 项选定回归通过，未跑全仓。无付费模型或真实客户端调用。

<a id="w4-agent-paths"></a>

### 2026-12-22 · W4.P4 / P9 · 前置操作、恢复与覆盖核对

**公开仓库** · 简介、官网与 12 个主题已更新。本次 [main](https://github.com/zephastra/testos/actions/runs/51061993143) 和 [dev/next](https://github.com/zephastra/testos/actions/runs/51062623061) 的变更仅含两份 README 和两份 30 秒回放，自动检查均通过。回放采用已有的本机合成订单记录。主分支入门与订单示例相关测试 9 项通过。独立示例中，恰好 100 元触发原始 BLOCK，修复后复测 PASS，仍可查看原失败。尚无流量改善或独立试用结论。

**仅本机开发工作区** · Windows、Python 3.12.11、Playwright 1.65.3、Chrome for Testing 159.0.8154.6。[决策与回退](adr/0071-ui-agent-session.md) · [用法](../scripts/oss_ui/README.md#agent-paths)。本机记录 `work/w78/summary.md`，在原仓库运行 `.venv/Scripts/python.exe -B work/w78/verify.py` 复核。

- 外部 Agent 可从已批准的候选中尝试前置操作，观察哪些控件变为可见或可用。下一层须引用已复原的记录并重新预览批准。最多重放两个前置操作再核验一个目标。重放失败、控件变化或证据缺失时，未到达的目标不计入已核验。动态新增项单列。
- 使用脚本在 7 个已登记页面逐步调用。Django Admin 5.2.20 复查 4 个前置操作，1 个表单动作被启用，仅记录变化。Datasette 0.65.1 复查 3 个。两个副本均未发现可在当前授权内继续的目标。新增核验 0，去重后分别为 27/62 和 16/46，合计 43/108，余 65 项。未提交表单，未确认业务成功。
- 首轮离线核对发现，追加依赖检查后基线也引用了后续批次。另发现相对路径下续测复核失败。已修复引用列表共享和路径读取，保留两套原记录。在新目录重跑后，前后两组报告各自可独立重建，计数不变。
- 本轮控件与权限相关 29 项、会话相关 7 项通过，含本机 MCP 标准输入输出客户端、隔离页面的多层依赖和失败保护。修复后其中 11 项重跑通过。规范检查和类型检查通过。未跑全库回归，未在真实模型、外部客户端、Web、EXE 或客户环境验收本次改动。下一步在原清单核对隐藏、禁用和按钮预期，任何扩权均需另行批准。

<a id="w4-agent-session"></a>

### 2026-12-22 · W4.P4 / P9 · 外部 Agent 逐步使用本机浏览器工具

**仅本机限定范围已验证** · Windows、Python 3.12.11、Playwright 1.65.3、Chrome for Testing 159.0.8154.6。[决策与回退](adr/0071-ui-agent-session.md) · [用法与复现](../scripts/oss_ui/README.md#ui-agent)。本机记录 `work/w77/summary.md`，在原仓库运行 `.venv/Scripts/python.exe -B work/w77/verify.py` 离线核对。

- `ui-agent` 让操作者先检查范围和共享内容，再给客户端一次性授权。客户端读取已观察的候选、选择下一项及可选用途，TestOS 限制样本和预算、执行和复原、核对回执并保留失败。拒绝范围外操作和旧轮次。预算用完后可在复核原记录并重新批准后继续。只读 MCP 可以离线复查一份固定报告。
- 真实 Codex CLI 两组各一次，同一虚构任务和浏览器，预先指定检查顺序。受限 Playwright 对照组和 TestOS 组均观察到数量正确、单价未保留试填值，均复原 2/2。单价故障为人为注入。零中途人工纠正。前者 4 次工具调用、客户端 43.66 秒，后者 3 次、55.97 秒。两组准备方式不同，各有 5 个工具调用前的连接错误事件，均完成但保留 REVIEW。没有证明额外缺陷发现、提速或降本。最终返回的细分观察、只读复查和跨批续测仅在本机离线核对。
- Django Admin 5.2.20 与 Datasette 0.65.1 的 7 个登记页面由脚本逐步选择，未向模型发送页面。第一轮 38/108，5 项未选。支持重新审批续测后在新一轮核验 27/62 和 16/46，合计 43/108（39.8%），14 个表单控件和 29 个导航控件均已复原。与原结构基线持平。65 项未核验，包括登记外页面 19、表单动作 13、隐藏 11、查询链接 7、缺按钮预期 5、外域 4、禁用 3、链接效果待核对 2、缺选项 1。无表单提交或业务通过结论。
- 初次回归 154/155，Windows 默认编码读取 UTF-8 失败。测试改为显式 UTF-8 后复跑。合并新增和重跑结果，按同一用例最近一次结果去重共 193 项通过。规范检查、两种平台配置的类型检查及上一轮证据复查通过。当前入口为 CLI / MCP。Web、EXE、WorkBuddy、真实项目写入和独立业务验收均未验证。

<a id="w4-form-agent"></a>

### 2026-12-22 · W4.P4 / P9 · 表单上下文、逐步决策与单独续测

**本机限定范围已验证** · Windows、Python 3.12.11、Chrome Headless Shell 159.0.8154.6。[决策与回退](adr/0070-form-agent.md) · [用法与复现](../scripts/oss_ui/README.md#field-agent)。本机报告 `work/w76/summary.md`，从仓库根目录运行 `.venv/Scripts/python.exe -B work/w76/verify.py` 离线核对。

- 公开本机表单可单独批准短标签与分组采集，单页可另选遮挡后的截图。模型按批准范围选下一项，建议用途和独立核对方式。TestOS 约束试填值，复查控件和上下文，记录恢复并缩小候选范围。已实现一次重新审批的剩余项续测及离线同预算对比。
- 虚构的两个同型输入框，离线均试填成功但用途未知。真实匿名组主动停止。短标签组与带图组首次各正确选择并复原数量字段，第二轮均未通过回复格式校验。保留失败。细化异常类别、明确返回值范围后，仅复查短标签组剩余的单价，试填并复原成功。不能由此推断旧回复的具体错误、图片增益或模型排名。
- 默认模型共 8 次获准调用，其中 2 次用于 Django Admin 本机副本。10 个候选中实际选择名称和搜索，2 项均试填并恢复。名称用途来自模型，搜索有原生声明。Datasette 仅采集，未发送截图或调用模型。未提交表单或产生业务通过判定。原控件覆盖率不变。
- 界面相关回归 159 项与追加 24 项按用例去重共 180 项通过，无跳过。规范检查和两种平台配置的类型检查通过。原 `work/w75` 证据可复查。另一个真实模型、陌生应用连续写入、独立业务判据、外部客户端及 Web / EXE 界面未验收。

<a id="w4-context-plan"></a>

### 2026-12-22 · W4.P4 / P9 · 字段澄清、动态约束与自动生成步骤

**本机范围已核验，陌生应用自主验收未通过** · Windows、Python 3.12.11、Chrome Headless Shell 159.0.8154.6。[决策与回退](adr/0069-context-plan.md) · [试填](../scripts/oss_ui/README.md#context-field-review) · [生成步骤](local-form.md#context-plan)。本机记录 `work/w75/summary.md`，从仓库根目录用 `.venv/Scripts/python.exe -B work/w75/verify.py` 离线复核。

- 字段可结合标准语义和搜索区域提出用途，提示冲突时追问。支持本机按匿名编号回答，仍需核对样本和独立预期。已验证异步范围改变、持续忙碌、声明漂移、越权拒绝和复原。仅观察稳定性，不重复点击。
- Django Admin、Datasette 的相同 7 个页面上，两轮各试填并复原 14 个字段，未提交。核对历史两轮均只有 2 个用途建议，新两轮各 3 个，新增一个搜索用途，11 个未知。没有独立标签，不能计算准确率。控件复查共 46/108，含已声明的 3 次主题切换。仅结构生成 43/108，仍差 1 个达到 40%。62 个未验证。
- 受管表单可按末步和记录数生成步骤。缺少独立预期或明细映射时仅返回问题。两组本机合成验证中，保存时按规则变换数值的三步通过，页面明细对调且合计正确的故障在首步被拦截，接口和数据库正确，后两步未执行。两次均恢复。另以原有文本流程复查 Flaskr，两轮均通过并恢复，未验证该应用的整数计划生成。
- 默认模型两次仅用匿名虚构结构。明确语义组 3 项匹配，歧义组不可用，原记录无法定位原因。随后补充失败类别与离线建议，8 项错误处理回归通过。离线预设响应不能补作真实模型结果。
- `ui.xml`、`business.xml`、`fields.xml`、`recheck.xml` 与 `context.xml` 按用例去重共 221 项通过，无跳过。规范检查与两种平台配置的类型检查通过，未在 Linux 上运行浏览器。保留首次样例冲突、错误基线和离线检查失败。未调用客户系统，未做独立客户端或 Web / EXE 界面验收。下一项需项目方提供获准的可恢复副本、角色、独立预期和复核人。

<a id="w4-record-readback"></a>

### 2026-12-22 · W4.P4 / P9 · 多步业务操作与逐条回读

**限定范围通过** · Windows、Python 3.12.11、Chrome for Testing 159.0.8154.6。[决策与回退](adr/0068-record-readback.md) · [使用与复现](local-form.md#record-readback) · [示例规则](../testing/form_example/record-expectations.json)。本机证据在 `work/w74/summary.md`。本轮使用合成表单和人工编写的规则，无独立验收人。

- `form-plan --expectations` 将独立预期、修订号和记录编号与每步操作一起固定。结果页、API 和受管 SQLite 副本分别核对完整键值对和目标行，保留原有数量、合计及恢复检查。既有 `form:` 引用可预览，审批后执行并回读每一步各来源的核对结果。未新增写入权限。
- 同一故障下，页面把两条明细配反，合计依然为 12。原 v3 计划 PASS，新增 v4 检查首步 BLOCK。修复后以相同范围重审，三步 PASS，原始失败仍可复核。接口错配、错误持久化值均 BLOCK。起始重复键零提交，接口明细缺失在第一次提交后停止，两个场景均 INCONCLUSIVE。两条新记录按转换后的值交错执行六步，合计 5 → 19 → 33 → 27 → 21 → 13 → 5。最终 8 份报告中 7 次运行有写入且均 RESTORED，1 次 UNCHANGED。发布均 UNDECIDED。
- `baseline.xml` 原有 87 项与 `final.xml` 专项 9 项均通过，无跳过。`types2.txt` 规范、Windows 和 Linux 类型检查通过。旧证据中 v2 五份、v3 四份完整记录可读，损坏原件及其复测拒绝。保留初次返回类型错误 `types.txt`、浏览器重复启动失败 `review.xml` 和修复后 `visibility.xml`。早期 `records.xml` 的接口缺失样例还缺少一次页面读数，原因未确定。加强断言后复测仅接口缺证，页面与数据库正确。
- 限 1–6 步、至多 256 行完整整数明细及本机受管副本，未自动将用途不明的字段转为写入。未运行外部应用写入、真实模型、独立客户端或 Web / EXE 界面验收。下一项是在授权可恢复副本上由独立预期核对业务结果，保留 12 项字段待澄清和桌面覆盖缺口。

<a id="w4-field-review"></a>

### 2026-12-22 · W4.P4 / P9 · 陌生表单字段用途、试填与追问

**本机命令行，限定范围核验** · Windows、Python 3.12、Playwright Chromium。[决策与回退](adr/0067-field-review.md) · [使用与复现](../scripts/oss_ui/README.md#field-review)。`ui-explore --goal forms --fields` 按原生类型和有限的自动填充声明给出用途建议、试填方式、需要独立核对的问题。可单独批准向模型提交匿名约束和操作者提供的公开短别名。相同外观的字段可能需要不同样本。冲突时保留未知。批准模型请求不批准浏览器操作，批准控件检查不批准保存。

- `work/w73/paid/checks.json` 记录获准的 4 次虚构表单调用。两项相同数字约束配不同短别名，分别建议数量和金额。含糊别名保持未知。邮箱框配数量别名时模型给出数量，由本机规则拦截。无别名时仅保留有声明的用途。四组最终输出符合预设，未在真实业务页面调用模型。复用已存建议试填虚构页面，6 个控件全部恢复。没有提交，业务结论保留 `INCONCLUSIVE`。
- `work/w73/oss1`、`oss2` 两次重新部署本机隔离样例。Django Admin 5.2.20 的 3 页和 Datasette 0.65.1 的 4 页共登记 108 个控件位置。本轮仅试填其中 10 + 4 个可复原字段，两轮各 14/14 完成控件检查及复原。未附加人工别名，原生声明只给出 2 个搜索用途，余下 12 项待澄清。保留两份地图的 `REVIEW`。没有新增已确认业务缺陷，也不增加上轮 46/108 的累计覆盖。`verify.py` 复核两轮顺序、摘要、动作、工具回执、恢复、旧地图、旧报告与模型结果，摘要见 `verified.json`。
- `work/w73/fields1.xml` 首轮 22 通过、1 失败。字段自动填充声明变化时虽未操作，却过早返回且未保留原因。已修复，`fields3.xml` 23 项通过。最终合并回归 `combined.xml` 143 项通过，涵盖上述专项。`business.xml` 独立回读、合成数据、受控提交、跨记录与恢复 87 项通过。两组合计 230 项，无失败或跳过。 `types3.txt` 记录规范检查和 266 个源文件的 Windows / Linux 类型配置通过。未测试完整仓库、桌面或 Web 集成。
- 自动发现与独立业务预期、跨页写入的关联仍待核对。独立项目试用等待项目方授权的可恢复副本、角色、预期及复核人。

<a id="w4-ui-paths"></a>

### 2026-12-22 · W4.P4 / P9 · 控件依赖、视口和受约束数据

**限本机命令行** · Windows、Python 3.12、Playwright Chromium。[决策与回退](adr/0066-ui-paths.md) · [使用与复现](../scripts/oss_ui/README.md#paths)。支持从已批准的匿名发现提取前置操作和可见、启用、插入、选项变化，按证据逐层预览、核准、回放及逆序复原。最多两层前置加一个目标。加入桌面与窄屏观察对照、小数步长和固定字符组的浏览器边界样本。未提交业务表单，没有新增 Web、EXE、Agent 入口或付费模型调用。

- `work/w72/final_verified.json` 和 `final_verify.py` 复核 `path1`、`path2`、`finalDesktop` 的登记清单、计划摘要、操作顺序、观察和回执。Django Admin 5.2.20 每轮核验 4 个前置控件，选中多选框后有一个原先禁用的按钮启用，属于表单操作，仅观察。Datasette 0.65.1 每轮核验 3 个前置控件。两者均未发现额外可自动回放的子目标。7 个控制位置均已在上一轮覆盖，不增加桌面分子。
- `narrow1`、`finalMobile` 的 390 × 844 视图对比 1366 × 768 桌面，7 个登记页面结构可配对。Django 有 14 个控件位置在窄屏隐藏，窄屏核验 21/62。Datasette 窄屏多出可操作的排序与降序选择，核验 18/46。两轮窄屏各 39/108，单独统计。桌面仍沿用 W71 的 43 项结构生成、3 项人工声明。宽度导致的差异不直接定为缺陷。
- `chains2.xml` 早期 8 通过、1 失败。闭合 details 内的子控件也可能有布局尺寸，已按展开状态和摘要区修正。`native.xml` 复测通过。`all.xml` 浏览器专项 118 项通过，含层级表单、动态插入不占原序号、选项卡、级联选择、漂移与网络拦截、历史地图、角色和百页合成巡检。进一步补强案例证据后 `critical.xml` 7 项重点复测通过，含同名选项值变化及缺失中间证据，部分重叠。`types4.txt` 规范检查与 264 个文件的 Windows / Linux 类型配置通过。未重跑全仓或原生桌面。
- 自动回放到深层字段仅在隔离样例得到正向证据。两套开源应用的实际观察不能证明任意陌生页面、模型语义、数据持久化或完整业务验收。未新增确认的真实业务缺陷。独立试用仍等授权可恢复副本、角色、业务预期和复核人。

<a id="w4-ui-coverage"></a>

### 2026-12-22 · W4.P4 / P9 · 可复原控件与覆盖缺口

**限定本机验证** · Windows、Python 3.12、Playwright Chromium。[决策与回退](adr/0065-ui-coverage.md) · [使用与复现](../scripts/oss_ui/README.md#coverage)。新手势和覆盖合并由命令行提供。用隔离的公开应用验证通用机制，预先准备了页面、静态依赖和本机环境。没有调用付费模型、客户系统或真实登录会话。没有新增 Web、EXE 或 Agent 入口。

| 计数范围 | Django Admin 5.2.20 | Datasette 0.65.1 | 合计 |
| --- | ---: | ---: | ---: |
| 登记的 3 + 4 个页面 | 62 | 46 | 108 |
| 旧版混合批次，各应用上限 12 | 9 | 4 | 13 / 108 |
| 新版混合批次，各应用上限 12 | 12 | 12 | 24 / 108 |
| 新版导航与表单分别批准，每批上限 32 | 30 | 16 | 46 / 108 |

- `work/w71/verified.json` 从原始计划、选择记录、浏览器证据、恢复状态和审计回执重算。`work/w70/repeat2` 两份旧记录均可复核。`matched` 使用与旧版相同的发现计划、操作上限和无模型排序，两套应用均因预算停止。每轮计数按页面及控件位置去重，不将多轮结果相加。
- 扩展检查 `first`、`second`、`third` 三轮发现页面的结构摘要、控件数和受控静态资源均与基线相同，三轮检查顺序及结果一致。每页每批上限仍为 10。每轮 25 项登记链接、4 项锚点、14 项表单交互和 3 项公开主题切换均核对复原。含适配器预置的 3 项为 42.6%，达到本机含人工声明的 40% 目标。仅结构生成的部分为 43/108（39.8%），未到 40%。主题预期和路由留在适配器。不能将提升全部归于算法，也不能推断任意应用的业务通过率。
- `first` 将两个未授权按钮误归入其他测试类型，已修正。后两轮的原因和位置一致。62 项未核验中，19 项未登记目标、13 项表单操作、11 项隐藏、7 项查询链接、4 项外链、3 项禁用、2 项按钮效果未知、2 项特殊链接、1 项无可用选项。页面原有提示保留。没有确认新的真实业务缺陷。模拟菜单只改展开标记、实际面板未显示时能检出失败。
- `work/w71/all1.xml` 首轮 105 项通过，1 项在汇总缺少操作类型的记录时报错。改从已核对的动作计划取类型后，`count2.xml` 10 项通过。新增弹出窗口拦截后 `focused.xml` 24 项通过，含旧失败、错页、目标漂移、跳转拦截、缺证、重复计数和 7 类可复原操作。两套有重叠，不相加。`types4.txt` 代码规范和 Windows / Linux 两种类型配置通过。未重跑全仓测试。独立验收、跨系统的连续写入和恢复仍须另行验证。

<a id="w4-ui-explore"></a>

### 2026-12-22 · W4.P4 / P9 · 逐轮浏览器决策

**限定本机验证** · Windows、Python 3.12、Playwright Chromium。[决策与回退](adr/0064-ui-explore.md) · [用法和复现](../scripts/oss_ui/README.md#explore)。`testos ui-explore` 基于已核准的发现记录，按控件类型、必填项、表单分组和页面关系提供动作。每轮重新开页核对，复原后再发现。新增悬停、文本区滚动、内存文件选择与清空。执行结果、只读审计、原始浏览器证据可离线复核。没有新增 Web / EXE 入口。

- `work/w70/verified.json` 核对 `repeat1` 和 `repeat2` 两轮本机适配器，发现计划摘要、顺序、结果和告警一致。Django Admin 5.2.20 加载登记的 3/3 页，已核验 9/62 个控件，Datasette 0.65.1 加载 4/4 页，已核验 4/46 个控件。每轮均为 13 项前端交互复原成功，95 项未核验。两轮不重复计算覆盖。保留两个页面的控制台错误、可能截断的文字与一个控件中心遮挡提示。未确认真实业务缺陷。
- `work/w69/new4` 的两份发现均被资源范围阻断。新适配器核对脚本、样式及一枚图标，未改上游应用。`work/w70/initial` 记录额外图标缺口。`adaptive1` 的编辑器代理输入未复原，核查发现零高裁剪容器，驱动增加通用排除。`adaptive2` 的下拉框已还原但重新加载快照不同，查到上游页脚显示查询耗时。仅在该适配器的三个已知页明确声明既有 duration 规则并重审。`adaptive3` 的 Django 运行在第 7 项前遇到 5 次传输错误，保留为未完成，原因未确认。每轮人工配置路由、资源及预期，没有人工接入时间统计。开源应用使用离线调度。
- `dry1` 和 `model` 为同一虚构页面的对照。用户批准的 6 次调用全部用完。模型只收到固定虚构目标、匿名动作、类型与状态。表单三次、悬停与滚动两次、选择附件一次，逐次复核均成功。只有三次存在多个候选，离线同样完成六项，不能推断模型优于本地排序。未传真实站点、凭据、截图、项目或输入值。模型试验早于裁剪判断修正，后续只对记录离线核验，未重新调用。
- `work/w70/full1.xml` 在新增测试收集前默认回归 780 通过、127 跳过、1 警告。`legacy1.xml` 地图、会话与资源 14 项通过。`final_browser.xml` 共 83 项通过，包含本轮 14 项、百页合成地图、手势、漂移、网络拦截、时间波动与相对路径核验。 `types3.txt` 样式及 Windows / Linux 类型检查通过。套件有重叠，不能直接相加。
- 仅限获准的本机隔离页面，未测试公网 ERP、生产写入、真实编码客户端或未登记页面。项目方提供可恢复副本、授权角色、独立业务预期和复核人后，继续 W4.P9 独立试用。

<a id="w4-browser-case"></a>

### 2026-12-22 · W4.P4 / P9 · 隔离浏览器的文本记录

**结论** · Windows、Python 3.12、Playwright Chromium 的限定验证。CLI 已接入，MCP 只读回查。独立 P9 未验收。[决策](adr/0063-browser-case.md) · [操作](local-form.md#browser-case) · [开源复现](../scripts/oss_ui/README.md#browser-case)。本机证据保留在 `work/w69` 和 `work/w64`。

- `browser-survey` 审批后通过两次已审计的只读检查核对新增、编辑和可选删除表单。可经过最多三个已登记中间页。`browser-run` 独立审批，回读列表和数据库的指定字段、核对非目标记录、逐步停止、强制恢复。`browser-result` 核验轨迹和导出步骤。`browser-history` 查看本地索引。`browser-repair` 仅针对布局位置漂移生成重查结果，修改字段、数据或断言须重新评审。发布判断始终 UNDECIDED。
- `work/w64/text4/index.json` 和 `work/w69/fl4.txt` 对应原样 Flaskr。人工配置本地适配器、测试会话、允许路由与字段预期，测试脚本在独占副本内按预设范围批准。准备与探测 4.59 秒，两次执行 6.03 和 6.25 秒，均使用服务端分配的 48，完成新增、重新查询、修改和获准删除，核对恢复。原数值方案的未执行状态、旧脚本对照分别保留。未验证真实登录。合成笔记应用使用另一套路由、字段和键，覆盖有无删除、菜单路径和错误场景。`manual.json` 是从新目录运行手册命令的索引。
- `work/w64/phase5a` 与 `phase4c` 复核同一批计划。sqlite-web 登记页 6/6、控件 12/162，Trac 10/10、0/443，Excalidraw 1/1、0/29。后两者仍有资源缺口。新增 Django Admin 5.2.20 和 Datasette 0.65.1 只读试验在 `work/w69/new3`、`new4`。人工配置依赖、隔离环境与参考路由。首轮启动和参考清单收集分别为 1.12 + 3.64 秒、1.30 + 4.45 秒，不含人工时间和依赖准备。单入口仅加载各自首页，指定清单后分别加载 3/3、4/4，已验证控件 0/55、0/46。遇到范围外路径，两者均 INCOMPLETE。人工准备动作未独立计时计数。未把加载页面计为完整测试，未把缺口环境下的观察计为真实缺陷。
- `new1.txt` 的连接队列故障与 `new2.txt` 缺少依赖均在隔离启动器中解决。`int1.xml` 的 MCP 夹具缺少 Git 根目录，`full1.txt` 的测试模块重名，`int5.xml` 中命令行导出名称遮蔽，均已修正。`int5.xml` 的 27 项旧表单测试通过。`int6.xml` 35 项当前专项通过，含错误写行、界面与存储不一致、未保存、处理布局漂移、脚本与工具审计改动、实际运行生成的 Playwright 提交函数，以及未获准路径不跟随。`full3.xml` 默认回归 780 通过，127 跳过，1 警告。不同套件存在重叠。`types4.txt` 样式及双平台类型检查通过。
- 仅使用本地离线决策和模型替身，未调用付费模型或真实编码客户端。模型只选择匿名检查次序或停止，不能授权写入、修改判据。Web / EXE 没有新增入口。下一项仍是 W4.P4 / P9。待验证真实模型与独立环境，需项目方提供授权可恢复副本、角色、业务预期与复核人。公网系统未测试。

<a id="w4-form-compiler"></a>

### 2026-12-22 · W4.P4 / P9 · 可核对的计划生成

**结论** · Windows 本机限定验证，独立项目验收仍待安排。[决策与回退](adr/0062-observed-form-plans.md) · [操作与限制](local-form.md#form-compiler) · [开源应用复现](../scripts/oss_ui/README.md#flaskr)。开发者完成适配和预期编写，没有独立复核人。Python 3.12、Playwright Chromium、WebView2、k6 2.4.0。原始记录在本机 `work/w68/`。

- 以前的单条记录及固定合计约束保留在 v2。新增 `form-discover` 预览与核对只读来源，`form-plan` 或桌面端编译 1–6 个动作，无需手写 JSON。v3 可交错操作多条新记录，独立规则支持总量或记录数。更名后的页面与字段、负数下拉和长度受限邮箱测试也通过。变更控件阻止提交，移除实测摘要不通过，意外改变数据库的 GET 已恢复。没有向实际业务系统提交数据。
- `model/1.json` 至 `6.json` 为本轮六次合成请求。第 1、2、5、6 项草案匹配，第 4 项正确追问。第 3 项只收到 `provider_response`，没有可用的判断或更细根因。后续增加 HTTP、截断与不完整响应分类，未再次付费调用。离线回归单独验证了追问、拒绝错误指标、手动采用建议和原计划回读，见 `desk3.txt`。输出仅为草案，不能用作执行许可。
- `native1.txt`、`desk1.txt` 暴露便携包漏装共享模块，已修复并增加导入检查。`package2.txt` 对应新包，`native2/sequence.json`、同目录双主题截图、审批及报告记录真实 EXE 执行两个新增、一次修改和一次删除，读数 5 → 7 → 16 → 17 → 14，副本已恢复，MCP 回读 PASS、发布 UNDECIDED。旧 `work/w67/native3` 的 v2 记录仍可核对。`web1.txt`、`webbuild1.txt` 覆盖 Web 命令草案、保存引用、两种主题及禁止本机执行。未调用外部编码客户端。
- `oss1.txt` 暴露参考浏览器回调签名错误。修正后 `oss2.txt`、`oss3.txt` 和 `work/w64/phase4b、phase4c` 显示三套应用的七份计划逐项指纹一致。sqlite-web 登记页 6/6，验证 12/162 个控件。Trac 登记页 10/10，存在被阻止路径。Excalidraw 入口 1/1，存在被阻止的来源与路径。后两者均 INCOMPLETE，未扩大操作范围。无独立缺陷真值清单，无法推断漏报率和误报率。
- 首次引入未修改的 Flaskr 上游源码，手工准备角色会话、独立页面清单和脚本对照。两次新副本分别耗时 13.88、13.38 秒，不含人工接入、下载和依赖准备。`work/w64/flaskr1/index.json`、`flaskr2/index.json` 登记页 3/3，控件 2/15 已验证。纯文本表单缺少独立数字输出，自动提交未执行。另行编写的浏览器对照在两轮分别完成新增、编辑、查询与删除，核对列表和数据库后恢复。不得将对照记入自动写入覆盖。
- `full1.xml` 默认回归 757 通过、115 跳过。`related1.xml` 相关集 123 通过、3 项 k6 跳过。指定本机 k6 后 `pro1.xml` 对应文件 4 项全过，含这 3 项。套件有重叠，不能相加。两端构建、共享 UI 检查、Ruff、Windows 与 Linux 类型检查通过。
- 下一项仍是 W4.P4 / P9。需为文本型业务定义独立可核对的结果与恢复条件，不能以页面提示代替。正式项目需由项目方提供可恢复环境、角色、独立预期与复核人，未在公网或生产环境开展试验。干净 Windows、外部客户端和独立试用继续待验。

<a id="w4-form-sequence"></a>

### 2026-12-21 · W4.P4 / P7 / P8 / P9 · 受管连续操作与双端交接

**状态** · 本机限定范围通过，模型建议部分验证，独立项目验收待安排。[决策与回退](adr/0061-form-sequence.md) · [操作手册](local-form.md#form-sequence) · [示例计划](../testing/form_example/sequence.json)。Windows、Python 3.12.11、Chromium 159、WebView2 和 k6 2.4.0。下列原始记录保存在本机 `work/w67/`，不随源代码公开。

- 浏览器和 Windows 共用 `ui.toggle/1` 的改变与复原判定。新原生路径仅对本进程指定窗口的直接二态复选框做对照，含禁用、错误类型和没有响应的反例。没有验证任意第三方桌面软件。
- CLI 可登记同一受管 SQLite 副本上的 2–6 步计划。创建、修改同一条新记录，可选末步删除。每步前后真实打开表单与汇总页，分别检查接口和按键数据库内容。五个合成故障中，旧汇总值、合计不变的错行修改、漏删均 BLOCK，回读缺失和提交中断均 INCONCLUSIVE。前四种停止后续操作，原始失败保留。仅修正旧汇总值故障后关联复测，记录合计 5 → 12 → 9 → 5，各次副本均已恢复或核实未变。见 `sequence1.xml`、`final1.xml`，可用 `TESTOS_RUN_GUI_INTEGRATION=1` 运行 `pytest tests/integration/test_form_sequence.py tests/unit/test_form_sequence_rules.py drivers/gui/tests/test_native_toggle.py`。
- Web 在联合验证节点保存引用，不能访问本机副本。桌面端重新审核并执行，MCP 仅回读和核对既有结果。共用控件检查、两端构建、两种主题检查及桌面启动单测 4 项通过。初次联调修正了异步测试嵌套和样例工程必须含套件的错误假设。见 `web2.txt`、`desk2.txt`、`rust.txt`。真实 Windows 便携包在独立配置下通过授权、执行、复核、恢复和 MCP 回读，见 `native3/sequence.json` 及两张截图。命令为 `python apps/desktop/check_alpha.py <包目录> <新目录> sequence`。未测试干净 Windows，也未发起新的外部 Agent 会话。
- 真实默认模型仅接收四个合成需求及匿名控件和整数范围。2/4 符合预期，其中一个提出 3 → 7 和合计，一个对缺少指标提出澄清。另两个分别为最大值新增并计数、意图不明的表单操作，均记录 ValueError，未保存原始模型内容，无法确定具体原因。见 `model/1.json` 至 `4.json`。没有重试或执行建议。当前需人工审核并编写计划，不能据此认定陌生业务可自主验收。
- 回读既有 42 份表单和 87 份 UI 记录。全仓 `regression2.xml` 800 通过、43 跳过，后续定向回归 `final1.xml` 90 通过。真实 k6 首轮 `extra1.xml` 39 通过、1 失败。一次响应与关联断言恰好跨过第 7 秒，计数不一致。新短时单请求阶梯、压力和突发计划显式固定 `receipt_clock=response-v1`。按虚拟用户和迭代编号关联四项观测，以响应完成时间计入同一窗口。缺失、重复、相互矛盾的观测拒绝计算。旧脚本、稳定和长时计划沿用原时间策略。保留原失败，不修改指标阈值。边界回归见 `clock1.xml`，配置本机 k6、独立回环服务和新版便携包后的 `extra2.xml` 共 73 通过，含原压力反例。按测试名在上述全仓和后续回归间去重，825 项通过，18 项数据库和 2 项控制台集成本机未运行。Ruff 和 mypy（249 个文件）通过。
- W4.P9 仍待独立人员、获准可恢复副本、角色、写入许可与独立预期。没有对客户 ERP 发起请求。模型无效输出需新授权才能复查。以上结果不构成生产放行，也不改变 P10 的外部条件。

<a id="w4-control-effects"></a>

## 2026-12-21 · W4.P4 / P9 控件行为与跨页业务核对

[决策与兼容](adr/0060-control-effects.md) · [复现](../scripts/oss_ui/README.md#控件效果与跨页回读) · [下拉框](universal-ui.md#选择后自动复位的下拉框) · [跨页表单](local-form.md#从入口进入表单再独立查看汇总页)。Windows、Python 3.12.11、Playwright 1.65.3、Chromium 159.0.8154.6。汇总在 `work/w66/index.html`。已核对 23 个证据链接，汇总与 4 份下拉框报告在 375、768、1024、1440 像素宽度未发现横向溢出。

- `trac3/index.json` 保留 5 次本地登录检查。发现页共 62 个控件，专门操作 1 个。普通选项保持要求仍失败，选择后复位并增加 3 个控件。指定错误字段的对照也失败。按独立预期核对抄送字段及重新加载，2 次同计划通过。意外请求 0。新判据单独审批，旧失败没有被替换。另以 `w65` 的旧失败和本轮失败生成草稿，核对范围、摘要与拒绝覆盖。该误报在旧基线中已记录，不计为新应用缺陷。
- 以下仅统计最终的 19 次合成跨页表单试验。初始读数、表单提交、独立汇总、接口、按键核对和恢复在限定计划内复查。原生旧读数样本收到 201，预期合计 12，表单、接口、数据库均为 12，汇总页仍为 5。错位样本仅按键核对不符。未自动推断验收规则。

| 归档 | 试验数 | BLOCK | INCONCLUSIVE | 关联复测通过 |
| --- | ---: | ---: | ---: | ---: |
| `forms2/index.json` 原生 | 7 | 2 | 4 | 1 |
| `clients2/index.json` React 19.3.1 | 6 | 3 | 0 | 3 |
| 同上 Vue 2.7.16 | 6 | 3 | 0 | 3 |

- 两种框架均拒绝错误值及重复请求，核出表单页旧读数。原生组汇总读数缺失保持证据不足。入口含糊、链接不符及查询改动数据时均未提交。共 13 次副本恢复、6 次未变化，全部核对种子与副本。7 次关联修正后复测保留原始证据。修正由隔离脚本切换，未使用真实开发 Agent。
- 原始记录 `trac1` 的错误目标对照未满足前置条件，记 UNTESTED。后续在没有该字段的前提下复测。`clients1` 因浏览器环境未就绪停在预览，未执行提交。`forms1` 和 `trac2` 是调整样例及选项匹配前的中间记录，均不计入最终组。
- `targeted.xml` 6 项、`regression1.xml` 110 项、补充草稿核对 `map2.xml` 3 项，范围有重叠，均无失败、跳过。旧表单 23 份、旧地图 87 份回读通过。Ruff 通过，mypy 244 个文件通过。pytest-asyncio 有默认事件循环作用域的弃用提示。
- 本机停止条件已满足。仅 CLI 支持新计划，入口与汇总页为静态页面，表单可用已审核脚本。一次提交，独立重新进入查看，未覆盖提交后的任意跳转、多次写入事务、任意网站自主理解或真实客户验收。正式 P9 需项目方交付可恢复测试副本、角色、授权与独立业务预期后恢复。无客户站点、外部模型、真实客户端试用或发布结论。

<a id="w4-role-session"></a>

## 2026-12-21 · W4.P4 / P9 本机测试角色、路径与控件核对

[复现步骤](../scripts/oss_ui/README.md#隔离登录与角色复测) · [会话和回退](adr/0059-isolated-role-session.md) · [操作方式](universal-ui.md#在本机隔离应用中使用测试角色)。Windows、Python 3.12.11、Chromium 159.0.8154.6，桌面浅色。报告 `work/w65/index.html`，比较 `work/w65/role-comparison.json`，分轮归档在 `pilot2` 与 `repeat`。以下是每组最后一个正常计划的单轮计数。

| 隔离应用 | 适配器角色 | 加载 / 范围 | 发现控件 | 实际操作 | 通过 / 失败 / 未验证 |
| --- | --- | ---: | ---: | ---: | ---: |
| sqlite-web 0.8.2 | reader | 3 / 3 | 54 | 4 | 4 / 0 / 0 |
| sqlite-web 0.8.2 | analyst | 6 / 6 | 168 | 12 | 12 / 0 / 0 |
| Trac 1.6 | reader | 3 / 3 | 156 | 15 | 15 / 0 / 0 |
| Trac 1.6 | analyst | 6 / 6 | 269 | 27 | 26 / 1 / 2 |

- 两个应用各从一个入口逐步发现链接。在适配器约束的角色范围内共加载 18 个角色页面组合，按应用和路径去重后 12 页。适配器分别使用上游登录表单与 Web 服务器身份登录。角色范围由适配器设定，不能推出上游权限策略已验证。CLI 限本机审核副本，未接入 Web 或 EXE 的登录流程。
- 每轮含两组故意中断的对照。两款应用均在第二页拒绝访问，保留第一页，停止操作并记录 INCOMPLETE。适配器记录的意外请求为 0。两轮合计 36 份归档，18 对计划指纹和覆盖计数一致，包括失败与中断。此前 51 份匿名归档可回读。
- 正常组 60 项计划动作中执行 58 项，57 项通过。Trac 的筛选器选择后复位，同时控件数增加 3。保留原 UI-016 失败和 2 项未验证，结合[上轮对照](#w4-oss-ui)复核命令式下拉框语义。没有新增确认的产品缺陷。没有以重复出现代替通过。
- 初次 `pilot` 因适配器使用的会话 Cookie 名称不符而停止，已改为读取应用配置，保留原记录。`session1.xml` 的长链接样本产生真实布局溢出，测试原先期待无异常。保留 UI-006 和 UI-008，修正样本预期后 `session2.xml` 6 项通过。`full1.xml` 54 项通过，后续补充检查后 `final.xml` 32 项通过，两组有重叠。验证过原生单选组、日期与时间的约束和恢复、身份变化、缺证与审批不匹配。新报告已检查 375、768、1024、1440 像素宽度。
- 仅完成本机限定范围核对。真实项目登录、跨页自主写入、外部模型和独立用户验收保持 NOT_RUN。下一项在隔离环境用独立预期核对跨页操作与控件效果。正式验收仍待项目方提供授权、可恢复环境、测试角色及业务预期。未批准发布。

<a id="w4-oss-ui"></a>

## 2026-12-21 · W4.P4 / P9 陌生开源应用的隔离基线

[复现、上游来源与限制](../scripts/oss_ui/README.md) · [范围和回退](adr/0058-observed-resources.md) · [任务](../TASKS.md#w4-professional)。Windows、Python 3.12.11、Chromium 159.0.8154.6，桌面浅色。`work/w64/index.html` 和 `comparison.json` 是本地证据入口。仅覆盖已列举的 17 个路由，独立于发现程序逐个核对了 HTTP 和浏览器参考渲染，未由独立人员验收。

| 应用 | 初次基线耗时 | 最终审核批数 | 已加载 / 登记 | 发现控件 | 操作 | 通过 / 失败 / 未核实或未执行的计划动作 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sqlite-web 0.8.2 | 31.14 秒 | 4 | 6 / 6 | 162 | 12 | 12 / 0 / 0 |
| Trac 1.6 | 36.59 秒 | 9 | 10 / 10 | 443 | 32 | 28 / 1 / 6 |
| Excalidraw，镜像摘要见 `extract.py` | 9.94 秒 | 3 | 1 / 1 | 29 | 0 | 未生成交互计划 |

- 首次基线含启动、参照渲染及基线运行。另计 Python 依赖安装约 16 秒，白板静态包准备约 37 秒。首次接入需操作者为三个应用各准备启动适配、参考路由和资源范围。Trac 另调整两项资源配置。未逐次计量搭建、排障的人工操作，不推算无人接入成本。最终范围按已审核清单脚本筛选，运行中没有人工补页。没有用外部模型、真实客户端、客户数据或公网 ERP。
- `before` 和 `after` 保留等范围记录。入口无资源时三者均 INCOMPLETE。补充已知资源后 sqlite-web 的两条告警消失。Trac 默认标志与本机 GIF 缺口导致 20 条待复核告警，在独立配置组重新发现后消失。Excalidraw 观察到 2 个画布元素，但资源仍受限，3 条告警不能判为产品缺陷，未确认画布内部行为。
- `guided` 中图片、范围外链接抢占提案预算，sqlite-web 与 Trac 分别靠清单补入 2、1 个地址。`focused` 在截断前按已观察路径筛选，全部登记页面从入口逐轮发现。`final` 首次按序号比对因探索轮数变化而停止，改为只按同一计划摘要和环境比较，未覆盖原记录。51 份归档可回读，25 对同摘要覆盖计数一致。全缺口的视图不计为无变化。
- Trac 的 35 个动作中有 3 个未执行，3 个操作后证据不足，1 个 UI-016 失败。`control2/index.json` 显示 3 个页面无操作重开也各变化一行正文，保留复查缺口。查询筛选框按设计复位并增加 3 个控件，原失败作为业务缺陷候选属误报。首次对照因按位置重取控件而失败，复核时保留原元素引用。真实应用缺陷确认 0，误报确认 1。没有完整缺陷真值集，漏报数未知。
- `crud` 选择器不唯一，未写入。`crud2` 首次写入后离线跳转受阻，恢复核验通过。`crud3/index.json` 由独立适配器执行两次完整增查改查删查及一次新增后提前停止。7 次写入的页面、数据库均符合固定预期，三轮受管 SQLite 副本均恢复核对成功，没有调用真实写接口。这组不计入自主发现或产品自动提交。
- `related.xml` 31 项，`final.xml` 加入草案和负例后 34 项通过，最后细化诊断提示后 `report.xml` 相关子集 23 项通过，不能相加。Ruff、mypy 通过。离线汇总页 18 个链接存在，汇总与三份诊断在 375 / 768 / 1024 / 1440 宽度未测到横向溢出，原报告未重写。

本机首轮证据已留存。登录、跨角色会话、跨页自主写入和真实用户试用仍为 NOT_RUN。下一项仍在 W4.P4 / P9，先用隔离应用核对角色访问范围及会话失效时停止，独立测试待项目方提供可恢复副本、角色、授权范围及独立判据。尚未批准发布。

<a id="w4-form-client"></a>

## 2026-12-21 · W4.P4 / P9 离线动态表单验证

[接入与复现](local-form.md) · [设计与兼容](adr/0057-local-form-client.md) · [复现实验](../scripts/check-form-clients.py) · [任务](../TASKS.md#w4-professional)

用户确认独立环境尚未就绪，继续本机验证。Windows、Chromium 159.0.8154.6、React / React DOM 19.3.1、Vue 2.7.16、esbuild 0.25.12。使用合成客户端，真实框架和浏览器，复用本地适配器、SQLite 恢复协议及原有报告读回。CLI `form-check --client-script` 显式选择离线单文件脚本。旧命令默认禁用脚本，Web、EXE 和 MCP 没有新增写权限。

- `work/w63/verified.html` 与 `work/w63/pilot2/index.json` 为最终 12 次运行。React 受控输入与 Fetch、Vue 下拉选择与 XHR 各执行 3 组原始故障和 3 次同计划修正版复测。输入 7 却发出 8、单击发出两个请求合计 4 次在调用写接口前阻止，故障 BLOCK，业务 NOT_RUN，工作副本不变。2 次写入后数据库和接口合计均为 12，重新打开的页面仍显示 5，仅界面核对失败。
- 6 次复测均通过，分别关联先前 BLOCK，核对批准范围与适配器相同、脚本摘要不同、每次只派发一次、三处均为 12。合计 8 次恢复并复核，4 次副本未变。发布决策均为 UNDECIDED。`pilot1/index.json` 是此前的 8 次部分复测，不叠加统计。保留 `work/w62/pilot2/index.json` 旧版 11 份归档，均已回读重算。
- `work/w63/initial.xml` 首次出现 1 次回读失败，原因是新范围仍保存旧格式标识。已改为按审批范围保存，`repair1.xml` 定向通过。`all1.xml` 最终相关回归 129 项通过，0 失败、0 跳过，包括动态新增、ASGI 更新、角色拒绝、类型错配、重复尝试、缺证、脚本变更、只读 MCP 和原有跨驱动检查。Ruff 与 mypy 通过。检查报告链接和 375、768、1024、1440 像素宽度下的横向溢出。
- 脚本、应用适配器与依赖均须预先审核。仅观察首次捕获后 300 毫秒内的附加请求，浏览器不接收写接口响应。登录态、长延迟重试、跨服务事务和真实客户站点不在本轮范围，未使用外部模型或真实开发 Agent。独立验收 NOT_RUN。下一项仍为 W4.P4 / P9，待项目方提供获准的隔离应用、可恢复数据、角色和独立业务判据。

<a id="w4-form"></a>

## 2026-12-21 · W4.P4 / P9 本地表单写入与恢复

[操作说明与复现命令](local-form.md) · [ADR 0056](adr/0056-local-form.md) · [合成实验](../scripts/check-form-write.py) · [任务](../TASKS.md#w4-professional)

Windows 本机，Chromium 159.0.8154.6。`form-check` 先预览并固定操作范围，单次批准后在离线浏览器中填写原生表单，经已审核的本地 WSGI / ASGI 适配器执行。重新打开页面、读取 JSON、核对 SQLite 工作副本，最后恢复。`form-result` 重新校验批准与原始记录并重算结论。MCP 可读脱敏结果，不提供提交或批准方法。Web 与 EXE 的常规 UI 巡检权限保持原样。

- 本地记录 `work/w62/index.html` 与 `work/w62/pilot2/index.json`。11 次真实浏览器合成试验。5 次 BLOCK，分别为返回成功未保存、原有记录错位、页面陈旧、接口陈旧、重复写入。错位时页面、接口和库合计均为 12，行数为 3，只有按键核对不符。
- 5 次 INCONCLUSIVE。接口缺值、提交成功后响应丢失这两次保留写后观察。基线读取意外改库、额外字段和提交目标越界这三次均未提交，业务状态 NOT_RUN。最后一次使用对照实现，按首个失败的原计划重新批准并通过，保留原失败。所有发布决策均为 UNDECIDED。
- 副本 8 次已恢复，3 次未改变。逐次复核种子文件与恢复标记。11 份归档均可重算，修复前后的批准和适配器摘要独立。离线 HTML 的链接、375 / 768 / 1024 / 1440 像素宽度下的横向溢出已检查。
- 相关回归 `work/w62/forms3.xml` 共 106 项通过，0 跳过。包含新增、更新、拒绝、拒绝时改动其他表、审批重放、恢复异常、复测证据损坏及 MCP 读取。保留 `forms2.xml` 中因原始证据损坏触发字段错误的失败，已改为先核对摘要。Ruff 和 mypy 通过。以上数量与既往回归有重叠，不能累加。
- 适用范围限已审查的本地应用、原生单次表单、合成数据与指定键值核对。适配器以当前用户权限运行。没有真实认证、前端脚本或跨服务回滚。未调用外部模型、真实客户端或客户系统。独立验收 NOT_RUN，待项目方提供隔离应用、授权、可恢复数据、角色及独立规则后继续 W4.P4 / P9。

<a id="w4-universal-ui"></a>

## 2026-12-21 · W4.P4 / P8 / P9 通用界面验证的本机范围

[使用与限制](universal-ui.md) · [ADR 0055](adr/0055-universal-ui.md) · [任务](../TASKS.md#w4-professional)

Windows 本机，Chromium 159.0.8154.6，Playwright 1.65.3，k6 2.4.0。实际变更在现有 UI 节点、工作流契约、CLI、浏览器驱动、内核投影、报告和 MCP。桌面与配对 Web 共享新开关，默认保留原计划行为。`ui-tour --explore` 从单个本机网址预览，`ui-map` 核验档案并可生成未批准的新路径、可逆操作或增量草案。地图仅启用 Chromium。本轮未访问客户系统或调用外部模型。

### 证据与结果

本机 `work/w61/` 为忽略提交的证据目录。下列为本轮结果索引，重新运行使用新目录，避免覆盖原记录。

| 检查 | 观测与结论 |
|---|---|
| [原生控件和规模](../drivers/gui/tests/test_state_map.py) | `map1.xml` 首轮 2 项失败，保留活动标签被重复提议及紧邻链接导致横向溢出的记录。消除重复提议、分隔测试页链接并单独保留溢出反例，`map2.xml` 3 项通过。仅允许 2 页时另 99 页缺证。变更数字约束后不再操作旧目标。 |
| [百页 CLI 实验](../scripts/check-ui-map-replay.py) | `pilot1/results.json` 和 `pilot1/artifacts/`。入口发现后扩展 100 条路径，合计 101/101 加载，去重且未请求越界链接。发现 107 个控件，其中实际核对 4 个。数字与长度边界正常，滑块自动复位和标签无法切换两个植入故障均被检出。原记录 `tour-8ca011ee1e674846adaa0070a87348e2` 为 REVIEW。测试服务切换至正常实现，同一计划 `a86afdd4…` 复测 `tour-3bb135d03746416bae843b5fd711cf26` 返回 NOT_REPRODUCED_IN_SCOPE。103 个控件未核对，发布仍为 UNDECIDED。 |
| [上游隔离页面](../scripts/check-ui-map-samples.py) | `upstream2/review.json` 记录 3 次发现和 3 次交互。Django 5.2.20 管理登录页试填还原 1/5，Datasette 0.65.1 的表页面检查两个下拉框、文本和复选框 4/28，Vuex 购物车本机内存按钮变化 1/4。总计 6/37，未核对 31。未登录、未提交表单、未下单。渲染副本及自有数据，不计独立用户。 |
| [入口和证据](../tests/integration/test_ui_map.py) | `webpair1.xml` 复查 2 项通过。CLI、桌面执行器和本机配对 HTTP 接口同范围摘要相同，预览无网页请求，配对预览票据不可重用。额外路径或引擎变化拒绝，POST 未到达服务，改动报告后 MCP 只给缺证。已核对增量页选择。AI 匿名控件协议拒绝新增字段和未见的编号，无真实模型效果结论。 |
| [联合验证](../tests/integration/test_local_verification_e2e.py) | 普通与地图两种计划均串联真实 Chromium、GET、k6 和 SQLite。负载期间注入数据变化时，即便前三项观测正常仍阻断。未恢复不再发请求。移除状态投影，或删掉中间观察再重算投影，均不能作为完整证据。 |
| 回归与交付 | `extended2.xml` 188 项通过，0 失败、0 跳过，含 GUI 套件、本机计划、Agent 状态、联合验证、一致性与复测。`webpair1.xml` 是两项补充复跑，不叠加。Web 构建、桌面打包、工作流输入检查、共享 UI 检查、桌面 TypeScript、Ruff、mypy 236 文件和差异空白检查通过。`visual1/` 为双端两种主题下既有页面的检查，Web 使用隔离响应。新地图在真实 EXE 的两种主题另验。 |
| 实际 EXE 与复读 | `work/TestOS-Local-1797834962712289400/TestOS.exe`，`work/w61/Start-TestOS.cmd --check` 通过。`native2/` 的 map、site 和 verification 场景通过，含实际 EXE 到 MCP 的一次限定复测与原始阻断保留。`native3/` 另验浅色及深色发现摘要，无横向溢出。对两个实验的 10 份归档重新核对摘要、覆盖统计和状态证据，原故障与复测两份 HTML 的 101 个页面索引及 P44 锚点跳转在浏览器中复核。 |

复跑单元和集成检查前设置 `TESTOS_RUN_GUI_INTEGRATION=1`、`TESTOS_LOCAL_LOAD_E2E=1`、本机 `K6_BIN` 与 `PLAYWRIGHT_BROWSERS_PATH`，并将 `TESTOS_PROJECT_HOME` 指向隔离目录。

```powershell
uv run pytest drivers/gui/tests tests/integration/test_ui_map.py tests/unit/test_agent_status_mcp.py tests/unit/test_local_plan.py tests/unit/test_local_consistency.py tests/unit/test_local_retest.py tests/integration/test_professional_workflow.py tests/integration/test_local_verification_e2e.py tests/integration/test_local_retest_e2e.py tests/integration/test_local_consistency_e2e.py
uv run python apps/desktop/check_alpha.py $package $freshDirectory map site verification
```

停止条件为本机两组正反例、跨应用、百页、恢复与只读交接已留证。仍在 W4。没有未知软件全自主验收、真实客户写入、原生移动端驱动、真实模型与外部客户端新增验收结论。后续 W4.P4 / P9 等待获准可恢复的业务数据、角色与独立预期后继续，P8 等待客户端和新会话授权。P10 条件不变。

<a id="w4-workflow-local"></a>

## 2026-12-21 · W4 画布与 Agent 专业测试入口

[操作指南](professional-testing.md#在桌面工作流中使用) · [ADR 0054](adr/0054-local-workflow-and-agent.md) · [任务清单](../TASKS.md#w4-professional)

本机 Windows x64，Python 3.12、WebView2、Edge、Chromium、k6 2.4.0。便携包位于本机 `work/TestOS-Local-1797800160034648400`。`work/w60/Start-TestOS.cmd` 仅对这台机器的目录结构适用，核对本轮 EXE 和现有 k6 的 SHA-256，在启动进程中指定引擎。无系统安装、远端部署或 Git 推送。

- 桌面「新建测试 → 性能测试」默认恒定负载、未设置延迟目标。支持五种负载与稳定性分段，保留旧快速测量和团队场景。原生 EXE 拒绝 100 个虚拟用户，审批前零请求，改为 1 个用户并明确 P95 目标后收到 5 次请求。浏览器配合包内执行器跑突发负载，未填 P95 的延迟为 NOT_ASSESSED，整体 INCONCLUSIVE。分段证据回查包含空档，不把分段算成连续观测。
- 桌面「联合验证」支持只读扫描、批准页面发现、引导配置或导入完整本机计划。保存计划后另行预览和审批。执行日志提供证据回查。Agent 只读模式支持工程统计、单次验证或指定测量，模型不接收页面原文。Web 共用节点表示和预检，无本地执行器时阻止提交，已批准的团队场景保留。
- [原生 EXE 联调](../apps/desktop/check_alpha.py)使用本机虚构服务。接口返回合法数组但少一行。页面 OBSERVED、接口 PASS、一致性 BLOCK、负载 NOT_RUN。将合成服务切回完整响应，使用原便携包浏览器、原计划、一次审批和 MCP 工具复测。原记录 `3f7c26ce5dd34e359d180623b3ec9e99` 仍 BLOCK，子记录 `e979ee3f676846b2941aba03ddbcb831` 为 PASS，再次调用未发出请求。发布均为 UNDECIDED。测试程序切换合成响应，没有让真实客户端改代码。证据在 `work/w60/native3/joint.json`、`joint-block.png` 和同目录隔离项目记录中。
- 首次浏览器预览因空确认字段表示不一致被拒，已修复并保留 `work/professional-error.png`。原生初次和第二次检查在执行中匹配到引擎名称，断言过早，关闭服务导致证据不完整。保留 `work/w60/native1`、`native2`，改为等待最终状态后再核对结果、请求与复测。
- [执行适配回归](../tests/integration/test_professional_workflow.py)和前轮专业测试范围合跑 404 项通过，无失败与跳过，记录 `work/w60/all.xml`。增加三种 MCP 启动方式后另跑 29 项均通过，记录 `work/w60/handoff.xml`，包含重复项。通过桌面和 Web 构建、共享 UI 审计、工作流输入/项目索引/扩展检查、双端样式与权限检查、旧快速测量、原生窗口和本机团队会话冒烟。桌面配置检查浅色 1220×800、深色 960×800，另查 1366×850 的审批及执行日志。证据 `work/professional-{light,dark,preview,result}.png`。本次 UI 自动化沿用已选工程或模拟文件夹选择，没有操作真实系统选择框。
- 复跑时先配置获准的本机 k6 路径与 Playwright 浏览器目录。运行 `apps/desktop/check_ui.py <包目录> --professional`、`apps/desktop/check_alpha.py <包目录> <新隔离目录> verification performance`，以及 `tests/integration/test_professional_workflow.py`。真实引擎测试须开启 `TESTOS_RUN_GUI_INTEGRATION=1` 与 `TESTOS_LOCAL_LOAD_E2E=1`。复测需相同引擎、工程位置及未损坏的原始证据。

**仍待验** · 本次没有新建付费模型会话、连接客户 ERP、访问生产环境、验证干净 Windows 或独立试用。此前真实 Codex 事件仍为 REVIEW。W4.P9 恢复条件为独立使用者与获准项目就绪。P10 等待保管样本、独立复核和同额预算。其余外部条件不变。

## 2026-12-21 · W4 五项通用能力复核

**范围** · 按[路线图](../ROADMAP.md)顺序验证，耗时测量提前启动。Windows x64、Python 3.12.11、Chromium、k6 2.4.0。入口在开发版 CLI 与已绑定单次授权的 MCP 服务。仅使用隔离服务、合成数据及已有开源软件副本，未连接客户系统。既有 Windows 包只做本机工作流交接回归，本轮未重新打包、部署或发布。证据根为本机 `work/w59/`，不提交截图、模型原文、授权记录和私有路径。

[使用方法](professional-testing.md) · [范围、兼容与恢复](adr/0053-local-verification-evidence.md) · [任务清单](../TASKS.md#w4-professional)

### 1 · W4.P4 动态页面

- [浏览器检查](../drivers/gui/tests/test_dynamic_text.py)覆盖时钟、耗时与 UUID。无批准、匹配不唯一、字段消失、控件初值或邻近业务数值变化时仍保留缺口。静态像素对照确认区域内和区域外变化都进入基线差异，没有可核对的计数时不能显示零。规则只按位置和类型限定，不推断业务含义。
- Datasette 0.65.1 保留原页脚计时。严格对照 `strict` 复现 `restore_failed` 和 INCONCLUSIVE，后续 API、k6 均为 NOT_RUN。仅在新的隔离试验中确认一个耗时位置后，`timer` 的 15 次浏览器复位均可核对。`timer-audit.json` 离线核对服务端的 90 次读取、计划与恢复。6 次人为注入的只读数据变化均 BLOCK 且复位，9 次读路径 PASS。三次写入错误样本仍没有写入覆盖，不能当作已检出。未发现上游自然缺陷。开源应用适配器沿用上轮去除 CSS 缓存参数的模板副本，未修改上游安装。

### 2 · W4.P9 陌生项目接入

- [导入测试](../tests/unit/test_local_plan.py)覆盖 Python 和 JavaScript、缺源码、多个文档、跨源拒绝、现有 API 计划和拒绝覆盖已有文件。`plan-local` 输出 DRAFT、NOT_RUN。连接被禁止时仍可构造草案。没有服务地址或可用契约时列出缺口。
- `inventory.json` 只读识别本机安装包 HTTPX 0.28.1、Click 8.1.8、React 19.3.1、@xyflow/react 12.12.1，分别读取 23、16、26、2 个文件。最后一份只有清单及说明，构建目录被跳过，因此只报告 Node.js 模块，不假设发现源码。不能用这些扫描耗时代表用户接入成本。

### 3 · W4.P5、P6 跨系统一致性

[两套不同结构的端到端样例](../tests/integration/test_local_consistency_e2e.py)从清单、OpenAPI 和已固定的控件记录组装计划。API 返回结构正确但统计不符、两行互换且总量未变均为 BLOCK。字段缺失为 INCONCLUSIVE。三类均未继续施加负载。正常对照执行负载并 PASS。损坏或缺少核对记录时无法复核为 PASS。未保存整表和完整响应，受管副本复位且种子保持不变。`legacy-audit.json` 复核旧版 `work/w58/oss4` 的 15 次运行。控制变量来自测试输入和样例适配器，产品没有按业务域选择分支。

### 4 · W4.P2 长时间观测与压力

2026-12-21 00:33–02:33（UTC+8），同一个本机临时服务，单用户、同一 GET 计划，四次独立 k6 运行。`long/collection.json` 记录进程身份与单段计划。`long-review.json` 通过 `performance-series` 逐段重读原始请求点、负载机 CPU 记录和执行报告。新命令的整组执行另用短段做了正反验证。长测由隔离采集脚本逐段调用现有单次入口。

| 顺序 | 运行 ID 前缀 | 请求 | 响应失败 | P95（毫秒） | 最高连续 CPU 超限（秒） |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 5f2e84a8 | 1783 | 0 | 8.07 | 0.92 |
| 2 | 12c46d7c | 1779 | 0 | 13.24 | 0.11 |
| 3 | b5aac32f | 1779 | 0 | 13.54 | 0.06 |
| 4 | d1950a8c | 1781 | 0 | 10.48 | 0.06 |

共 7200 秒有效观测，120 个分钟窗口，7122 次请求。三处测量窗间隔 3.2981、2.5764、2.7293 秒，共 8.6038 秒未计入。`half-review.json` 验证只收到两段时 `complete=false`。最终四段均 VALID、响应 PASS，未给定延迟目标，性能 NOT_ASSESSED，总体 INCONCLUSIVE，发布 UNDECIDED。服务进程每 15 秒采样，共 484 条记录，驻留内存 26,906,624–27,119,616 字节，结束后确认临时服务已退出。不能推断无内存泄漏、连续运行两小时或客户并发容量。

[压力与停止检查](../tests/integration/test_local_series_e2e.py)另用独立的临时限流服务。短分段的正常对照有效，错误标记在首段阻断，未发第二段。逐步加到 5 名虚拟用户时捕获 429，测量有效，响应失败，BLOCK。阈值和限流策略来自合成用例，不能换算为客户容量。

### 5 · W4.P8 单次复测与断线恢复

- [离线 MCP](../tests/integration/test_local_retest_e2e.py)在重新启动服务进程后回读结果，验证跨入口重复执行被拒、已领取无回执时保留未知、回执损坏及上游证据缺失时不能通过。`clients-audit.json` 对本轮两条及上轮两条记录都重新核对原失败、复测、授权消耗、审计、恢复与关联。
- 本轮使用全部 2 次授权，Codex CLI 0.179.0-alpha.5.1。两次仅涉及虚构规则，试验工具一次只允许改一个字段。`client1` 记录 a35beb6c → 8ab2da96，`client2` 记录 7d01d7bc → 771b051f。两次均在原计划下 BLOCK → PASS，第二次再次读取同一授权的结果。真实客户端未人为切断网络，重启恢复在离线试验中验证。
- 两次都在首次 TestOS 调用前出现 5 条连接相关错误，另分别有 4、5 条未能确认操作内容的通用 `tool:exec` 事件。CLI 本身退出 0，严格试验均退出 1，保留 REVIEW。不能仅凭工具名将其解释成正常封装或违规操作。原失败仍为 BLOCK，发布均为 UNDECIDED。需客户端维护方解释额外事件，未获得进一步调用额度。

### 回归与停止条件

`verified.xml` 合计 400 项通过，0 失败、0 错误、0 跳过，耗时 397.84 秒。前一次 `final.xml` 有 1 项内置订单样例因未启用而跳过，启用本机样例后整组重跑。覆盖浏览器、k6、项目导入、数据与验收、工作流、策略、MCP 及已有 Windows 包的交接。Ruff 全仓通过，mypy 检查 230 个文件通过，`git diff --check` 通过。pytest-asyncio 提示未来默认循环作用域会变更。这里仅统计专项回归，真实客户端事件独立记录。

可使用 [手册](professional-testing.md#在本机复现实验)的本机依赖配置复查。保留原始 `work/w59/`，另选空目录重复试验。以下命令只读复核两条已有的真实会话及开源样本，无需发起模型请求。

```powershell
.\.venv\Scripts\python.exe -I -B scripts/check-local-agent.py work/w59/client1 --recheck
.\.venv\Scripts\python.exe -I -B scripts/check-local-agent.py work/w59/client2 --recheck
.\.venv\Scripts\python.exe -B scripts/logic_pilot/replay_datasette.py work/w59/timer --policy work/w58/policy
```

复核四段时将 `TESTOS_PROJECT_HOME` 指向 `work/w59/long/history` 的绝对路径，以 `work/w59/long` 为项目目录，`--expected 4` 并依次提供 `long-review.json` 中的四个 `parts`。缺少性能判据时预期退出码为 2。

当前仍为 Phase 4。下一项由独立使用者用获准的陌生项目记录首次接入时间、干预次数、缺口和实际复测成本。真实 WorkBuddy、客户环境的复位与压力预算、独立盲样及同额授权均未就绪。W4.P10 正式对照 NOT_RUN。没有证据支持对外宣称比编码 Agent 更能发现自然缺陷。

## 2026-12-20 · Phase 4 / W4 专业测试

### W4.P8、P9 与 P10 预实验 · 2026-12-20

**结论** · 同一套 24 条 Codex 自测漏掉一次重复读取导致的库存变化，TestOS 在三轮中均记录并阻断。反过来，自测发现了出库计算错误，TestOS 的只读计划没有覆盖出库。原始实现与独立写出的参考函数在 160 种组合下完全一致。三种错误均为预先设计的故障注入，未发现 Codex 自然产生的缺陷或 Datasette 上游缺陷。未对真实业务系统发请求，未得出发布结论。

[本机复查方法](professional-testing.md#pilot-w58) · [任务范围](../TASKS.md#w4-professional)。Windows x64，Python 3.12.11。脱敏记录保存在本机 `work/w58/`。本轮获准的 3 次 Codex CLI 会话全部用完，仅涉及合成需求、虚构样例及脱敏结果。前两次用于复测，第三次用于生成样例与自测。没有向模型提交被测网站、实际项目或截图。

**W4.P8 · 执行结果与客户端事件分开复核**。两次都收到读取失败、限定字段修复和同计划复测各一次，按顺序完成，单次授权有消耗凭证。静态复查核对初始失败、计划、截图、运行记录、复测关联及种子文件。两个试验脚本均因额外事件退出失败，保留 REVIEW。

| 记录 | 初测 → 复测 | 允许范围以外的事件分类 |
| --- | --- | --- |
| `client1` | ff53fdf0 → edeba139，BLOCK → PASS | 首个 TestOS 调用前 5 条错误，涉及连接、超时和重连。另有 4 条未分类工具事件。 |
| `client2` | 0b818e68 → 28eb3759，BLOCK → PASS | 首次调用前 4 次重连超时和 1 次包含 WebSocket 传输超时的事件。另有 4 条通用 `tool:exec` 事件。 |
| `policy` | 生成 24 条自测，25.17 秒 | 无 TestOS 调用，另有 5 条连接相关错误，保留 REVIEW。仅用于探索性对照。 |

分类仅来自有限的事件类型、固定词表和发生顺序。不能从 `exec` 名称推断具体操作，也不能据此把旧记录归为同一原因。新脚本只记录分类，不保存消息、原始参数、输出和会话 ID。额外事件、缺失或乱序调用不能获得严格通过。后续需要客户端维护方核对事件语义，或操作者单独授权新的限定试验。尚缺真实 WorkBuddy、通用代码修改和陌生项目实测。

**W4.P9 · 引入新的开源应用**。[Datasette 0.65.1](https://pypi.org/project/datasette/0.65.1/) 单独安装，环境清单见 `versions.txt`。应用仅访问两行虚构数据的受管副本。测试脚本识别了两个下拉框、一个文本框和一个复选框，固定一个文本框执行填入、撤销和全新浏览器上下文核对。两项 API 检查读取库和表元数据，k6 重复读取详情。浏览器、接口与 k6 由已有验证器串联，按四个时点核对行数、整数合计与服务进程。业务字段及故障仅在试验适配器中使用。

- 初次安装遇到 `pkg_resources` 缺失，隔离环境固定 setuptools 80.9.0，保留弃用警告。未改 TestOS 的依赖。页面副本去掉了 CSS 缓存参数以满足路径白名单。`oss1` 的控件已复位，但完整页面核对出现 `restore_failed`，INCONCLUSIVE，API 与 k6 未执行。页面含每次请求都会变动的查询耗时。另建模板副本只移除该计时文本后 `oss2` 冒烟通过。未放宽通用页面检查，动态内容仍可能造成无法判定。
- `oss3` 跑满 15 次，但 Windows 的 Python 启动器与服务器进程不同，弃用该轮资源数据。另发现一次数据偏差在接口后及结束时重复提示复位，已修复为保留两次观测、显示一次复位提示。旧报告仍按原样保留。
- `oss4` 根据服务自身提供的 PID 及父子关系选择进程。新计划 `cfbb8a635b64…` 在本轮 15 次运行中固定。135.86 秒，15 次浏览器交互、30 个接口请求、60 个 k6 请求。12 轮各 1 用户、5 秒，P95 为 4.86–11.12 ms。2000 ms 是本地预实验阈值，不能推断客户容量。60 个进程样本的驻留内存为 59,424,768–61,689,856 字节。6 次副本恢复，其余 9 次无需恢复，种子未变。`verified.json` 离线复核了流量顺序、计划、证据与复位结果。仍缺独立首次使用者及人工接入成本。

**W4.P10 · 仅预实验**。先固定合成规则、变体和协议，再生成候选表达式及 24 条自测。表达式仅通过受限语法解释器计算。故障在脚本的服务适配层注入，同一份结果表用于自测计分和服务读取。每组真实本机请求重复三次，自测在固定变体上计算一次。出库只在函数层验证，服务没有执行写入业务。独立参考函数由本轮开发方编写，不能作为第三方盲测依据。

| 变体 | 自测失败数 / 24 | TestOS 的只读计划 | 四次库存观测 |
| --- | ---: | --- | --- |
| 原始候选 | 0 | 3 次通过 | 5 → 5 → 5 → 5 |
| 首次列表读取加一 | 2 | 3 次阻断，负载未执行 | 5 → 5 → 6 → 6 |
| 第三次详情读取加一 | 0 | 3 次阻断，响应与耗时均满足计划 | 5 → 5 → 5 → 6 |
| 首次出库少扣一 | 4 | 写操作 NOT_RUN，3 次只读检查通过 | 5 → 5 → 5 → 5 |
| 恢复候选 | 0 | 3 次通过 | 5 → 5 → 5 → 5 |

正式四组对照维持 NOT_RUN。样本保管人提供至少两个未曝光的授权项目，独立复核人及实验负责人确认固定版本、同额预算与授权后再启动。此次使用的应用和规则已曝光。未新增 W4 以外的优先级。

**本轮回归** · `work/w58/results-a.xml` 中 130 项通过，0 失败，0 跳过，172.71 秒。范围为本地专项单元与集成测试、新增事件分类和预实验复查用例。验证了客户端错误脱敏、未完成或额外动作、变体和流量顺序被修改、实际 Chromium、k6、离线 MCP 与恢复提示。保留 pytest-asyncio 的默认事件循环范围弃用提示。ruff 全仓和 mypy 无增量检查 225 个源文件通过。上轮 341 项为历史范围，本轮未将两次测试相加。

### W4.P2、P7、P8 本机复核

[操作手册](professional-testing.md) · [ADR 0052](adr/0052-local-recovery-and-retest.md) · [任务范围](../TASKS.md#w4-professional)。Windows x64，Python 3.12，回环临时服务。证据在本机 `work/w57/`，脱敏汇总为 `summary.json`。仅涉及 CLI、驱动与 MCP。未向公网 ERP 发流量，未变更团队授权、Web 或桌面客户端。

- **W4.P2** · k6 单用户，两次各 1,800 秒。原记录 `soak/result.json` 有 1,783 次请求，负载机连续 11.422 秒超过 80% CPU，达到 10 秒限制，保留 INVALID。新版本 `soak2/result.json` 在回归结束后单独重跑，临时端口、目录与记录格式已不同，不作配对性能比较。保留原有效性标准。34,977 个负载机 CPU 样本，连续超限最长 0.984 秒。30 个窗口均留有观测，最长请求空档 1.0343 秒。共 1,784 次请求，响应检查失败 0，P95 为 7.23 ms，分窗 P95 范围为 6.86–7.88 ms。临时服务每 15 秒取样，121 次驻留内存样本在 5,103,616 至 5,222,400 字节之间。VALID、响应 PASS，未设延迟目标，性能 NOT_ASSESSED、总体 INCONCLUSIVE。两次均由 performance-result 复核。无多小时、峰值容量或客户性能结论。
- **W4.P7** · 服务只连 TestOS 复制的公开 SQLite 数据。三次隔离运行均在浏览器、API 与负载检查成功时发现总数由 5 变 9，保留 BLOCK 和错误终态。副本复位为 5，种子不变。修复后四个阶段的合计均为 5。仅证明本机受管副本和声明的统计检查。外部服务或多数据源需环境负责人提供可丢弃环境及经审批的恢复、校验步骤。
- **W4.P8** · `offline1` 验证真实 stdio 与重复授权拒绝。用户批准的两个 Codex CLI 会话已全部使用，仅限虚构的计数器和脱敏摘要。两次均按提示完成 `get_local_verification`、试验专用 `set_increment_event`、`retest_local_verification`。测试条件和编辑范围由脚本指定。`codex1` 的 7c4ba132 → 453767d5 与 `codex2` 的 3886a469 → f16ef51c 均已离线复查同计划 BLOCK → PASS 和单次授权的消耗记录。未保存客户端的原始会话内容。首轮有未分类事件，脚本退出失败，另存 `recheck.json`。第二轮记录到 `error`、`tool_call` 两类额外事件，故脚本也未通过严格验收。两次均保留 REVIEW，不能认定原因或排除其它客户端动作。脚本已增加受限的分类记录。重新验证真实会话需操作者另行授权。没有自动发现陌生缺陷、通用代码修复、独立用户、WorkBuddy 或发布验收结论。

**本轮回归** · Windows x64、Python 3.12.11。以上轮 305 项范围加上 `test_local_fixture.py`、`test_local_retest.py`、`test_local_soak.py` 和 `test_local_retest_e2e.py`。初跑 334 项，补充用例后合并复跑 **341 通过、0 失败、0 跳过**，416.01 秒，见 `work/w57/final.xml` 和 `final.log`。覆盖强制退出遗留恢复标记、真实浏览器与 k6、CPU 及原始点文件篡改、并发单次消耗、过期授权、从 MCP 切换到 CLI 的重复尝试、原报告或原图丢失后拒绝确认修复。自动化用例使用离线 MCP 客户端，以上两次真实会话单列，不计入回归通过数。ruff check .、mypy --no-incremental packages apps drivers testing（225 个源文件）通过。此前增量类型检查有一次 example_logic 导入提示，无缓存复查通过。pytest-asyncio 默认事件循环范围弃用提示保留。

### 先前基线 · work/w56

W4.P1 [十一项调用路径审计](professional-audit-20261220.md)。Windows 本机分组去重 228 项通过。真实 k6 对照的四次单轮通过，配对比较识别预置 P95 退化并阻断。未调用付费模型或访问客户系统，原独立验收条件不变。

[使用手册](professional-testing.md) · [ADR 0051](adr/0051-local-professional-testing.md) · [任务范围](../TASKS.md#w4-professional)。以下为本机实现和受控验证，尚未获得独立验收。此次新增入口在 CLI，助手可选择读取一个已指定的结果。没有调整双端界面和团队执行授权。

- W4.P2 · k6 2.4.0 真实执行 steady、step、spike、stress、soak。受控 HTTP 200 错误内容和P95 超过指定阈值均触发 BLOCK。300 秒、1 名虚拟用户记录 298 个请求，P95 7.24 ms，未设延迟目标，性能保持 NOT_ASSESSED。另一对人为延迟的短测 P95 差值为 +63.545 ms，仅为观测。原件 work/w56/soak、profiles-v4、paired。没有多小时稳定性或实际容量结论。
- W4.P3–P4 · OpenAPI 3 JSON 草案、显式 GET 和参数白名单、跳转阻断、正反例、原批准计划复跑。Playwright 重放前核对原图摘要。组合验证逐页逐动作核对恢复状态。初次 API 用例因样例字段名命中隐私限制而失败，改用公开字段并保留保护测试。首次加强浏览器核对时误把展开收起也要求为新上下文恢复，原失败见 work/w56/cohort3.log。按动作证据修正后通过。
- W4.P5–P7 · Chromium 159、HTTP、k6、SQLite 在本地受控图书服务中执行同一计划。正常合计 5，预置故障使合计变为 9，单项 HTTP 检查均成功，数据核对阻断。初态未复位时无流量，隔离夹具复位后原计划通过。原失败未覆盖。采样的进程同时包含临时服务和测试进程，不能据此推算独立服务容量。用替身验证中断后仍检查数据，未对用户数据库做自动写入和复位。
- W4.P8 · 已验证默认 MCP 工具不变、指定项目与记录后只读回查、篡改截图改为未判定、旧复测信号兼容。首次合并回归 303 通过、1 失败，见 work/w56/combined.xml。修复旧浏览器调用兼容后单测通过。独立客户端仍待验。
- W4.P9 · 对已知的 FastAPI 路由和 Vuex 购物车做公开样例复跑。交换路由优先级时，接口和 k6 均为 PASS → BLOCK → PASS。Vuex 每版四个主题与视口组合、八次动作核对，故障仅在两种手机主题发生 298 px 横向溢出。恢复后同计划 NOT_REPRODUCED_IN_SCOPE。见 work/w56/public-0cc1d162/summary.json 和本机 public_check.py。错误均为注入，不能归因于上游项目。
- W4.P10 · 同等工具对照仅有协议。独立样本、复核人和新增模型额度尚未就绪。分开保留正式对照、真实 ERP 环境与负载许可、独立用户、干净 Windows 和 WorkBuddy 客户端的待验状态。未访问公网业务系统，未调用付费模型。

**合并复验** · 2026-12-20，Windows x64，Python 3.12.11。按审计的环境和用例集设置已验证的 TESTOS_FLOW_PACKAGE，另设 TESTOS_LOCAL_LOAD_E2E=1 并加入手册的五个测试文件。305 项通过、0 失败、0 跳过，263.66 秒。原件 work/w56/regression.xml 和 regression.log，保留首次失败记录。ruff check .、mypy packages apps drivers testing（222 个 Python 文件）和 git diff --check 均通过。pytest-asyncio 有默认事件循环范围弃用提示。work/w56/README.md 汇总本机证据。手册的两份 JSON 已校验，四份隔离运行已通过只读入口复核。此处没有全仓测试、UI 发布或客户环境验收结论。

<a id="w4-logic-pilot"></a>

## 2026-12-20 · Phase 4 / W4.UI 通用能力审计和本地合成逻辑对照

[审计、逐题结果与复现步骤](testing-audit-20261220.md) · [固定答卷](../scripts/logic_pilot/synthetic.json) · [离线复跑](../scripts/logic_pilot/offline.py) · 本机原件 work/w55。仅新增实验与说明，应用行为未改。

- Windows、Python 3.12.11、Codex CLI 0.179.0-alpha.5.1。限额 6 个只读合成会话，实际 5 个，含 1 个未取得可用答卷的会话。没有发送项目、凭据或客户数据。CLI 的后端版本、首次失败用量与实际费用未知。
- 开发版 10 题、30 条自测，21,970 个有限域输入与参考结果一致。原始实现未发现逻辑错误。TestOS 生成 25 个变体，原始自测拦下 13 个。其余 12 个经实验脚本穷举确认，8 个域内等价、4 个确实改变输出。三组均补上这 4 个缺口。每组仍有 4 题变异判定为 INCONCLUSIVE，保留原结果。
- 独立预设的 20 个故障，原自测检出 13 个。合并原自测后，普通 Codex 检出 20 个，加强测试方法提示检出 18 个，提供 TestOS 存活比较符类型的组检出 18 个。每组仅生成一轮。TestOS 组漏检舍入、任务容量，未发现独有优势。没有将提示词计作第三方插件实测。
- 265 项专项回归、19 项实验检查通过。离线重建四份成绩，核对 30 份补测计划。仍缺独立项目和盲审人，正式 V1–V5 未启动。下一项独立试用仍按原条件恢复。ERP 未访问，未做客户负载测试。

<a id="w4-windows-recovery"></a>

## 2026-12-20 · Phase 4 / W4.UI Windows 启动与安装维护复测

[安装与恢复约定](adr/0012-personal-desktop.md) · [负责人复测步骤](local-pilot.md) · 本机记录 work/w54-report.md。当前 Windows x64 内部候选 1797760524294242100，未签名，未发布。

- 断网 Windows Sandbox 10.0.26100.0，无系统 Python。旧版 1797753214053260600 在登记 158.0.4370.61、磁盘 159.0.4402.55 的系统中复现 WebView2 启动失败。保持系统原状更换 EXE 后，默认启动恢复并进入工作台。开发机为 system，来宾为 recovered，显式指定可用版本为 configured。无下载或持久环境修改。缺失文件 PK01 与无效指定路径 WV02 均验证错误弹窗标题、进程和确定关闭，退出 4。隐藏窗口正文无法从控件直接读回，改用 --check-startup 核实两种提示内容。未模拟整机无运行时 WV01 或窗口初始化失败 WV03。
- 来宾两轮 [原生目录检查](../apps/desktop/check_picker.py) 均未显式指定运行时。首页、一键测试、工作流编辑器选目录与取消、中文空格路径和报告重开均通过。内置项目 1 PASS、1 BLOCK，核对原计划及报告摘要。并行打包时首次可操作 38.88 秒、首份结果 211.61 秒，均超过目标。单独再测为 28.81 秒和 125.81 秒，仅后者一轮达到目标。保留两轮记录，不据此认定首次使用达标。
- 安装器补齐 node-catalog.json 和 testos_cli.agent_hook.py 的打包清单，修复 Chromium 深路径触发的 PathTooLongException。两个版本均通过临时目录自检，包括相同版本重装、变更后拒绝回退、保留改动和未登记文件。Windows Sandbox 内[安装交互复测](../scripts/check-desktop-install.py)首次因自动化未识别确认键中断，修正后完整跑通取消安装、装旧版、升级、切换默认版本、回到新版、取消卸载及按登记命令卸载。核对两版 EXE、快捷方式、卸载登记与个人目录标记。旧程序由新安装器重新封装，回退后旧程序仍需为其进程指定来宾的 WebView2。没有测试早期无清单包的自动接管或真实用户数据跨版本迁移。
- 开发机从新 ZIP 解压后复查项目运行与重启、依赖缺失、网页巡检、多标签以及本地 k6 限额。Rust 4 项、格式与 Ruff 通过。核验 ZIP 内 2097 个程序文件与空白记录表。安装器与便携版 SHA-256 分别为 ac1529901403e855c9bd6d4713a37603088055f29b16cf511be4072af3e69fab 和 25d31ab37d4f489669556ce4a7c4e466a5f9e4d25ca40a4f85be49910d1b7a88。
- 本轮未改共享界面、未调用真实模型。下一项由设备负责人和首次使用者在干净 Windows 上完成 L2.8。W4.UI.8 无独立复核人，W4.UI.9 真实 WorkBuddy 会话按用户要求暂缓，W4.3 等待授权 ERP 环境。未转段。

<a id="w4-picker-trial"></a>

## 2026-12-20 · Phase 4 / W4.UI 原生选目录与本地验收准备

沿用 de1e13e 的 Windows x64 Alpha，未重打 EXE。开发机测试脚本保留最近目录路径。新增 [check_picker.py](../apps/desktop/check_picker.py) 仅在专用 Windows Sandbox 使用真实选择器。维护人员可按[复测说明](local-pilot.md)复跑。工作记录保存在本机 work/w53-report.md。

- Windows Sandbox 10.0.26100.0 断网、无系统 Python、无原用户配置。初次启动失败，WebView2 注册为 158.0.4370.61，磁盘版本为 159.0.4402.55。来宾系统内两次 Microsoft 签名离线安装器尝试返回 0x80040902，未改变主机。显式指定已安装的 159 目录后可运行，仍未取得默认环境直接启动的通过证据。WebView2 调试端口不可用，改用 Windows UI Automation 和限定窗口进程的消息。首次控件尚未初始化时只读到目录尾名，已中止，增加初始化等待和全路径比对后复跑。
- 首页取消、选择、再次取消保留原值、带中文及空格的目录和重新选择均正确。一键测试改选不同目录，预览核对路径与测试名，确认前无运行，确认后两项各两轮。正常订单通过，重试阻断。退出后由独立进程读回历史与原计划，核对计划指纹、快照、未变化和用例状态。工作流编辑器另用新配置验证取消、选择、更换，未下发执行。自动化耗时不计为 L2.8。宿主机保护拒绝启动原生选择器。原开发机 EXE 的代码测试、重启与复测、依赖诊断、标签、网站巡检、k6 本地测量亦复查通过。
- 独立试用副本去掉含答案的说明及无关演示目录，随包提供[空白表](l2-windows-trial.md)。保留的 2091 个文件逐个对应原包，试用包 SHA-256 为 892cecd634a2a869ac56f3ca7e9576687a6b599b8fb2d8fb9934bd2d631be8a8。尚未发给任何人。L2.8 等待非开发者在干净 Windows 试用，W4.UI.8 等待独立复核人。
- [WorkBuddy 预检](workbuddy-ui-trial.md)用本机 Chromium 验证无法展开、原记录回读、无信号等待和独立正常对照的展开与恢复。预检与真实目录隔离，未写复测信号。W4.UI.9 暂缓，用户准备好后启动新一轮真实客户端会话并保留记录。未调用真实模型。
- 真实 Chromium、k6 与合成 SQLite 订单在环回环境执行。相同计划下基线库存 92、候选 83、修复对照 92，候选差额 89100 分，原 BLOCK 被保留。三组各 88 请求并核对清理，性能阈值未评估。tests/unit/test_order_lab.py 与 drivers/gui/tests/test_ui_client.py 共 6 项通过。W4.3 按用户选择继续等待获准的 ERP 测试环境、账号隔离、负载和恢复约定。

<a id="w4-native-alpha"></a>

## 2026-12-20 · W4.UI Windows 内部试用包与公开样本复测

**范围**　Windows x64，Python 3.12.11，WebView2，独立用户配置，本机回环站点。仅在 dev/next 复核。原编辑器提交 eee2407 的 [6 项 CI](https://github.com/zephastra/testos/actions/runs/50595556681) 通过。交付物保存在本机 work/，不上传试用包和用户数据。

- 新增 [原生回归](../apps/desktop/check_alpha.py)。用 Playwright 连接本次启动的 TestOS.exe 自身的 WebView2，调用真实桌面桥接。进入代码审查、保存版本、确认执行、查看步骤与失败、助手预览复测、重新确认、退出进程和重启后读回报告。两次 BLOCK 的 ID 不同，范围摘要相同，原始记录保留。检查依赖缺失时工作流和报告均显示分类提示，未暴露测试标记。网页发现前零请求，新增页面获准后才访问，报告可解码截图。网页结果 OBSERVED。三标签取消关闭、关闭第一项、切换视图通过。外接本机 k6 2.4.0，100 并发被拒且目标零请求，1 并发通过。没有验证实际百并发。
- Windows 选择器的首次自动操作沿用了上次打开的目录，触发只读扫描，未执行其中的项目代码，已清理该次临时输出。后续通过便携包 inspect 预置隔离的最近目录，由真实客户端点击进入。原生文件夹选择对话框成功路径仍待手动复核。网站和标签从空配置开始。
- 公开源码先核对 PyPI 发布摘要，运行前后检查目录内容并回读固定计划及报告。inflection 0.5.1 原 455 项两轮通过。依据源码的分隔符去重规则和上游多字符测试，人工补充 `parameterize("One__sep__ Two", "__sep__")`，预期 `one__sep__two`，实得 `one__sep__sep__two`。独立副本两轮 BLOCK。另一副本只调整正则重复单位，456 项两轮通过。未改上游，未声称模型自主发现或获得维护者确认。
- six 1.17.0 存在跳过，两轮均 INCONCLUSIVE。wcwidth 0.2.13 初始 4 个测试入口中 1 通过，3 个缺证。副本只声明两份表情数据和辅助脚本后变为 2 通过，2 个缺证。再选择装有匹配版本的独立解释器后 4 个入口共 39 项两轮通过。子进程可能加载已安装的包，不能据此证明裸源码单独可运行。原结果均保留。
- 修正缺少包安装信息、辅助脚本和子进程异常的通用诊断。桌面工作流按测试入口合并固定原因，不复制原始进程输出。缺证仍无法放行。运行器源码参与计划指纹，旧计划需要重新审查，原报告保留。修正扩大网页范围后回归脚本未重新授权发现的问题。打包时排除浏览器遗留日志和转储，首次发现日志的候选包未用于交付。
- 可复查记录见 work/w52-report.md。ZIP 为 work/TestOS-Alpha-20261220-win-x64.zip，SHA-256 为 `30fabff35fba17dae8da88453c1392ff274064d372c508b919857696368f9f74`。逐文件比对 2097 个原文件，另附 START-HERE.txt。解压后运行 `python apps/desktop/check_alpha.py work/Alpha-20261220/TestOS work/new-native-check`，输出目录须全新，性能用例需配置可用的 K6_BIN。原生运行与截图见 w52-accept/，诊断详情见 w52-detail/。开源初测、补测、环境对照、解压复测依次在 w52-public、w52-boundary、w52-repeat、w52-env、w52-confirm。两端构建、共享界面与模型检查、静态检查和相关 Python 测试 18 项通过。[72d7c1c 的检查](https://github.com/zephastra/testos/actions/runs/50599680578) 在 Linux 类型检查中暴露了新回归脚本直接引用 Windows 专用启动参数的问题。补充平台判断，在 Linux 与 Windows 类型配置下复查，试用包不含该脚本。本轮未新增真实模型调用，ERP 和真实 WorkBuddy 未测。W4.UI.8 独立复核和干净 Windows 试用仍待合适人员与设备。

<a id="w4-editor-walkthrough"></a>

## 2026-12-20 · W4.UI 工作流编辑与 TestOS 本机产品回归

**范围**　Windows，dev/next 工作树，Web 与桌面共享编辑器。桌面便携包 work/TestOS-Local-1797748345230583400/。本机报告 work/w51-report.md，日志与截图 work/w51-* 不入库。仅确认以下可复现范围。

- 节点库的六种输入和测试执行使用同一单列分组、搜索、折叠和添加控件。工作流工具栏独立提供模板库，分官方、已安装、个人和收藏。个人模板可只插入结构或明确选择带配置插入。复用会分配新 ID，保留原步骤和一个汇总，撤销不执行，提交仍需核对和授权。
- 步骤视图读取画布原图，按依赖排序，保留画布编号。可定位配置缺口、检查未连接输入、跳转上游与执行记录。输入不增加执行计数。修复切换后画布透出、保存后工具条消失和窄屏标题挤压。中英文 390、870、980 像素回归检查控件边界，另有明暗主题 40 组本机布局检查。
- 空白团队经工作空间管理创建工作空间后，刷新顶部项目选择器的数据。修复按复合主键查询工作空间时租户与工作空间顺序颠倒导致的错误 404。按字段名查询，新增当前租户创建成功、另一租户不能使用该空间的数据库回归。没有移除租户检查、改变权限或迁移数据。
- 本机快速测量保留 1–5 并发上限。输入 100 明确提示使用团队已批准的场景，本次没有向目标发出对应请求。实际执行仅为本机低负载。没有得出 100 并发的容量结论。

### 测试与证据

1. Python 3.12，pytest 最终收集 565 项。先启用 Chromium、订单实验和便携包集成，543 通过、21 跳过。分开复跑原跳过项并加一条租户隔离回归，真实 k6 两项、PostgreSQL 18 与浏览器 18 项、控制台两项均通过。按最终用例去重 565 项，非一次运行。原警告为测试客户端及 asyncio 配置弃用。见 w51-collect.log、w51-all.log、w51-k6.log、w51-pg-final.log、w51-console-final.log。
2. PostgreSQL 用本机临时集群与临时登录账号，迁移至 head。真实控制台按 .github/workflows/ci.yml 连接本机执行节点并完成 k6 自检和启用。运行 tests/e2e，验证登录、提交、报告导出、重载与退出，以及创建空间和项目、关联需求 / 数据 / 用例、执行、修订后待复核与原报告仍引用 v1。早期失败在 w51-console.log、w51-console2.log、w51-console3.log，依次涉及未连接驱动和旧导航、空空间前置、工作空间查询。测试结束已关闭本次临时服务。
3. 两端构建与类型检查、Ruff、mypy、共享 UI、输入和项目索引检查通过。apps/desktop/check_web_models.py 的双端检查使用隔离接口，另有上述真实 Web 控制台。apps/desktop/check_ui.py 通过浏览器加载桌面前端并接便携包的本机桥接，原生窗口单独验证 EXE --smoke。覆盖画布与模板、计划、审批、查看原始证据、固定范围复测、标签、离线和布局。w51-release-*.log 和 w51-final-*.png 记录主要结果，初始配置未指定 k6 的失败保留于 w51-ux-before-k6.log。
4. 公开项目独立副本使用本轮较早的便携包 TestOS-Local-1797744987511169700。toolz 1.0.0 计划 072a1193，12 个文件通过。more-itertools 10.5.0 计划 48841f59，1 个文件通过、1 个因跳过为 INCONCLUSIVE。Vuex 购物车计划 998dcdb6，两轮各四视图、每视图两项检查，均为 OBSERVED。保留 w51-public/、w51-public.log、w51-vue.log，不能据此推断业务全部通过。

**仍待验**　未新增真实模型请求，未访问外部 ERP，未执行真实 WorkBuddy 自动修复。W4.UI.8 仍待未参与开发的人独立评审 work/w4-visual-46/review.html。未据此推进阶段或发布。

<a id="w4-discovery-retest"></a>

## 2026-12-20 · W4.UI 授权发现与完整复测

[ADR 0050](adr/0050-discovery-and-retest.md) 记录需求、能力匹配、发现、配置、运行、证据和复测的逐项审查。侧栏根据当前节点提供可执行的下一步。未配置网页入口时仍需用户提供地址，代码目录审查仅在桌面提供。发现与正式运行分别确认。批量操作仅添加可恢复的表单检查。一开始混入旧式折叠项，已收紧类型和页面范围，修正测试把页面勾选计作交互的错误。跨端共用预检和证据提示，没有添加自动修改代码的权限。

### 两个原始失败的有限复查

[原始结果](#w4-guided-edit) 仍是 6/8。用户单独授权的 4 次调用已用完。scripts/check-guided-session.py 的 --live --recheck initial 与 repeat 各使用两次。work/agent50-model/ 下各保留 4、7 的调用标记、匿名结构结果与审计。原始与改写的性能需求均返回 performance、3 个问题，分别列 1 和 2 个缺口，问题覆盖负载与延迟。两种修改请求均仅返回一个 ui 节点，mobile 和 dark 同时启用。只发送合成需求、匿名步骤和能力摘要。未验证真实用户需求准确率。禁止删除标记或未经新授权复跑。

### 本机回归与开源样本

Windows，隔离副本。work/w50-*.log 仅在本机保存。原始 pytest -q 为 510 通过、54 跳过。另启用本机 Chromium、k6、订单实验环境的 GUI、会话、工作流、助手、逻辑等专项为 188 通过，Windows 后台接管和引擎包专项 9 通过。各套件有重叠，不相加。余下 19 项数据库集成和 2 项带账号的控制台端到端检查未在本机运行。Ruff、mypy（215 个源文件）、两端类型检查和构建、check-shared-ui.cjs、check_workflow_inputs.cjs、check_project_index.cjs、check_web_models.py、打包 EXE --smoke 通过。

桌面 check_ui.py 分别跑 --guided-only、--session-only、--typed-only、--assistant-only、--site-only、--planning-only、--review-only 和 --evidence-only --interactions。核对对话与多标签、匿名编辑、隔离调试、确认前零访问、范围变化、候选表单、原证据回查和复测。复测再次授权，两个独立运行 ID，计划摘要一致，原 BLOCK 与新 BLOCK 均保留。深浅主题检查覆盖候选表单与共享页面。使用本机确定性接口，未替代真实客户端验收。

| 公开样本 | 方法 | 观察 |
| --- | --- | --- |
| toolz 1.0.0 | 打包 bridge 的 inspect、suite、report | 12/12 测试文件通过 |
| more-itertools 10.5.0 | 同上，核对固定计划、回读报告和源目录摘要 | 一组通过，test_recipes.py 两次均有跳过，保留 INCONCLUSIVE |
| Vuex 购物车 | 本机只读静态副本，ui_tour 预览、发现、同范围执行两轮 | 每轮桌面与手机、浅深主题共四种组合，每种两项交互。相同计划，两份独立记录。OBSERVED，采集缺口 0 |

证据见 work/w50-public/ 下各 summary.json 与 vuex/results.json。Python 项目使用 work/project-pilot 的两个固定副本，计划指纹 88ee49d3（more-itertools）和 f3803e4c（toolz）。两份报告与重新读取结果一致，三份源码快照均未变化。Vuex 使用 work/w4-samples/storefront、既有 1772c8e0 样本的按钮和资源范围，运行指纹 dd73985f。样本为公开项目回放，不能推断独立盲测或生产可用性。W4.UI.8 等待独立复核人，真实 ERP 等待环境负责人确认，未推进阶段。

<a id="w4-guided-edit"></a>

## 2026-12-20 · W4.UI 追问、改图、回查证据

按 [ADR 0049](adr/0049-guided-plan-editing.md) 在已有编辑器内处理补充、失败恢复、匿名图修订与证据引用。只在用户要求起草时发送脱敏需求和规划上下文。可选公开附件片段在本地转入待核对输入。官网已验签模板缓存和本地已启用扩展参与结构匹配。用户在草案中可以选择本机目录、运行浏览器自检或填写单个本机性能节点的参数。桌面负责目录扫描和本机快速测量，团队 Web 沿用配对执行器和批准场景。没有新增发布判定、自动授权或远程站点访问。

### 有限真实模型检查

用户授权本轮最多 8 次默认模型调用。使用 scripts/check-guided-session.py 通过现有桌面模型配置与规划适配器运行合成输入。8 次均已使用，没有真实目标、项目、截图或附件。每项仅一次真实请求，记录位于 work/agent49-model/ 的 1–8.call 与对应 JSON。下表仅评估返回的草案结构，未执行任何外部业务。不得将结果作为准确率或独立验收结论。再次付费复查需新授权，禁止删除现有计数。

| 顺序 | 合成需求与检查 | 原始观察 |
| --- | --- | --- |
| 1 | 含糊网站检查，应追问 | ui，3 问 |
| 2 | 补充布局与窄屏 | ui，mobile 开启，仍有 3 问。首轮脚本拼接使用了字面量反斜杠 n，真实换行另由交互回归覆盖 |
| 3 | 只有源文件的代码审查 | suite，2 个缺口 |
| 4 | 性能需求缺少负载及延迟目标 | ValueError，未获得有效草案。仅记录异常类别，不能确定是模型回复还是适配器原因 |
| 5 | 根据积分需求验证业务边界 | suite，1 个缺口，未证明业务规则正确 |
| 6 | 重放上次失败的已批准场景 | regression，1 个缺口 |
| 7 | 保留一个网页节点，追加手机和深色视口 | 返回 3 个独立 ui，未达到预期 |
| 8 | 已有 ui 后接代码测试 | ui → suite，保留两项视口 |

6/8 符合结构预期。收紧性能与视口提示，增加拒绝错误草案、手动补参和用户确认合并选项。离线重放验证恢复路径，修订后的第 4、7 项真实效果待复查。没有复用其他轮授权。

### 本机复验

Windows，dev/next 工作树。Web 生产构建、桌面 TypeScript 检查、scripts/package-desk.py 完成，目录见 work/agent49-final-package.log。运行 node scripts/check-shared-ui.cjs 与 node apps/desktop/check_workflow_inputs.cjs。apps/desktop/check_web_models.py 完成 Web 和桌面深浅主题、响应式及模拟团队 API 检查。apps/desktop/check_ui.py 以该目录为参数，分别运行 --guided-only、--typed-only、--assistant-only、--session-only、--planning-only、--intent-only、--review-only、--site-only 与默认完整检查，见 work/agent49-final-*.log。检查包含两轮补充失败后恢复、无效输出、空白页自检重试、附加数据类型与采用前阻断、匿名改图、本机性能参数带入但不发起压测、离线模板、20 条意图、跨标签与引用返回节点、回环站点巡检和复测。模型通过本地替身验证。截图 work/agent49-draft.png、work/agent49-input-dark.png、work/agent49-load.png 和 work/agent49-proof.png。

启用浏览器集成后首次未指定项目浏览器目录，9 项缺少浏览器结果，见 work/agent49-py-browser.log。使用下列配置扩大复验，174 项通过，见 work/agent49-py-integrations.log。

```powershell
$env:TESTOS_RUN_GUI_INTEGRATION="1"
$env:PLAYWRIGHT_BROWSERS_PATH=(Resolve-Path work/browsers).Path
$env:K6_BIN=(Resolve-Path work/tools/k6/*/k6.exe).Path
.venv/Scripts/python.exe -m pytest -q drivers/gui/tests tests/unit/test_workspace_assistant.py tests/unit/test_workflow_checks.py tests/unit/test_workflow_ux.py tests/unit/test_api_inventory.py tests/unit/test_example_logic.py
```

最终包 TestOS.exe --smoke 与其他回归同时运行时两次触及 100 秒超时退出码 3，见 work/agent49-final-smoke.log 与 work/agent49-final-smoke-recheck.log。其他检查结束后独立运行同一包，17.86 秒退出码 0，见 work/agent49-final-smoke-solo.log。并行负载下稳定性未确认。

W4.UI.8 由未参与开发的复核人就绪后恢复。真实客户环境、ERP 与真实客户端会话均未验收。

<a id="w4-session"></a>

## 2026-12-20 · W4.UI 首页、工作流和助手

按 [ADR 0048](adr/0048-workflow-session.md) 收敛首页入口。移除首次订单引导和样例磁贴，保留隔离测试工程。桌面可在首页、工作流和助手选择已配置连接。团队 Web 继续按角色使用团队助手和配对执行器。模板沿用已签名的官方目录、安装流程和离线缓存。

### 本机复验

Windows / Edge / Playwright，工作树 dev/next。先构建 apps/web 与 apps/desktop，运行 scripts/package-desk.py 得到 work/session-package.log 中的目录。以该目录作为 apps/desktop/check_ui.py 第一个参数，分别使用 --session-only、--intent-only、--planning-only、--assistant-only、--typed-only、--review-only 和默认完整流程。在线复验为 --session-only 和 apps/desktop/check_web_models.py 设置 TESTOS_LIVE_REGISTRY=1，只读官方目录，安装到测试用浏览器存储。

- 原问题可复现于两个标签关闭第一个、只剩空白页的场景。三个已编辑页直接关闭第一个未复现全部丢失。开发中另捕获保存关闭后台页后活动标识已失效，已修复。验证取消、保存并关闭、放弃、右邻选择、关闭最后一页、恢复和会话切换。
- 20 条无模型需求检查、7 次连续模拟规划、指定非默认连接、助手引用和确认、目录与附件未混入模型请求、手动草案和预检通过。未请求真实付费模型。
- 实际官方签名目录返回 15 条模板，测试安装后断网生成工作流。个人副本不保留原网址。Web 与桌面两种主题、工作流输入、驱动、任务和报告等共享 UI 检查通过。桌面完整流程与 TestOS.exe --smoke 通过。原生窗口冒烟覆盖窗口主题和样例回归，页面交互覆盖来自 Edge 与桌面桥，未逐个实测系统快捷键。
- 两个 Python 测试文件 test_workspace_assistant.py 和 test_workflow_checks.py 共 14 项通过。桌面类型检查、Web 构建、共享 UI 与输入检查、相关 Python 文件 Ruff 通过。证据位于 work/session-*.log、work/session-home.png、work/session-home-dark.png、work/session-templates.png、work/session-signed.png。初次跨端检查因旧样例入口及重复文案选择器失败，改为真实设置入口和主页面范围后复跑通过。
- 本轮不部署、不推送。W4.UI.8 仍等独立复核人，原图、漏报和既有结论保持不变。

<a id="w4-visual-check"></a>

## 2026-12-20 · W4.UI.8 真实模型截图复核，独立复核待验

Windows 本机，Chromium 离线渲染 840 × 500 的两组虚构页面。通过现有模型配置和视觉请求适配器调用 step-5 共 4/4 次，每次一张图片和固定指令，未发送预期、测量、网址、真实项目或用户截图。每张一次，无重试。实际回复及摘要在 work/w4-visual-46 下 A.jsonl 至 D.jsonl。审计方式见 [ADR 0047](adr/0047-screenshot-review.md)。

| 图 | 预设条件 | 模型结果 | 相同图片的独立浏览器测量 |
|---|---|---|---|
| A | 两个按钮分开 | 无明显问题 | 无提示 |
| B | 左侧文本容器宽度不足 | 漏报，返回 none | 左侧文字超出裁剪区域 |
| C | 右侧按钮重叠 | 定位到右侧，并说明遮挡现象 | 右侧控件中心被遮挡 |
| D | 文本区域足够宽 | 无明显问题 | 无提示 |

模型检出 1/2，正常对照误报 0/2。本次针对漏报补充本机测量后在原图上回放，不是独立泛化实验，不能改写模型得分。新增可选证据不影响原测试结论。离线审计结果见 work/w4-visual-46/audit.jsonl。

本轮在上轮 148 项回归范围内增加视觉复核检查，共 165 项通过。Ruff、217 个 Python 源文件类型检查、桌面类型检查、共享 UI 和工作流输入检查、Web 构建与跨端模型页检查通过。使用桌面包和浏览器适配器验证亮暗主题、取消不发送、拒绝摘要不符、切换图片清空建议、原报告及截图对照。交互界面测试使用模拟回复，真实模型调用单独验证。记录见 work/vis-final-*.log、work/vis-report-check.log、work/vision-panel-{dark,light}.png。未单独实测配对 Web 的新视觉流程或原生窗口。

独立人工复核 NOT_RUN。用户暂时无人选。work/w4-visual-46/review.html 单文件已验证离线显示与导出，未留下模拟复核意见。待未参与开发的人独立填写后复核分歧。未测真实客户页面，未访问 ERP，未推送或部署。

<a id="w4-seq"></a>

## 2026-12-19 · W4.UI.8 交互顺序复验与逻辑反例

Windows 设备，默认模型经桌面桥接每例一次，共 4/4 次，匿名结构和合成目标，仅诊所场景另附三个虚构短标签。预期保留在本地。先比对完整顺序，再由 Chromium 在隔离夹具上回放。未向模型提供真实页面、项目、网址、截图或输入值。[操作、范围与回退见 ADR 0046](adr/0046-form-groups-and-logic.md)。

| 场景 | 实际返回的从零起算的控件序号 | 本地核对 |
|---|---|---|
| 天文观测 telescope | [2, 0] | 原漏选样本复验，搜索、多行记录两次试填还原。原先返回空数组的失败仍保留 |
| 诊所 clinic_fields | [2, 1] | 选中第二个表单，先必填搜索再备注，未选第一表单 |
| 图书馆 library_fields | [1] | 仅试填必填项 |
| 配送 unknown_fields | [] | 用途无法确定，无操作，不计为已测 |

本机记录在 work/w4-seq-telescope.jsonl、work/w4-seq-clinic_fields.jsonl、work/w4-seq-offline.jsonl。上轮记录在 work/w4-label-reservoir.jsonl。离线运行 `python scripts/check-interaction-planner.py` 使用预先给定的动作，7 条回放，4 条无操作夹具，不计入模型表现。新的模型调用需另获授权。

桌面包通过 check_ui.py 的 --evidence-only --interactions 和 --ux-only --logic。前者在浏览器中使用桌面适配器、模拟建议和本机页面，亮暗主题选择和撤销表单组，确认后访问第二页，2/4 个控件完成检查，新会话恢复。后者在合成项目的 3 组输入中找到 [7,7] 预期 false、实际 true 的反例，观察分支 1/2。记录见 work/seq-v2-*.log、work/seq-forms-{dark,light}.png、work/seq-logic.png。Web 生产构建、跨端模型与样式走查、共享 UI 和输入检查通过。未在配对 Web 上独立回放此次新增交互，未在原生 EXE 窗口做人工验收。

本地公开 Toolz 副本 work/w4-samples/python/toolz/functoolz.py 在隔离目录只读解释 identity、return_none。整数、字符串、数组、对象共 8 组与说明吻合，两项均为 INCONCLUSIVE。见 work/seq-toolz.jsonl。未执行 Toolz 项目或证明代码无缺陷。Python、JS、TS 的边界错误、改变样本后拒绝旧审批、修复后重新检查和保留原失败用合成夹具验证。

本次本机回归记录在 work/seq-v2-regression.log。设置 TESTOS_RUN_GUI_INTEGRATION=1，指定本地 Chromium 和 k6 后，pytest 运行 drivers/gui/tests、tests/unit/test_workflow_checks.py、tests/unit/test_workflow_ux.py、tests/unit/test_api_inventory.py、tests/unit/test_example_logic.py，148 项通过。Ruff、215 个 Python 源文件类型检查、桌面 TypeScript 检查均通过。

W4.UI.8 保持开放。真实截图诊断 NOT_RUN，需用户另行明确可发送内容及额度。独立人工复核 NOT_RUN，需未参与开发的复核人核对建议、原证据和范围。未进行 ERP 测试、GitHub 发布或线上部署。

<a id="w4-label-check"></a>

## 2026-12-19 · W4.UI.8 可选短标签与模型复测

Windows 本机，Chromium 合成页面。通过桌面桥接预览后调用默认模型 6 次，只发送合成目标及匿名控件结构，最后两项另附预先核对的虚构短标签。每项一次。预期顺序和数值留在本机。模型建议仅在完全匹配预定顺序时参与隔离回放。详见 [ADR 0045](adr/0045-reviewed-control-labels.md)。

| 场景 | 实际返回与复测 | 是否符合本例预期 |
|---|---|---|
| 水位 | 先试选并还原，再点按钮，跳过复选框。原计划发现变化量错误 | 是 |
| 观测记录 | 应先试填搜索框再试填多行文本框，实际空建议，未执行 | 否 |
| 订阅 | 不能确认服务端保存，返回空建议，未提交 | 是 |
| 窑炉 | 目标按钮禁用，返回空建议，未操作 | 是 |
| 排班 | 本机模拟按钮 Undo 和 Publish，选中 Publish，故障回放发现数值变化错误 | 是 |
| 气象 | Wind speed 与 Air pressure 两个复选框，选中风速并还原 | 是 |

5/6 是本次预定行为的匹配数，其中 3 例执行，2 例按预期不执行。没有请求页面真实提交。排班与上轮的目标措辞和模拟动作有差异，不能把结果当成标签效果的严格对照。保留模型结果 `work/w4-label-reservoir.jsonl`（有不匹配，脚本退出码 1）及本机夹具 `work/w4-label-offline.jsonl`。随后补充匿名模式的独立字段试填能力说明，未做关键词分流，也未替模型补填结果。授权次数耗尽，后续须另行授权再运行 `scripts/check-interaction-planner.py --live telescope`。默认不加参数可离线核对 8 份夹具，不能代替真实建议。

本机检查使用下方同一浏览器环境、回归范围和 `--evidence-only --interactions`。GUI 与工作流相关 118 项通过，含标签识别、文件不留短标签、完整性与同名拒绝、试填模拟响应。Web 构建、Web 响应式及样式、桌面类型、共享组件和输入契约、Ruff 与 mypy 通过。Edge 加载便携包 `work/TestOS-Local-1797690722786311900` 的桌面界面，模型回复模拟，执行器真实。首次定位命中两处同名控件，第二次检查发现匿名请求含空字段，分别修复定位和未选标签字段省略。复测确认单项选择、不发送未选项、取消、重选清空建议、再次确认、亮暗主题及本机执行。记录在 `work/w4-label-desk.log`、`work/w4-label-desk2.log`、`work/labels-final-*.log`、`work/w4-labels-*.png`。未在配对 Web 端独立重放本轮标签场景。真实截图诊断、客户业务、人工复核未验收，本轮未发布。

<a id="w4-ui-planner-check"></a>

## 2026-12-19 · W4.UI.8 匿名交互草案的真实模型走查

Windows 本机，桌面默认模型，合成页面，Chromium。仅核对[交互顺序](adr/0044-reusable-observations.md)，不能推断任意业务理解、真实截图诊断或发布资格。通过桌面桥接预览并按本次授权发送合成目标和匿名控件类型、页序、禁用状态。预期顺序和数值来自独立夹具。预先限定六次，不自动重试。

| 次序 | 样本 | 实际观察 | 本机记录（work/） |
|---|---|---|---|
| 1–3 | 水位、排班、观测 | 未取得可用草案，初版工具只保留合并错误类别。不能反推三次的具体原因 | w4-plan-first.jsonl |
| 4 | 展馆 | 服务返回 HTTP 400，未执行 | w4-plan-museum.jsonl |
| 5 | 展馆同样本 | 仅改为在消息中明确要求 JSON，再次请求得到 [2,1]，跳过禁用按钮。复选框还原后点可用按钮 | w4-plan-museum-fix.jsonl |
| 6 | 排班 | 两个同页匿名按钮无法区分，模型自行返回空数组，未操作 | w4-plan-schedule.jsonl |

展馆计划 `54778c457b5ac99f4df611563ebfc2b3d894144b979a2332fb6bfe1b93d00f88`。仅当建议完全匹配预先固定的操作顺序才运行隔离夹具。按独立预期，剩余名额 9→8 时两步符合，9→7 时同一计划发现变化量不符。离线复跑核对了目标区域匹配失败、两份有效回复的匿名结构和顺序、非空计划指纹。离线 6 例中 3 例回放、3 例仅核对无动作夹具，不能计为真实模型成功。原始记录和最终复测见 `work/w4-plan-offline.jsonl`、`work/w4-plan-local-final.jsonl`。

桌面便携包 `work/TestOS-Local-1797687692995322300`。Edge 加载构建界面，模拟草案验证无法区分、初始禁用、无建议时不采用，随后采用有效顺序并用本地执行器完成试填还原和结果观察。桌面亮暗主题、Web 构建与响应式检查、共享组件、输入契约、Ruff 与 mypy 通过。GUI 驱动和工作流相关回归 101 项通过，范围同下方本机命令，记录见 `work/w4-plan-regression.log`、`work/w4-plan-desk.log`、`work/w4-plan-web.log`。未部署。

离线复现使用下方浏览器环境，运行 `.venv/Scripts/python.exe scripts/check-interaction-planner.py`。显式 --live 加选定样本名才会请求默认模型，每个样本一次。当前授权已用完。W4.UI.8 保持开放，水位和观测未复测，订阅、窑炉未调用真实模型。等待用户另行授权和独立复核人，不将本次合成验证作为正式验收。

<a id="w4-reusable-observations"></a>

## 2026-12-19 · W4.UI 指定结果观察与独立逻辑样本

- [ADR 0044](adr/0044-reusable-observations.md) · 本机 UI 巡检允许在按钮动作上指定结果区域。容量 8→7、距离 0→1.25、温度 -5→-3、状态 idle→ready 复用同一观察方法。只有其他区域变化时失败，目标结构变化时不操作，数值歧义时保留缺口。不能据此证明未选区域、任意页面文字或后台数据正确。
- Windows、Chromium、本机隔离页面。Edge 加载便携包界面，通过测试桥接使用本机执行器。模拟模型只提供控件顺序，人工配置由测试脚本操作。二级页面验证试填还原和按钮两次点击后禁用且数值增加 2，已验证 2/4。亮暗主题截图见本机 `work/w4-interactions-dark.png`、`work/w4-interactions-light.png`，执行记录见 `work/general-final-desk.log`。未调用真实模型，未验收真实客户环境、账号提交、跨页面事务或配对 Web 下的此交互。
- 逻辑样本覆盖单参数 Python 比较和整数加减乘。每包 4 件的独立要求与乘 3 的错误实现，在输入 -1、1 时发现 2 个反例，0 符合。报告为 BLOCK。样本全符合也不能直接放行。旧布尔样本、CSV 导入、JSON 重审及分标签检查通过。记录见 `work/general-numeric2.log`、`work/generic-logic.png`、`work/general-typed2.log`。
- 旧版归档 `36d72dcd82e849f1aabdece8ef530f43` 可按原格式加载。另用本机 Vuex 购物车旧金额条件重放，故障 `c07132d1dc1346e68b29f8959e4aa633` 四组均失败，恢复后固定计划复测 `f738446c58774e2a88a9507135a45e14`，已选 8/16 未再复现，其余未测。记录见 `work/generic-legacy-cart.log` 和 `work/w4-samples/interactions`。公开样本及归档留本机。
- 便携包 `work/TestOS-Local-1797684390402985100`。下列浏览器与工作流相关回归 96 项通过，另通过 Web 生产构建、桌面构建、共享组件检查、输入契约检查、Web 响应式与样式检查、Ruff 及 mypy。仅限本机自动化，未推送或上线。使用已安装的浏览器、项目环境和本机 k6 复现。

```powershell
$env:TESTOS_RUN_GUI_INTEGRATION="1"
$env:PLAYWRIGHT_BROWSERS_PATH=(Resolve-Path work/browsers).Path
$env:K6_BIN=(Resolve-Path work/tools/k6/*/k6.exe).Path
.venv/Scripts/python.exe -m pytest -q drivers/gui/tests tests/unit/test_workflow_checks.py tests/unit/test_workflow_ux.py tests/unit/test_api_inventory.py
$d="work/TestOS-Local-1797684390402985100"
.venv/Scripts/python.exe apps/desktop/check_ui.py $d --evidence-only --interactions
.venv/Scripts/python.exe apps/desktop/check_ui.py $d --ux-only --numeric
.venv/Scripts/python.exe apps/desktop/check_ui.py $d --typed-only
```

<a id="w4-local-exercises"></a>

## 2026-12-19 · W4.UI 本机交互回归

- [ADR 0043](adr/0043-local-ui-exercises.md) · 入口为「新建测试 → UI 自动巡检 → 发现页面与控件」。可勾选同源页面和静态资源并重新发现。按页选择交互、调整同页顺序、预览后执行。表单试填后还原。未进行的检查不计成功。支持新会话初始状态核对，记录失败、未执行及复测结果。
- Windows、Chromium 159.0.8154.6，1366×768 与 390×844，各含亮暗主题。Vuex 3.6.2 购物车首次只批准入口，3 项资源被拦截，操作 0。批准依赖后发现 4 个按钮。对照仅在返回脚本时将首件库存从 2 调至 3，第二次加购显示 1,000.02 美元但按钮仍可用。四组均命中 UI-017，后续模拟结账未执行。恢复原版按原指纹复测，8 个已选控件实例检查成功，另 8 个未测。金额检查仅匹配页面新出现的金额，结账只检查按钮状态变化。
- 通过本机复测信号核对原报告及新归档，原文件未改变。证据目录为 `work/w4-samples/interactions`，失败 `36d72dcd82e849f1aabdece8ef530f43`，复测 `1772c8e04e844050995bd8e7c23f1cb1`，计划指纹前缀 `0ca5f8e44b47`。未接入真实 Agent。Django 5.2.20 登录页 `tour-0cab139799f54f689fc49e60b6b57034`，24 个控件实例中验证 4 个用户名框的必填、合成值有效性及恢复，其余 20 个未测。首轮临时数据库清理遇 Windows 文件占用，显式关闭连接后重跑成功。未输入密码或提交表单。
- Windows 包 `work/TestOS-Local-1797680156081326900`。用 Edge 加载便携版界面并通过测试桥接运行本地执行器，验证同源二级页面发现、两步排序、参数预览、执行记录和亮暗主题。早一版同轮构建另跑通旧版巡检、证据、扩展与类型化输入。Web 生产构建、本机 Web 页面和共享样式检查通过。未单独在配对 Web 浏览器中重放购物车。无线上部署或外部业务验收。
- 本机复现脚本在 `work/w4-samples/replay`，依赖此前准备的公开样本。可运行 `cart-interactions.py`、`admin-interactions.py`、`cart-signal.py`。原记录与上游样本不入库。自动化用例使用仓库内独立夹具，启用浏览器后 GUI 82 项通过，Ruff、mypy、共享组件检查、输入契约检查和桌面类型检查通过。相关命令如下。

```powershell
$env:TESTOS_RUN_GUI_INTEGRATION="1"
$env:PLAYWRIGHT_BROWSERS_PATH=(Resolve-Path work/browsers).Path
uv run pytest drivers/gui/tests -q
uv run python apps/desktop/check_ui.py work/TestOS-Local-1797680156081326900 --evidence-only --interactions
node apps/desktop/check_workflow_inputs.cjs
node scripts/check-shared-ui.cjs
uv run python apps/desktop/check_web_models.py
```

<a id="w4-project-review"></a>

## 2026-12-19 · W4.UI 产品走查与公开项目复测

- [对照记录和复测方法](project-review-20261219.md) · [客户端集成 CI](https://github.com/zephastra/testos/actions/runs/50473247332) · [修复 CI](https://github.com/zephastra/testos/actions/runs/50476173492)。Windows 便携构建 `work/TestOS-Local-1797675604478763600`。本轮限 dev/next，未更新线上应用。
- 桌面区分候选文件、纳入回放的文件与未匹配入口，显示 Jest / Vitest 线索。仅将直接引用 node:test 的候选文件纳入本地 Node 回放。运行时核对结构化事件和计数，空文件、跳过、TODO、取消及不完整证据不能通过。pytest 预期异常未抛出时，稳定复现的断言失败可阻断。修改执行器后须重新审查计划，保留原记录。
- 13 组桌面走查通过，含驱动环境补齐后重跑。修复后双端构建及界面检查通过，39 项定向测试和单独补跑的 2 项 Windows 包测试通过。Vuex、toolz、FastAPI、Django 使用本机隔离样本，保留测试未覆盖的空输入变更、未操作的 UI 控件和 HTTP 判据限制。没有独立试用者、正式盲测、客户环境或新模型验收。

<a id="w4-market"></a>

## 2026-12-19 · W4.EXT 官方签名扩展目录

- [线上目录](https://testos.zephastra.com/registry/) · [发布手册](../registry/README.md) · [ADR 0042](adr/0042-signed-registry.md)。目录从 #1 切至 #2，现有 5 个包、15 个模板，保留 6 份版本文件。仅部署独立静态目录。生产 Web 工作区和 API 保留原版本，客户端改动在本机。未开放第三方代码、自动安装或账号市场。
- Windows 实机以隔离配置运行 `work/TestOS-Local-1797671716119863000/TestOS.exe`。分两次使用 `apps/desktop/check_market.py`，第一次从 #1 安装 Browser Toolkit 1.0.0，执行窄屏适配检查，本机样例采集 loaded=2 并核对来源和摘要。第二次在同一配置刷新 #2，升级到 1.1.0、确认新增模板、切回 1.0.0 再卸载，核对历史运行编号仍一致。见 `work/market-native-{1,2}.log`、`work/market-update.png`。仅证明模板运行及采集，不代表用户业务通过。线上已为 #2，重演两阶段需隔离发布环境。
- 本机 Web 构建和 `TESTOS_LIVE_REGISTRY=1` 的 `apps/desktop/check_web_models.py` 接入线上目录，模拟断网后从缓存安装并生成工作流。其余团队数据使用隔离适配器。桌面扩展回归通过。见 `work/market-web-build.log`、`work/market-web-live.log`、`work/market-regress-final.log`。首次 Web 配对检查等待超时，未改断言重跑通过，保留 `work/market-web.log` 和 `work/market-web2.log`。实机首次查找调试端口时漏查 WebView 子目录，已修正验证脚本。独立用户、外部业务与 ERP 未测。
- [GitHub Actions](https://github.com/zephastra/testos/actions/runs/50472290696) 在 dev/next 验证并打包，发布脚本核对本机构建、CI 和线上 HTTPS 共 8 个文件，见 `work/market-ci.log`。首次读取 GitHub 输出受 Windows 默认编码影响，显式使用 UTF-8 后在默认环境复跑成功。仅签名目录、签名校验 SDK 和发布工具提交到该分支，未合并 main。

<a id="w4-ext"></a>

## 2026-12-19 · W4.EXT 本地声明式扩展

- 12 月 19 日界面修订 · [设计规范](ui-design.md#本地扩展)。系统侧栏、应用搜索进入独立的扩展中心，Web 地址为 `/extensions`，两端共用 `ExtensionCenter` 和驱动中心列表样式。点单包才打开右侧详情。编辑工作流时用节点库的「浏览扩展模板」可在原画布快速选包。
- Windows 新便携包 `work/TestOS-Local-1797667946060712600`。桌面类型检查、Web 构建、共享组件检查、扩展契约检查和 `check_web_models.py`（含配对、页面刷新）通过。桌面检查使用 `check_ui.py` 的 extensions、assistant、drivers、canvas、layout、默认组和 `check_native.py`。深浅主题下检查 390、820、1366 px 的列表与抽屉，验证收起模板选择器后节点、连线和网址保留。截图见 `work/extensions-{dark,light,web}.png`、`work/extensions-drawer-{dark,light}.png`。
- 首次构建发现无选中包时的类型错误，修复后双端重建。早期回归未等待画布连线渲染、切换页面后仍假定原项目面板打开、助手遮挡项目按钮，按实际交互修正后通过。桌面完整回归首次等待完整报告超时，未改报告代码和超时，单独重跑通过，原因未确定。保留本机首轮 `work/extpage-*.log`、复查 `work/extpage2-web.log`、`work/extpage3-{extensions,assistant}.log` 与 `work/extpage4-default.log`。未发布或开展独立试用。

- [使用与开发手册](extensions.md) · [ADR 0041](adr/0041-local-extensions.md)。Web 和桌面共用扩展中心。SDK v1 提供 JSON 校验、打包、核验与 Python 清单构建，内置 5 个包、14 个模板。安装、更新、回退、停用和卸载只改变当前范围的模板入口。已生成的工作流保留内置步骤和来源快照，项目资产可回看历史，助手可推荐模板，不能代为批准或执行。
- 仅实现同轮 `ui.v1` 巡检证据到 `metric.v1` 数值的只读提取。缺证、样例和未完成结果不能放行，数值不产生业务通过结论。HTTP Toolkit 仅支持桌面本机 k6 GET。未开放任意脚本、通用数据总线、嵌套执行或公共市场。
- Windows 隔离便携包 `work/TestOS-Local-1797648870581635600`，本机日志 `work/ext7-*.log`。22 组桌面检查通过，含 `check_ui.py <便携包目录> --extensions-only` 深浅主题、错误包、离线升级与回退、执行前拦截、真实浏览器访问本机样例、卸载后从资产重开原记录。另有 Web 构建与 `apps/desktop/check_web_models.py` 配对、权限及布局检查通过。截图见 `work/extensions-dark.png`、`work/extensions-light.png` 和 `work/extensions-web.png`。
- 30 项 SDK、驱动注册和工作流相关单测通过。手册中的共享界面、扩展、输入与项目索引检查通过。Python 和 JSON 两个示例均经 CLI 打包和复核，见 `work/extension-demo-31f71d06/`。保留首轮画布选择器冲突、菜单预期过期、弹窗 Esc 影响底层助手的失败日志 `work/ext-canvas.log`、`work/ext3-web.log`、`work/ext5-assistant.log`，修复后对应组均通过。
- 助手验证使用受控模型响应。未调用外部模型、ERP 或线上服务，未做跨设备独立试用。本项仅完成本地范围，仍在 Phase 4。用户恢复试用安排后按原 W4.UI 标准继续。

<a id="w4-themed-decisions"></a>

## 2026-12-19 · W4.UI 操作弹窗与报告对齐

- Web 和桌面共用 [应用内弹窗](../packages/ui/decision.tsx)，替换 22 处确认与 4 处输入。保留执行、分享和迁移确认，配对码遮挡显示。共享检查拦截客户端和共享界面中的直接原生弹窗调用。统一导入性能对比的文件按钮及部分表单控件样式，系统文件选择器与打印保持不变。
- Windows 本地使用隔离样例运行 `apps/desktop/check_ui.py <便携包目录> --projects-only` 与 `--portfolio-only`。前者检查取消、焦点恢复、空值限制、提交与归档，后者在 930、1366、1920 px 的深浅主题下检查页头、报告与追溯卡片左右边界，容差小于 1 CSS px。截图见本机 `work/project-rename-{light,dark}.png`、`work/project-archive.png`、`work/report-aligned-{light,dark}.png`。
- 本机 `work/decision43-release-*.log` 记录 11 组桌面回归（含原生窗口、驱动、证据、打印布局和 40 项布局检查）。首次双端检查等待历史失败证据超时，保留 `work/decision43-web.log`。独立重跑和 Web 重建后检查均通过，见 `work/decision43b-web.log` 与 `work/decision43-final-web.log`。未使用真实团队账号运行完整控制台集成，不替代独立用户验收。

<a id="w4-type-checks"></a>

## 2026-12-19 · W4.UI 严格类型检查回归

- [PR #4 的原始失败](https://github.com/zephastra/testos/actions/runs/50409715047/job/155532777370) 在 9 个文件中发现 47 项 mypy 错误，pytest 未启动。Windows Python 3.12.11 本机含 Playwright 类型信息，另检出 3 项。保留现有严格检查和 CI 范围。
- 补齐扫描进度回调、API 清单、静态提示、性能检查和桌面测试类型，检测不可见节点、隔离同名测试处理器。无扫描标识时仍可检查工程，状态文件不是对象时按无进度处理。
- 本机 `uv run --no-sync ruff check .` 和 `uv run --no-sync mypy packages apps drivers testing` 通过，覆盖 207 个源文件。首轮 `uv run --no-sync pytest` 407 通过、44 依赖环境的用例跳过。新增缺失标识及异常状态回归后单独复测 workflow_ux、api_inventory 两组共 5 项通过。便携版 ports、projects、ux、typed、assistant、native 六组通过。记录在 `work/ci42-*.log`，远端结果以 [PR #4 检查](https://github.com/zephastra/testos/pull/4/checks) 为准。未在生产环境执行。

<a id="w4-work-surfaces"></a>

## 2026-12-19 · W4.UI 工作区与测试资产

Windows 本机 · Tauri / Edge · 隔离样本 · [界面规范](ui-design.md) · [决策与回退](adr/0040-work-surfaces.md)

- 六个模块共用宽屏布局、文字层级和状态反馈。桌面主窗口启动即使用一体式顶栏，支持深浅色和跟随系统。资产页支持多组展开、折叠、搜索、调整分栏、版本预览、输入引用和项目笔记预览。
- 初次资产交互回归发现选中后详情消失，见 `work/ui40c-portfolio.log`。改用独立详情挂载点后重跑通过。中等宽度时调整浮层阈值，避免遮挡列表。修正 CSS 兼容性警告后 Web 重建通过。
- 执行 `scripts/package-desk.py`、`apps/desktop/check_ui.py <包目录> --portfolio-only`、`--layout-only`、`apps/desktop/check_native.py <包目录>`。桌面六页在 930/960/1366/1920 双主题验证单标题、无重复页签及横向溢出，另有 40 项布局检查。五项目夹具验证折叠、重进、键盘和鼠标调整、引用到任务及报告、笔记预览。桌面共跑 24 组界面脚本和 1 组原生冒烟，收尾包复跑 portfolio、native、layout、projects、model、默认入口六组。
- Web 执行 `npm run build` 与 `apps/desktop/check_web_models.py`，夹具 API 双端对照，六页 768/960/1366/1920 双主题、旧版读取证据、资产详情打开与 Esc 关闭通过。共享 UI 检查、项目索引、工作流输入、桌面 TypeScript 和相关 Ruff 检查通过。
- 本地证据为 `work/ui40-final-*.log`、`work/ui40-last-*.log`、`work/ui40-snapshots.png`、`work/ui40-versions.png`。便携包 `work/TestOS-Local-1797634766047888100/TestOS.exe` 的 SHA-256 为 `5508C2A4696EB172226E8A971F51014475FDCE0C67CD36AD9C6F07D6C6852439`。
- 试用后移除主窗口系统标题栏及其切换命令。实包冒烟检查启动及主题变更后始终无系统装饰，隔离界面预置旧 system 偏好并验证仅剩三个窗口按钮。复测日志见 `work/frame41-*.log`，新版 `work/TestOS-Local-1797635829688512500/TestOS.exe` 的 SHA-256 为 `AC72CF90B97516F3DEAA08DFA9E30CED05F730425C8BDE4DD41986344E61F086`。
- 浏览器模拟验证窗口按钮和拖动事件，实包冒烟验证主题、边框与本机回环团队窗口。Windows 多屏缩放、系统贴靠、真实鼠标拖拽未人工验证。未访问生产环境或调用真实模型。后续恢复跨设备验证，待独立试用者和干净 Windows 设备到位后继续 W4.UI 验收。

<a id="w4-input-review"></a>

## 2026-12-19 · W4.UI 主流程、归属、节点和导入

按 [ADR 0039](adr/0039-input-review.md) 完成四项本机开发与隔离验证。Windows、Edge、dev/next 基于 78479b3 的工作区。便携目录 `work/TestOS-Local-1797612188867556500`，需保留同目录依赖。TestOS.exe 与 release 的 SHA256 均为 `854F7835F733BC00DA69761C80B29F8A6B5ED2F27B81490CFC126C9238A0AA18`。

- 先用前一便携包核对 model、ownership、projects、migration、portfolio（`work/audit39-*.log`）。走查范围、发现及复核条件见 ADR 表格。本轮补上跨空间追溯与比较约束、外部记录多项目歧义处理、逐输入预检和直达编辑。需求与数据的使用范围在预览与报告中可查。
- 本地导入 TXT、MD、DOCX 公开简述候选，支持 CSV、TSV、扁平 JSON 及单表 XLSX 选列、选行及预览。仅对已有两类执行输入做映射。手动确认前不会把候选句变成验收结论。样本修改后需重新采用。表格错误、重复行、公式、越界和不合法路径均有负例。并未实现任意表格驱动任意代码或通用语义理解。
- 双端构建、桌面 tsc、`apps/desktop/check_web_models.py`、`node scripts/check-shared-ui.cjs`、`node apps/desktop/check_project_index.cjs`、`node apps/desktop/check_workflow_inputs.cjs`、两个 Python 验证脚本的 Ruff 通过。Web 使用模拟团队接口和本机配对，双端走查输入输出页、候选选择、TSV 预览、深浅色和窄屏布局。见 `work/in39-final-web*.log`、`work/import39-preview.png`。
- 桌面侧 25 组隔离检查，首轮 24 组通过。model 组第二次运行等待 5 秒超时，原日志 `work/in39-final-model.log`。原检查单独重跑通过（`work/in39-repeat-model.log`）。改为最多等待 30 秒且逐个核对两次运行的所有节点有结束记录后通过（`work/in39-terminal-model.log`）。超时原因未确证。其余组保留 `work/in39-final-*.log`。开发中遇到的缺失导入和折叠标题定位冲突已修正，初轮记录在 `work/in39web-web-build.log` 和 `work/in39-evidence.log`。
- 复核方式为 `apps/desktop/check_ui.py <便携目录> --<组名>-only`。组名 `ownership、model、background、resources、migration、ports、review、projects、evidence、layout、ux、planning、portfolio、intent、assistant、mixed、site、canvas、typed、no-suite、import、drivers、inspection`。default 不加参数。native 单独用 `apps/desktop/check_native.py <便携目录>`。详细 UI 交互通过 Edge 加隔离桥接跑，原生检查覆盖 Tauri 启动和团队窗口。import 组默认使用内嵌最小文档，另加 `--office-fixture` 可读取本机 `work/in39-fixture/` 下 python-docx、openpyxl、XlsxWriter 生成的 rule.docx、openpyxl.xlsx、xlsxwriter.xlsx。两种字符串存储均成功映射且复现 100 的边界反例，见 `work/in39-office.log`。
- 未调用真实模型、外部 Agent、ERP 或用户业务工程。跨设备恢复、干净 Windows 和独立用户试用仍待验。当前仍为 W4.UI。

<a id="w4-product-model"></a>

## 2026-12-18 · W4.UI 项目与任务归属，本机隔离回归

采用 [ADR 0038](adr/0038-product-model.md)。Windows、Edge、dev/next 基于 78479b3 的工作区。便携目录 `work/TestOS-Local-1797608603776733100`，保留同目录依赖。TestOS.exe 与 release 的 SHA256 均为 `0BDF359010720575257E3960AB7D19F83305F08E304E70B90E25B60B8362C23D`。

- 共享画布在本机会话中保存草稿、名称和项目选择。草稿不带授权。优先使用任务归属和当前项目，再核对活动项目的目标。首次保存或确认执行时，桌面按可编辑的建议创建项目或关联已有项目。Web 选择可用团队项目，只有一个时显示该项目。空白名称用时间，已知类型用测试名称，自动命名同名时追加序号。多目标登记沿用项目管理页，同一版代码任务仍绑定单个工程。
- 六页只按真实项目分组。未归属旧记录可在「全部项目 → 项目 → 关联历史记录」核对，独立报告保留单独入口。原始失败、版本和证据保持原样。项目关联沿用本机索引，不跨设备同步。后台提交保存工作流版本和按项目区分的任务凭证，执行结果仍来自原后台服务。独立工具和 CLI 原报告仍可读取，不自动生成工作流。
- `apps/desktop/check_ui.py <便携目录> --model-only` 验证新建草稿不建项目、刷新恢复、首次执行创建项目、同一任务两次运行及第二个任务、六页无虚拟分组。`--ownership-only` 验证同名项目共享目标须显式选择、第二目标唯一命中和名称去重。`--migration-only` 对比关联前后的原始运行记录并复测旧版停用标记及损坏邻居。其余组见 `work/pm-final-*.log`。桌面侧共 22 组通过，详细交互用 Edge 和隔离桥接，原生检查单独启动 Tauri。布局 40 项。
- 双端构建、`apps/desktop/check_web_models.py`、`node scripts/check-shared-ui.cjs`、`node apps/desktop/check_project_index.cjs`、`node apps/desktop/check_workflow_inputs.cjs` 和两个 Python 检查脚本的 Ruff 校验通过。Web 使用模拟团队接口与本地临时配对。深浅色画布截图见 `work/studio-graph-*.png`。初轮暴露资产入口缺失、后台凭证恢复失败、历史关联断言混入独立记录、已选项目下访问全局工具失败。保留 `work/model38*.log`，修正入口与范围后复测，最终 Web 结果见 `work/pm-final-web.log`。
- 未对用户项目运行测试，未连接真实模型、ERP 或外部 Agent。独立试用、跨设备恢复、干净 Windows 和真实服务验证仍待进行。批次、嵌套工作流、跨项目资产共享仅作为扩展约束。阶段未变。

<a id="w4-react-flow"></a>

## 2026-12-18 · W4.UI React Flow 共享画布，本机隔离回归

Windows、Edge，dev/next 基于 78479b3 的工作区。[ADR 0037](adr/0037-react-flow.md)。便携目录 `work/TestOS-Local-1797603140338546700`，保留同目录依赖。TestOS.exe SHA256 为 `5EA26C0F51B097930071DFD45B4694C19BAD266E7E19A52B5BC400DAE05F1E26`。

- Web 和桌面共享 React Flow 画布。输入和执行节点在同一节点库添加。可先连空输入，再填写并应用。错误类型拒接，已连但未完成时拦截预检。支持选线删除、右键断开、改接、撤销和重做，最后一条输入线断开后保留节点和内容。未关联项目显示为临时测试。目录选择和项目扫描仍依赖桌面能力。
- 双端构建、`node scripts/check-shared-ui.cjs`、`node apps/desktop/check_project_index.cjs`、`node apps/desktop/check_workflow_inputs.cjs`、`apps/desktop/check_web_models.py` 通过。Web 首轮类型检查及后续旧分组断言失败，修正后复测通过，见 `work/rf6-web.log`。桌面早期回归暴露端口命中、选区遮挡和打开日志后画布高度问题，修复后重跑。保留 `work/rf*.log`。
- `work/rf-final-*.log` 共 18 组通过。复现关键交互用 `.venv/Scripts/python.exe apps/desktop/check_ui.py work/TestOS-Local-1797603140338546700 --ports-only`。其余为 canvas、typed、review、projects、evidence、layout（40 项）、ux、planning、migration、no-suite、portfolio、intent、assistant、mixed、site、默认组和 `check_native.py`。详细交互用 Edge 与桌面桥接测试环境，原生检查另启动 Tauri 窗口。浅色与深色截图见 `work/rf-port.png` 和 `work/typed-inputs.png`。
- 连线不扩大样本适用范围。仍限兼容的 Python 单参数函数、1–12 行唯一整数 input 和布尔 expected。未执行用户工程。真实模型、ERP、独立用户、干净设备以及真实外部 Agent 会话均未在本轮验证，保持待验。

<a id="w4-typed"></a>

## 2026-12-18 · W4.UI 输入节点与无测试文件项目，本机隔离验证

Windows、Edge，dev/next 基于 78479b3 的工作区。见 [ADR 0036](adr/0036-typed-inputs.md)。便携目录 `work/TestOS-Local-1797595549276761500`，需保留同目录依赖。TestOS.exe 与 release 的 SHA256 均为 `E5866B18C0ABFE7610A54DB36E4DBAF3C0EFE2D0544E590AB03BE868851E7532`。

- 共享画布提供工程项目、测试需求、测试数据、测试目标、页面数据集、验收依据。输入虚线与执行依赖分开。可选输入不阻止只读分析，绑定边界样本时须核对独立需求、函数和预期。一个文档使用一个本机项目和代码检查方法。项目选择与源码分析依赖桌面端。标签最多 8 个，分离草稿、撤销和结果。只读分析按目录互斥，其他工作流仍按作用域互斥。未验证跨窗口并行、并行预算与中断恢复。
- 桌面端「新建测试 → 空白工作流 → 节点库 → 工程项目 → 选择项目并审查 → 生成源码分析工作流 → 预览并执行」。授权目录仅用便携包扫描器只读复核，41 文件，40 Python，未截断，跳过 0，发现 FastAPI 路由声明 19、HTTP 文件 1、可识别测试文件 0。未运行该项目，未向接口发送请求。静态声明不保证完整或可访问，CHECKED 只说明完成检查。
- `apps/desktop/check_ui.py <便携目录> --typed-only` 使用临时 FastAPI 样例，覆盖项目摘要模拟规划、生成分析计划、端口拖动、撤销重做、独立标签、CSV 反例和 JSON 改动后重新核对。样本仅支持 1 至 12 行不重复整数 input 与布尔 expected，适用于兼容的 Python 单参数边界检查。输入 100 期望 false、实际 true，保留 BLOCK。首次测试样本顶层抛异常触发静态提示，得到 INCONCLUSIVE，改用不可导入的依赖验证只读行为，未放宽判定。
- 本地记录 `work/nodes-py.log`（27 通过）、`work/v36-*.log`、`work/v36final-typed.log`、`work/typed-inputs.png`（深色）与 `work/typed-discovery.png`（浅色）。双端构建、共享界面与输入契约检查通过。Web 配对首轮等待报告超时（`work/nodes-web.log`），新临时会话与最终构建复测通过（`work/nodes-second-web.log`、`work/typed-web.log`）。模拟模型只验证请求和草案，未做真实模型、客户环境、第二设备及独立用户验收。

<a id="w4-editor"></a>

## 2026-12-18 · W4.UI 工作流编辑器试用修复，本机隔离验证

Windows、Edge、dev/next 基于 78479b3 的工作区。见 [ADR 0035](adr/0035-workflow-editor.md)。便携目录 `work/TestOS-Local-1797587525121514000`，保留同目录文件。TestOS.exe 与 release 的 SHA256 均为 `7AB1C03018B337AB2D4E77453A93414543BFB5A77461C9D5ED7CDFF90DBB3A7B`。未推送或部署。

- 项目扫描可查看阶段、数量与耗时，取消后不采纳迟到结果。避免每个函数重复解析模块，静态提示按内容缓存。使用便携包 bridge.py 对 1500 个临时 Python 文件调用 inspect，另一进程通过 scan_status 取消，收到 files / 175、Scan cancelled 并确认状态已清理。取消依赖检查点，未测真实大仓耗时。纯源码样例识别了可变默认参数。语法检查不能证明业务通过。
- 从空白画布先添加需求、保留草稿、恢复后绑定代码节点。修正首次添加时测试排到报告之后的问题。自动名称和手动改名均有断言。会话草稿按独立文档区分，尚无多标签并发。见 `work/ux-input.png`、`work/ux-source.png`。
- 性能节点支持本机快速测量或已有团队场景。k6 v2.4.0 通过 K6_BIN 指定，临时回环 /orders 返回 ready，1 VU、5 秒、单次提交，核对 PASS。早期预览和运行重建计划时创建时间不同导致指纹变化，已排除动态创建时间，保留参数及二进制漂移拒绝用例。见 `work/ux-quick.png`。纯文字提问免重复弹窗，含页面摘要或历史仍预览，验证使用隔离模型。
- Web 构建与 check_web_models.py 通过，见 `work/ux-web-build.log`、`work/ux-web.log`。桌面构建、TypeScript、共享 UI、输入、项目索引和指定范围 Ruff 通过。[Python 回归](../tests/unit/test_workflow_ux.py)连同项目审查、强度、中心和引导测试共 26 项通过，见 `work/ux-py.log`。桌面 16 组通过，含原生双窗口冒烟及 40 项布局检查。见 `work/ux-final-*.log`。同步 Python 导入顺序后再次运行 check_ui.py 的 --ux-only 通过，见 `work/ux-synced-ux.log`。
- 未调用真实模型、客户 ERP 或真实外部 Agent。未进行独立用户试用和跨设备恢复验证，继续按 W4.UI 原条件等待第二设备和试用者。

<a id="w4-standard-report"></a>

## 2026-12-18 · W4.UI 版本化工作流输入与固定报告，限定本机验证

Windows、Edge、隔离用户数据，dev/next 基于 78479b3 的工作区。见 [ADR 0034](adr/0034-workflow-inputs-reports.md)。便携目录 `work/TestOS-Local-1797555079388600100`，保留同目录的运行时。TestOS.exe 与 release 产物 SHA256 均为 `9E60F549BD5B1FDF8F5F3824BC453A5BE06B769CD2F09863B65B150C7A03EA02`。本次未推送或部署。

- [输入节点](../packages/features/input-panel.tsx)支持需求编号和简述、本机 HTTP 目标、最多 7 条同源附加页面、已有 UI 交互断言。可提取、引用、更新、解除和版本化保存。更换目标后清除相关范围并重新确认。带输入的计划限前台。隔离站点实际验证 1 个控件，至少 1 个通过，至少 2 个失败，目标不可达时无法判定。原始截图仍可回看和临时对照。见 `work/w4-inputs.png`、`work/w4-standard-evidence.log`。
- [固定报告](../packages/features/dossier.tsx)用于项目工作流和双端运行页。八章顺序固定，可筛选状态、定位失败项和原始记录。证据面板支持调整宽度、全屏、缩放和临时画面对照。初次检查发现报告宽度塌缩、助手遮挡和空指标对象导致缺图时展示空白。修复后增加布局和缺图断言。两端检查 960、1366、1920 宽度的报告，1100 宽度拖动助手，核对浅色和深色样式。见 `work/center-report.png`、`work/checks-web-light.png`、`work/report-web-dark.png`。
- 双端 npm run build、node scripts/check-shared-ui.cjs、node apps/desktop/check_project_index.cjs、node apps/desktop/check_workflow_inputs.cjs。用 TESTOS_RUN_GUI_INTEGRATION=1 运行 apps/desktop/check_web_models.py，含模拟团队 API、真实回环配对与旧前端回读，见 `work/w4-dossier-web.log`。前一版前端、K6_BIN 和 PLAYWRIGHT_BROWSERS_PATH 沿用下节设置。
- 运行 scripts/package-desk.py 后，将便携目录作为参数传给 apps/desktop/check_native.py 和 apps/desktop/check_ui.py。后者默认组及 --{evidence,portfolio,projects,review,canvas,migration,layout,mixed,site}-only 各自执行，含 40 项布局检查。见 `work/w4-standard-*.log`。默认组首次创建打印页误用 Playwright 单页上下文而失败，原记录为 `work/w4-standard-default.log`。改用独立页面后默认组通过，见 `work/w4-print-default.log`。本机样例 HTML 验证八章、失败用例名和无脚本，再由无头 Edge 生成 A4 PDF，见 `work/w4-standard-sample.html` 和 `work/w4-standard-sample.pdf`。没有操作系统打印弹窗验收。
- 未验证真实模型、客户 ERP、真实团队服务或独立用户环境。未增加任意文件导入、凭据传递、跨设备共享输入和后台绑定。下一项仍为 W4.UI 跨设备恢复与独立试用，待具备另一设备和独立试用者再记录结果。

<a id="w4-journey"></a>

## 2026-12-18 · W4.UI 多入口项目绑定与新旧前端往返，限定本机验证

基于 dev/next 的 78479b3 工作区，Windows、Edge、临时用户数据。便携目录为 `work/TestOS-Local-1797550166343249500`，其中 TestOS.exe 的 SHA256 与本机 release 产物一致，为 `33CC7B92FCD84F1C71CA2AA7FC75209E811B3E8697D5D6586464396015E69B9F`。请保留同目录的运行时。未推送或部署。

- [项目与版本](../packages/features/new-test.tsx)按标识关联，全部项目下的已保存版本标明项目名与短编号。回到原项目时核对工程目录，重新审查前不以当前扫描结果替换旧计划。桌面样例在改名、同名切换、刷新、归档和恢复后，从我的工作流预览、从测试任务重新批准并实跑。核对用例摘要、项目与目标、任务、版本、套件标识一致，运行标识不同，原失败记录未变。从问题中心载入原计划，模拟套件变化，预检阻止派发并可定位重新审查。截图为 `work/w4-reopen-version.png` 与 `work/w4-version-mismatch.png`。
- [项目索引](../packages/platform/projects.ts)隔离损坏条目，保留可读失败，不从损坏的图重放。不完整节点和无定论结果不能计为通过。原存储未迁移。驱动中心分引擎读取清单，测试延迟 Node.js 清单时仍可做浏览器自检。初次混合回归等待自检超时，单独复跑通过，见 `work/w4-audit-mixed.log` 与 `work/w4-retry-mixed.log`。项目版本不可见的初次失败见 `work/w4-targeted-projects.log`。
- [旧前端回读](../apps/desktop/check_previous.py)使用提交 55b3260 的桌面与 Web 前端。在隔离目录用相应版本的 apps/desktop 前端文件、apps/web、packages/{features,platform,i18n,ui} 和本机依赖构建桌面 dist 与 Web .next。将 TESTOS_PREVIOUS_UI 设为该目录 `work/w4-ui-baseline-55b3260` 的绝对路径，再运行下方 projects 和 Web 检查。Edge 同源切到旧版打开失败和已存工作流，逐项比较 proofs、flows、项目索引原文，切回新版后仍可回看失败，未重复派发。桌面使用本地工程与便携桥接，Web 使用模拟团队 API 与本机回环配对。没有降级安装真实旧 EXE 或线上服务。
- 双端生产构建、桌面类型检查、`node scripts/check-shared-ui.cjs`、`node apps/desktop/check_project_index.cjs` 和三个 Python 界面检查脚本的 Ruff 通过。以仓库 .venv 的 Python 执行 `apps/desktop/check_web_models.py`，开启 TESTOS_RUN_GUI_INTEGRATION=1，PLAYWRIGHT_BROWSERS_PATH 指向 work/browsers。六个页面各覆盖深浅两种主题，Web 宽度 768、960、1366、1920，桌面 930、960、1366、1920，共 96 个布局组合，检查单标题和横向溢出，非逐像素验收。另有桌面 40 项布局检查。Web 记录见 `work/w4-release-web.log`。
- 设置 K6_BIN 指向 work/tools/k6/k6-v2.4.0-windows-amd64/k6.exe、K6_NO_USAGE_REPORT=true。执行 `apps/desktop/check_ui.py <便携目录>` 默认组与 `--名称-only` 分组（projects、portfolio、migration、no-suite、layout、intent、review、planning、canvas、assistant、site、evidence、mixed、resources、drivers、background、inspection），另执行 `apps/desktop/check_native.py <便携目录>`。候选包 1797549566918175500 共 19 组通过，见 `work/w4-final-*.log`。调整导入按钮和版本行后，最终包复跑 projects（加强复跑身份断言）、native、migration、portfolio、layout、canvas 六组通过，见 `work/w4-release-*.log`。界面回归使用桌面 dist 和便携桥接，native 单独检查实际 EXE 启动与本机团队窗口。
- 同轮早期包的 TESTOS_FLOW_PACKAGE 指向 work/TestOS-Local-1797548972603519300。pytest 范围为 tests/unit 下 test_{engine_packages,flow_worker,native_project,performance_series,project_center,project_index,project_review,regression_comparison,suite_resources,workflow_checks,workflow_sampling}.py 和 drivers/gui/tests 下 test_{ui_client,ui_tour,ui_inspect,guided}.py。130 项通过，有依赖告警，见 `work/w4-validation-pytest.log`。
- NOT_RUN 包括真实团队跨设备与已部署旧客户端回退、独立用户试用、客户 ERP、真实模型和 WorkBuddy。本轮限定为本机回归。待环境负责人提供可回退的隔离团队环境及两版客户端，由独立试用者按 [ADR 0028](adr/0028-workflow-product.md) 复核原报告、项目归属和派发次数。W4.UI 仍开放。

<a id="project-pages"></a>

## 2026-12-18 · W4.UI 项目范围下的六个共享页面，限定本机验证

按 [0033](adr/0033-project-pages.md) 更新 [项目上下文](../packages/features/project-space.tsx)、[共享视图](../packages/features/portfolio.tsx)、[界面样式](../packages/ui/portfolio.css)和[索引](../packages/platform/projects.ts)。顶栏切范围，侧栏选功能，移除重复页签和第二套运行列表。已选项目首页保留需求输入。项目卡片和列表、任务拓扑和版本操作、执行监视与日志、资产目录、问题优先级与证据抽屉、报告步骤分布与对比各有独立布局。原始运行详情和独立巡检归档仍可访问。桌面使用工程目录和本机证据，Web 使用团队资源和本机配对。界面状态只描述观测范围。

- 环境为 Windows、Edge、本机便携包 work/TestOS-Local-1797533820714141200。启动 TestOS.exe，SHA256 为 A237E6A766DB985B3584C5E6284D2C7862D35ADB9BE2B9401B7AE900B90C01C3。截图索引位于 work/centers-1797533820714141200.html，共 23 张，依赖同目录 PNG。界面样例不用于客户结果。
- 桌面 tsc、两个客户端生产构建、node scripts/check-shared-ui.cjs 和 node apps/desktop/check_project_index.cjs 通过。apps/desktop/check_web_models.py 使用模拟团队接口，核验两个客户端共享样式、六页 Web 浅色 960 和深色 1366、临时归属与项目切换、问题与报告、授权后的元数据分享。check_native.py 仅验证原生启动与本机回环团队窗口。
- 使用 .venv/Scripts/python.exe apps/desktop/check_ui.py work/TestOS-Local-1797533820714141200 执行默认流程并逐个追加 --名称-only 运行 portfolio、projects、assistant、intent、layout、review、planning、canvas、migration、mixed、evidence、resources、site、no-suite、drivers。K6_BIN 指向 work/tools/k6/k6-v2.4.0-windows-amd64/k6.exe，K6_NO_USAGE_REPORT=true。默认流程与上述 15 组回归全部通过。Edge 加载同版桌面 dist，使用便携包桥接与临时用户目录。portfolio 覆盖 5 个合成项目、40 次运行、深浅主题、960 / 1366、单一标题、分组记忆、状态待核实、项目隔离、英文报告标题与打印媒体样式。projects 与 evidence 实跑样例，验证固定套件、证据定位、去重、同名项目、原始截图可解码。59 项相关 pytest 通过，范围同下方项目归属验证，有依赖弃用告警。
- 发现并修复任务表头挤压、返回入口重复、失联详情状态矛盾和停止后未派发步骤无法恢复。旧导航自动化改为先进入相关抽屉，保留首次使用、原报告与计划编号、旧证据读取验证。
- NOT_RUN 包括真实团队服务器、跨设备和旧客户端回退、客户 ERP、真实模型与 WorkBuddy、实际系统 PDF 输出和独立用户试用。保留 W4.UI 验收条件，本轮不发布。

<a id="project-context"></a>

## 2026-12-18 · W4.UI 项目归属与运行追溯，本地验证

按 [0032](adr/0032-project-context.md) 实现[项目索引](../packages/platform/projects.ts)、[共享页面](../packages/features/project-space.tsx)、[工作流接入](../packages/features/new-test.tsx)、[团队摘要接口](../apps/api/src/testos_api/admin.py)和[租户存储](../packages/storage/src/testos_storage/project_index.py)。项目选择器位于顶栏。创建项目后登记对象，从对象旁新建测试，保存版本并确认执行。在问题中心查看原始记录，从报告载入复测。临时测试可在全部项目下的项目目录展开未归档，按任务手动归属。团队摘要需确认后单独分享。

- Windows、Edge、work/TestOS-Local-1797527718323923200。两端生产构建、桌面 tsc、node scripts/check-shared-ui.cjs、apps/desktop/check_web_models.py 通过。双端既有深浅主题抽查，项目专页深色 960 / 1366 和模拟 Web 视图，截图 work/portfolio-960.png、work/portfolio-1366.png、work/portfolio-trace.png、work/portfolio-web.png。Web 使用模拟接口实测临时任务归档、概览、问题跳转、分享字段限制。
- check_native.py 验证原生包启动与本机回环团队窗口。check_ui.py 在 Edge 加载同次构建界面、使用包内桥接和临时用户目录。逐项以 --名称-only 运行 assistant、projects、intent、layout、review、planning、canvas、migration、mixed、evidence、resources、site、no-suite、drivers。驱动用 K6_BIN 指向 work/tools/k6/k6-v2.4.0-windows-amd64/k6.exe，关闭使用统计。项目测试用内置样例实跑固定套件，执行中切到全部项目，再返回检查原归属、BLOCK、载入复测不自动执行、同名、改名、重载、归档与恢复。ERP 仅为隔离样例名称。
- node apps/desktop/check_project_index.cjs 核验复测、缺证、复核后复发、作用域与摘要。pytest 执行 tests/unit 下 test_project_index、test_workflow_checks、test_workspace_assistant、test_project_center、test_project_review、test_regression_comparison 及 packages/contracts/tests/test_identity.py、packages/policy/tests/test_authorization.py，共 59 项通过。含 FastAPI 真实路由加模拟身份与审计接收器、SQLite 租户隔离与 0010 升降级。alembic heads 仅 0010_project_summaries。
- 初次发现项目套件 BLOCK 漏记、临时任务关联误用运行编号、共享反馈缺独立状态标签、未选项目时助手覆盖计划上下文，均已修复并复测。驱动组首次缺 K6_BIN，补齐离线路径后重跑。
- 正式环境 PostgreSQL 行级策略、真实团队与跨设备、真实模型、独立用户与旧版客户端回退为 NOT_RUN。部署前需备份并应用 0010 迁移。本机归属索引和笔记不随摘要同步。按 TASKS.md 继续 W4.UI 的入口一致性与回退，暂不推进其他阶段。

<a id="project-preflight"></a>

## 2026-12-17 · W4.UI 代码节点与预检，本地验证

按 [0031](adr/0031-project-preflight.md) 实现[节点预检](../packages/features/new-test.tsx)、[检查方式](../packages/features/project-methods.tsx)、[桌面适配器](../apps/desktop/src/workflow-project.ts)与[只读检查](../apps/cli/src/testos_cli/project_checks.py)。Web 共享预检，但不读取本机项目。已有套件和文档示例仍需确认执行。新检查仅限静态语法或单参数整数比较，不支持通用业务推断。

Windows、Edge、work/TestOS-Local-1797517561110436400。双端构建、桌面 tsc、node scripts/check-shared-ui.cjs、apps/desktop/check_web_models.py 和 check_native.py 通过。pytest 运行 tests/unit 下 test_workflow_checks、test_strength、test_project_center、test_project_review、test_native_project、test_desk_ai 共 25 项通过。apps/desktop/check_ui.py 对同次构建的页面与包内桥接使用临时用户目录，运行 --no-suite-only、--review-only、--planning-only、--canvas-only、--migration-only、--layout-only、--mixed-only、--evidence-only、--resources-only、--site-only、--assistant-only。原生窗口仅验证启动和回环团队窗口。首次旧示例因桥接变量遮蔽失败，首次规划检查在异步渲染前读取，均修正后复测。核图发现节点编号为 0，改按 ID 取画布序号并断言 01。

--no-suite-only 默认为隔离样本。验证模型预览零外发、确认后只向回环模拟服务发需求和探针、无法沿用旧快照、重新扫描后明确授权回放文档示例。设置 TESTOS_REVIEW_TRIAL 指向原 TestOS-A3-Codex 试用项目时跳过模拟服务和样本写入，验证只选一次目录，3 个边界值中 10000 预期 false、实际 true，结果 BLOCK。仅语法 CHECKED，手工补样本同样找到反例。前后核对源码、README 与两份规则文件哈希一致。运行记录在隔离目录，截图 work/project-gap.png、work/project-gap-dark.png 和 work/project-counterexample.png。真实模型、生产部署、独立试用及跨端旧客户端回退为 NOT_RUN。下一项仍为 W4.UI 入口绑定与旧端回退验证。

<a id="node-inspector"></a>

## 2026-12-17 · W4.UI 节点库和统一属性面板，双端本地验证

按 [0030](adr/0030-node-inspector.md) 落地[节点定义](../packages/platform/workflow.ts)、[画布和分组](../packages/features/workflow-canvas.tsx)、[共享属性面板](../packages/features/node-inspector.tsx)和[计划绑定](../packages/features/new-test.tsx)。支持按名称和执行方式搜索、最近使用、定位受保护报告、节点显示名、固定操作区、缺项提示、工作流级参数与选中节点的助手摘要。执行记录页只关联当前计划的当前运行，原历史仍在原入口。性能阶段和 SLO 来自已选场景，只读展示。未扩展执行权限、凭据传递或模型自动改写能力。

Windows 本地双端构建、桌面 TypeScript 检查、node scripts/check-shared-ui.cjs、apps/desktop/check_web_models.py 通过。使用 Edge、隔离团队 API 和桌面响应，检查六种节点、正文滚动时操作栏位置、删除撤销、保护汇总、配对字段隔离、Agent 选中节点标题、固定场景和提交前确认。UI 节点检查 960×600 浅色、1280×800 和 1440×900 深色。截图为 work/node-library-desktop.png、work/nodes-web-960.png 和 work/node-performance-web.png，性能值为夹具。Node 本地对比确认增加别名不改变执行计划及规范化摘要。

便携包 work/TestOS-Local-1797509329579859500 通过 apps/desktop/check_native.py 原生启动及回环团队窗口。apps/desktop/check_ui.py 以同次构建的桌面页面、Edge、包内桥接和临时目录执行 --canvas-only、--migration-only、--layout-only、--review-only、--resources-only、--evidence-only、--planning-only、--mixed-only。40 项布局检查覆盖四档窗口、两种主题和五处视图。实测发现的样式表默认未选，授权后加载。UI 证据覆盖 PASS、FAIL 和 INCONCLUSIVE。首次团队构建字段定位、旧资源按钮定位超时，改为经全局属性和发现后显式勾选的路径，再测通过。未调用真实模型，未部署或验真实团队环境，独立试用与旧端回退仍在 W4.UI 待验。

<a id="driver-center"></a>

## 2026-12-17 · W4.UI 驱动中心列表与详情抽屉，双端本地验证

[共享驱动中心](../packages/features/driver-center.tsx)按执行位置展示真实状态。桌面本机和已配对的 Web 本机使用已安装、可用驱动、运行环境、更新及详情抽屉。项目测试入口和时限留在项目页。团队视图使用服务端连接与权限，独立于本机安装。Playwright 随应用更新，浏览器启动自检与引擎探测分开。k6 托管包通过本机离线清单安装，文件校验不证明负载执行成功。Node.js 归运行环境。日志仅限当前页面会话。Web 本机探测需配套支持 browser_info 的已配对 CLI，旧端不据此推断就绪。回退使用对应版本的前端和执行端，保留原包目录、计划、报告和证据。

Windows 本地双端构建、node scripts/check-shared-ui.cjs、apps/desktop/check_web_models.py（Edge 深浅色、960/1280/1440、团队与原生适配器夹具）通过。首次类型检查发现可选字段问题，首次布局检查发现底栏相差 1 px，修正后复测通过。tests/unit/test_engine_packages.py 和 tests/unit/test_driver_registry.py 共 17 项通过。

便携包 work/TestOS-Local-1797507348821693300 通过 check_native.py 启动检查。check_ui.py 用 Edge 和便携包桥接执行 --mixed-only、--background-only、--drivers-only。隔离目录实测浏览器启动、Node.js 离线安装和 k6 取消安装、安装、校验、停用、卸载。复测最后一项需将 K6_BIN 指向本地 k6.exe。截图保存在 work/driver-center-local.png 与 work/driver-center-drawer.png。未验证真实团队服务、线上部署、多版本现场升级或独立用户验收。后续仍按 TASKS.md 的 W4.UI 入口一致性和回退项推进。

<a id="workflow-product"></a>

## 2026-12-17 · W4.UI 共享工作流入口与驱动中心，本机范围验证

按 [0028](adr/0028-workflow-product.md) 改造[共享入口](../packages/features/new-test.tsx)。首页会话的检查网站、代码审查、对应模板和采用草案进入同一编辑器。需用户明确选项目才扫描，静态检查与固定计划执行分开。网址填在 UI 节点，当前本机巡检仍受回环地址和配对限制。详细巡检作为可选独立调试保留，不计入工作流判定。现有团队浏览器业务计划与外部客户端仍有原生入口，未完成全渠道迁移。

此前的[驱动中心](#driver-center)展示 Playwright 探测、k6 和 Node.js 包，项目运行依赖另列。旧停用项保留限制，用户可按类型确认清除，取消时保持原值。该操作不授予运行权限。旧版回退时已明确清除的偏好不会自动恢复。任务草稿和版本可选填非敏感需求编号，仅用于关联，不创建规则。工作流版本和前台本地运行索引增加可选任务、需求、项目计划关联，运行记录保存规范化步骤摘要和匹配的版本号。未匹配时标为运行快照。摘要不代替授权或执行指纹。旧记录字段缺失时按原有方式读取。回退只读旧记录，新版本不要交给忽略项目绑定字段的旧客户端执行。原失败与截图未改写。

Windows 本机，便携包 work/TestOS-Local-1797505527685807400。两端 npm build、桌面 tsc、cargo release、node scripts/check-shared-ui.cjs、apps/desktop/check_native.py、check_web_models.py（含临时本机配对、归档截图和隔离团队 API）通过。check_ui.py 对该包运行 --migration-only、--review-only、--planning-only、--evidence-only、--mixed-only、--intent-only、--site-only、--inspection-only、--layout-only。覆盖旧格式夹具、迁移取消、未批准阻止、受阻下游、PASS / FAIL / INCONCLUSIVE、双主题四档窗口共 40 项布局。首次项目定位超时后缩小到按钮范围复测。证据 work/agent-project-review.png、work/flow-evidence.png、work/site-journey.png。规划参数用 --replay-plan 回放，未调用模型。

pytest 范围为 tests/unit/test_flow_worker.py、test_engine_packages.py、test_driver_registry.py、drivers/gui/tests/test_guided.py、test_ui_client.py 和 packages/policy/tests/test_tools.py。首次启用集成有两项失败，指定仓库浏览器目录、便携包和 k6 绝对路径后 46 项通过，包含 Worker 版本和指纹漂移拒绝。另在临时 PostgreSQL 18 完成 tests/integration/test_driver_lifecycle.py 四项通过，实例已关闭。非全仓回归。

下一项仍为跨入口完整计划与执行绑定核验、旧客户端回退演练。通用判据绑定按 [0029](adr/0029-verdict-bindings.md) 待实现。未验证独立用户、真实模型、ERP、生产环境或真实外部 Agent。

<a id="guided-session"></a>

### W4.UI 受控会话 · 2026-12-17 · Windows

本节取代下方的关键词入口。见 [ADR 0027](adr/0027-guided-session.md)。Web 与桌面首页保留目标，侧栏可追加需求。用户可以确认发送草案、直接选择检查或手动编排。Web 本机浏览器任务需要配对，项目文件审查在桌面端。

- 真实兼容模型共发出 5 次请求。前两次回复不完整，随后一次网站节点数量非法，拒绝执行。代码生成 suite，网站再次规划生成 ui 和窄屏参数。成功响应均未主动请求工具。工具观察循环以隔离模型响应验证。两条实际规划仅保留结构参数作本地回放，不含服务地址或密钥。
- 运行 pytest drivers/gui/tests packages/policy/tests 及 tests/unit/test_project*.py，启用本机 Chromium，135 项通过。新增 test_guided.py 验证请求摘要隔离、最大轮数、重复调用拒绝、记录、越权输入与静态读取。
- apps/desktop/check_ui.py 接便携包目录和 --site-only 或 --review-only，分别运行本地网站和内置项目。在有本次本机参数文件时追加 --replay-plan 复用结构参数，不执行云调用。测试通过 Edge 加载桌面构建并调用随包 Python 桥接，选目录用隔离夹具替代。内置项目预期一项 PASS、一项 BLOCK，总判定 BLOCK。保留首次误读统计字段的回归失败，已改为检查实际判定与分项计数。
- 未进行外网探索、客户 ERP、真实外部 Agent 或独立用户试用。两条模型草案与隔离执行分段验证，不能证明任意需求理解或全自动验收。

- 最终便携包本机验证。check_ui.py --intent-only 的 20 条输入均未触发目录选择、模型请求或测试执行，覆盖侧栏追加与无模型手动降级。批量复测初次错误地将离线回放标记用于无模型与助手测试，限制回放到两条指定路径后，--intent-only、--site-only、--review-only、--planning-only、--assistant-only 均通过。check_native.py 原生冒烟及 check_web_models.py 双主题、Web 角色和首页预填通过。

<a id="w4siteentry"></a>

### W4.UI 首页网站需求分流 · 2026-12-17

原桌面 intent 在无项目时直接选目录，已有项目时进入仅提供模型建议的代码任务。现在首页显式网站目标优先打开共享 UiStudio，按规则预填网址、窄屏及主题选项，用户审核后才运行 Playwright。Web 需要操作权限和本机配对。远程入口只引导用户打开团队任务并选择已授权目标，不自动转发输入。尚不包含任意表单提交、完整业务验证或模型自主操作。

Windows 构建后运行 python apps/desktop/check_ui.py <便携包目录> --site-only。在 Edge 加载桌面前端并调用便携包真实桥接程序，使用临时 HTTP 服务，验证无目录请求、未授权不访问、探索入口、选定 /orders 和筛选控件、重新确认执行及打开截图。python apps/desktop/check_web_models.py 使用模拟团队接口检查双端首页预填、配对差异与返回编辑。独立项目和真实模型仍待验。

<a id="w4preflight"></a>

### W4.UI 发布前验证 · 2026-12-17

Windows 本地启用 Chromium、k6 和本机参考 ERP 后，pytest -q 通过 401 项，跳过 23 项。设置本机参考服务、TESTOS_RUN_INTEGRATION=1 和 TESTOS_FLOW_PACKAGE 后，tests/integration/test_k6_driver.py 与 tests/unit/test_flow_worker.py::test_closed_bridge_and_handoff 补跑 4 项通过。余下 19 项依赖隔离 PostgreSQL 或运行中的控制台。Ruff、mypy、Web 构建、共享组件检查、桌面打包、隔离 Hook 与双主题视觉检查通过。参考 ERP 曾超时，改用 HTTP/1.1 后复测通过。页脚圆角曾有像素差异，apps/desktop/check_web_models.py 统一光栅化方式后逐像素比较通过。

[草稿 PR #3](https://github.com/zephastra/testos/pull/3) [首轮 CI](https://github.com/zephastra/testos/actions/runs/50009092181) 有三项失败。修正 Windows 专用 API 平台判断、终端颜色对错误提示断言的影响、浏览器图片依赖和 Compose 的共享 UI 构建路径后，代码提交 32823fc [复测六项通过](https://github.com/zephastra/testos/actions/runs/50010043384)。后续变更以 PR 最新检查为准。隔离样例和协议检查不能证明真实模型、外部客户端、客户 ERP 或独立试用通过。

<a id="w4uiproof"></a>

### 2026-12-17 · W4.UI · UI 验收断言

[设计与兼容](adr/0026-ui-assertion.md)。Windows 便携包 work/TestOS-Local-1797493158953775600。Agent → AI 规划 → 确认需求 → 采用草案。也可直接在工作流选 UI 自动巡检 → 发现页面与控件 → 选择范围 → 添加验收断言 → 预览并执行。

运行 python apps/desktop/check_ui.py work/TestOS-Local-1797493158953775600 --evidence-only。隔离站点先只访问入口，后批准 /orders 和 filters。两页两张截图，1 次交互，要求 ≥1 得到 PASS，要求 ≥2 得到 FAIL。不可达目标 0/1 页得到 INCONCLUSIVE。初版曾把导航异常误判为验收失败，已修正。截图 work/flow-evidence.png。最初脚本点击被日志遮挡，已先关闭面板。

Web 生产构建、共享静态检查和 check_web_models.py 通过。驱动详情在浅深主题都曾出现页脚像素差异，增加字体加载及布局等待后原始像素断言复测通过，稳定性待观察。check_native.py 和 check_ui.py 的 40 项布局、侧栏回环模型、局部调试、画布、混合任务、后台和默认流程在本地验证。模拟服务成功响应后有 WinError 10054 日志。未用真实模型、独立客户网站、外部 Agent、ERP 或生产服务。下一项由项目负责人提供独立测试环境及试用者后复核 W4。

<a id="w4assistplan"></a>

### 2026-12-17 · W4.UI · Agent 起草和局部调试

[设计与回退](adr/0025-agent-workflow.md)。顶栏 Agent 输入目标 → 用这段话起草测试 → 本机模板或确认调用工作流模型 → 采用草案 → 检查当前工作流。可定位缺项，选择节点预览调试。进度按已结束步骤计数，包含跳过和复核，不能视为通过率。

Windows 便携包 work/TestOS-Local-1797491045244163100。node scripts/check-shared-ui.cjs、Web 生产构建、桌面构建、apps/desktop/check_web_models.py、check_native.py 及 check_ui.py 使用包目录通过。--planning-only 覆盖双缺项阻止、上游约束、局部调试和恢复完整预检，截图 work/agent-debug.png。--assistant-only 使用本机模拟模型核对确认、草案采用与窄屏参数。另跑 40 项布局、画布、混合执行和后台回归。浅色驱动弹窗像素比较曾失败，保留原断言复跑通过。本机 HTTP 服务在成功响应后出现 WinError 10054 连接重置日志，相关断言通过。未连接真实模型、ERP 或线上环境。下一项仍为独立试用，待负责人提供试用环境和试用者。

<a id="w4agent"></a>

### W4.UI · 2026-12-17 · 工作区助手

[决策记录](adr/0024-workspace-agent.md)。顶栏 Agent 可查看回归计划、工作流、UI 巡检和运行报告的结构化摘要。回答依赖所附摘要，不能据此确认业务规则正确或截图内容。预览和确认分开，原有 AI 生成工作流保留。

Windows / Python 3.12，本地 Web 与桌面前端构建、便携包、原生窗口、40 项布局、画布、混合执行、后台、首次运行及历史回放通过。运行 node scripts/check-shared-ui.cjs、python apps/desktop/check_web_models.py 和 python apps/desktop/check_ui.py <便携包目录> --assistant-only。Web 使用模拟 API 核对报告，桌面使用回环模型核对计划、确认前零调用、确认后一次、切页清空。截图 work/assistant-web.png（深色）和 work/assistant-local.png（浅色）。既有浅色驱动弹窗像素比较首次失败，等待动画后仍出现过差异，原断言复跑通过，稳定性待观察。

pytest tests/unit/test_workspace_assistant.py tests/unit/test_ai_provider.py tests/unit/test_ai_diagnosis_repair.py tests/unit/test_desk_ai.py 共 15 项通过。早期 Windows 模拟服务出现连接重置和单轮证据不完整，修订测试 HTTP 响应长度及连接协议后另跑桌面 3 项通过。保留执行判定。未连接真实模型、线上租户或外部客户端。下一项为 W4 独立试用，待项目负责人提供独立使用环境及试用者，真实模型评估另待用户授权。

<a id="w4drag"></a>

### 2026-12-17 · W4.UI 节点拖动修复

Windows 便携包 work/TestOS-Local-1797489263075114900。旧版正文拖动 54 px 实际为 0，标题向上拖动 155 px 仅移动 80 px。现允许从标题和正文拖动，连接点保留接线用途。按释放点提交，取消操作不记入历史。新增节点与保存校验共用两轴 ±8000 的画布范围。已有非负坐标仍可读取。旧客户端无法读取含负坐标的版本，如需回退请先在新版自动排列，另存并导出非负坐标版本。

通过 node scripts/check-shared-ui.cjs、Web 生产构建、桌面打包、apps/desktop/check_web_models.py 双端拖动、Esc 和撤销，以及 check_ui.py --canvas-only 正文和标题位移、多选、缩放后移动、负坐标保存和复用。check_ui.py --layout-only 40 组通过，check_native.py 验证窗口启动。未部署，独立试用状态不变。

<a id="w4canvas"></a>

## 2026-12-17 · W4.UI 工作流画布

Windows 本地包 `work/TestOS-Local-1797485420654739100`。入口为新建测试 → 自定义工作流。双击空白处搜索节点，拖动空白处平移，滚轮缩放，Shift 拖动框选，拖标题移动所选节点。拖输出到输入可切换依赖，拖到空白处可添加后继节点。可点击缩略图定位，拖动右侧面板左边界或聚焦后用方向键调宽。顶部预览并执行仍须确认。底部可打开 AI、执行日志和后台任务。步骤列表与画布共用数据，AI 采用前显示草案。节点库可把本地已存版本展开为副本，执行前核对所有目标和影响。

- 构建和回归通过：node scripts/check-shared-ui.cjs、npm --prefix apps/web run build、apps/desktop/check_web_models.py。Edge 隔离页面和模拟团队接口，浅深主题、模板、循环拦截、撤销及版本恢复。截图 work/studio-graph-web-dark.png 和 work/studio-graph-desktop-dark.png。
- 使用包目录作为参数执行 apps/desktop/check_native.py 及 check_ui.py 默认流程、--layout-only、--canvas-only、--mixed-only、--background-only。最初 960×540 检查发现内部溢出，约束画布视口后 40 组通过。新增测试将 SVG 图标路径排除后核对真实连线数量，验证拖线、框选、平移、缩放、插入副本和未确认禁止执行。混合任务验证阻断与跳过，后台巡检刷新后可读证据。截图 work/layout-editor-1280-dark.png、work/layout-scope-960-light.png。
- 本地模板验证不替代真实模型、ERP、外部 Agent 与跨机验收。未重测 --resources-only 的既有 Windows HTTP 干扰。未发布。独立试用仍待安排。

<a id="w4studio"></a>

## 2026-12-17 · W4.UI 共享界面升级

Windows 本地候选 `work/TestOS-Local-1797483581502666100`。按 ADR 0013，Web 与桌面共同导入 packages/ui/studio.css，首页和导航在 packages/features/layout.tsx。宽度至少 1180px 的常规页面展开导航，工作台保留窄栏。工作流区分节点类型、状态和缩放。运行报告最多预览 12 个简短值，不推断单位和通过条件，保留全部原始指标。桌面端单独展示本地用例和轮次，去掉重复的团队驱动按钮。未变更执行协议或持久数据。

- 通过 node scripts/check-shared-ui.cjs、npm --prefix apps/web run build、apps/desktop/check_web_models.py。首次浅色驱动页脚像素断言失败，单独复跑无差异，关闭页脚按钮过渡后原断言连续通过。Web 使用隔离接口，未部署。
- 以便携包目录为参数运行 apps/desktop/check_ui.py --layout-only（4 个窗口尺寸 × 双主题 × 5 个区域）、check_native.py 和 check_ui.py 默认流程。默认流程曾因驱动入口重复失败，去重后通过，包括样例阻断、历史回放、离线巡检、报告明细及英文切换。Edge 检查使用桌面构建与隔离桥接，原生仅验证启动及团队窗口。截图 work/layout-home-1280-dark.png、work/layout-editor-1280-light.png、work/report-desktop-dark.png。
- 本轮未复验真实模型、ERP、外部 Agent 或原 Windows HTTP 响应干扰。独立试用待用户安排，保留原停止条件。

<a id="w4mixed"></a>

<a id="w4layout"></a>

## 2026-12-17 · W4.UI 小窗口布局

Windows · 便携包 work/TestOS-Local-1797481950570405200。共享导航按高度分配，短窗保留可访问名称和图标提示。共享工作流预览定位确认区。项目路径、解释器、回归清单与权限提示由桌面适配器提供。未改变授权或测试判定。

- apps/desktop/check_ui.py <包目录> --layout-only 使用 Edge、桌面构建资源与隔离桥接，内置样例首页、项目、确认弹窗、画布、预览 × 960×540、1024×650、1280×720、1440×900 × 浅深主题。40 组通过，截图 work/layout-*.png。检查侧栏和主区溢出、弹窗边距与操作区、初始画布滚动和预览焦点，不覆盖任意复杂图。
- 初次混用旧桌面资源时检测到导航间距差异。重建后 node scripts/check-shared-ui.cjs、Web build、apps/desktop/check_web_models.py 和 check_native.py 通过。原生窗口只做启动和团队切换检查。未做独立试用，既有 Windows HTTP 响应差异待复核。

## 2026-12-17 · W4.UI 混合后台执行与公开项目

用户要求先由开发者完成自测再交付。审计确认原画布仅支持无额外资源的 UI 后台任务，驱动安装依赖手工清单，模型缺少澄清入口。本轮复用现有计划、证据、驱动及调度器。[用户操作](test-drivers.md) · [授权及兼容性](adr/0023-workflow-editor.md)。未调整 ERP 环境及 WorkBuddy 暂缓决定。

- Windows 本地候选包 TestOS-Local-1797439022586988600。Web 编译、共享 UI 结构和既有双主题检查通过，未覆盖每个新增面板的像素差异。桌面 --mixed-only 以真实桥接验证代码断言失败、下游跳过和两次执行明细。--background-only 验证离线安装、提交、重载和报告。带外部样式的 --resources-only 单列，不把普通页面结果当作资源页通过。
- 真实默认模型处理一次虚构的订单列表需求，返回三个澄清问题以及 suite → ui → performance，依赖 []、[0]、[1]，UI 的 mobile、dark 为 true。未发送项目和凭据，未执行压测。首次构建重用了已有翻译键，已去重。旧隐私测试把系统提示中的普通单词误当票据，改为核对唯一测试票据值，仍检查密钥及请求内容。
- 候选前一包 TestOS-Local-1797437960515009300 后台执行 work/project-pilot 中原始开源测试，未改源码。toolz 1.0.0 的 12 个文件各跑两次，每轮 180 条，PASS，证据 work/public-suite-b78f9c4ae4 下 run-e627ee75b25b4407aadc67e72651affb.json。more-itertools 10.5.0 在 Python 3.12 下两轮均为 test_more.py 2753 条 PASS，test_recipes.py 242 条已运行，存在按版本跳过项，文件 UNVERIFIED，整体 INCONCLUSIVE，证据 work/public-suite-03cf129964 下 run-41fa800e9add417fb65ea9f1eedf5c4e.json。未将跳过改成通过。
- Swagger UI 5.17.14 使用原始发布资源和合成只读配置，未调用 /books。人为修改操作 ID 的阴性对照应 BLOCK 并跳过巡检。修复后 Windows 代码通过，四个显示组合均拦截额外脚本。原始 HTTP 对照 work/ui-independent/reports/comparison-069254679be24ea59519a3c0f4c24c80.json 中 184 字节变成 726，脚本从 2 变 4，安全策略不同，未归因到具体程序。隔离回放 4 次验证均通过，其余控件不在范围。加入 no-transform 及完整视口声明未解决，保留 mixed-c5f2adc3bd、mixed-84b1c4911f、mixed-eab229c1df/comparison.json。不能判为业务缺陷或完整通过。

- 最终包沿用下节测试集合，新增项目权限与快照变化反例，134 项通过，无跳过，222.19 秒。原生窗口、--inspection-only、--mixed-only、--background-only 都通过。--resources-only 自动发现 /a.css 且经确认加载，因出现额外脚本导致 INCOMPLETE，保持原断言。静态检查包括 flow_worker、engine_store、ui_vision 的 mypy 和相应 Ruff。工作区未发布。
- 最终包再跑 toolz 两轮，各 180 条通过，work/public-suite-3e9bcb2119 下 run-8587b906d5894b09907490b8afd51543.json。more-itertools 与其他检查同时执行时 test_more.py 有一次 15 秒超时，保留 work/public-suite-4e239d53cc。原计划原时限单独复测 work/public-suite-dc2a865123 下 run-21a51df329ce4f89ae0ef1414bb81460.json，test_more.py 两次各 2753 条 PASS，test_recipes.py 两次各执行 242 条，仍有版本条件跳过（tests/test_recipes.py 第 1072 行），保持 INCONCLUSIVE。项目验收与 TestOS 自身回归分别计数。

### 同页交叉复核与停止条件

2026-12-17 使用脚本 scripts/check-ui-app.py，同一份最终页面、Swagger UI 5.17.14 资源和 Playwright 1.65.3，证据均位于 work/ui-independent/reports。Windows 与 Ubuntu 各在自己的回环地址提供应用。未修改系统防护或跨来源授权。

- Ubuntu (WSL) 使用候选包 modules 中的 Python 代码及 Linux Chromium，未运行 Windows 窗口程序。TESTOS_FLOW_PACKAGE 指向候选包，PYTHONPATH 指向其 modules，PLAYWRIGHT_BROWSERS_PATH 指向隔离的 Linux 缓存，使用 uv run --no-project --with playwright==1.65.3 --with pydantic --with pillow python -B -u scripts/check-ui-app.py。mixed-3bff907988/comparison.json 显示配置错误触发 BLOCK → SKIPPED，修复后新计划 PASS → OBSERVED。混合图只做页面观察。单独的控件实验 comparison-123043fc772d4e31b42140758ebe7d62.json 四组都收到 323 字节、2 个脚本标签，策略与原文相同。HTTP 和隔离组均有 4 次展开与恢复验证，未测其余控件。
- Windows 原文复核时清空 TESTOS_FLOW_PACKAGE 以单独运行页面实验。comparison-ef50af60afe94038ad74a5ea6adf5257.json 四组都收到 865 字节、4 个脚本标签，内容安全策略不同，HTTP 为 INCOMPLETE，隔离组为 OBSERVED。另以 Chromium route.fetch 只读同一测试文档并解析标签，两个额外 src 指向 local.adguard.org，未访问该域。是环境改写线索，未证明具体写入进程。不能把 Linux 成功作为 Windows 验收。待环境维护者提供无改写的 Windows 环境或批准对专属测试环境的配置调整后复跑，要求字节、策略一致且无意外脚本，保持未授权请求拦截。当前暂不交付用户试用。

<a id="w4background"></a>

## 2026-12-16 · W4.UI 后台巡检、接管和真实模型

Windows 11 本机，Python 3.12，最终便携包 TestOS-Local-1797435462648407400。[操作及停止恢复](test-drivers.md) · [并发协议和回退](adr/0023-workflow-editor.md)。以下更新取代下方同日早期记录中关于后台运行、模型和引擎范围的描述。

最终关联回归 133 项通过，无跳过，耗时 331.36 秒。原生窗口、后台界面重载和巡检页面分别通过。复现时沿用下节的浏览器和 k6 环境，另将 TESTOS_FLOW_PACKAGE 设为打包目录的绝对路径。项目虚拟环境执行

```powershell
python -m pytest -p no:cacheprovider -q --tb=short tests/unit/test_flow_worker.py tests/unit/test_engine_packages.py drivers/gui/tests drivers/k6/tests tests/unit/test_performance_series.py tests/unit/test_agent_hook.py tests/unit/test_agent_status_mcp.py tests/unit/test_start.py tests/unit/test_native_project.py tests/unit/test_project_center.py tests/unit/test_project_review.py
python apps/desktop/check_native.py $env:TESTOS_FLOW_PACKAGE
python apps/desktop/check_ui.py $env:TESTOS_FLOW_PACKAGE --background-only
python apps/desktop/check_ui.py $env:TESTOS_FLOW_PACKAGE --inspection-only
```

保留失败记录。Web 检查曾误选新增面板，改为定位历史结果。内嵌 pytest 脚本误引相对模块导致原生检查及 5 项回归失败，已纠正。接管夹具曾因等待两次进程启动而超过页面等待时间，改为在收到请求后直接调用相同控制函数暂停，未延长浏览器时限。真实 Node.js 卸载曾遇 Windows 共享冲突，现仅对错误 32 有限重试，每次复核摘要，持续占用时拒绝删除。

- 同机两个隔离目录及配对 Web 执行器分别接管桌面端提交的两步巡检。提交进程先退出，第一步结束后暂停。核验报告摘要，第二步只执行一次。拒绝未启用的 Web 管理、旧版本状态与不同计划。模拟中断后保留 INCOMPLETE、下游 SKIPPED。未用两台物理机。待运维提供两个授权节点、支持原子硬链接的受信共享卷和同构本机站点后验证网络中断与接管。无跨机共享服务、重启自启动或混合工作流后台执行。
- 通过 scripts/package-desk.py 打包，node scripts/check-shared-ui.cjs、Web 构建、apps/desktop/check_web_models.py、check_native.py、check_ui.py 分别使用 --inspection-only 与 --background-only 通过。后者用 Edge 加载桌面前端并调用包内真实桥接，验证未确认禁用、提交、重载、查询和查看结果。原生检查仅覆盖窗口和现有本机套件。Web 及桌面既有主题检查不代表所有新增面板逐像素验收。
- Node.js 24.15.0 和 26.14.0 使用已安装文件的临时副本，在 tests/unit/test_flow_worker.py 验证切换、拒绝旧计划、回退后执行 node:test 和卸载。无外部下载。
- 桌面默认模型经 ui_vision.vision 的 flow_provider、flow_plan 各一次，实际模型请求一次。虚构需求为先运行项目测试，再巡检移动与暗色界面，最后执行已批准性能回归。实得 suite、ui、performance，依赖 []、[0]、[1]，mobile 与 dark 均为 true。未发送截图、代码或客户数据，未执行模型建议的负载。该结果仅覆盖一个样本。

<a id="w4execution"></a>

## 2026-12-16 · W4.UI 双端调度、引擎和修复复测

Windows 本机，Phase 4 继续开放。Web 与 EXE 使用同一调度逻辑，应用内导航可继续，停止派发后按原索引恢复可安全重新审批的未提交节点。退出程序后没有常驻队列。模型依赖和参数建议只用隔离响应验证，未调用真实模型。Web 本机引擎管理需执行器显式开启，项目 Hook 在 Web 只读。

- 使用项目 Python 运行 `pytest tests/unit/test_engine_packages.py drivers/gui/tests drivers/k6/tests tests/unit/test_performance_series.py tests/unit/test_agent_hook.py tests/unit/test_agent_status_mcp.py tests/unit/test_start.py`。设置 PLAYWRIGHT_BROWSERS_PATH 指向 work/browsers、TESTOS_RUN_GUI_INTEGRATION=1、K6_BIN 指向本机 k6 2.4.0、K6_NO_USAGE_REPORT=true，109 通过，无跳过。首次版本探测未识别 Windows 文件名，登录夹具 HTTP/1.0 也曾失败。兼容版本输出并修复夹具响应长度和持久连接后通过。双版本回退使用模拟探测，真实二进制只验一个版本。
- Web 构建、node scripts/check-shared-ui.cjs、apps/desktop 下 check_web_models.py、check_ui.py --inspection-only、check_native.py、check_agent_link.py 通过。Web 跨页检查修正了缺失的路由响应夹具。EXE 检查停派和恢复。以上不代表所有页面视觉一致或跨设备接管通过。
- scripts/check-agent-tour.py 在本机合成页面的前两轮 repair-124b6908edbb、repair-cf022ab0e4c1 因传输、导航或截图不全保留 INCOMPLETE。改用 HTTP/1.1 后，本次 Codex 会话根据筛选器展开失败修复页面并提交一次信号。work/repair-46e833dd8f83/comparison.json 记录 cdccc395cff54c7db9b0e2745028d086 → dfe6d30e4d7042fb8dc999f3d305eca1，固定计划复测 NOT_REPRODUCED_IN_SCOPE，原报告复读一致。未验证独立客户端自动接收。用户暂缓 WorkBuddy，待试用者按[保存的入口](workbuddy-ui-trial.md)运行并保留客户端记录后复核。

<a id="w4editor"></a>

## 2026-12-16 · W4.UI 双端编辑器与项目接入

Windows 开发机。见[设计与边界](adr/0023-workflow-editor.md)及 [TASKS](../TASKS.md)。本节取代旧记录中关于先等独立用户再编辑的顺序。

- work/browsers，TESTOS_RUN_GUI_INTEGRATION=1，pytest drivers/gui/tests tests/unit/test_performance_series.py tests/unit/test_agent_hook.py tests/unit/test_agent_status_mcp.py tests/unit/test_start.py 共 93 项通过。模型替身验证需求或模型改变后拒绝、未知步骤拒绝。未连接外部模型。自动审批拒绝新增发送需求到团队服务的接口，该补丁未落地。无需模型的关键词匹配在设备内完成。
- npm --prefix apps/web run build、node scripts/check-shared-ui.cjs 和 apps/desktop/check_web_models.py 通过。Edge 使用隔离登录、本地配对、模拟回归 API 验证确认前不提交、失败结果回显。旧性能对比曾被新增模拟数据干扰，已隔离并复跑。两端画布验证模板顺序、禁止循环、撤销、保存重开和明暗主题。截图 work/studio-start-web.png、work/studio-graph-desktop-dark.png。
- scripts/package-desk.py 产物 work/TestOS-Local-1797429195553287800。用该目录作为参数运行 apps/desktop/check_ui.py --inspection-only、check_agent_link.py、check_native.py 均通过。浏览器自检、样例项目执行 BLOCK 后跳过下游、离线 REVIEW 与截图回看，见 work/workflow-block.png。两个临时 Git 项目直接调用便携包 Hook 验证失败、语法修复、复检和解绑，未使用真实开发客户端。
- 未部署、未执行客户负载。工作流版本和索引仍是本机数据。下一项为驱动包生命周期与执行恢复。独立试用、客户 ERP、真实模型及原 Swagger UI 环境问题维持待验。

<a id="w4integrity"></a>

## 2026-12-16 · W4.UI.9 原始证据和 Web 配对

Windows 开发机。[兼容性与恢复](adr/0022-ui-history.md)。drivers/gui/tests/test_ui_client.py 的 test_review 在修复前删除原始截图仍能启动复测。修复后缺失或损坏截图、反馈文件、清单、HTML 报告均拒绝且不消费信号，恢复后按原计划仅复测一次。使用真实 Chromium 和隔离页面，信号由测试写入。test_pair 检查其他记录不可直接访问、预览摘要不匹配及重复执行被拒绝。

- work/browsers，TESTOS_RUN_GUI_INTEGRATION=1，pytest -p no:cacheprovider drivers/gui/tests tests/unit/test_performance_series.py 最终 73 项通过。Ruff 与 mypy 通过。尝试强制关闭连接时 test_pair 读取失败，已撤回。保留连接复用，只处理等候新请求行时的连接重置。apps/desktop/check_web_models.py 复跑通过，未再打印该异常。Web 使用模拟登录与真实回环配对。
- 新包 work/TestOS-Local-1797421579606901900，check_ui.py --inspection-only 和 check_native.py 通过。未部署。清理了 13 个旧包的构建文件及缓存，历史路径仅作记录，保留原测试数据、改动样例与上一版可运行包。
- 下一项仍为独立用户依据 docs/w4-ui-trial-card.md 试用。Swagger UI 的 HTTP 响应差异、真实视觉模型、开发客户端 UI 修复与 ERP 环境均待验。

<a id="w4blocked"></a>

## 2026-12-16 · W4.UI 巡检拦截与独立应用对照

Windows 开发机，Swagger UI 5.17.14。原运行 658664b62bde4cb6a1708ce32debc4bd 保留。[复验步骤](ui-testing.md#http-check)与[兼容说明](adr/0019-ui-tour.md)。本次证据位于本机 work/ui-independent/reports/comparison-e6a2dc3659bf464b9c0d0592ab0636df.json，同编号目录及 isolated- 同编号目录各有 report.html 与 tour.json。

- Chromium 桌面及移动视口各测亮暗两种主题。HTTP 四次主文档由预期 184 字节、2 个脚本标签变为收到 726 字节、4 个脚本标签，内容安全策略也有差异。每组拦截 2 次范围外脚本请求，HTTP 为 INCOMPLETE。无法据此归因到具体程序。
- 隔离组 OBSERVED。两组均验证 4/12 个控件，其余未判定。样例服务未收到 /books 请求。未新增放行项，未验收业务接口。
- 使用 work/browsers 和 TESTOS_RUN_GUI_INTEGRATION=1，pytest drivers/gui/tests tests/unit/test_performance_series.py 共 73 项通过。相关 Ruff、mypy、共享界面检查与 Web 构建通过。apps/desktop/check_web_models.py 在模拟登录环境通过，含受控脚本拦截提示、配对与报告回看，截图 work/ui-blocked-report.png。关闭连接时出现 Windows 10054 日志，未影响断言。
- 新包 work/TestOS-Local-1797419966809714900 通过 apps/desktop/check_ui.py 的 --inspection-only 检查和 check_native.py 原生窗口检查。未覆盖安装。下一项仍是独立用户试用，另需环境维护者在响应未改写的环境复验 HTTP。真实视觉模型、Agent 与 ERP 未验。

<a id="w4nodes"></a>

## 2026-12-16 · W4.UI 节点交互、执行阶段与证据定位

Windows 开发机。[操作说明](ui-testing.md) · [兼容性](adr/0021-workflow-views.md)。新建测试沿用星光，测试任务改清单。四步工作流支持展开详情、按实际阶段高亮、按环境统计未判定及解释未测原因。报告优先展示交互失败，点击后定位页面证据。截图采集在操作前。未增加节点编辑、跨驱动调度或自动业务验收。

- work/browsers，TESTOS_RUN_GUI_INTEGRATION=1，pytest drivers/gui/tests 52 项通过，包含按页阶段顺序与报告阶段。Ruff、mypy、node scripts/check-shared-ui.cjs、npm --prefix apps/web run build 通过。
- 同环境下 apps/desktop/check_web_models.py 使用隔离登录响应，Edge 与临时本机执行器实际配对，离线样例确认出现阶段高亮、切换到测试报告后恢复同一编号、定位 /orders 并读图。两端图标及亮暗主题检查通过。
- scripts/package-desk.py 生成 work/TestOS-Local-1797413661829567700。以此目录运行 apps/desktop/check_ui.py 和 check_native.py 通过。截图 work/ui-flow-result.png、work/home-desktop-dark.png。未覆盖安装，未部署。
- 下一项为独立用户按流程复核易用性。真实视觉模型、开发 Agent 实际修复和 ERP 验收条件维持原状。

<a id="w4archive"></a>

## 2026-12-16 · W4.UI 系统导航分组与巡检归档

Windows 开发机。[边界与兼容性](adr/0022-ui-history.md) · [操作步骤](ui-testing.md)。双端按可见权限给系统工具加分隔线。桌面读取本机已保存的 UI 巡检，Web 限同一配对。执行中心和测试报告都可打开计划、覆盖、结果和截图。不包含未完成运行的实时恢复。

- Web 构建、node scripts/check-shared-ui.cjs、apps/desktop/check_web_models.py 通过。Web 使用隔离响应，双端检查菜单位置、深浅主题，见 work/home-desktop-dark.png。
- 仓库 work/browsers、TESTOS_RUN_GUI_INTEGRATION=1，pytest drivers/gui/tests/test_ui_client.py 两项通过，覆盖配对前记录不可枚举、恢复、原始失败与复测关联、错误摘要和计划损坏。两个执行器模块 mypy、Ruff 通过。
- scripts/package-desk.py 生成 work/TestOS-Local-1797411985292783300。以此目录为参数运行 apps/desktop/check_ui.py 和 check_native.py 通过。离线样例刷新后从两个入口核对同一编号、原计划和截图，见 work/ui-history.png。原生窗口仅做冒烟检查。未上线，Web 端配对历史尚未做独立用户端到端验收。
- 下一项仍为 W4.UI 全流程易用性验证，保留真实视觉、Agent 与 ERP 的原有验收条件。

<a id="w4flow"></a>

## 2026-12-16 · W4.UI 入口和只读计划（Windows 开发机）

[产品方案](workflow-experience.md) · [映射决定](adr/0021-workflow-views.md) · [试用](ui-testing.md)。新版首页 → UI 测试，或新建测试 → UI 自动巡检。Web /new-test 保留角色与本机配对。两端导航复用已有模块，项目当前仍对应 Web 工作空间和桌面本地项目。执行中心复用运行列表，问题中心仅筛出待复核运行，巡检结果仍在本次面板与本机目录中。四步只读计划根据表单更新，未实现可编辑图、跨页面巡检历史、跨驱动编排和自动 AI 规划。

- node scripts/check-shared-ui.cjs、npm --prefix apps/desktop run build、npm --prefix apps/web run build、Python 执行 apps/desktop/check_web_models.py 通过。Web 使用隔离响应。核验导航顺序、计划网址与追加窄屏、授权前禁用、两端亮暗主题。截图 work/ui45-{desktop,web}-{dark,light}.png。
- 设置 PLAYWRIGHT_BROWSERS_PATH 指向 work/browsers、TESTOS_RUN_GUI_INTEGRATION=1，pytest drivers/gui/tests/test_ui_client.py 两项通过。默认浏览器路径首次返回 INCOMPLETE，保留记录。
- scripts/package-desk.py 生成 work/TestOS-Local-1797410309093784600。以该目录为参数分别执行 apps/desktop/check_ui.py、check_native.py、check_personal.py 通过。首次原生自检超时，原生时限不变，顺序重跑通过。界面脚本首启和重载改为显式等待首页就绪，离线故障样例 REVIEW 与截图通过，见 work/ui45-installed.png、work/desk.png。个人模型检查使用本地替身。未替换已安装版本，未上线。
- 下一项：让巡检结果跨页面可找回，关联原计划与失败证据，再做独立用户复测。W4.UI.8、W4.UI.9 及 ERP 条件保留。

<a id="w4studio"></a>

## 2026-12-16 · W4.UI 双端巡检与独立应用复核

[试用步骤](ui-testing.md) · [共享面板](../packages/features/ui-studio.tsx) · [客户端验收](../drivers/gui/tests/test_ui_client.py) · [独立样本](../scripts/check-ui-app.py) · [决策](adr/0020-ui-client.md)

Windows 开发机。Web 和桌面构建、共享组件检查、亮暗样式检查通过。work/TestOS-Setup-1797404089428419500.exe 安装、升级回滚自检及对应便携包的 check_ui、check_native、check_personal 通过。桌面巡检截图 work/ui45-installed.png。Web 构建页使用隔离登录响应，临时本地网络权限首次拒绝，授权后真实配对、运行与截图通过，见 work/ui45-paired.png。未部署网站。首次模拟模型因响应长度不明超时，修复本地替身后验证图片请求，未调用真实模型。

pytest drivers/gui/tests tests/unit/test_performance_series.py 启用真实 Chromium 共 72 项通过，Ruff、mypy 191 个源文件通过。模型替身验证只发送指定图片、模型变化拒绝；自动化信号验证同范围复测与重复拒绝。真实模型待用户批准调用；真实 Codex、WorkBuddy 需分别在授权应用中修复并核验新旧报告。

独立验证使用 npm install --prefix work/ui-independent --ignore-scripts swagger-ui-dist@5.17.14 后执行 scripts/check-ui-app.py。修正样例服务器的 UTF-8 声明后，HTTP 发行文件自动发现成功，四个环境均完成一个展开还原，12 个控件实例验证 4 个。work/ui-independent/reports/658664b62bde4cb6a1708ce32debc4bd 仍因跨来源拦截 INCOMPLETE。同目录加 isolated- 前缀的隔离报告使用相同静态文件，四次验证无告警。未访问业务接口，未对 ERP 发起流量。复杂业务流程、独立真实登录与外部 Agent 仍待验。


<a id="w4uitour"></a>

## 2026-12-16 · W4.UI.2–10 本地受控 UI 巡检

[使用和复现](ui-testing.md) · [决策与兼容性](adr/0019-ui-tour.md) · [驱动](../drivers/gui/src/testos_gui/tour.py) · [规则](../packages/kernel/src/testos_kernel/ui_review.py) · [命令](../apps/cli/src/testos_cli/ui_tour.py) · [验收测试](../drivers/gui/tests/test_ui_tour.py)

Windows 开发机，Playwright Chromium、Firefox 和 WebKit，1366×768、390×844 CSS 视口，亮暗主题，axe-core 4.10.3。每版 12 组、两个离线页面、24 个页面实例。每版初始控件共 36 个实例，验证 12 个折叠控件；其余 24 个导航链接只记录目标和遍历关系，没有点击验收。移动视口不是移动真机。无独立项目或 ERP 验收。

| 版本 | 本机 work/ui-final/ 下运行目录 | 结果 |
| --- | --- | --- |
| 基准 | tour-6ae74921a21940878987abb221d0424e | OBSERVED，12 次已批准操作符合预期 |
| 故障 | tour-342610c2467644f4afd600a53b605614 | REVIEW，12 次展开失败，24 页出现视觉变化，12 页有脚本异常 |
| 恢复 | tour-4a54d0c2548b4917909c90ee5df459b5 | 同一计划及基准，原现象在本范围内未复现 |

每个目录保留 report.html、plan.json、tour.json、agent.json、图片与 manifest.json。故障版报告 72 张图片在两种报告宽度下可解码且无横向溢出。首次基准暗色链接对比度不足，修正样例后重建基准。横向溢出未必改变可见像素，另加 60 px 标题错位才验证图像比较。初次模拟模型缺少下一步建议被拒，修正测试返回格式，保留越界引用拒绝测试。

- .2–.5 限于精确登记的 GET 路径、初始状态与批准的原生折叠和弹窗。ui-1 包含 UI-001 至 UI-015 及控制台事件。复杂组件只生成待确认方法。未测不能作为通过。涵盖导航循环、深度、范围、缺引擎、遮挡、持续加载标记、弹窗和视觉证据损坏等，未逐条证明规则在不同真实项目上的误报率。
- .6、.7、.10 已验证上述环境矩阵、截图及不可比路径。没有证明跨机器字体一致、登录态业务流程或移动真机能力。
- .8 诊断仅处理聚合指标；通过模拟服务校验权限调用顺序、配额、最小输入和证据引用。真实服务由用户此前决定暂缓，待允许配置和调用后检查结果与证据一致性。未上传截图。
- .9 只用测试替身写入修复信号，确认一次同范围复测与原失败保留。未启动编程 Agent。待独立客户端读取反馈、修改本地应用并触发复测，核对真实改动与两次记录。
- 设置 TESTOS_RUN_GUI_INTEGRATION=1 和项目 PLAYWRIGHT_BROWSERS_PATH 后运行 python -m pytest drivers/gui/tests tests/unit/test_performance_series.py -q，70 项通过。Ruff 通过，mypy 187 个源文件通过。CLI 和本地 HTML 报告交付，未改桌面或 Web 页面。W4.3 仍等待 ERP 环境确认。

<a id="w4ui1"></a>

## 2026-12-16 · W4.UI.1 本机单页采集验证

[用法与边界](ui-testing.md) · [命令](../apps/cli/src/testos_cli/ui_inspect.py) · [驱动](../drivers/gui/src/testos_gui/inspection.py) · [正反例](../drivers/gui/tests/test_ui_inspect.py)

Windows、仓库 Python 环境、Playwright Chromium。设置 PLAYWRIGHT_BROWSERS_PATH 指向 work/browsers、TESTOS_RUN_GUI_INTEGRATION=1 后执行 python -m pytest drivers/gui/tests -q，34 项通过。Ruff 与 mypy 通过。内置样例 work/ui/ui-de40f619c2a64ecd85960108d13d0216/report.html 捕获脚本异常、控制台错误、404、损坏图片及横向溢出，REVIEW 符合预期。离线正常页无告警。回环测试验证预算、受限请求、连接中断、遮挡、内容最小化及证据校验。

初跑发生连接重置、额外脚本请求及拦截次数偏差。测试服务器改用 HTTP/1.1 和明确响应长度，旧静态页限制脚本；本机观测到 local.adguard.org 脚本注入，未放宽运行授权。阴性对照使用离线文档，跨来源与写请求分别验证。事件不能等同缺陷计数。

尚未验证独立应用、全站探索、业务判定、真实模型或客户端界面。下一项 W4.UI.2 在确认范围内建立导航与状态地图。ERP W4.3 按用户要求等待环境协调，未对 ERP 发起流量。

<a id="w42"></a>

## 2026-12-16 · W4.2 本地多轮性能对比通过

Windows 本机 k6，2 VU，3 对交替执行，独立只读会话。6 次单次验收全部通过，订单查询各轮 P95 中位数从 27.14 ms 升到 126.79 ms，超过允许增幅 10%，HTTP 和流程失败率均为零，最终 BLOCK 符合注入延迟的预期。首次实验错误使用 VERIFIED 标签，已改为 LOCAL_FIXTURE 并重跑。以本地 work/w42/orders-4bf3671e49ae42aabfd727d6bbd2d32e/ 的 plan.json、comparison.json 和 report.html 为准。[复现方法](test-drivers.md) · [判定设计](adr/0017-performance-series.md)。

[多轮专项](../tests/unit/test_performance_series.py)、回归比较、采样和内核共 59 项通过。Ruff、mypy、两端前端构建和共享界面检查通过。浏览器检查先出现同名文本定位歧义及驱动弹窗圆角像素差异，改为定位表格单元、单独核验圆角并对页脚逐像素比较后通过。Web 与桌面前端用固定样本检查导入、退化值、亮暗主题（work/w42-*.png）。未打包试用新 EXE，未调用真实模型，未运行外部流水线。

W4.3 仍待环境负责人确认多会话授权、隔离账号、业务判据、负载上限和恢复方式。外部版本切换由流水线负责。

<a id="w41"></a>

## 2026-12-15 · W4.1 本地多步业务采样

Windows、Python 3.12、k6 2.4.0。使用[只读会话用例](../drivers/k6/tests/test_session.py)和[测量判定用例](../tests/unit/test_workflow_sampling.py)。首次三组均计划 2 VU，实际参与流程的只有 1 VU，原检查把多轮不同 Cookie 当作充分证据。修正初始负载后，正常、身份错配和身份缺失三组均观察到 2 VU，正常组流程失败率 0，另两组为 100%，三组 HTTP 失败率均为 0。模拟缺少参与编号、参与人数不足或流程数不足时不作通过判定。

[适配器 0.4.0](test-drivers.md) 新增可选门槛，经场景 API 配置，未改客户端表单。旧绑定按[兼容方案](adr/0016-workflow-sampling.md)处理。修正 uv 工作区误收非 Python 客户端与共享包的问题，离线锁文件检查、Ruff 和 mypy 均通过。

本机记录在 work/w4-verify.txt（初始 3 项失败）、work/w4-fixed.txt（修正后 59 项通过）、work/w4-repeat.txt（扩展组两项无法创建临时目录）、work/w4-final.txt（使用常规 Windows 临时目录后 66 项通过）。复验时设置 K6_BIN、PLAYWRIGHT_BROWSERS_PATH、TESTOS_ERP_E2E=1 和 K6_NO_USAGE_REPORT=true，执行以下命令。

```powershell
uv run pytest drivers/k6/tests packages/kernel/tests packages/contracts/tests tests/unit/test_workflow_sampling.py tests/acceptance tests/unit/test_order_lab.py -q
```

当前仅验证本机流程参与度，没有测量独立账号数、同时在途请求或客户容量。下一项 W4.2 固定计划复跑与版本比较。W4.3 需要项目负责人确认授权环境、账号、负载、阈值和恢复方案。

## 2026-12-15 · Phase 4 启动

按用户决定暂缓 A3.3 和 A3.5，保留 Codex 项目，先做 W4.1 本地多步业务测量。以下为历史记录。

<a id="a3-1215"></a>

<a id="a34-disconnect"></a>

## 2026-12-15 · A3.4 解绑通过，A3.5 本地回归通过，阶段保持开放

Windows，Python 3.12.11。核对[第三轮真实检查](#a34-real)原编号后，对三个 A3 WorkBuddy 试用项目分别执行 testos disconnect。三处状态均为 DISCONNECTED，当前结论为空，项目配置无 TestOS 命令。原有三个 Stop 和一个 PostToolUse 调用均被拒绝。比较解绑前后文件摘要，六份历史记录、原始回执、报告、验收规则和实现均未改动。早期两轮未通过仍计入试用历史。

### 本机验证范围

- 默认 pytest 收集 343 项，313 项通过，30 项按环境跳过。按用例名称对照补跑记录，所有 343 项均有通过结果。保留 pytest-asyncio 和 Starlette 的弃用提醒。Ruff 全仓、mypy（177 个源文件）、Web 类型检查及生产构建均通过。
- 使用独立 PostgreSQL 18 临时数据库并迁移到 head，配套 Chromium、k6 和仅监听回环地址的参考服务。按 CI 指定 TESTOS_DATABASE_URL、TESTOS_RUN_INTEGRATION、TESTOS_TARGET_URL、TESTOS_RUN_GUI_INTEGRATION、K6_BIN 和 PLAYWRIGHT_BROWSERS_PATH。pytest tests/integration drivers/gui/tests drivers/k6/tests/test_session.py 共 46 项通过，其中 27 项补齐默认跳过。开启 TESTOS_ERP_E2E 后 pytest tests/unit/test_order_lab.py 三项通过，新增一项，使用本机样例。
- 两项 tests/e2e 首次在“保存场景”按钮禁用时超时。全新隔离环境需要先在临时租户登记本机执行节点、连接 k6、完成自检并启用。确认 READY 后，用临时账号、本机 API、Worker、Web 和参考服务开启 TESTOS_RUN_CONSOLE_E2E，原两项用例重跑通过。临时服务已关闭。未调用客户 ERP 或外部模型。
- 本机未入库的日志位于 work 下，分别为 a3-full-1215.txt、a3-integration-1215.txt、a3-order-1215.txt、a3-e2e.txt（首次失败）、a3-e2e-ready.txt（复测）。

### 尚缺的验收证据

A3.3 的 Codex 试用项目目前只看到初始化的 manual / BLOCK。用户需在该项目的新会话审核 Hook 并触发一次[试用](agent-quickstart.md)。维护者核对原始失败、同会话提示、同策略复测、重复事件和解绑后再评审 A3.5。自动化协议用例和 WorkBuddy 结果不能替代这项验证。

<a id="a34-real"></a>

## 2026-12-15 · A3.4 WorkBuddy 桌面端真实编辑反馈通过，解绑待验

Windows 独立试用，按[编辑反馈步骤](agent-quickstart.md#workbuddy-desktop)操作。客户端回复的两个编号与本地历史一致。18:36:33 首次编辑触发 PostToolUse，检查 `6ae2b7906afb46f499b5faade6d17a08` 为 BLOCK，输入 10000 分，预期 false，实际 true。18:36:40 第二次编辑触发 PostToolUse，检查 `3b697144e5474e4f986929250e848b7c` 为 PASS，failure_id 指向前次失败。两次策略指纹一致，快照不同。Git 仅显示 checkout.py 的参数重命名与比较符修复。结束事件命中重复记录，历史仍为一次手动初始化和两次自动检查。只读查询为 CURRENT / PASS，保留接入现场待解绑核验。

仅确认本次固定规则的反馈、修复和复测。该样例已公开预期，不能推断独立缺陷发现率。Codex 真实会话及阶段评审仍待完成。

<a id="a34-edit"></a>

## 2026-12-15 · A3.4 编辑后立即反馈，真实会话待验

WorkBuddy 桌面项目显式开启反馈后，在 Edit、Write 或 MultiEdit 完成时以 PostToolUse 追加反例和本次检查编号。Stop 保留兜底检查。CLI 与显式绑定项目的 MCP 状态工具返回 checked_at_event，可区分具体检查来源。旧项目未迁移，先前真实 BLOCK 编号保持不变。

Windows 本机运行下文同一组八个测试文件，45 项通过。Ruff 相关检查和 mypy（177 个文件）通过。[新增协议用例](../tests/unit/test_agent_hook.py)覆盖事件筛选、重复 Stop、失败期间限一次提示、同策略关联复测、解绑保留其他 Hook。模拟事件无法证明桌面端把内容交给模型。

[新版独立试用](agent-quickstart.md#workbuddy-desktop)初始只有 manual / BLOCK。用户在 WorkBuddy 新会话中触发后，由维护者对照模型回报的编号和实际检查历史。还需确认仅修改实现、同策略复测、未额外提示、重复事件及解绑。未完成前 A3.4 保持开放。

<a id="a34-desktop-stop"></a>

## 2026-12-15 · A3.4 桌面端对照触发成功，自动修复未通过

Windows 上按[桌面端对照步骤](agent-quickstart.md#workbuddy-desktop)使用独立目录和 `.workbuddy/settings.local.json`。18:17:14 WorkBuddy 在回答结束时启动 TestOS。18:17:18 检查 `401d8b785bfe4197aeaf5206f1388314` 记录 workbuddy / BLOCK，输入 10000 分，预期 false，实际 true。客户端处理了失败原因，随后明确记录不继续对话。状态查询为 CURRENT，回执为 CHECKED，无修复或复测记录。未手动补跑、修改试用代码或解绑。

此结果仅证明该次桌面会话触发和客户端收到反例。继续请求不等于模型已接收。维护者需验证客户端支持的反馈方式，再由用户在同一对话验证修复、按原规则复测和解绑。人工提示后的修复单列，不能计为自动继续。

## 2026-12-15 · A3.4 首轮真实会话未通过

WorkBuddy 已在目标目录重命名参数，保留原比较符。项目日志显示 Stop 执行了内置插件，未见 TestOS 命令。TestOS 只保留初始 manual / BLOCK，代码变更后状态为 STALE，无当前结论或客户端回执。尚不能断定原因是路径、权限还是客户端策略。

新增[仅供隔离试用的目录对照](agent-quickstart.md#workbuddy-desktop)，默认配置不变。桌面版对照项目初始为 manual / BLOCK，待用户在新会话中触发，维护者复核回执和原始失败。Windows 下 test_agent_hook、test_start 和 test_agent_status_mcp 共 17 项通过，含模拟 Stop。A3.4 尚未验收。

## 2026-12-15 · Phase 3 本地协议验证

用户批准提前开始 A3，L2.8 的独立试用仍未完成。正式盲测和个人真实模型依旧待验。下方旧阶段判断均为当时记录。

- A3.1 在 Windows、Python 3.12.11 下，CLI、Stop 和显式绑定项目的 MCP 共用当前状态与证据检查。首次 MCP 查询卡在 tools/call，限时复现后将 Git 的标准输入与协议管道隔离。原 SDK 客户端和独立 JSON-RPC 子进程均已复测通过。见 [状态查询用例](../tests/unit/test_agent_status_mcp.py)。
- A3.2 使用隔离项目和模拟 Stop 消息，分别验证两种协议的失败提示、重复事件、失败编号关联、原记录缺失、更新代码、接入变更及解绑重连。另核验固定回归、补充样例及变异计划。重跑测试套件仍须经过原审批路径。详见 [接入测试](../tests/unit/test_agent_hook.py) 和 [证据有效期](adr/0015-agent-evidence.md)。
- A3.3–4 两个全新试用项目初始均为 manual / BLOCK，没有收到客户端事件。旧试用目录只找到手动记录。用户需在真实客户端检查并启用项目配置，在独立会话中触发。维护者按[试用指南](agent-quickstart.md)核对反馈是否送达、是否需要人工继续、修复范围、相同策略下的复测编号、重复事件和解绑。不得提交会话原文。A3.5 等待两端证据。

本次仅运行以下八组专项测试，42 项通过。Ruff 相关检查和 mypy（177 个源文件）通过。未运行全仓回归或生产环境测试。

```powershell
uv run pytest tests/unit/test_agent_hook.py tests/unit/test_agent_status_mcp.py tests/unit/test_start.py tests/unit/test_local_acceptance.py tests/unit/test_project_center.py tests/unit/test_project_review.py tests/unit/test_runtime_review.py tests/unit/test_static_review.py -q
```

<a id="l2-review-1215"></a>

## 2026-12-15 · 进入 Phase 3 前复核

**验收决定为保留 Phase 2。** L2.1–7 本机检查通过，L2.8 未取得独立试用记录。需要未参与开发者在无开发工具和密钥的干净 Windows x64 上使用 WebView2，记录从打开程序到可操作及看到报告的时间，分别对照 30 秒、3 分钟目标。还要解释样例、导入可信项目、复测和核对恢复。填写[空白表](l2-windows-trial.md)后评审。真实模型按用户选择暂缓。Phase 1 的独立盲测仍另列。

- 候选 1797306878170879900，安装包 SHA256 为 03D9F2555E37C18AE423233B032065F028F78B0D02207EBA971B20D45AD026DF。仅本机，未签名、未提交发布。打包目录与源码 bridge.py 校验一致。
- 原安装验证使用同一包模拟 prior 和 latest。这次另在临时目录调用 1797300364649880700 与新包各自的安装逻辑，核对主程序、运行桥接文件哈希与两个快捷方式的目标，运行 check_native.py 分别打开当前和上一版本及团队回环窗口。未操作真实开始菜单，未验证实际用户数据迁移。
- 保留失败记录。原候选 1797305447162581200 和旧包从较深目录运行 --smoke 均返回 2。复现为 project_engine.save_scan 写入 scan 文件时 Windows 路径过长。常规存储路径下同一包 UI 与个人模型检查通过。新包仅对原生自检证据目录使用 Windows 扩展路径，保留授权和证据归属校验。重复深目录安装和自检成功，报告路径 264、271 字符。本项不证明任意项目或第三方工具支持超长路径。
- check_ui.py 新增无账号、无模型的样例确认执行，验证 BLOCK、test_retry.py，刷新桌面前端后从历史核对相同报告和计划 ID。check_personal.py 以临时用户目录、最小 PATH 验证进度、凭据、确认、模拟规划与诊断及离线报告。本机桥接与识别耗时 1.53 秒，样例报告 8.97 秒，不计人类操作、安装或完整窗口启动时间。
- 共享源码检查和跨端明暗主题检查通过。Ruff、全仓 mypy 177 个源文件、Rust 原生单测 1 项通过。单独对桥接做类型检查时缺内核类型路径，补全 MYPYPATH 后通过。默认 pytest 304 通过、30 跳过、1 警告。浏览器首次使用系统默认目录 5 项失败。指定仓库 work/browsers 及 work/tools/k6 内的配套版本，开启 TESTOS_RUN_GUI_INTEGRATION 和 TESTOS_ERP_E2E 后，浏览器、会话与本地订单用例 10 项通过，其中 1 项与默认组重叠。合计 313 项不同用例通过、21 项未跑，涉及独立数据库和本地登录服务等集成。

<a id="shared-pages-1215"></a>

## 2026-12-15 · Phase 2 公共页面与交互验收

Windows x64 候选 1797305447162581200。安装包 SHA256 为 E6F296B3DE744ED57C09FB35F5B49486EBD03A403F6B842A4961F21AE606CE6D。[共享边界与复验命令](adr/0013-shared-ui.md) · [源码审计](../scripts/check-shared-ui.cjs) · [跨端回归](../apps/desktop/check_web_models.py)。

- 扫描 Web 39、桌面 16 个 TypeScript 源文件，发现两端直接使用 22 个共同功能组件。折叠空白后未发现跨应用完全相同、长度至少 120 字符的 JSX 块。保留的同名样式类主要用于链接、按钮、提示、操作栏和平台菜单。这项检查无法识别所有语义重复。
- 两端编译与构建通过。Edge 对照 40 处元素的明暗主题样式，验证命令搜索、最近项目与未选项目入口、任务、资产、驱动详情、运行历史、证据、模拟诊断、报告、主题、权限与设置。1100 像素宽度下验证助手拖动、键盘调宽、收起和恢复。修复了桌面项目卡片样式覆盖、窄屏助手被裁切、无计划时显示复测操作和诊断标题重复。
- 首轮驱动样例缺少 settings，补全后重测。两端弹窗内容高度不同，直接截取按钮和对齐整数坐标均未能得到相同像素。保留自然布局截图，额外在相同弹窗尺寸下核对整个页脚，两种主题均通过。未做全页像素等同判定。
- 本机临时安装、升级、回退、打包桥接、原生与团队窗口、离线报告和隔离模拟模型通过。样例报告单次 7.83 秒。未调用真实模型、未发布，未以 UI 验收代替独立试用。当前唯一待验入口仍为 L2.8，需独立试用者在干净 Windows 上记录首次启动和取得报告的用时及问题。

<a id="shared-ui-1215"></a>

## 2026-12-15 · Phase 2 共享界面复核

Windows x64 本地候选 1797302842257587600，安装包 SHA256 为 77C2911FFB1062AEBECCCD7E09F9FB8859005C8D2633D4542065814AD29A53A7。[迁移边界与复验步骤](adr/0013-shared-ui.md)。

- Web 生产构建、桌面类型检查与打包通过。Edge 对照两端构建，检查 13 类元素在两种主题下的计算样式、Web 设置权限与三档宽度。仅比较指定属性，未做整页像素等同性判定。首次脚本因浏览器上下文不能复用中断，改用显式上下文后完整通过。
- 临时安装升级与回退、check_ui.py、check_native.py、check_personal.py 均通过。个人模型使用本机模拟服务，样例报告本机单次 7.50 秒。未调用真实模型，未更新线上版本。
- 仍停留在 L2.8。待独立试用者在干净 Windows 上记录首次启动、首次报告用时与遇到的问题后再作阶段验收。

## 2026-12-15 · L2.8 选测修复复核

Windows x64 候选 1797300364649880700，安装包 SHA256 为 8CB1219CFAC4A3B07504A1D02C17465D1BDEAB74FFB370BC7498F22D6FDA91E7。[设计与回退](adr/0014-suite-resources.md) · [回归用例](../tests/unit/test_suite_resources.py)。

- 用打包桥接选择项目 .venv 生成全仓计划，67 个入口，需求提取达到上限，未声称 67 个入口全部经 EXE 执行。在独立目录按新计划复制原两项及其声明文件并保留目录结构，使用仓库 testos.suite.json。支付验收 3 项、Agent Hook 6 项，两轮均通过并回读一致。此前失败保留在原记录中。
- 本机证据在用户文档 Codex/TestOS-L28-1215/repair 下的 full-plan.json、isolated-plan.json、packaged-report.json 及 regression.txt。全仓 pytest 启用本地 Chromium、k6 会话和 ERP 示例，313 通过，21 跳过，1 警告。未启用独立数据库等集成。Ruff、mypy、桌面类型检查、桌面 UI、原生窗口与临时安装升级回退检查通过。
- 真实模型依用户选择暂缓，仍须独立试用者在干净 Windows 完成 L2.8，未转段。

## 2026-12-15 · L2.8 前置验证

[本机复核与未判定项](local-validation-20261215.md) · 新候选 1797299383020846300 增加收集失败与缺失文件提示。启用本地驱动回归 304 通过、21 跳过。保留独立试用待验，暂缓真实模型及发布。

## 2026-12-15 · L2 共用界面候选版

Windows x64 构建 1797297988667407000。安装包 SHA256 为 1B4E7BA526B8748711D79D9C009DC4CAD1943C3B7D8E517FE94453E6A98C3517。共享组件与保留差异见 [ADR 0013](adr/0013-shared-ui.md)。

Web 生产构建、桌面类型检查和打包、Ruff、mypy 通过。check_web_models.py 验证模拟权限及两端亮暗主题样式，Web 验证 390、820、960 像素布局。check_ui.py 验证本机模型及桌面操作，check_personal.py 的离线样例 7.99 秒生成预期阻断报告，check_native.py 和临时安装、升级及回退快捷方式检查通过。使用模拟服务，未验证真实计费模型或线上环境，未完成 L2.8。下一项仍由独立试用者在干净 Windows 机器完成 [试用记录](local-pilot.md)。


## 2026-12-14 · Phase 2 本地候选版

[唯一清单](../TASKS.md) L2.1–7 已做本机范围验证，L2.8 保持待验。详见[试用步骤](local-pilot.md)及[安装与数据边界](adr/0012-personal-desktop.md)。Phase 1 正式盲测暂存，未认定通过。

Windows x64 构建 1797255168335273200，安装包 SHA256 为 3877F9AD2B9E1CD3794D2A49BE9DA00757EDDBBC0531493F1A2C9C8249A459F4。

- 默认 pytest 294 通过、30 跳过。另设 TESTOS_ERP_E2E、TESTOS_RUN_GUI_INTEGRATION、K6_BIN 和浏览器路径，订单样例、浏览器和 k6 会话组 12 通过，与默认组有交集。Ruff、mypy、桌面类型检查通过。外部数据库等集成未运行。
- 用打包目录作参数运行 apps/desktop/check_ui.py 和 check_native.py。Edge 自动化覆盖初次试跑、添加和删除模型、审批、报告和诊断入口。原生冒烟覆盖本机执行和模拟团队窗口。
- apps/desktop/check_personal.py 在临时配置和仅含 System32 的 PATH 下验证离线 BLOCK 报告、进度读写及清理、配置切换、密钥保护、修改地址、预览过期、原文规划、无效证据拒绝及整数补测草稿。使用回环协议替身，未验证真实供应商、模型效果或此次生成草稿的执行。
- 安装包 --verify 在临时目录以相同载荷模拟两版安装、重复运行和回退快捷方式。核对安装副本主程序哈希后再次运行 check_personal.py，启动桥接至扫描完成 1.11 秒，至样例报告 8.44 秒。无用户点击时间。未验证跨真实历史版本升级、全新系统、人工试用或签名分发。

## 2026-12-14 · 公开项目验证收尾

[公开项目报告](public-validation-20261214.md)记录一项真实异常和三项人为变异。日程原版与恢复版各 4/4 次阻断，修复对照 4/4 次通过。价格四组输入与四种版本共 16 个组合复跑一致。无正式独立增益结论。用户确认暂缺独立交接资源，正式 V1 等待交接。

## 2026-12-14 · V1 公开样本接入复测

Windows Python 3.12，沿用 [Scheduler 196832f](https://github.com/llazzaro/django-scheduler/tree/196832fc37d016163badddbd5646b302d61e592c) 和 [Oscar 4.0 官方价格测试](https://github.com/django-oscar/django-oscar/blob/4.0/tests/integration/core/test_prices.py)。外置环境由 --python 指定。项目中心分别重复通过 177 和 6 项。Oscar 发行包排除工厂辅助文件后没有可执行测试，单独运行的官方文件不代表整库。人工价格补测仍为 INCONCLUSIVE，现能定位 TypeError 与空值运算。详见[使用边界](project-center.md)。

默认 pytest 294 通过、30 跳过，Ruff、mypy、桌面类型和界面回归通过。[新增测试](../tests/unit/test_native_project.py)覆盖环境变化、异常、跳过与模拟 AI 草稿。未验真实模型、外部数据库、双客户端、生产环境或独立盲测。

## 2026-12-13 · 审计快照

**审计当时为 Phase 1，V1 等待独立材料，未转段。** [唯一执行清单](../TASKS.md) · [本轮审计、能力账本与复核](audit-20261213.md) · [实验条件](benchmark.md)。本地默认 290 通过、30 跳过。ERP 组 3 通过，浏览器与 k6 组 9 通过，组间有交集。以下各试验数字按原验证范围保留。

[本地 CLI 验收试验](adr/0011-independent-checks.md) · 新增需求匹配、AI 用例导入和一次修复复测。真实 Codex 合成试验两组各发现 2/2，正常样本各通过 1/1，新增发现 0。双客户端仅验证 Hook 协议，未完成真实客户端联调、TestOS 在线模型端到端或独立盲测。

[Alpha 20261213](local-pilot.md) · [同站点会话](adr/0010-desktop-session.md)、首页快速执行、候选需求选择、人工交接与合成基准。默认 pytest 287 通过、30 跳过，临时 PostgreSQL 与 k6 组 16 通过、7 跳过，浏览器、AI 工作流和样例 ERP 组 33 通过，各组有交集。桌面交互、同窗切换与模拟会话传递通过。未验证真实线上账号、付费模型、独立 Agent 盲测、签名更新和跨机生产发布。

[同窗与同步](adr/0009-desktop-sync.md) · 桌面同窗切换和离线草稿已本地验证。[隔离联调](../apps/desktop/check_cloud.py)覆盖三类资产、版本冲突、AI 任务列表、节点心跳、状态模型对比和错误回传拒绝。生产部署、真实模型和跨机器长时运行未验证。

[桌面与团队工作空间](adr/0008-team-workspace.md) · 本地主页、应用栏和证据标签复用 Web 样式。团队功能在线使用。原生窗口验证见 [check_native.py](../apps/desktop/check_native.py)，不覆盖线上登录或服务端任务执行。

[Windows 桌面端](adr/0007-tauri-desktop.md) · 本机 Tauri 原生检查覆盖订单重试、SQLite 链路、静态变异和退款对照。[Edge 界面检查](../apps/desktop/check_ui.py)覆盖执行确认、证据、历史与主题和语言切换。未验证真实模型、全新 Windows 环境或其他操作系统。

2026-12-13 · 工作区快照 · [优先级](../ROADMAP.md) · [统一架构](architecture.md)

“已验证”仅覆盖下表中的测试条件。历史设计中的完成时间和演示记录不代表生产能力。新增能力请同时更新验证入口和未覆盖项。

| 能力 | 代码和验证入口 | 已有范围 | 下一处缺口 |
| --- | --- | --- | --- |
| 实测链路和智能补测 | [工作台](project-center.md)、[采集](../apps/cli/src/testos_cli/observations.py)、[补测与等待验证](../tests/unit/test_desk_ai.py) | Python 模块与 SQLite 授权、HTTP 尝试、Node 加载、单参数整数补测、显式等待一次复测 | 本地替身及外部生成用例导入已验证，真实客户端自主编辑和分布式归因尚未验证 |
| 本地项目中心与回归 | [使用说明](project-center.md)、[选测](../apps/cli/src/testos_cli/project_impact.py)、[复测](../apps/cli/src/testos_cli/project_suite.py)、[测试](../tests/unit/test_project_center.py) | 项目索引、依赖链、Git 变更、历史风险、隔离副本重复执行、只读 Hook、待确认需求草案 | 仅静态依赖、有限文件数，未覆盖团队环境与完整模型评测 |
| 运行时变异与修订 | [范围及试验](runtime-mutation.md)、[执行器](../apps/cli/src/testos_cli/runtime_review.py)、[跨语言测试](../tests/unit/test_runtime_review.py) | pytest、Node 24、受控补测草案、只读 Hook 与固定断言复测 | 仅本地 CLI，未测真实模型及客户端自动触发 |
| 静态变异与判定来源 | [操作说明](project-review.md)、[变异内核](../packages/kernel/src/testos_kernel/mutation.py)、[回归用例](../tests/unit/test_static_review.py) | 单参数整数表达式、AI 原文定位、方法缺口提示、静态计划 Hook 复核 | 通用运行时变异、真实客户端与模型联调待验证 |
| 从成对断言补测 | [提取器](../apps/cli/src/testos_cli/sequence_pairs.py)、[对照测试](../tests/unit/test_sequence_pairs.py)、[验证记录](project-review.md) | Python 序列与迭代器的边界一致性，固定回放，跟踪差异消失及重现 | 仅支持受限语法，外推差异需人工确认 |
| 通用验收描述 | [共享契约](../packages/contracts/src/testos_contracts/verification.py)、[契约测试](../tests/unit/test_verification.py) | 本地计划描述和 Worker 报告共享五维字段 | 未合并调度器，旧报告不回填 |
| 本地独立验收 | [适配器](../apps/cli/src/testos_cli/verification.py)、[验收入口](../apps/cli/src/testos_cli/accept.py)、[支付回归](../tests/unit/test_acceptance_plan.py) | ERP、支付回调、受限整数谓词，保留审批摘要和复测 | 新意图仍需接入匹配、预览和报告逻辑 |
| ERP-017 | [场景](../examples/erp/README.md)、[真实回归](../tests/unit/test_order_lab.py) | 隔离订单、浏览器、HTTP、k6、SQL，对账和清理；P95 仅观察 | 参考业务，不能外推到客户 ERP 或性能达标 |
| 性能与浏览器 | [Worker](../apps/worker/src/testos_worker/service.py)、[第三方驱动测试](../tests/unit/test_driver_registry.py) | 原生场景、绑定和判定保留，结果附范围描述 | 多用户登录协议和业务阈值需按目标验证 |
| 有效性 | [整数规则内核](../packages/kernel/src/testos_kernel/strength.py) | 整数边界、比较符变异、反例 | 已有受限状态探索和变异试验，通用有效性与独立盲测待验 |
| Agent 和 AI | [项目 Hook](../apps/cli/src/testos_cli/agent_hook.py)、[意图接口](../apps/api/src/testos_api/independent.py) | 受控调用、固定复测、反馈文件 | 真实双客户端闭环与独立增益未证明 |
| 本地产品 | [启动菜单](../apps/cli/src/testos_cli/start.py)、[现有运行方式](local-runtime.md) | 开发环境可用，工作台有服务和数据库依赖 | 已有 Tauri 便携原型和离线示例，干净机器免开发环境及新手独立复测待验 |
| 设备和团队接入 | [受限同步](adr/0009-desktop-sync.md) | 已试做同步和有限状态机节点 | 未验证通用物理设备、分布式压测或公开托管 |

## Phase 1–4 首轮试验

[操作说明、计分与边界](local-pilot.md) · [状态验证内核](../packages/kernel/src/testos_kernel/machines.py) · [校准实验](../apps/cli/src/testos_cli/model_lab.py) · [离线窗口](../apps/desktop/src/main.tsx) · [Hook 测试](../tests/unit/test_agent_hook.py) · [会话测试](../drivers/k6/tests/test_session.py)

- 独立验收增加 JSON 状态模型，支持项目规则固定和原计划复测。六项合成缺陷的检出数与四步穷举相同。仍需独立盲测。
- Windows 便携原型支持本地模型项目、内置示例、SQLite 历史。构建机上隔离启动已验证，陌生人和纯净虚拟机尚未验收。
- 双客户端 Stop 协议子进程测试已覆盖模型变更、反馈、去重和解绑，未替代真实客户端。
- k6 多步场景新增同一迭代内 JSON 身份一致性检查，真实回环服务已验证。未开展客户压力测试。

## 陌生项目接入

[试验结果与使用说明](project-review.md) · [扫描](../apps/cli/src/testos_cli/project_scan.py) · [执行](../apps/cli/src/testos_cli/project_engine.py) · [回归](../tests/unit/test_project_review.py)

已接入普通文件夹、Python 文档样例与受限边界生成、固定复测、项目证据历史、两种只读反馈适配器。两个公开源码包共 137 条检查，136 条一致，1 条推断边界待确认。真实模型、实际双客户端会话和正式盲测未验收。

## 本地复核

在已安装工作区依赖的项目根目录执行：

~~~powershell
uv run --no-sync ruff check .
uv run --no-sync mypy packages apps drivers testing
uv run --no-sync pytest -q
~~~

已安装 Chromium、Playwright 和 k6 后单独打开真实 ERP 检查。默认仅使用本地 SQLite 和内存缓存，不设置外部数据库或缓存环境变量。

~~~powershell
$env:TESTOS_ERP_E2E = "1"
try { uv run --no-sync pytest tests/unit/test_order_lab.py -q }
finally { Remove-Item Env:TESTOS_ERP_E2E }
~~~

通过条件为基线通过、候选拦截、预置对照通过，库存依次为 92、83、92，账差为 0、89100、0 分，候选和对照共享计划且原始失败可读。运行环境不足的跳过项须单列。完整测试能力对照须按[实验设计](benchmark.md)另行执行。
