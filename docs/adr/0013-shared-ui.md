# 0013 Web 与 Windows 共用 React 界面

2026-12-15 · Phase 2 · L2.1–L2.7 本地候选

## 盘点与决定

两端曾分别维护模型表单、状态提示、任务输入与证据标签。桌面模型列表重复排列操作且使用原生确认框，Web 端已有列表和详情布局。两端的交互在 packages/features 中合并，用参数表达差异。Web 的授权目标、配额和账号菜单，桌面的同步、文件选择与本机执行各自保留。工作区与项目数据结构不同，通过适配器接入共享页面。

- packages/ui 提供基础样式、主题、语言切换、通用控件。packages/i18n 管理语言偏好及原有词典。Web 旧路径继续转发，保持导入兼容。
- packages/features 下的 chrome、workspace、os-apps 和 model-console 供两个入口使用。新外观在共享层修改。应用层组合平台特有操作。
- packages/platform/models.ts 定义连接、输入与操作。Web 在 ai-settings/page.tsx 保留身份、权限、HTTP 和授权目标。桌面 ModelPanel.tsx 映射本地命令。仅显式操作可发送新密钥，列表中不返回密钥。Windows 用户加密记录增加可选名称，旧记录回退为模型 ID，旧程序可忽略名称。升级和回退见 [0012](0012-personal-desktop.md)。
- 两端由各自构建工具解析 @testos，沿用 apps/web 安装的 React 和图标依赖。构建上下文需包含 packages 及应用源码。桌面静态打包，网页上线不会自动改变已安装的 EXE。

## 2026-12-15 · 公共页面验收边界

早期仅共享表头、列表和输入控件。本轮把两端都存在的页面布局、导航与交互归到共享组件。两端可分别交付，修改共享代码后需要重新构建和发布各自的客户端。

| 入口 | packages/features 维护 | 应用适配器负责 |
| --- | --- | --- |
| 应用外壳、菜单、命令搜索 | layout.tsx 的 Shell、Launcher 和 chrome.tsx | Web 路由、角色过滤与账号菜单，桌面切页、登录和离线命令 |
| 首页和控制中心 | Home、HomeItem、FirstTask、Resources、IntentComposer、AppTile | 本地最近项目、首次引导、示例与团队运行数据，快捷命令及可见应用 |
| AI 测试 | tasks.tsx 的 Tasks 统一任务输入、审查区和历史列表 | Web 的目标授权、需求导入、确认和调度，桌面的本地项目、补测参数、预览及授权 |
| 测试工作台 | workbench.tsx 的 Workbench 组合栏目、可调整分栏、证据标签和助手 | Web 的任务树、事件、后续提问，桌面固定计划与开发工具交接 |
| 报告、证据、诊断 | RunReport、Evidence、Checks、Diagnosis、History | 浏览器截图与步骤、本地回归轮次与链路、原始数据、执行和导出权限 |
| 驱动中心 | catalog.tsx 的 DriverCenter、DriverDialog 统一指标、列表、状态、操作、详情与标签切换 | Web 的连接自检、限额、增删和授权，桌面按实际计划汇总文件和时限。计划中不代表自检通过 |
| 工作空间与项目 | Projects 统一项目分组、标识、列表和操作区 | Web 创建空间、授权与项目归属，本地目录选择、最近项目和回归分析 |
| 测试资产 | Assets 统一分类、列表、空状态、来源与操作入口 | Web 的版本编辑、覆盖关系和数据管理，桌面的候选需求、文件和来源证据 |
| 模型管理 | model-console.tsx | 云端配额、成员权限、本机加密与模型调用 |

桌面 main.tsx 组合页面，useDesktop.tsx 持有本地状态和操作，desktopRuntime.tsx 封装桥接入口。共享组件不接收完整桌面上下文。共享页面通过类型化参数和插槽表达平台差异。没有为本地缺失的执行状态、有效性或发布决策编造值。

## 审计与验证

1. 在仓库根目录安装两端依赖后运行 `node scripts/check-shared-ui.cjs`。遍历两个 src 目录下全部 TS 和 TSX 文件，列出共同使用的组件、适配器中仍共用的样式类及折叠空白后相同、长度至少 120 字符的 JSX 块。关键共享入口缺失会失败。不同写法的等价代码或短片段仍需人工审查。
2. 依次运行 `npm --prefix apps/web run build`、`npm --prefix apps/desktop run build` 和 `python apps/desktop/check_web_models.py`。Edge 加载本地构建，使用隔离 HTTP 和 IPC 响应。核对浅色与深色主题，比较计算样式、检查导航、模型权限和三档宽度、任务、项目、资产、驱动详情、历史、证据、模拟诊断和报告。1100 像素窗口检查助手边界、鼠标拖动、键盘调整、收起和重开。
3. 视觉证据保存在本机 work 下，如 `checks-desktop-dark.png`、`diagnosis-web-light.png`。默认布局截图保留两端内容差异。驱动详情在相同弹窗高度下额外逐像素比较页脚。它只检查共同区域，不代表整页像素相同，两个客户端同时出现的视觉退化仍可能通过。此项为本地自动检查，未在远程 CI 验证。
4. 对新打包目录先运行 scripts/build-installer.ps1，再用目录作参数调用 apps/desktop 下的 check_ui.py、check_personal.py 和 check_native.py。前两项验证打包桥接和隔离数据，最后一项打开原生窗口。真实模型与独立新手验收单独记录。
