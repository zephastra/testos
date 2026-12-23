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

## 停止条件

新键不可预测、纯文本、布局漂移、错误写入、只读越界、缺失审计、错页、历史回放与恢复均应有可复查的结果。开源试验中分开统计人工配置、读页面、验证控件和真实提交。独立项目的业务预期与验收人仍由项目方提供。
