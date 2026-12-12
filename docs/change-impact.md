# 从 GitHub 变更到独立验收

## 先确定判断依据

业务负责人先写明来源、版本、边界和验收点。例如“超过 100 元减 10 元”，应先约定 100 元原价、100.01 元减 10 元，再检查实现。在「需求、用例与数据」登记GitHub 仓库（例如 team/shop）和路径（如 src/orders/ 与 src/price.py，每行一个）。目录以 / 结尾，文件名精确匹配，区分大小写，不支持通配符。路径作用于整条需求的所有验收点。编辑后须重新勾选人工确认。旧记录可继续读取。

将用例检查关联到具体需求版本和验收点。用例说明本身不会运行。以真实运行创建固定回归，审核断言、前置条件与数据影响，先执行并人工选定基线，再提交候选。详见[回归与版本对比](regressions-and-integrations.md)。

## 在回归与版本对比中分析

1. 填写 owner/repo 和 PR 编号，由系统解析共同祖先及候选提交。也可以直接填写前后两个完整 40 位提交 SHA。起始提交须为候选的祖先。可先用 zephastra/testos 的 182d42c210e21b8503a60b7e288406457b9f99d0 与 03e6684b732cd47ad27cd66d0dbaa1ce563e1b34 验证文件读取。没有配置需求时应看到两条未映射路径。
2. 查看变更路径、命中规则、来源、版本、用例、固定回归和运行证据。重命名同时检查新旧路径。若没有当前用例或固定回归，先补齐设计。选择回归只预填候选 SHA，执行前核对部署、环境、数据和授权。
3. 运行完成后重新分析。对每个回归选取当前空间该 SHA 的最新提交记录。新运行尚未完成时不会回退到旧的成功结果。提交号是调用方的声明，变更放行还要求部署系统提供独立签名证明。运行时的基线与 GitHub 起始提交各自独立，基线不一定来自起始提交。

## 如何理解结果

- BLOCK 表示部署版本不符或关联有效运行失败，应查看原始证据定位问题。一个回归包含多项检查时，整个回归失败会阻止其关联规则放行，不能据此断定每个规则都有缺陷。
- INCONCLUSIVE 表示尚不能判断。包括未映射、无变更、未确认、缺少当前用例或回归、未执行、没有基线、缺少可信部署证明、无法比较、缺少逐项结果等。未确认的新草稿不会静默移除上一确认版本的覆盖范围。
- PASS 仅表示命中范围的关联回归和逐项有效检查通过。路径映射没有分析跨模块依赖，不能证明所有业务风险均已覆盖。此页只提供建议，不改发布权限，不自动部署。单次固定回归检查与变更门禁相互独立。即使回归通过，缺少部署证明时变更门禁仍会显示证据不足。

## 接口与边界

人类用户登录后调用 POST /change-impact，JSON 字段为 repository、base、head 或 repository、number。只向 api.github.com 请求 GitHub 数据，变更报告丢弃补丁，只向页面返回文件路径、状态和当前租户可读的证据摘要。不会对外发送需求、密钥或运行报告。GitHub 限流、响应超过 8 MB、文件数达到 300 或回归列表达到 500 时停止分析，避免截断后误报。没有后台同步、自动执行或永久存储分析报告。可手动下载 JSON，文件包含业务规则，按内部资料保管。

## 风险建议与独立用例

- 展开「文件变更与覆盖范围」，按文件预览。TestOS 在服务端用关键词识别边界、金额、权限、数据、可靠性、接口、断言七类变化。差异行号是 GitHub 单文件补丁中的序号。模型只收到类别名，不接收代码、路径、行号、业务规则或运行证据。缺少补丁、未命中类别或补丁不完整时请人工复核。模型建议不能作为缺陷结论。
- 在「需求与用例」下方选择已确认的当前验收点，预览并确认模型地址和输入。模型只接收该验收点原文，生成带引文、步骤和预期结果的草稿。系统核对引文是否来自原文，不保证语义正确。审核后可下载或带入用例编辑器。执行 HTTP 指标时须人工补充表达式，不能将功能草稿当作已自动验证。
- 预览不计模型调用，确认后按一次诊断计入共享额度。两个入口只允许有创建场景权限的人类主体。切换模型、变更输入或改变语言后需重新预览。草稿与建议都不会更改门禁。

## 部署证明

部署观察服务应独立核验目标实际运行的版本及连续运行区间，禁止直接照抄请求中的 SHA 签名。TestOS 服务端配置 TESTOS_DEPLOYMENT_PUBLIC_KEY（原始 Ed25519 公钥的标准 Base64）和只读目录 TESTOS_DEPLOYMENT_PROOFS。保管好观察服务私钥，TestOS 不需要私钥。下面示例在可信观察服务内运行，obs 由观察服务提供，private 为其私钥对象。

```python
import base64, hashlib, json
from pathlib import Path

def write_receipt(directory: Path, obs: dict, private):
    pair = json.dumps([obs["tenant_id"], obs["run_id"]], separators=(",", ":")).encode()
    path = directory / (hashlib.sha256(pair).hexdigest() + ".json")
    payload = json.dumps(obs, ensure_ascii=False).encode()
    signature = private.sign(b"testos-deployment-v1\0" + payload)
    path.write_text(json.dumps({
        "payload": base64.b64encode(payload).decode(),
        "signature": base64.b64encode(signature).decode()
    }), encoding="utf8")
```

obs 必须恰好包含 tenant_id、run_id、repository（小写）、environment、target_url（冻结场景的完整目标地址）、build_ref、commit_sha（实际部署的 40 位小写 SHA）、observed_from 和 observed_until（含时区的 ISO 8601 时间，区间覆盖整个运行）。每份文件最多 16 KiB。只校验当前候选运行，未接入真实部署观察服务前，保持未配置状态。

## 私有仓库与 PR 门禁

只有本地账号认证模式 local 支持服务端仓库凭据。将 TESTOS_GITHUB_READ_TOKENS 作为服务端秘密配置，格式为按租户、仓库逐层索引的 JSON，例如 {"tenant-id":{"org/repo":"READ_ONLY_TOKEN"}}。只授权对应仓库的代码及 PR 读取，限空间 owner、admin、operator 使用。不要把真实值写入仓库。公开库无需配置。

在可信工作站配置 TESTOS_API_URL 和短期用户会话 TESTOS_ACCESS_TOKEN。执行 `testos impact-gate org/repo 17 FULL_HEAD_SHA`，输出 JSON，退出码 0 表示关联检查通过，1 表示阻止，2 表示证据不足、PR 更新或请求异常。请勿将用户会话注入 PR 代码环境。本版按需拉取 PR，不会自动订阅 Webhook、写回 GitHub 或修改分支保护。

## 属性与变异检查

`testos test-strength checkout.py contract.json` 只解析形如 `def eligible(amount): return amount > 100` 的 Python 顶层单参数整数比较，不导入被测模块。独立规则示例：

```json
{"criterion":"discount@1/min","function":"eligible","comparison":">","threshold":100,"examples":[50,150]}
```

工具在两侧阈值及其相邻整数检查规则是否等价，报告反例。若等价，再将原比较符逐个换成其余五种，检查给定样本能否区分这些变化。上述样本会遗漏等于 100 的情况，加入 100 后可识别全部五种变异。退出码 1 表示规则不一致，2 表示样本不足或不支持，0 表示本范围通过。独立规则文件应由业务方审核，此工具不验证其来源，也不会自动给变更门禁加分。

## 后续迭代与验收

1. 将真实部署系统接入签名观察流程，持久化分析快照。
2. 引入依赖关系和风险建议。AI 只能提出候选规则、测试与理由，须展示依据和未覆盖部分。增加业务审批和开发角色分离，验证未授权主体无法修改已确认标准。
3. 把整数比较扩展到隔离执行器和真实测试套件，分别记录未发现、超时、等价待审等结果。之后再评估跨设备证据和多模型评审。
