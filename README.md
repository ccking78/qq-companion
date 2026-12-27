<p align="center">
  <img src="docs/overview/cover.svg" width="100%" alt="QQ 小鲸鱼（QQ Companion）：基于 QQ-agent 与 NapCat 定制的陪伴型 QQ 群智能体">
</p>

<p align="center">
  <strong>QQ 小鲸鱼（QQ Companion）</strong> · 基于 <a href="https://github.com/K0nd1us/QQ-agent">K0nd1us/QQ-agent</a> 定制的陪伴型 QQ 群智能体<br>
  用专用 QQ 小号通过 <strong>NapCat / OneBot</strong> 接入大模型，实现<strong>免 @ 自然接话、看图理解与表情包斗图</strong>，兼顾强隐私边界与本机/云端双部署。
</p>

<p align="center">
  <a href="#比起通用机器人它专门改了什么">核心定制</a> &ensp;·&ensp;
  <a href="#系统怎么运转">架构图解</a> &ensp;·&ensp;
  <a href="#快速开始">快速开始</a> &ensp;·&ensp;
  <a href="LOCAL_COMPANION.zh-CN.md">本机接入细则</a> &ensp;·&ensp;
  <a href="README.en.md">English</a>
</p>

---

## 比起通用机器人，它专门改了什么？

很多 QQ 机器人必须生硬地 `@` 才能说话，或者默认打开远程同步与全群响应。本项目基于上游 `QQ-agent`（保留原 MIT 许可与署名）面向**小范围熟人群陪伴**做了四项关键收口：

| 维度 | 具体实现 | 为什么要这样设计 |
| :--- | :--- | :--- |
| **自然参与群聊** | 通过 NapCat / OneBot 接入专用 QQ 小号，支持免 @ 接话、看图理解与表情包收藏/发送 | 像群里的普通朋友一样聊天，不破坏群聊氛围 |
| **安全与隐私闸门** | 默认关闭社区名单同步、用量遥测与远程价格表；强制校验单群白名单与启用回执才自动恢复 | 杜绝误回复陌生群、杜绝私聊与跨群串话，初配不全时保持暂停 |
| **NapCat 协议精细适配** | 适配 NapCat 4.18.19 收藏返回字段与备注接口，超时后仅按 MD5 回查不重复上传；Fake-IP 兼容仅限显式 HTTPS 域名 | 避免斗图刷屏重复上传，同时保留 TLS 逐跳安全校验 |
| **本机 + 云端两条路线** | `main` 提供 Windows 一键启动与本地动态扫码页；`codex/cloud-existing-ecs` 提供 ECS 双容器 + DeepSeek 预算熔断账本与资源守护 | 既能本机零成本尝鲜，也能安全迁到已有网站共存的云主机常驻 |

## 系统怎么运转？

<p align="center">
  <img src="docs/overview/flow.svg" width="100%" alt="QQ 小鲸鱼运转链路：NapCat/OneBot 接入、单群白名单守门、多模态模型与本地隔离数据目录">
</p>

## 快速开始

### 1. 本机 Windows 版（当前 `main` 分支）

需要 Node.js 20+ 与单独安装的 NapCat（`v4.18.19`，不随本仓库分发）。推荐目录结构为父目录下放 `qq-agent/`（本仓库）与平级的 `data-local/`、`napcat-local/`、`logs/`：

```powershell
# 安装依赖
npm ci

# 通过本机启动器拉起组件（自动检查端口，默认未完成白名单回执前保持暂停）
.\local-companion\Start-Companion.ps1
```

默认仅绑定本机回环端口：控制台 `http://127.0.0.1:19310`、动态扫码页 `http://127.0.0.1:19398`、NapCat WebUI `19399`、OneBot `19300/19301`。详细配置与白名单回执格式请阅读 [LOCAL_COMPANION.zh-CN.md](LOCAL_COMPANION.zh-CN.md)。

### 2. 云端 ECS 容器与 DeepSeek 版（`codex/cloud-existing-ecs` 分支）

该分支提供 NapCat + Agent 双 Docker 容器、`systemd` 资源守护（保护同机已有网站）、以及内置 **18 元停调预算账本**与日间主动话题限频的 DeepSeek 切换脚本，详见该分支的 `deploy/README.zh-CN.md` 与 `deploy/DEEPSEEK.md`。

> [!IMPORTANT]
> **上游致谢与合规声明**：本仓库基于 [K0nd1us/QQ-agent](https://github.com/K0nd1us/QQ-agent)（提交 `fdfd325e`）二次定制，完整保留原项目 [MIT 许可证](LICENSE) 与作者署名。仓库内**不包含任何 QQ 登录态、群号、OneBot Token 或模型 API 密钥**，使用前请在本机私有目录自行配置并遵守对应平台规则。

<details>
<summary><strong>展开查看：本机运行目录布局、核心配置示例与回归测试</strong></summary>

### 本机运行目录布局

```text
<运行根目录>/
  qq-agent/                         本仓库（含 start-local.mjs、local-companion/）
  data-local/                       私有配置、聊天记忆、表情图片（不入仓）
  napcat-local/                     QQ 登录态与缓存（不入仓）
  logs/                             运行日志（不入仓）
  selected-test-group.private.json  授权单群定义
  group-enablement-result.json      用户确认后的启用回执
```

### 隐私与安全核心配置片段（合入本机私有 `config.json`）

```json
{
  "privacy": { "communitySync": false, "telemetry": false, "remotePriceFeed": false },
  "sticker": { "enabled": true, "collectEnabled": true, "qqProtocol": "napcat" },
  "security": { "allowPrivateImageHosts": false, "proxyFakeIpHosts": ["multimedia.nt.qq.com.cn"] },
  "allowAllWhenEmpty": false,
  "allow": { "groups": [], "private": [] },
  "server": { "port": 19310 }
}
```

### 同系列项目分工

- **[qq-companion](https://github.com/ccking78/qq-companion)**（本仓库）：免 @ 陪伴型 QQ 群友，支持看图与表情包，基于 NapCat / OneBot。
- **[qq-group-bot](https://github.com/ccking78/qq-group-bot)**：严格走 QQ 官方 API 的受控 `@` 问答机器人（NoneBot2 + 双模型自动回退）。
- **[wechat-assistant](https://github.com/ccking78/wechat-assistant)**：本机只读微信群消息摘要工作台（不含自动回复与发送）。

</details>

---

[本机接入细则](LOCAL_COMPANION.zh-CN.md) · [上游项目 QQ-agent](https://github.com/K0nd1us/QQ-agent) · [ECS 部署分支](https://github.com/ccking78/qq-companion/tree/codex/cloud-existing-ecs) · [English](README.en.md) · [MIT](LICENSE)
