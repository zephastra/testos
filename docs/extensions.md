# TestOS 扩展 · 使用与开发手册

[产品决策](adr/0041-local-extensions.md) · [实现与验证](implementation-status.md#w4-ext) · [SDK](../packages/platform/extension-sdk.ts) · [示例清单](../examples/extensions/responsive.json)

<a id="data-check"></a>

## 核对接口、导出文件和命令行任务的真实结果

以[按分组统计金额](../examples/data-checks)为例。A 应为 15，B 应为 30。两个值互换后总额仍是 45，返回码也可能正常。先独立准备预期文件，再按唯一键核对每条记录。不能把被测程序刚生成的文件当预期。命令行入口复用下方的 JSON 和 CSV 插件，不需要工作流界面。

```text
testos data-check examples/data-checks/export.json trial-1
testos data-check examples/data-checks/export.json trial-1 --approve PREVIEW_DIGEST
testos data-result trial-1 RECEIPT_DIGEST
```

第一行只预览，第二行代入预览的 digest 执行并独占新目录。示例故意交换结果，期望 BLOCK。保存执行返回的 digest 到独立位置，第三行据此核对审批、观测凭据和判定，不再调用被测程序。复核成功仅表示凭据一致，原 BLOCK 保留。执行退出码为 0、1、2，依次表示通过、阻断和未决或参数错误。均不自动放行。

每份计划只选一个来源。文件置于计划同一目录，名称互异。输入和预期文件各不超过 1 MiB，结果最多 10,000 条，接口另受自身预算限制。只比较声明的列，要求每个键唯一，行序可变。差异含缺失、新增、变化数及各列变化数，每类最多列出 8 个行号，从 1 开始，不计表头。缺失行定位预期文件，其他行定位实际结果。凭据保留摘要及计数，不保存原始数据行。计划中的公开列名、路径和配置会保存在审批记录中。

| 来源 | 使用条件 |
| --- | --- |
| [文件](../examples/data-checks/export.json) | 独立的 CSV 或 JSON 样本与预期使用同一规则 |
| [接口](../examples/data-checks/api.json) | 已运行的本机公开合成接口，1–8 个获准的只读 GET。先检查每步响应，再核对最后一次 JSON 响应的记录，无需重复请求 |
| [命令行任务](../examples/data-checks/job.json) | 已审查的本地脚本和镜像，rootless Podman。Windows 示例用 WSL Ubuntu，Linux 删除 wsl 字段。image 填已安装、含示例所需 BusyBox 工具的镜像完整 ID。不会拉取或构建镜像 |

命令行任务只支持可信脚本。先审查脚本、镜像与输入，再批准摘要。脚本在一次性容器的 /job 下运行，由 /bin/sh 调用，参数为 input 和 output。网络关闭、系统只读、无项目目录挂载，使用普通用户和 4 MiB 临时工作目录。限制为 8 秒脚本运行时间、64 MiB 内存和 24 个进程。结束时检查脚本和输入未变、输出存在、只剩这三个文件，并核实容器清理。超时、缺观测或未核实清理均不能通过。仅检查结束时的工作目录，不能检测已撤销的中间改动，也不能保证对抗恶意程序。不会跟踪宿主机进程、端口或注册表。

修复后在原项目使用新目录，将 `--previous trial-1 --previous-sha RECEIPT_DIGEST` 加到预览和执行两条命令中，使用新预览的摘要。允许更换候选导出或脚本。改变独立预期、判据、接口范围、任务输入或镜像需另建测试。复现合成对照可执行下列命令，选择一个新的输出目录。第二行仅适用于已核对本机镜像及示例脚本的环境。

```text
python scripts/check-data-jobs.py trial-api-export
python scripts/check-data-jobs.py trial-with-jobs --approved-job
```

<a id="data-agent"></a>

## 多文件命令行程序与 Codex 复测

如果任务依赖多个代码文件，在计划旁建 `app` 子目录。向 `job` 增加显式清单，如 `"sources": ["bin/main.js", "lib/transform.js"]`。启动脚本仍与计划同级，在容器内可通过 `app/bin/main.js` 访问程序。只传送声明的普通文件，最多 64 个，总计 1 MiB。不安装依赖，运行时和工具须提前装入受信任的本地镜像。不要使用生产配置、密钥或未审查的包。

多文件模式在原有检查之外核对源文件指纹及目录条目数，脚本改了源码或留下额外文件也会阻断。审批绑定每个源文件。复测锁定启动脚本、源码清单、输入、镜像和判据，仅允许候选源码内容变化。旧的单文件模式沿用原指纹。

### 在开源命令行程序上复现

从 npm 获取 [jsonexport 3.2.0 的发布包](https://registry.npmjs.org/jsonexport/-/jsonexport-3.2.0.tgz)，保留压缩文件，不用安装。准备已审核的本地镜像，需提供 /usr/local/bin/node、/bin/sh 及 BusyBox 常用命令。实测 Node 18.16.0。Linux 原生环境省略 `--wsl Ubuntu`。准备命令校验固定的包 SHA-512，只复制所需源码和许可证，生成虚构输入及独立 CSV 预期，不能替代执行授权。

```text
python scripts/prepare-jsonexport.py jsonexport-3.2.0.tgz sample IMAGE_ID --wsl Ubuntu
testos data-check sample/split-plan.json before
testos data-check sample/split-plan.json before --approve FIRST_DIGEST
testos data-result before RECEIPT_DIGEST
```

每个用例使用独立的新目录。将 split 替换为 two、four 可测其他多字节字符，control、plain、aligned 是对照。原版在本机文件读取块边界上会静默损坏字符，退出码仍是 0。分块取决于运行环境，其他版本需重新验证。源码清单与数据构造只用于这个独立样例。

### 只公开必要文件，先看提案再复测

对已验证的多文件 BLOCK，先预览待披露内容。下面只选两个文件，按需追加 `--share`。最多 12 个文件或总计 32 KiB。除非确认每个文件可以完整披露，否则不要启动 MCP。模型能看到所选**全文**、失败统计和摘要。输入样本、原始导出、宿主路径及连接配置不进入工具结果。禁止在所选代码中包含秘密。

```text
testos data-agent sample before RECEIPT_DIGEST session --share bin/jsonexport.js --share lib/core/stream.js
testos data-agent sample before RECEIPT_DIGEST session --share bin/jsonexport.js --share lib/core/stream.js --offer OFFER_DIGEST
testos data-agent sample before RECEIPT_DIGEST session --share bin/jsonexport.js --share lib/core/stream.js --patch DRAFT_DIGEST
```

第二行作为编程助手的 MCP 标准输入输出启动命令，需安装 testos-cli 的 mcp 依赖并使用绝对目录。请助手依次调用 `inspect_data_failure` 与 `propose_data_fix`。后者提交 offer 和 edits，每项为 source、old、new，必须在原始文本中唯一匹配且不重叠。客户端只能留下提案。关闭会话，检查 session/proposal.json，第三行使用提案返回的 digest 导出 session/candidate.patch，不执行补丁。

保留原件，在一次性工作副本的 app 目录内检查并应用认可的改动。使用同一计划重新预览与批准，两个摘要不可混用。将结果和首次失败分开保留。

```text
testos data-check sample/split-plan.json after --previous before --previous-sha RECEIPT_DIGEST
testos data-check sample/split-plan.json after --previous before --previous-sha RECEIPT_DIGEST --approve NEW_DIGEST
```

## 新增的本地测试插件

**可导入扩展中心的模板包**。 [Release Smoke](../examples/extensions/release-smoke.json) 组合代码样本、已授权本地 HTTP 检查、浏览器与失败计数。[Interaction Audit](../examples/extensions/interaction-audit.json) 提供移动端数据交互核验与暗色问题数提取。各有两个模板。按下方离线打包方法生成包后导入。沿用 SDK 1，安装后需选择测试输入和授权范围，测量值本身不能放行。尚未发布到官方目录。

**命令行文件插件**。使用现有驱动 SDK 的独立本地注册表。仅接收用户指定的文件内容，安装扩展模板不会启用文件读取。支持保存的 JSON 接口响应、CSV 导出和 JSON Lines。后者每行一个对象，不使用 path，拒绝空行、重复字段和非有限数值。无需部署服务，不会发起请求。

```text
testos file-plugins
testos file-check examples/file-checks/json-lines.json examples/file-checks/events.jsonl event-check.json
testos file-check examples/file-checks/json-records.json examples/file-checks/response.json response-check.json
testos file-check examples/file-checks/csv-export.json examples/file-checks/duplicate.csv duplicate-check.json
testos file-check examples/file-checks/csv-export.json examples/file-checks/duplicate.csv duplicate-check.json --verify RECEIPT_DIGEST
```

JSON 用 path 指定对象下的记录数组。CSV 首行为不重复的列名。检查 columns 指定的所有非空列，允许额外列。支持 string、integer、number、boolean，CSV 布尔值写小写 true 或 false。unique 是联合唯一键，数值按数值相等比较，保留前导零的编码应选 string。min_rows 与 max_rows 默认 1 至 10000，UTF-8 文件上限 1 MiB。样例 [invalid.json](../examples/file-checks/invalid.json) 将布尔值写成字符串，[duplicate.csv](../examples/file-checks/duplicate.csv) 含重复编号。

退出码 0 代表样本满足规则，1 代表样本违反规则，2 代表规则、文件、资源或凭据不足以判定。检查结果中 column_index 从 0 开始，依 columns 声明顺序。只保存统计、版本与摘要，不保存单元格内容。初次输出文件必须不存在，复查需从独立记录取得原摘要。保留旧凭据及对应版本，规则或文件改变要另开检查。离线核验只涵盖文件内容，不能证明服务、导出过程或发布状态。

## 从第一次使用开始

1. 在新版客户端左侧进入「扩展中心」，点击「刷新市场」。在「探索市场」中找到 Assertion Toolkit，点「查看详情」打开右侧抽屉。点「安装」，核对包名、版本、影响和摘要后确认。安装不会访问测试目标。
2. 在抽屉里选择「提取已验证控件数」并点击「使用模板」。关闭抽屉后可从「已安装」列表的「管理」重新打开。在已有工作流上追加步骤时，直接在画布「节点库」中展开「扩展模板」，也可点「浏览扩展模板」切换扩展包。选用后追加独立分支，汇入原报告，可以撤销。
3. 选中 UI 自动巡检节点，填写获授权的本机 HTTP 页面。Web 端按原提示配对。需要验证交互时明确选择可用控件，仅加载页面时已验证控件数可能为零。
4. 选中「提取巡检指标」检查字段。来源必须是一个 UI 自动巡检节点，断线或误连会阻止执行。预览并确认后才执行。可保存工作流版本。
5. 打开运行报告，查看数值、来源运行编号、证据摘要。在「测试资产」选定项目后展开「扩展使用记录」，可以返回最近一次执行并查看受阻历史。载入原计划复测需要重新确认。

「驱动中心」继续管理引擎和运行时。安装扩展不会下载引擎、授予网络权限或创建已批准的团队场景。桌面本机和各网页工作空间分别保存安装状态，不通过团队同步。文件选择、页面运行、模型发送等仍受原有权限约束。

## 官方目录与离线使用

点击「刷新市场」才请求[官方目录](https://testos.zephastra.com/registry/)。目录 #2 提供 5 个签名包，共 15 个模板。初次离线可用内置的 14 个模板。刷新失败时保留上次验证成功的目录，重开应用会重新校验缓存。已有 Browser Toolkit 1.0.0 时，在「更新」中查看并确认升级。首次直接安装 1.1.0 的用户没有可切换的上一版。详见[发布手册](../registry/README.md)。

| 包 | 可复用模板 | 运行条件 |
|---|---|---|
| Browser Toolkit | 多视口与暗色巡检、窄屏适配检查、代码与页面联合检查、暗色页面控件核验（1.1.0） | 浏览器巡检，代码分支需要本地项目 |
| Data Toolkit | 多页面数据巡检、代码边界样本、需求与代码检查、需求与业务回放 | 创建已连接的空输入，用户须补全并应用 |
| Assertion Toolkit | 交互覆盖核验、提取已验证控件数、多视口采集缺口 | 仅本轮 ui.v1 证据；观察值没有通过判定 |
| HTTP Toolkit | 本机 GET 响应检查、GET 与页面检查 | 仅桌面已支持的本机 k6 GET，小负载、2xx 与公开响应关键字；不支持任意远程请求 |
| Performance Toolkit | 团队性能回归、业务回放与性能回归 | 选择团队已批准场景，核对构建和提交 |

模板不复制账号、目标、授权、脚本或以前的判定。原有引擎、执行器、项目套件未改注册逻辑。一个包可以提供多个单节点预设和多步骤模板。选用后即展开为可编辑的内置节点，来源标识记录生成时的包、版本、配方及摘要。用户修改后的计划以最终审批快照为准。带输入和指标的流程限前台，后台不支持时不丢字段派发。

## 编写第一个包

离线包为 UTF-8 JSON，最大 32 KiB。无需账号或外部包服务器。使用 Node.js 22.18+ 或 24，在仓库根目录运行。命令拒绝覆盖已有文件，请为不同构建选择新文件名。

```powershell
node scripts/extension.mjs check examples/extensions/responsive.json
node scripts/extension.mjs pack examples/extensions/responsive.json work/responsive.testos.json
node scripts/extension.mjs verify work/responsive.testos.json
```

开发者页提供可直接安装的示例包。手工编辑清单后重新执行 pack。安装入口只接受封装后的文件。清单示例见 [responsive.json](../examples/extensions/responsive.json)。

也可以在已安装工作区依赖的 Python 3.12 环境生成清单，然后走相同的校验和打包步骤。

```python
from pathlib import Path
from testos_driver_sdk.extensions import Extension

kit = Extension("local.mobile", "Mobile checks", "1.0.0")
kit.add("inspect", "Check mobile",
        {"op": "browser", "mobile": True},
        {"op": "measure", "field": "loaded"})
kit.write(Path("work/mobile.json"))
```

```powershell
node scripts/extension.mjs pack work/mobile.json work/mobile.testos.json
node scripts/extension.mjs verify work/mobile.testos.json
```

Python 只生成清单。打包器与 Web、桌面客户端使用完全相同的 TypeScript 校验器。只允许 SDK 1、local. 开头的包 ID、三段数字版本、1 至 16 个具有唯一 ID 的配方，每个配方 1 至 8 步。每个步骤只描述一个预设。自动生成汇总报告。

| op | 生成的节点 | 可选配置 |
|---|---|---|
| browser | UI 自动巡检 | mobile、dark 布尔值，input 可为 dataset、target、requirement |
| source | 代码测试 | input 可为 samples 或 requirement |
| get | 本机 k6 GET | input 可为 target 或 requirement，目标及响应关键字留空 |
| load | 团队性能回归 | input 可为 requirement |
| replay | 业务回放 | input 可为 requirement |
| assert | 现有 UI 验收断言 | 必须紧随 browser，不能在包中设门槛 |
| measure | 提取巡检指标 | 必须紧随 browser，field 必填 |

measure 可读取 registered、loaded、verified、failed、findings、gaps。数值只来自同轮上游，原始截图索引、采集状态或摘要不完整、样例和未完成结果保留为待复核。不能把缺失数据替换成零。成功读取会记录 metric.v1、来源、SHA-256 和数值；不会发出业务 PASS。不同版本的数值只在同项目、作用域、任务、可比计划和目标下作对照，不自动归因。

## 管理、回退和恢复

- 官方包由「刷新市场」获取，保留 ID 不能经本地文件安装。自制包通过「本地安装」导入同 ID 的更高版本。确认更新后保留上一版，可用「切换版本」在两者之间切换。停用状态随更新保留。重新安装同版或更低版本会被拒绝。若替换客户端内置的未签名版本，须同时维护 priorReleases。
- 停用或卸载撤回模板入口，已保存的工作流仍独立可读。需要恢复模板时重新安装对应文件。每个范围至多 32 个包。更新只替换模板索引，原授权、项目、版本和证据均不迁移。
- SHA-256 用于核对文件内容，无法证明作者身份。陌生包先审阅，未识别字段和脚本会被拒绝。存储损坏会停止加载扩展，保留原始记录。不要清空整个浏览器存储。恢复时须在备份后只还原对应范围的 .extensions.1 键并重新载入。
- 助手可展示与草案匹配的已安装模板及相关内置包。只有选择附上页面摘要并确认后，才会将扩展的固定操作名随摘要发给模型，包内容、作者文本和安装清单不会作为工具注册。提议不能自行安装、发起运行或批准判据。
- SDK 1 不支持外部可执行插件、任意代码、嵌套工作流、开放网络权限、第三方自行上架或自动更新。旧客户端遇到新节点不可回放时使用新版打开原始记录。

## 验证

```powershell
node apps/desktop/check_extensions.cjs
node scripts/check-registry.mjs
node apps/desktop/check_workflow_inputs.cjs
node apps/desktop/check_project_index.cjs
node scripts/check-shared-ui.cjs
npm --prefix apps/desktop run build
npm --prefix apps/web run build
```

Windows 使用隔离便携目录作为 check_ui.py 的第一个参数，分别运行 --extensions-only 和 --assistant-only。双端联调使用 apps/desktop/check_web_models.py，真实账户、真实外部模型和 ERP 不属于这组检查。
