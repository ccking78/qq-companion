import fs from 'node:fs';
import path from 'node:path';
if (!process.env.QQ_AGENT_DATA_DIR || !path.isAbsolute(process.env.QQ_AGENT_DATA_DIR)) {
  throw new Error('An explicit absolute QQ_AGENT_DATA_DIR is required');
}
const { getConfig, DATA_DIR } = await import('./src/config.js');
const cfg = getConfig();
const selected = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'cloud-enablement.private.json'), 'utf8'));
if (selected.version !== 1 || selected.groups?.length !== 1 || cfg.allow?.groups?.length !== 1
    || String(selected.groups[0]) !== String(cfg.allow.groups[0])
    || cfg.allowAllWhenEmpty !== false || cfg.allow.private?.length !== 0
    || (cfg.proactive?.enabled !== false && cfg.companion?.enabled !== true) || cfg.tools?.crossChatSend !== false
    || cfg.extensions?.hotReload !== false || cfg.snowluma?.autoLaunch !== false
    || ['communitySync', 'telemetry', 'remotePriceFeed'].some(k => cfg.privacy?.[k] !== false)) {
  throw new Error('Cloud single-group policy does not match the enabled profile');
}
if (cfg.companion?.enabled === true && (cfg.api?.baseUrl !== 'https://api.deepseek.com'
    || cfg.api?.model !== 'deepseek-flash' || cfg.api?.provider || cfg.api?.fallbackModels?.length
    || cfg.memory?.useChatModel !== true || cfg.api?.visionModel !== 'deepseek-flash')) {
  throw new Error('Cloud DeepSeek profile mismatch');
}
const { createApp } = await import('./src/app.js');
const app = createApp();
const enabled = selected.enabled === true;
app.orchestrator.paused = !enabled;
app.orchestrator.pauseReason = enabled ? null : 'Cloud login and acceptance pending';
let stopping = false;
async function stop() {
  if (stopping) return;
  stopping = true;
  await app.stop();
  process.exit(0);
}
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
process.on('uncaughtException', () => process.exit(1));
process.on('unhandledRejection', () => process.exit(1));
await app.start();
