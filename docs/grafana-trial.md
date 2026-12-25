# W4.P4 / P9 · Grafana 首次接入实测

2026-12-24，Windows、Chromium、WSL Ubuntu、无特权 Podman。选用 [Grafana 11.6.0 组织页面](https://github.com/grafana/grafana/blob/v11.6.0/public/app/features/org/OrgProfile.tsx)和 [Go 后端](https://github.com/grafana/grafana/blob/v11.6.0/pkg/api/org.go)，从上一轮的 Vue 管理界面切换到 React。保留 PostgreSQL 15.20 以便对照。只在本机合成副本上测试，未修改上游镜像。

**结论**　首次接入超过十分钟，仍需项目脚本。相同计划能识别一次只影响关联表的受控错误，并在恢复后复测。只覆盖已登录用户的一次更新，未发现可归因于上游的原生缺陷。未验证完整业务系统、独立用户接入或模型自主修复。

## 四项指标

| 指标 | 数据与口径 |
| --- | --- |
| 首次冷启动 | 从第一次检查工作区到首次成功提交、核验和恢复 **1,882.309 秒**。草案落盘时 1,650.416 秒，含故障及复测报告共 1,953.697 秒。 |
| TestOS 内模型配置占比 | **4/27，14.81%**。一次真实 Codex 会话提出控件、按钮、目标表、目标列四个值，全部原样采纳。控件和列各只有一个对应候选。按钮从两个中选择，三个表中两个含同名列。 |
| 外部配置与修正 | **23/27**。初次正式草案输入 22 项，第二次观察后追加 1 项明确拦截的上报路径。改写模型输出 0 项，项目方手写 0 项。接入执行者另修正一次 API 读回缺少记录编号的问题。 |
| 已有引擎改动 | **0 个文件、0 行**。基准 `e5d9d17d1743a9b04b6e521fb0998944634462b1` 的 apps 227、packages 189、drivers 51、scripts 89，共 556 个原有文件按 SHA-256 核对一致。新增文件单列。 |

按开始时约定，分母为[明确输入](../scripts/oss_ui/grafana_setup.json)和采纳的模型输出中每个非空标量路径各一次，数组逐项计。输入包括角色与登录 4 项、页面与请求及样本 6 项、表 3 项、目标变更 1 项、标签与允许提交按钮 4 项、读取与拦截路径 5 项。模型输出路径为 `fields.name`、`submit`、`table`、`columns.name`。事先指定了业务目标、允许的按钮文字和待核对表。模型选择的是实际控件编号和映射，独立观测结果用于校验。此比例只代表配置项来源。TestOS 外的编码助手承担接入人员工作，全部计作外部配置。自动派生的主键、样本匹配、摘要、票据、默认值及证据均排除。

新增 [部署和只读观察](../scripts/oss_ui/grafana_lab.py) 196 行、[校验、故障和复测](../scripts/oss_ui/check_grafana.py) 283 行，共 **479 行 Python**，其中非空 432 行。JSON 另有 35 行。脚本包含部署、数据准备、专用查询、业务预期和故障对照，行数是本次实际新增量，并非接入一个新应用必需的最少行数。本机另有离线计量工具 `work/w95/measure.py`，不参与测试执行。

## 时间与证据

北京时间 17:55:06.816 起算，含选型、首次拉取 Grafana、编写和修正脚本、失败重试、模型、审核、等待与恢复。沿用已安装的客户端、浏览器、容器工具和缓存的数据库镜像。此前 Directus 的同应用追加任务计时不能作为新应用冷启动基准。

| 终点 | 当地时间 | 本机证据 |
| --- | --- | --- |
| 计量规则与原文件清单 | 17:55:58.800 | `work/w95/baseline.json` |
| 首次可审核草案 | 18:22:37.232 | `work/w95/third/prepared.json` |
| 首次提交和恢复 | 18:26:29.125 | `work/w95/third/run/original.json` |
| 完整报告 | 18:27:40.513 | `work/w95/third/run/summary.json` |

终点取原始文件最后写入时间。完整计量见本机 `work/w95/assessment.json`。成功的准备和执行命令内部用时分别为 150.53 秒、204.38 秒，未计入前期接入和审核等待。客户端两次工具调用均有对应结果，另有 3 条事件归因不完整，严格客户端验收保留 REVIEW。

1. `probe1` 和 `probe2` 的 `survey.json` 保存只读观察。整表自动读取报 `Review unsupported or sensitive columns`，时间戳类型超出现有支持范围。接入脚本只读出 3 张表的 9 个获准字段，并显式核对成员和团队的组织编号。没有自动推断数据库外键。未验证其他列不变。
2. `first/discovery.json` 对应首次匹配失败，适配代码传入了组织名，漏传 API 返回的记录编号。修正后在 `second/discovery.json` 观察到额外 POST，已被拦截。两次均无业务写入，恢复成功。
3. `third` 明确拦截并记录前端指标上报，不允许其发出。真实客户端输入和结果见 `setup/packet.json`、`proposal.json` 和 `receipt.json`。重新部署后再核对草案，三个执行票据各允许一次组织改名。仅中间副本启用试验触发器，模拟连带改错团队名。
4. 三次提交均返回 HTTP 200。三次重新开页、独立 API 和目标组织记录都符合预期。只有故障副本的 `after.db.preserved` 为 BLOCK，读回摘要匹配预先指定的团队误改结果。复测绑定原失败。每次停止应用、从原始模板重建数据库并对比规范化转储摘要。回收后未见残留试验容器。发布状态保留 UNDECIDED。

## 本机复查

沿用 [Windows 与 WSL 的既有准备步骤](../scripts/oss_ui/README.md#spa-setup)。已有报告可直接离线复核，无需再次部署或调用模型。

```powershell
$python = ".\.venv\Scripts\python.exe"
$trial = "scripts/oss_ui/check_grafana.py"
& $python -I -B $trial --recheck work/w95/third
```

重新试验时使用新目录。下列命令只在本地一次性环境中使用，数据库不发布端口。默认脚本提供候选，不计为真实模型。复现真实客户端选择需获准后将 `--offline` 换为 `--approved-codex`，本轮客户端进程使用 `TESTOS_CODEX_TRANSPORT=http`。每次准备启动一次会话。只发送已审核的公开结构、控件编号和短标签。

```powershell
wsl.exe -d Ubuntu -- podman --remote=false pull docker.io/grafana/grafana@sha256:b739cda4b61ba3b90707578b643a22cd851fecf4498e6c6ec2d8f9d622a5d0b2
wsl.exe -d Ubuntu -- podman --remote=false pull docker.io/library/postgres@sha256:5431b29c59f807043386076eca4cada025b77cf0a4210578a98ec39f833ad9d9
$env:PLAYWRIGHT_BROWSERS_PATH = (Resolve-Path work/browsers).Path
$folder = "work/w95/repro"
& $python -I -B $trial --offline $folder
& .\.venv\Scripts\testos.exe spa-draft $folder
```

核对新摘要、单次更新范围、三次独立执行和中间的故障注入。仅在获准后执行。缺少恢复证据时保留原件并停止，不将删除容器计为恢复。

```powershell
$pin = Read-Host "Paste the reviewed draft digest"
& $python -I -B $trial --apply $pin $folder
& $python -I -B $trial --recheck $folder
```
