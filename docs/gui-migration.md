# 旧版 GUI 能力迁移

## 保留与整合

- `drivers/gui/src/testos_gui/web.py`：Playwright 会话、角色/文本/CSS/XPath/testid 定位、打开、点击、输入、按键、选择、等待、断言、截图。
- `drivers/gui/src/testos_gui/windows.py`：Windows UIA 窗口连接、定位、操作、窗口断言、截图。只清理本次启动的应用，不关闭既有应用。
- `drivers/gui/src/testos_gui/verifiers.py`：文件存在、非空、JSON 和 CSV 解析。CSV 会实际消费并校验行，文件访问限定在场景文件所在目录。
- `packages/contracts/src/testos_contracts/gui.py`：GUI 场景、步骤记录与报告契约。
- `packages/kernel/src/testos_kernel/functional.py`：纯函数判定。断言失败为有效 FAIL；动作、快照、清理等执行错误为 INVALID / NOT_ASSESSED；没有执行断言不能通过。
- `apps/cli/src/testos_cli/local_gui.py`：停止于首个失败，保存前后快照、步骤结果、截图、场景和报告。报告保留制品 SHA-256 与大小，可用现有证据存储校验。
- `apps/cli/src/testos_cli/main.py`：统一 CLI 的 `gui-run` 入口。

旧数据库、Web 页面和旧编排器未直接合并。新版使用现有契约、判定和证据包，不依赖旧 SQLite、FastAPI 模块或旧目录。未迁入 AI 占位生成器、空定时任务/密钥模块、缓存和依赖目录。

## 本地使用

```powershell
uv sync --all-packages --dev --all-extras
uv run python -m playwright install chromium
uv run testos gui-run examples/scenarios/gui_web.yaml --allow-local-execution
uv run testos gui-run examples/scenarios/gui_windows.yaml --allow-local-execution
```

Web 示例需要参考应用在 `127.0.0.1:9001` 运行；Windows 示例需要先打开记事本，窗口标题可按系统语言调整。报告默认保存至 `artifacts/gui-<id>/report.json`。命令通过返回 0；断言失败或执行异常返回 1。

GUI 场景只用于可信本地操作，会以当前用户权限访问浏览器、桌面与应用，截图也可能包含桌面内容。它没有远程目标授权、租户隔离或生产审批接线，不能当作远程执行服务使用。`--allow-local-execution` 必须显式提供。异步浏览器链路支持整体超时；Windows UIA 的同步系统调用不能保证被异步超时立即中断。

原始截图和步骤目录保留用于排障，截图不做内容脱敏。文本制品经过现有证据包的脱敏规则；这不等于对任意业务秘密的完整检测。

## 验证

```powershell
uv run pytest drivers/gui/tests -q
$env:TESTOS_RUN_GUI_INTEGRATION='1'
uv run pytest drivers/gui/tests/test_browser_integration.py -q
```

自动化覆盖成功、断言失败、动作失败、清理失败、超时、证据哈希、文件越界、截图文件名和 CSV 格式。真实浏览器集成通过 CLI 执行输入、点击、截图与断言，分别验证 PASS 和 FAIL。

Windows 真实桌面交互需要在交互式 Windows 环境单独验收；模拟测试和浏览器测试不能替代它。

旧目录删除后再次本地验证：GUI 测试 20 项通过，包含两个真实无界面 Chromium CLI 场景（成功与断言失败）；新增 GUI 源码的 mypy 检查通过，迁移文件的 Ruff 检查通过；API、Worker、GUI 均可导入，应用和驱动代码没有旧目录依赖。CI 已增加独立的真实浏览器测试任务，尚未宣称远程流水线通过。

## 旧目录归档

删除前已将旧源文件、数据库、运行制品和嵌套 Git 历史归档至 `work/TestOS-old-backup.zip`，并验证压缩包完整性。归档不包含可重建的 `node_modules`、`.next`、`.venv` 和 Python 缓存。`work/` 不进入版本控制和 Docker 构建。

## 迁移当时的问题（历史快照）

当前验证口径见[实现状态](implementation-status.md)。

迁移中修复了契约/存储的 `ResourceRef` 缺失导入、策略工具的 `dataclass` 缺失导入，以及 uv 工作区误将 Next.js 前端作为 Python 包的问题。

完整测试首次执行结果为 115 通过、27 失败、6 跳过。失败涉及原有性能场景测量窗口校验、权限测试缺失导入、工具执行和部分 API 测试；该结果包含当时新增的 16 个 GUI 测试。未在本次 GUI 迁移中扩大修改这些业务逻辑。PostgreSQL、真实 k6 与 Windows 桌面仍需对应环境验证。

## 统一驱动接线

浏览器已另行接入统一 API/Worker 和驱动管理页，详见 [测试驱动](test-drivers.md)。上文的本地权限限制指 `gui-run` CLI 路径；Windows UIA 尚未注册为远程驱动。
