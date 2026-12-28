# 从 JMeter CSV 生成离线测试包

外部工具 [jmeter_pack.py](../scripts/jmeter_pack.py) 通过 TestOS SDK 生成数据包。使用已安装本仓库依赖的 Python 3.12 环境。转换器独立分发，桌面安装包只需已有的 latency_trace 能力。没有下载、执行第三方插件或发起网络请求。

## 准备

用独立审核的压测方案确定工作负载摘要、各采样器预期总数和允许的 P95 增幅。确认两次运行的脚本、并发、时长、环境和参数可比较，保留原始文件和运行日志。工具无法从 CSV 证明负载等价、来源独立或采集完整。workload_verified 固定为 false。未核实这些条件时不能用结果放行。

以下 profile.json 仅演示格式。将示意摘要替换为实际工作负载清单的 SHA-256。

```json
{
  "workload": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "counts": {"search": 200, "details": 200},
  "growth_percent": 10
}
```

每份 JTL 需为已完成的 UTF-8 逗号分隔 CSV，含唯一表头 label、elapsed（非负整数毫秒）和 success（true 或 false）。每份最多 16 MiB，最多 8 个标签，每个 1 至 100000 条。使用独立文件。混入额外采样器、缺样、基线失败或 P95 分辨率不足均拒绝生成。请避免采集敏感字段。

```sh
python scripts/jmeter_pack.py --profile profile.json --baseline base.jtl --candidate current.jtl --output draft
testos plugins review draft
testos assist --project draft
testos review-next --project draft --run
```

保留转换输出的三份输入摘要。规则按标签排序，从 1 编号，按最近秩法取第 ceil(0.95 × 样本数) 项，含失败样本，单位转换为微秒。每组独立比较，任一请求失败或增幅超过审核上限都会阻断。规则包仅含工作负载关联摘要和统计值。标签、URL 与响应不写入包。转换本身不产生测试结论。

复测时将新结果转换到新目录，核实两份 testos-checks.json 完全一致，归档原观测，更新项目的 observation-N.json，再按[原失败回执复测](agent-kit.md#首次测试和本地报告)。
