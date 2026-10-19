# QQ 小鲸鱼本地接入版

此仓库保存当前 Windows 本地 QQ 群友的源码与回归测试。上游为 [K0nd1us/QQ-agent](https://github.com/K0nd1us/QQ-agent)，固定基础提交 fdfd325e148d91845a0aeea3dfdff4cf92fc61a1；原 MIT 许可和署名保留。

## 本次实际实现

- 普通专用 QQ 小号，经 NapCat / OneBot 接收群消息；无需 @ 唤醒。
- 当前模型配置为本机 Cockpit 的 gpt-6-luna，reasoning_effort=low。模型账号凭据不在仓库。
- 真实群聊已确认接话、看图和发表情。两张测试表情在 QQ 收藏列表按 MD5 回查成功；漏发的第二张已补发。
- NapCat 4.18.19 收藏使用受控本地文件路径；原生返回字段为 emoId、resId；备注使用 set_custom_face_desc。超时后只回查，不再次上传。
- 默认关闭社区名单同步、用量遥测、远程价格表。
- 腾讯图片代理 Fake-IP 兼容仅对显式配置的 HTTPS/443 域名生效，保留 TLS 与逐跳安全检查。

## 运行布局

将本仓库克隆为 qq-agent 文件夹。其父目录为运行根目录：

~~~text
<运行根>/
  qq-agent/                     本仓库
    start-local.mjs             群白名单校验与启动入口
    local-companion/            PowerShell 启动器及动态扫码页
    napcat/shell/               另行安装的 NapCat，不提交
  data-local/                  含 API Key、聊天记录、记忆、表情，不提交
  napcat-local/                QQ 登录状态和缓存，不提交
  logs/                       进程日志，不提交
  selected-test-group.private.json
  group-enablement-result.json
~~~

QQ-agent 依赖用 npm ci 安装。Node 需在 PATH；否则启动 PowerShell 前设置 QQ_COMPANION_NODE 为 node.exe 的绝对路径。配置与登录数据需从本机私有备份恢复，或按上游 README 重新配置；本仓库不携带可直接登录的资料。

local-companion/Start-Companion.ps1 检查端口后启动组件。控制台为 http://127.0.0.1:19310 ，动态扫码页为 http://127.0.0.1:19398 ，NapCat WebUI 为 19399，OneBot HTTP/WS 为 19300/19301。配置必须使用对应端口。

start-local.mjs 校验单个授权群、启用回执及当前配置一致才自动恢复。初次配置不完整时保持暂停。selected-test-group.private.json 为 [{"id":"<群号>","name":"<群名>"}]；group-enablement-result.json 的 connected=true、paused=false 表示已经由使用者完成指定测试群启用。仅在本人确认群白名单后创建该回执。

## 配置要点（合并到本机私有 config.json）

~~~json
{
  "privacy": { "communitySync": false, "telemetry": false, "remotePriceFeed": false },
  "api": { "baseUrl": "http://127.0.0.1:59950/v1", "model": "gpt-6-luna", "thinkingEffort": "low" },
  "sticker": { "enabled": true, "collectEnabled": true, "qqProtocol": "napcat", "encourage": 2 },
  "security": { "allowPrivateImageHosts": false, "proxyFakeIpHosts": ["multimedia.nt.qq.com.cn"] },
  "allowAllWhenEmpty": false,
  "allow": { "groups": [], "private": [] },
  "server": { "port": 19310 }
}
~~~

群号、OneBot token、模型 API key 在本机填写。不能将这里的空白白名单当成全部开放。

## NapCat 安装与本机适配

官方包 v4.18.19：NapCat.Shell.Windows.Node.zip；SHA256 a08e7bebe49f656807f198bbf3a5d3f2fd6f840499728d665285323db4342d77。可使用上游 scripts/setup-napcat.mjs 安装，二进制不入库。

本次运行另做两处目录适配：QQ 用户目录计算和 Core dataPath 优先使用环境变量 NAPCAT_USER_DATA_DIR；worker 的 execArgv 去掉 --no-sandbox。启动器设置 NAPCAT_WORKDIR 与 NAPCAT_USER_DATA_DIR，防止与日常 QQ 混用。安装后需重新应用这两处目录适配，环境变量本身不足以修改未打补丁的 NapCat。

本次包缺失 crypto.dll 和 ssl.dll，从本机已安装且数字签名有效的 QQ 复制补齐；不在 GitHub 分发。若 wrapper.node 无法加载，先检查这两个依赖。本机第三方代码适配后的 SHA256 为 7b6d579155bdb0cf42c7c2e06dca35938dbfc7ba1b79501d08a3fda3789f89bf，仅对应这次固定包。

## 验证

~~~powershell
node test/sticker-collect-test.mjs
node test/local-proxy-images.mjs
node test/local-privacy.mjs
node test/wake-semantics-test.mjs
~~~

收藏测试 10 项、代理图片测试 8 项、唤醒测试 10 项通过；隐私测试为零外部请求。测试使用独立临时目录。

## 当前边界

依赖本机电脑唤醒、Cockpit 与 QQ 组件运行。仅配置的测试群开启，私聊与跨群发送关闭。无人发言时主动开话题尚未开启；安卓手机尚未接入。GitHub 同步不改变当前运行程序，也不等于云端部署。
