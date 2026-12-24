# ADR 0063 · 受控浏览器检查和服务端分配键的文本记录

2026-12-22 · Phase 4 · W4.P4 / P9，沿用 P7、P8。限定本机验证。[命令与边界](../local-form.md#browser-case)

## 依据

旧版数值表单依赖预先指定的新键、表单 ID 和独立数字指标。Flaskr 的主键由数据库分配，原生文本表单不提供这些条件。保留原数值流程及其首次未执行的记录，新增可独立核对的文本检查，复用项目存储、浏览器探测、审批指纹、受管副本、工具审计和恢复。测试工具不能自行声称一个未知网站允许写入。

## 决策

- `browser-case/1` 仅接受项目负责人明确给出的公开字段映射、角色、例子键、入口、可选中间页和允许的操作路径。测试样例必须是虚构的，使用专用副本。适配器负责应用的本地传输与测试会话。业务站点路径、登录和结果表均由项目方配置。适配器和依赖仍是可信任的本机代码，指纹只固定入口文件，无法限制其访问其他资源或固定其间接依赖。应用及依赖由操作者单独核验和隔离。
- 第一次批准只探测。浏览器不联网，禁用站点脚本、外部资源与跳转，不把页面正文、会话或原值交给模型。两次工具选择经已有 ToolExecutor 记录。观察范围为新增页和已知样本的编辑页。可选模型只能选择已列出的匿名只读动作或停止。默认离线执行。中间页只允许唯一明确的下一跳，按实际顺序冻结。未识别控件、重复表单、隐藏字段、凭据及读取期间改库均停止。审批范围不随后续页面变化扩大。
- 由相同的控件位置、选择器、长度约束和确定性样本生成可导出的 Playwright 函数及回放动作。历史代码必须与当前生成器逐字节一致。正式回放不载入或执行磁盘脚本。人工核对第二份预览后才分配唯一运行目录、记录批准、独占副本并依次提交。浏览器产生的请求必须逐次匹配方法、页面、字段、数量及内容。仅在获准时为本次新记录单独执行删除。
- 数据以声明的整数主键和文本列为准。新增前后求差集，只接受一个新键。记录每步提交的摘要、目标行摘要、其余行摘要、行数、页面核验及请求轨迹。每次回到列表检查独立样本，并检查新记录的可见文本和链接是否属于同一行。改动后旧样本必须消失。删除后同时核对链接、文本和数据库。只对列出的字段下结论，其他列、其他表、外部服务和登录未覆盖。出现不一致立即停止，证据缺失或恢复失败不得判通过。测试结果不能决定发布。
- 保留原失败、生成代码、来源和工具审计。项目索引只辅助查找，重新执行必须提供来源 ID 和摘要。修复仅适用于位置变化，需要重新检查页面和人工批准执行。约束、判据、数据、页面链路不变，保留原始引用。MCP 仅返回指定运行的判定项和恢复状态，不能生成授权、执行或修改证据。

## 兼容、恢复与回退

既有 form、source、地图及数字报告不迁移。若工作副本标记为待恢复，使用既有 `fixture-reset` 预览并核对，再按摘要恢复。执行中断后不得复用旧批准。可关闭新入口并保留只读结果核验，历史记录目录独立保留。以后改变样本生成、动作或证据语义时需保留旧版读取与渲染路径，重新审批新版本。

## 2026-12-23 · Optional model-directed execution

The original read-only model survey and deterministic replay remain available.
An optional `text-agent/1` draft pins the inspected source, model profile digest,
prompt, synthetic values, operations and maximum turns. The separate execution
approval covers those values and the original browser, adapter, rule and snapshot.
Only pending anonymous fields, a valid submission or stopping are eligible on
each turn. Never follow model-supplied routes or change an approved expectation.
The runner archives ordered observation digests and decisions. Reopening a receipt
reconstructs the offers and verifies the submission history before evaluation.

The first two trial receipts retain their original scope layout. Their live
settings are bound through `assisted.request.model` and `assisted.limit`. New
drafts also identify this mode in the outer model field. No stored approval is
rewritten. To roll back, disable the text draft entry and use the existing
survey and fixed runner with fresh approval. Keep the reader and evidence.
An assisted result cannot become a fixed script export or fixed-plan parent.

## 2026-12-24 补充 · 只读接入草案

允许先通过 `browser-setup/1` 提议 [BrowserRule](../local-form.md#browser-setup)。只读范围指定入口及角色，生成草案时另行指定两条实际链接、公开样本及结果列。通用逻辑不根据页面用词推断权限。唯一空表单与已知编辑样本、完整字段集合和逐列独立值必须一致。相邻标题只用于建议，不能证明可访问名称或保存结果。Agent 仅可在匿名观察中提出对应关系。显式审查生成的规则后才能创建标准检查，原有执行审批保持独立。

使用草案的检查包含可选的 `setup_ref`，验证时回读草案、批准范围、两个工具审计、基线和表单。对旧记录不补写引用。布局修复仍要求另行批准并保留原始失败链接。失败或中断后核对副本并在需要时走 `fixture-reset`。回退时保留证据和读取逻辑，新项目继续使用人工 `browser-survey`。模型建议、局部候选链接和试验成功都不授予写权限。

## 2026-12-24 补充 · 可选本机 HTTP 连接

在现有 `browser-setup` 和 `browser-case` 的范围中增加可选 `site` 配置，绑定 JSON 指纹、回环端口、角色、副本、可选登录与详情页和标签检查。每阶段独立审批，新建内存会话，禁用代理、重定向和浏览器外部请求。原生浏览器负责生成请求，传输层对照后仅向已确认的本机应用发送。登录信息和防伪值不进入 Agent 提议或报告。操作者负责确认服务独占指定副本，不允许第三方副作用。

匿名控件顺序经独立样本匹配后固定。运行证据复核实际填入顺序、提交内容摘要、详情请求轨迹和 SQLite 结果，缺少恢复不得判通过。选中标签判据时分开记录业务和标签结果。只读 Agent 工具不能申请登录或业务执行。仅支持受控原生文本表单。回退时停用 JSON 入口，保留现有读取与证据核验，旧 Python 适配器记录沿用原协议，不改写审批。

### 2026-12-24 · 可选的样本详情读回

启用 `learn_detail` 时保留操作人声明的详情路径模板，预览额外列出样本 GET。详情链接与编辑链接必须唯一且同属一行。每个获准结果值须完整、唯一地匹配一个可见文本块。只保留列表列序、标签序列和列位置，连同样本基线纳入草案、审批和复测，Agent 无权指定读回位置。布局漂移停止，禁止降级为全文包含匹配。关闭此选项并重新审批即可回退。未启用时沿用原序列化格式，历史记录不重签。

## 2026-12-24 · 可选的单页应用编辑试验

原有表单使用 SQLite 文件与服务端页面。动态页面需要把浏览器发出的 JSON 变更和独立关系库读回绑定。新增的 `spa-edit/1` 仅用于一次性本机试验，复用表单判定入口与工具审计。既有格式、授权指纹和历史读取均保持原样。

操作人预先限定角色、合成样本、可见标签、路由、请求体、返回状态与独立投影。模型只能提交观测到的字段和按钮编号。执行前用唯一基线值重新核对映射，实际请求必须与获准变更完全相符。修改前后分别打开新页面、单独请求 API 并只读查询数据库。任一必要证据缺失或复位无法验证均不得通过。试验脚本依据本地预审范围生成每次执行的指纹，不作为通用授权服务。

具体登录、数据库结构、业务判据和故障注入保留在隔离试验中。故障与复测使用相同计划和不同执行记录，复测引用原失败摘要。回退时停用该试验入口，回收专属环境，保留全部记录及对应版本的离线读取器。旧的表单路径无需迁移。

## 停止条件

新键不可预测、纯文本、布局漂移、错误写入、只读越界、缺失审计、错页、历史回放与恢复均应有可复查的结果。开源试验中分开统计人工配置、读页面、验证控件和真实提交。独立项目的业务预期与验收人仍由项目方提供。
