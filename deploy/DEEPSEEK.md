# 小鲸鱼 DeepSeek 云端切换

本版保留 NapCat + Agent；只替换 Agent 镜像。部署来源固定 Git 提交及发布包 SHA256；私有仓库通过一次性强制命令 SSH 通道上传。真实 API 密钥只在服务器 /dev/tty 隐藏输入，以 root 专属0600文件短暂交给迁移进程，读取后立即删除，不进入命令行或聊天。

## 行为与费用

- 正式名小鲸鱼，主要外号大肥鱼；独立平等群友，管理员只有管理权限。
- 官方 https://api.deepseek.com / deepseek-flash，文字与图片共用，显式关闭思考，输出最多768 token，单次运行最多4轮。
- companion.enabled=true 启用官方端点/模型检查与持久预算。每次 HTTP 请求先预留，所有主聊、工具续轮、记忆整理、探测及重试共用；未知响应保留预留。损坏或写入失败停止新调用。
- 按官方高峰价输入2元/百万token、输出8元/百万token保守估算，不计缓存折扣；18元停止新调用，为20元目标留2元缓冲。它不是供应商账单的硬封顶，其他应用共用密钥产生的消费不受此账本约束。价格变更后需复核。
- 主动话题北京时间09:00—23:00、每日最多2次；每次发送前占位，回执不明仍占用。每日最多4次尝试、尝试间隔至少2小时；模型沉默也计费。发送队列延迟后再次检查。夜间普通接话不受主动时段限制。
- 单群、禁止私聊与跨群；关键词触发加约2%本地随机机会，活跃话题3分钟；不为每条群消息另调判定模型。
- 已有偏好/群梗/表达习惯成长保留；事件记忆和情绪演进层属于后续阶段。

聚合账本在 data/companion-policy.json，不含群号、成员ID或聊天正文，随一致性数据快照备份。单个 Agent 进程独占该账本。备份恢复会回到快照时点，供应商账单不会倒退；恢复后应先对账再继续调用。

## 切换事务

受限入口执行 `python3 deepseek-cutover.py --revision <完整40位提交> --source-dir <已校验发布包的source目录> --key-file <root专属临时密钥文件>`。入口对上传包先核对预置SHA256，拒绝符号链接、目录穿越和超大包，成功执行或失败后均删除该临时SSH公钥。先核对预期容器和单群、限资源构建镜像，再进行隔离文字、图像及合成工具往返验证。验收容器不加载 OneBot，不发送群消息，真实 API 预检成本计入账本。

成功后暂停旧 Agent，仅 stop/up agent，切换配置与镜像；新实例先暂停启动，确认 OneBot 和策略就绪、QQ与网站容器ID/启动时间/重启次数均未变化，再恢复在线。失败恢复原配置、compose和旧镜像。镜像和新源码保存在 /opt/qq-companion/releases/，compose build context指向已验收源码；现有根目录历史源码不代表正在运行的版本。

强制备份使用资源受限的临时 systemd unit 调用 worker --force；随后直接读取新快照中的部署版本、角色哈希、模型配置和聚合账本。只有快照时间晚于本次备份开始且读回一致才报告forced_verified；失败单独报告，不把进程退出0当新快照。服务器 private/deepseek-cutover-receipt.json 是无密钥回执。旧配置、旧镜像ID和compose保存在 root 专属 private/deepseek-rollback，仅用于本次恢复。

预检失败：旧模型保持运行，保留真实API预检费用。切换后启动失败：自动回滚。新服务在线但备份失败：保留新服务，回执 backup=failed_needs_retry，需要补备份。重复运行会重新预检；已经切换则拒绝重复迁移。

当前模型能力与价格依据：[DeepSeek官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)、[图像理解](https://api-docs.deepseek.com/guides/vision/)。行为参考与替代方案见 doc/research-deepseek-companion-20261020.md。

## 隔离验证

- node test/companion-policy-test.mjs
- node test/companion-proactive-test.mjs
- python test/deepseek-cutover-test.py

本机离线故障注入不能替代云端 Docker 构建或真实 API 验收；云端脚本会执行这些步骤后再切换。
