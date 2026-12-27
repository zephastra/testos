# TestOS 官方扩展目录

使用 `node scripts/registry.mjs audit <已下载的目录镜像> registry` 检查在线镜像。目录内需要包含 index.json 及其引用的包。该命令检查签名、逐包摘要和相对本地最新签名目录的增删升级，拒绝旧序号、同版本不同内容及单包降级。不会联网、签名、安装或部署。客户端在下载前和缓存提交前都比对当前缓存中的版本。已移除再上架的历史版本由发布端全历史审核负责。

[线上目录](https://testos.zephastra.com/registry/) · [签名清单](https://testos.zephastra.com/registry/index.json)

本目录只收录 SDK 1 的声明式包。目录与包分别签名。客户端内置发布公钥，安装或更新需确认，模板不带目标、脚本、凭据或授权。已发布文件不可覆盖，升级时保留旧版本。打包使用 Node 24。

1. 运行 `node scripts/registry.mjs draft registry work/candidate.json`，从已验签的最新序号生成完整候选。编辑其中的 manifests，保留仍需上架的扩展。用 `node scripts/registry.mjs review work/candidate.json registry` 检查增删、步骤、输入、压测和版本变化。不得降低版本或替换同版本内容，移除后重新上架也会检查历史。核对报告后保留 digest。使用原发布账户运行 `./scripts/sign-registry.ps1 work/candidate.json <已审核的摘要>`。候选或签名基线改变须重新审核。密钥由 Windows DPAPI 保护，保存在本机应用数据的 TestOS/Publisher 目录，不进入仓库、服务器或 CI。丢失后须更新客户端信任的公钥，保留旧签名验证能力。
2. 运行 `node scripts/check-registry.mjs` 和 `node scripts/registry.mjs build registry work/release-3`，输出必须是新的目录。验证签名、文件摘要、版本和兼容性，提交新包及 releases 下的签名清单。推送到 dev/next 或 main 后，Actions 自动生成 testos-registry 产物。
3. 首次部署时在 TestOS 的 HTTPS server 中引入 deploy/registry.nginx，准备独立静态目录和初始 current 符号链接。后续在已有发布权限的设备运行 `python scripts/publish-registry.py <用户@主机> --identity <密钥文件路径>`。要求 gh 已登录、SSH 已知主机、服务器具备 Python 3 和 flock。命令等待当前提交的 CI 并逐文件比对本机签名构建，指定 --check-only 仅比对。通过后仅切换静态版本，失败回退，线上客户端按「刷新市场」主动同步。GitHub 无服务器登录权。
4. 如需恢复旧内容，重新发布更高序号的签名目录，保留所有历史包。已同步的客户端拒绝过期序号，已安装的用户在管理中单独回退。离线时仍可使用已验证缓存和已安装版本。
