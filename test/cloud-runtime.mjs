import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { bootApp, freePort, waitFor, createMockOneBotHttp, createMockOneBotWs, listen } from './_harness.mjs';

const token = 'cloud-test-only-'.repeat(4);
process.env.QQ_AGENT_BIND_HOST = '0.0.0.0';
const harness = await bootApp({config: {server: {port: await freePort(), token}, extensions: {hotReload: false}}});
try {
  assert.equal(harness.app.server.address().address, '0.0.0.0');
  assert.equal((await harness.request('GET', '/api/status')).status, 401);
  assert.equal((await harness.request('GET', '/api/status', {headers: {'x-console-token': 'wrong'}})).status, 401);
  assert.equal((await harness.request('GET', '/api/status', {headers: {'x-console-token': token}})).status, 200);
  console.log('PASS wildcard listener requires console authentication');
} finally { await harness.teardown(); }

const data = fs.mkdtempSync(path.join(os.tmpdir(), 'qq-cloud-'));
const obHttp = createMockOneBotHttp();
const httpPort = await listen(obHttp.server);
const obWs = createMockOneBotWs();
const wsPort = await obWs.ready();
const port = await freePort();
const base = {
  allow: {groups: ['456'], private: []}, allowAllWhenEmpty: false,
  proactive: {enabled: false}, tools: {crossChatSend: false}, extensions: {hotReload: false},
  privacy: {communitySync: false, telemetry: false, remotePriceFeed: false},
  snowluma: {autoLaunch: false, dir: '', httpUrl: `http://127.0.0.1:${httpPort}`, wsUrl: `ws://127.0.0.1:${wsPort}`},
  server: {port, token}, api: {model: 'mock-only', baseUrl: `http://127.0.0.1:${httpPort}/v1`}
};
const env = {...process.env, QQ_AGENT_DATA_DIR: data, QQ_AGENT_PORT: String(port)};
const entry = path.resolve('start-cloud.mjs');
const configFile = path.join(data, 'config.json');
const enabledFile = path.join(data, 'cloud-enablement.private.json');
function write(cfg=base, enabled=false) {
  fs.writeFileSync(configFile, JSON.stringify(cfg));
  fs.writeFileSync(enabledFile, JSON.stringify({version: 1, groups: ['456'], enabled}));
}
let child;
async function stopChild() {
  if (child && child.exitCode === null) {
    child.kill('SIGTERM');
    await new Promise(resolve => child.once('exit', resolve));
  }
  child = null;
  fs.rmSync(path.join(data, 'qq-agent.lock'), {force: true});
}
try {
  for (const [label, patch] of [
    ['cross-group send', {tools: {crossChatSend: true}}],
    ['private chat', {allow: {groups: ['456'], private: ['777']}}],
    ['community sync', {privacy: {...base.privacy, communitySync: true}}],
    ['weak console token', {server: {port, token: 'short'}}]
  ]) {
    write({...base, ...patch});
    const result = spawnSync(process.execPath, [entry], {env, encoding: 'utf8', timeout: 10000});
    assert.equal(result.status, 1, `must reject ${label}: ${result.error || ''}`);
    if (label !== 'weak console token') assert.match(result.stderr, /Cloud single-group policy/);
    fs.rmSync(path.join(data, 'qq-agent.lock'), {force: true});
  }
  console.log('PASS actual cloud entrypoint rejects unsafe profiles and weak token');
  for (const enabled of [false, true, true]) {
    write(base, enabled);
    let diagnostics = '';
    child = spawn(process.execPath, [entry], {env, stdio: ['ignore', 'pipe', 'pipe']});
    child.stdout.on('data', b => {diagnostics += b.toString();});
    child.stderr.on('data', b => {diagnostics += b.toString();});
    const status = await waitFor(async () => {
      if (child.exitCode !== null) throw new Error('cloud process exited');
      const r = await fetch(`http://127.0.0.1:${port}/api/status`, {headers: {'x-console-token': token}, signal: AbortSignal.timeout(1500)});
      if (!r.ok) return null;
      const v = await r.json();
      return v.onebot.connected ? v : null;
    }, 10000, 'cloud entrypoint ready').catch(e => {throw new Error(`${e.message}: ${diagnostics.slice(-1500)}`);});
    assert.equal(status.paused, !enabled);
    const health = spawnSync(process.execPath, ['src/cloud-healthcheck.mjs'], {env, encoding: 'utf8', timeout: 7000});
    assert.equal(health.status, 0);
    await stopChild();
  }
  console.log('PASS initial pause, explicit resume, restart persistence and health probe');
} finally {
  await stopChild();
  obWs.server.close();
  obHttp.server.close();
  fs.rmSync(data, {recursive: true, force: true});
}
