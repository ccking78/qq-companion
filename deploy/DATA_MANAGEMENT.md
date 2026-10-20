# 数据管理与备份

默认关闭；部署时通过私有 config.json 的 dataManagement 开启，adminQq 必须使用 QQ 数字 ID。真实 QQ 号和令牌不可提交 Git。

## 存储与保留

- 云端业务目录：/opt/qq-companion/private/data。聊天原文 30 天；模型会话、应用日志、操作审计 7 天；长期记忆保留至主动删除。
- 每五分钟及启动时清理过期在线数据。已收藏图片属于独立持久资料，可在统一删除中清理可定位副本。
- 云端加密仓库：private/backup-repo；密码：private/backup-password；协调状态：private/backup-control。
- 每天北京时间 04:00 后生成新备份；每分钟检查删除及过期任务。备份保留实际最近 7 天，删除旧数据时 forget 后 prune，再重新备份。
- App 在事件循环中同步复制一致业务快照；备份包含业务配置、cloud-enablement、记忆、消息、模型会话、图片、stack.env 和 NapCat 配置。
- 活跃 QQ 原生数据库不纳入一致业务恢复保证；需要时重新扫码。QQ 客户端缓存、QQ 收藏、第三方模型服务商记录以及用户自行保存的副本不由本系统清除。
- 删除标记保留群号、目标 QQ 和时间，供阻止旧消息重新入库与拒绝恢复旧快照；不含消息正文。备份中的标记不允许覆盖更晚的本机删除账本。

## QQ 命令

纯文字发送，不附引用或转发。群友只能操作自己，管理员可在操作后指定目标 QQ。

| 命令 | 作用 |
| --- | --- |
| /记忆 查看 [QQ] | 查看群内该成员的长期印象 |
| /记忆 修改 [QQ] 内容 | 覆盖该成员的群内印象（1至300字） |
| /记忆 删除 [QQ] | 删除当前印象及内部副本；聊天保留，因此今后可能重新形成印象 |
| /资料 删除 [QQ] | 预览统一删除范围，生成10分钟确认码 |
| /资料 确认 确认码 | 管理员在同群确认执行 |
| /资料 状态 | 管理员查看在线、云端、本机处理进度 |

统一删除包含本人在该群的消息、群内机器人发言、该群混合印象及内部副本、模型运行记录、提醒、可定位收藏图片、本人全局备注、应用日志和已纳管旧备份；其他群友原始发言保留。模型正在处理该群时先拒绝修改，避免结果覆盖清理。

## 本机同步与恢复

sync-backup.py 接受私有 JSON 配置。通过 SSH forced command 下载加密仓库；该密钥不能开 shell、PTY 或转发端口。文件逐个验证 SHA256，restic check 通过才向云端确认。

Windows 当前用户任务每分钟及登录时补同步；电脑离线时不能清理本机副本，直到登录上线后完成。即使 ECS 暂时不可达，本机也先执行 7 天过期清理。已登记迁移副本在确认删除时立即淘汰，否则在纳管后 7 天淘汰。

恢复命令：python restore-backup.py 私有同步配置 新的隔离目录 [snapshot]

恢复前校验删除账本与 manifest，拒绝未完成同步及早于删除的快照；restic restore --verify 后校验 JSON。仅恢复到新目录，不直接覆盖线上数据。重新上线需核对文件归属、Linux 路径与启用配置，并在启动时执行保留期清理。

## 运维

systemctl status qq-companion-backup.timer qq-companion-backup.path

systemctl start qq-companion-backup.service

只需强制新备份时运行：python3 /opt/qq-companion/deploy/backup-worker.py --force

故障查看 private/data/backup-status.json 和服务日志。仓库密码需和备份共同保管；私有目录仅授权当前运维用户，备份内容虽加密，配置和密码文件本身仍需保护。
