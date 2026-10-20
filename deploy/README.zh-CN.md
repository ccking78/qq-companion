# 小鲸鱼：现有 ECS 部署

## 当前架构

- Linux amd64 ECS 上运行 NapCat 4.18.19 与 QQ-agent 两个独立容器。
- 模型继续使用 Windows Cockpit，经 Tailscale 私网 HTTPS 调用；电脑、Cockpit 和 Tailscale 都需在线。
- 原单一测试群白名单、禁止私聊、禁止跨群、关闭主动开话题和第三方同步的配置会保留。
- 初次迁移默认暂停。登录确认后将 `private/data/cloud-enablement.private.json` 的 `enabled` 改为 `true`，重启 agent 才恢复；该文件也决定后续容器重启时的启用状态。
- 管理端口仅映射到 ECS 的 `127.0.0.1:19310` 与 `127.0.0.1:19399`，OneBot 不映射宿主端口。远程管理使用临时 SSH 转发；不开公网管理端口。

## 文件

代码放在 `/opt/qq-companion`；所有私有配置、聊天记忆、表情和 QQ 登录态放在其 `private/` 下，不进入 Git 或构建上下文。

| 路径 | 用途 |
| --- | --- |
| `private/data` | Agent 配置、聊天历史、记忆和表情 |
| `private/qq` | Linux QQ 登录态，首次需要重新扫码 |
| `private/napcat` | OneBot 与 WebUI 配置 |
| `private/plugins` | NapCat 插件目录，初始为空 |
| `private/stack.env` | Cockpit 私网主机名、地址和首次扫码后确认的 `QQ_ACCOUNT`，不含模型密钥 |
| `private/protected-site.private.json` | 要保护的网站容器名及 Compose 项目名 |
| `private/migration-receipt.private.json` | 迁移计数和文件 SHA-256 |

NapCat 与 Agent 都将表情目录映射为 `/data/sticker-images`，方便协议端读取收藏用的本地图片。模型密钥仅保存在受限的私有配置中。

## 迁移与安装

1. 先记录并核实网站容器、健康状态、启动时间和重启次数。定向停止旧机器人的守护，再备份其代码、私有配置与停止后的数据。删除对象必须逐项校验归属；不使用全局 prune。
2. 从官方仓库取得固定镜像并核验摘要。当前 Compose 和 Dockerfile 固定到 Linux amd64 manifest。Docker Hub 无法访问时，可在可联网电脑下载并验证 OCI 归档，经 SSH 执行 `docker image load --platform linux/amd64`。
3. 构建 Agent：

   ```bash
   cd /opt/qq-companion
   docker compose --env-file private/stack.env -f deploy/compose.yaml build agent
   ```

4. 暂停本机 Agent，等待或中止在途会话，停止专用本机 Agent 与 NapCat。确认进程已停止，再清理本机陈旧锁（如果有）。
5. 在 Windows 执行 `prepare-private.py`，目标须为全新目录，源 Agent 锁必须不存在。脚本复制数据、校验表情文件、转换本地文件 URI，并生成新的控制台、OneBot 和 WebUI 令牌：

   ```text
   python deploy/prepare-private.py --source-data <原 data-local 绝对路径> --destination <全新私有目录> --model-url https://<电脑的私网主机名>/v1 --cockpit-ip <电脑的 Tailscale IP>
   ```

6. 经 SSH 将私有目录传入 ECS，验证迁移清单的全部目标文件 SHA-256。目录属主设置为容器 UID/GID 1000；根目录权限 0700、配置文件 0600。不要迁移 Windows DLL、补丁或 Windows QQ 登录态。
7. `protected-site.private.json` 格式为 `{"container":"原网站容器名","project":"原网站 Compose 项目名"}`。
8. 安装两个 systemd unit，执行 `systemd-analyze verify`，再启用 `qq-companion.service` 与 `qq-companion-resource-guard.service`。首次仍保持 agent 暂停，完成云端扫码后核验群列表与白名单。
9. 首次扫码并通过 OneBot `get_login_info` 核对专用账号后，在私有 `private/stack.env` 添加 `QQ_ACCOUNT=<已核对的专用 QQ 号>`，然后执行 `docker compose --env-file private/stack.env -f deploy/compose.yaml up -d --no-deps napcat`。固定版本的入口脚本只有收到 `ACCOUNT` 才会通过 `-q` 选择缓存账号；只保存登录目录仍会再次进入扫码流程。验证重建和重启 NapCat 均能自动登录，并重新核对白名单。账号仅保存在私有文件，不提交 Git。
10. 将启用文件设为 `true`，调用鉴权后的 `DELETE /api/pause` 清空暂停期间的未读并恢复，再验证 agent 重启后保留启用状态。实际测试无需 @ 接话、识图、发表情与已有记忆。仅重启新机器人容器验收，避免重启网站、Docker 或宿主机。

## 资源与恢复

NapCat 硬上限 768 MiB，Agent 192 MiB；CPU 上限分别为 0.75 与 0.5 核。容器日志最多各 16 MiB，不申请 privileged 或 Docker socket。启动服务在新容器未运行时要求至少 900 MiB 可用内存。

资源守护每 10 秒检查：可用内存低于 180 MiB、磁盘剩余小于 1 GiB，或网站持续约 30 秒不健康时，停止本项目并写入 `private/resource-stop.private.json`。恢复前先查明原因；确认资源足够后删除该标记，再重启本项目服务。该保护是运行期兜底，2G 的实际余量仍需看登录和群聊时的观测。

```bash
systemctl status qq-companion qq-companion-resource-guard
cd /opt/qq-companion
docker compose --env-file private/stack.env -f deploy/compose.yaml ps
docker stats --no-stream
```

普通控制台暂停只改变当前进程；若希望重启后继续暂停，还需将启用文件设为 `false`。手动资源停机后的恢复也不会自动打开群聊。

## 验证

- `node test/cloud-runtime.mjs`：实际监听与管理鉴权、拒绝越界配置、初次暂停、显式恢复、重启状态及健康探针。
- `python test/cloud-migration.py`：源停止约束、Windows 到 Linux 的表情路径、文件完整性、记忆原样保留和初次暂停。
- 云端另验证 Node 22 构建产物、只读根文件系统运行、真实 Cockpit 通路、QQ 登录、群白名单、资源占用及原网站基线。

本次临时 SSH 授权到期后失效；OpenSSH 8.9 的 `expiry-time` 必须使用服务器本地时间的纯数字格式，不附加 `Z`。部署结束应关闭本次隧道并移除本次临时公钥。
