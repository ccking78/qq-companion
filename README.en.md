<p align="center">
  <img src="docs/overview/cover.svg" width="100%" alt="QQ Companion: Customized QQ group AI companion based on QQ-agent and NapCat">
</p>

<p align="center">
  <strong>QQ Companion (QQ 小鲸鱼)</strong> · Customized from <a href="https://github.com/K0nd1us/QQ-agent">K0nd1us/QQ-agent</a> (MIT)<br>
  A privacy-hardened QQ group companion via <strong>NapCat / OneBot</strong> supporting mention-free replies, vision understanding, and sticker collection across Windows local and ECS Docker setups.
</p>

<p align="center">
  <a href="#what-was-customized">Customizations</a> &ensp;·&ensp;
  <a href="#how-it-works">Architecture</a> &ensp;·&ensp;
  <a href="#quick-start">Quick Start</a> &ensp;·&ensp;
  <a href="README.md">简体中文</a>
</p>

---

## What Was Customized

Built atop `K0nd1us/QQ-agent` (MIT license and upstream attribution preserved) for tight-knit single-group companionship:

- **Natural Group Interaction**: Runs on a dedicated QQ account over NapCat / OneBot with mention-free participation, image understanding, and QQ sticker collection/lookup (MD5 verification prevents duplicate uploads on timeout).
- **Strict Safety & Privacy Gates**: Disables community list sync, telemetry, and remote price feeds by default; enforces single-group allowlist + explicit enablement receipt (`paused` on incomplete setup); blocks DMs and cross-group messaging.
- **Two Deployment Modes**: `main` provides Windows PowerShell launchers and a localhost QR login page (`127.0.0.1:19310` / `19398`); `codex/cloud-existing-ecs` adds dual-container Docker Compose, systemd resource guards, and a DeepSeek budget-capped ledger.

## How It Works

<p align="center">
  <img src="docs/overview/flow.svg" width="100%" alt="QQ Companion flow: NapCat/OneBot, single-group allowlist gate, multimodal LLM/sticker tools, and isolated private storage">
</p>

## Quick Start

Requires Node.js 20+ and a separately installed NapCat Shell (`v4.18.19`). No credentials, group IDs, or chat histories are committed to this repository.

```powershell
npm ci
.\local-companion\Start-Companion.ps1
```

See [LOCAL_COMPANION.zh-CN.md](LOCAL_COMPANION.zh-CN.md) for the exact local directory layout and `config.json` snippet, or check the [`codex/cloud-existing-ecs`](https://github.com/ccking78/qq-companion/tree/codex/cloud-existing-ecs) branch for Linux Docker/ECS deployment.

> [!IMPORTANT]
> Derivative of [K0nd1us/QQ-agent](https://github.com/K0nd1us/QQ-agent) under the original [MIT License](LICENSE). All API keys, tokens, and session files must stay in external private directories.

---

[Local Setup Guide (zh-CN)](LOCAL_COMPANION.zh-CN.md) · [Upstream QQ-agent](https://github.com/K0nd1us/QQ-agent) · [ECS Branch](https://github.com/ccking78/qq-companion/tree/codex/cloud-existing-ecs) · [简体中文](README.md) · [MIT](LICENSE)
