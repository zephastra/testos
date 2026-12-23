# 0072 · 有依据的控件尝试、分批复查和明细计划

2026-12-23 · Phase 4 · W4.P4 / P9 · 本机范围

## 目的

在既有页面清单上核验更多可逆交互，让外部助手了解操作前提、数据约束和未测原因。对写入操作复用受管表单的独立规则、授权和证据。沿用 [0068](0068-record-readback.md)、[0069](0069-context-plan.md) 和 [0071](0071-ui-agent-session.md)。

## 决策

- 只读本机副本的发现计划可明确选择 `navigation_pairs`。只有单独复核的 `paths` 计划可以执行配对的导航折叠。关系须有相邻的唯一导航区、展开标志、可见性、公开链接和可辨认的关联。接受相符的显式控件引用，或限定的空按钮与唯一结构标识关系。结构属于候选线索。禁止根据客户名、链接、框架名或按钮文案决定行为。表单命令不在范围内。
- 每次动作重新检查身份。核对原导航区实际收起、同一元素再次可见及原状态恢复。只改属性、身份变化、资源越界、证据缺失均不能判为成功。发现前提不自动授予下一步权限。模型不能指定选择器、代码、原始值或发布结论。
- 新会话的 `structure/1` 提示只增加动作目的、已获准的同组字段类型与必填标志、用途依据及澄清问题。试填时只允许受限的合成文本按长度调整。涉及明确格式的值不做截断处理。匿名模式不发送页面标签、网址或输入值。报告中的控件通过仅代表指定手势与恢复得到核验。
- 复用受管副本上的 `form-plan` 生成器。按操作范围、记录数和修改次数选取合法且相邻不同的输入，最多两条新增记录、每条四次修改、总计六步。删除须明确选择。没有独立预期、页面和接口明细映射时只生成问题和草稿。命令行与桌面共用编译和固定计划流程，Web 可生成参数并保存引用。实际执行仍需单独授权。
- 对同计划复测，先验证原失败、两份批准记录和当前结果，再比较检查项。原阻断缺少复测证据时列入未确认。展示两个恢复结果，不修改原始报告、最终门禁或发布决定。
- 分开记录外部客户端事件和本机证据。客户端多余事件或传输错误均使严格检查失败，即使预期工具调用在本机已产生有效记录。

## 兼容与回退

旧计划缺省关闭配对动作，序列化时省略关闭项。无指导标记的旧会话按原规则重建。对比信息按需从证据计算，旧报告无需改写。回退时在发现计划中去掉配对选项，使用既有手动操作及固定引用。已产生的新证据仍需用支持相应标记的版本读取。保留原始报告、来源、副本与批准文件。若恢复失败，暂停新运行并按 [恢复流程](../local-form.md) 处理。升级或回退后重新预览，禁止代用旧批准。

[本机验证结果与限制](../implementation-status.md#w4-guided-ui)

## 2026-12-23 · Evidence for control relationships and client replies

The optional `control_context` flag records local structural relationships on isolated discovery pages. An explicit controller reference must resolve to a unique element. Group numbers only identify a shared blocking container on one page. A disabled form command and an empty list in the same form can coexist for unrelated reasons. Keep such observations separate from an effect measured during a reversible action. No flag changes the action list, the approved budget or how verified controls are counted.

An initial path offer may include counts of hidden or disabled targets declared by an offered control. These are hints for the agent. Replaying a newly observed prerequisite still requires its own approval. No hidden labels, values or selectors are added to the offer. The flag defaults to off and is omitted from older plan serializations. To roll back, omit it on the next discovery and approve the new plan. Keep the original reader and evidence for any plan that used it.

An optional local expectations template reuses the existing record contract. It leaves status codes, independently expected results and page/API mappings for review. It grants no execution rights. Existing reviewed JSON, approval and recovery procedures still apply.

The synthetic client harness compares a digest of each returned JSON object to a reply reconstructed from verified evidence. Conflicting representations, missing replies, unexpected events and transport errors fail strict verification. A generic tool name cannot prove what it executed. Historical records lacking reply digests retain their original status and cannot establish reply equality. Leave `TESTOS_CODEX_TRANSPORT` unset to restore the original client transport. No global client settings are modified.

[Reproduction and remaining limits](../implementation-status.md#w4-client-replies)
