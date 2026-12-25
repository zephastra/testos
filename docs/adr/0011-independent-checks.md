# 0011 · 独立用例、修复反馈与配对试验

## 决策

需求原文提供验收依据。静态匹配只负责推荐，模型只提交数据，执行与判定交给现有 pytest 驱动。单项补测和项目回归分开审批。补测草稿不会自动并入项目回归。工作目录副本不能隔离操作系统权限，只执行可信项目。

## 入口

在 TestOS 仓库运行 `uv run testos discover-tests <项目路径>`。从扫描到的需求中，按英文函数词和未验证整数边界的重合程度展示前 20 个候选。仅支持已识别测试对应的单整数 Python 判断函数。先确认来源与函数对应，再使用 TESTOS_API_URL 和 TESTOS_ACCESS_TOKEN 预览模型并批准发送需求与比较符。

也可追加 `--cases reply.json` 离线导入 Codex 或 WorkBuddy 的回复。文件不超过 64000 字节，包含 1 至 20 条用例。例如需求原文为下列 basis 内容时，可导入

```json
{"cases":[{"basis":"A pressure reading must strictly exceed 37 to trigger.","args":[37],"expected":false}]}
```

检查原文引用和漏测输入后展示草稿与文件摘要。用户仍须核对预期是否符合原文。未找到支持的匹配、来源不符或范围变更不能放行。

在可信 Git 项目上执行 `uv run testos agent-loop <项目路径> --agent both --seconds 120`。核对项目套件后先重复运行，复现阻断后单独批准持久 Hook 和一次监测。客户端需要自行启动并信任配置。两个客户端各自接收一次同快照反馈。测试、驱动或范围改变会停止自动复测。超时不会卸载 Hook，使用 `uv run testos disconnect <项目路径>` 解除。旧记录缺少 seen_clients 时按上次客户端恢复。原始报告留存。

## 配对实验

运行 `uv run python scripts/run-paired.py trial-01` 在新目录生成三个随机编号样本和摘要。追加 `--codex <可信的可执行文件路径>` 会使用当前账户和额度，在单独临时目录调用 Codex CLI，要求只返回数据。只读权限与提示词无法保证保密隔离。手动模式分别将 native.txt 和 independent.txt 交给新会话，将返回值保存为同名 JSON。运行 `uv run python scripts/score-paired.py trial-01`。若生成 repair.txt，将新会话回复保存为 repair.json，再以相同评分命令追加 `--repair`。

两组同样最多六例，分别可见需求加实现、仅需求。评分器只接受限定的比较表达式，每组分别重复执行候选和正确对照。对照未通过或运行不一致则不下结论。复测校验样本和用例摘要，只允许改比较符，保留原失败并重新引入缺陷。查看 repaired.json 中的 retest、matches_sealed_rule 和 reintroduced。摘要只能检查本地一致性。旧试跑缺少样本摘要字段，需把 private.json、seal、native.json、independent.json、repair.json 复制到新目录重新评分，保留原始记录。

2026-12-13 本地合成试跑，两组均发现权限和调度边界错误，均放行正常样本。独立组新增发现 0。两处修复均与预存规则一致，重新引入后再次阻断。实验仅考察信息可见性。样本由本轮开发方设计，正式评估仍须由独立保管人提供未曝光项目，隔离答案与执行环境，固定预算，复核误报、漏报、额外发现及成本。
