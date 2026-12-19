# W4.UI · 产品走查与公开项目复测

2026-12-19 · Windows、Python 3.12.11、Node 24.15、k6 2.4.0、Chromium 和 Edge。集成版本 389fef2，修复版本 2471c1e。目标是确认选定的测试真的运行、误报可识别、未测范围可追溯。开发者看过源码，使用本机副本和植入对照。没有独立盲测得分。

## 用户从项目进入工作流

桌面用隔离配置、实际便携包的桥接程序和 Edge 打开桌面前端。文件选择器以给定目录替代，模型相关的对话使用本机替身。首轮从首页、选择项目和新建测试进入，覆盖 20 条意图、无测试项目、网页巡检、端口、项目归属、扩展、驱动、画布、40 个布局断言、混合工作流、助手和历史回放。第一轮驱动组缺 K6_BIN，设置已校验的 k6 2.4.0 路径后重跑通过。见本机 work/w4walk-index.log 和 work/w4walk-drivers-retry.log。

修复版本重跑 review、no-suite、mixed、typed、portfolio 和新增 framework 组。最后一组使用真实 Vuex 目录，分别在亮暗主题检查节点和预检提示，且没有派发 suite。Web 生产构建和本机模拟团队接口的 check_web_models.py 通过。证据为 work/w4walk-final-index.log、work/w4walk-framework*.png、work/w4walk-web.log。Windows 包的两个进程交接测试在设置 TESTOS_FLOW_PACKAGE 后单独通过，仅验证本机隔离实例。

## 公开项目和对照

| 对象 | 测试与实测结果 | 限制 |
|---|---|---|
| [toolz 1.0.0](https://github.com/pytoolz/toolz/tree/1.0.0) | 原版 12 个文件各两轮通过。将 first 改为取第二个元素，两个文件阻断。去掉测试目录后扫描 15 个文件，植入语法错误时阻断，恢复后为 CHECKED。 | CHECKED 只表示完成检查。首轮取第二项的对照缺少 itertools 前缀，结果为 INCONCLUSIVE，纠正对照后重跑。 |
| toolz 空输入 | 将 first 的 next(iter(seq)) 改为 next(iter(seq), None)，原测试全部通过，遗漏了空序列行为变化。单独添加以原版本行为为依据的 pytest.raises(StopIteration) 后，旧执行器返回 INCONCLUSIVE，修复后 1 个文件阻断。恢复源码后优先执行该文件，13 个文件均通过，原失败保留。 | 这条补测由验证者添加。没有依据认定上游存在缺陷，也没有自动生成补测的结论。 |
| [Vuex 3.6.2](https://github.com/vuejs/vuex/tree/v3.6.2) | 扫描 283 个文件，原计划把 18 个 Jest、辅助和类型测试候选都列为 Node 入口。修复后显示候选 18、纳入回放 0，并说明原因。 | 没有执行 Jest。间接封装的 node:test 可能被排除，需用原项目命令核实。扫描还触发文档需求条数上限。 |
| Vuex 购物车 | 原始组件经本机打包，桌面与窄屏、亮暗各一组。对照为窄屏设置 620px 最小宽度。仅两种窄屏出现 238px 溢出，恢复后同计划 NOT_REPRODUCED_IN_SCOPE。 | 每版 16 个控件实例，TestOS 自动操作 0。另用 Playwright 独立验证两次加购、库存按钮禁用、合计 1,000.02 美元和模拟结账。 |
| [Django 5.2](https://github.com/django/django/tree/stable/5.2.x) 管理后台 | 5.2.20 登录页四个组合均加载，共发现 24 个控件实例，未执行登录。另用 Playwright 和一次性数据库核对必填项、登录、创建组及数据库记录。 | 独立对照首次在浏览器事件循环内同步查库失败，关闭浏览器后查库并释放连接重跑通过。没有记录凭据。 |
| [FastAPI 0.115.0 示例](https://github.com/fastapi/fastapi/tree/0.115.0/docs_src/path_params) | tutorial002 与 tutorial003 在本机 FastAPI 0.166.0 运行。静态识别 3 条 GET。6 轮单用户检查，4 轮正常通过，错误响应标记和 422 各一次未达到 2xx 与内容判据。 | 无效整数返回 422 符合接口预期。快速 GET 的失败不能推导出业务错误。 |
| k6 延迟对照 | 对同一 /items/42、同一计划，2 用户、每轮 5 秒、P95 小于 100 ms、错误率 0。三轮各 10 次，P95 分别为 22.94、205.95、2.27 ms。仅中间注入 200 ms 延迟时失败。 | 本机小样本仅验证判定路径，无法推断生产容量。 |

## 修复与复现

- Node 的文件级成功事件和 TODO 曾被计作真实用例。以执行器结构化事件核实用例及汇总，保留待定状态。项目预检只自动选择能识别直接 node:test 引用的 JS/TS 文件。候选中有排除项时不得用部分运行放行。检测到 Jest 等依赖只提示框架线索。
- pytest 只将调用阶段明确的预期异常未抛出补充识别为断言失败。跳过、普通环境异常和通用 pytest.fail 仍保留未验证。两次执行须稳定。原执行器指纹已变化，旧计划需重新审查，原始报告不改写。
- 在仓库根目录运行以下复查。桌面目录参数替换为本机新包，未设置 TESTOS_FRAMEWORK_TRIAL 时使用隔离 Jest 样例。Web 先执行 npm --prefix apps/web run build。

```powershell
uv run pytest tests/unit/test_project_center.py tests/unit/test_runtime_review.py tests/unit/test_flow_worker.py tests/unit/test_native_project.py tests/unit/test_extension_sdk.py -q
uv run python apps/desktop/check_ui.py <便携包目录> --framework-only
uv run python apps/desktop/check_web_models.py
node scripts/check-shared-ui.cjs
```

仅本机保留 work/w4walk-{toolz,toolz-supplement,toolz-final,vue,vue-scan,vue-scan-fixed,admin,admin-final,fastapi,performance}.log。work/w4-samples/replay 下保留本次临时复查脚本，依赖同目录的公开样本和本机运行时。原始巡检报告与截图见 work/w4-samples/tours 下 606c41db、2bcbbea7、f2f73481、90c17ddf 对应的 tour 目录。性能证据在 quick-performance 下，三轮编号前缀为 bf5d3173、494ad496 和 1b8cb0e9。完整本机日志、上游代码和临时数据库不进入版本库。
