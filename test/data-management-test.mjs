import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const base = fs.mkdtempSync(path.join(process.env.QQ_TEST_TEMP_ROOT || os.tmpdir(), 'qq-data-management-'));
process.env.QQ_AGENT_DATA_DIR = path.join(base, 'data');
const { ChatStore } = await import('../src/store.js');
const { MemoryStore } = await import('../src/memory.js');
const { SessionRegistry } = await import('../src/sessions.js');
const { getConfig, updateConfig } = await import('../src/config.js');
const { DataManagement } = await import('../src/data-management.js');
const dataDir = process.env.QQ_AGENT_DATA_DIR;
updateConfig({ dataManagement: { enabled: true, adminQq: ['99999'], chatDays: 30, sessionDays: 7 } });
const store = new ChatStore(0), memory = new MemoryStore(), sessions = new SessionRegistry(0);
const replies = [];
const orchestrator = { runningChats: new Set(), consolidating: new Set() };
const manager = new DataManagement({ dataDir, getConfig, updateConfig, store, memory, sessions, orchestrator,
  emit() {}, sender: { async sendTextBatch(key, values) { replies.push(...values); } }, logger: { prune() {}, clear() {} } });
const now = Date.now(), DAY = 86400000, key = 'group:12345';
function message(uid, text, ts = now) { return store.appendIncoming(key, { senderId: uid, senderName: uid, text, ts, mid: Math.round(Math.random() * 1e8) }); }
async function command(uid, text, extra = []) {
  return manager.handleCommand({ chatKey: key, senderId: uid, senderName: uid, event: { user_id: uid, message: [{ type: 'text', data: { text } }, ...extra] } });
}
try {
  message('11111', 'expired', now - 31 * DAY);
  message('11111', 'delete-sentinel');
  message('22222', 'keep-other-original');
  store.appendIncoming('group:67890', { senderId: '11111', text: 'other-group', ts: now });
  let run = sessions.create({ chatKey: key, trigger: [] });
  run.startedAt = now - 8 * DAY; sessions.finish(run.id, 'done');
  // finish sets endedAt; age the real persisted/index record to simulate old data.
  const old = sessions.index.find(e => e.id === run.id); old.endedAt = now - 8 * DAY;
  fs.writeFileSync(path.join(dataDir,'data-management-audit.jsonl'), JSON.stringify({at:now-8*DAY,action:'old-fixture'})+'\n');
  assert.deepEqual(manager.maintain(now), { messages: 1, sessions: 1 });
  assert.equal(sessions.get(run.id), null);
  assert.equal(fs.readFileSync(path.join(dataDir,'data-management-audit.jsonl'),'utf8'),'');
  memory.append(key, 'memberImpression', 'target-secret', { userId: '11111', target: 'A' });
  memory.append(key, 'memberImpression', 'mixed-secret', { userId: '22222', target: 'B' });
  memory.replaceMember(key, '11111', 'A', ['new-target-secret']);
  const internal = path.join(dataDir, 'memory/backups/group_12345/11111.json');
  assert.ok(fs.existsSync(internal));
  await command('22222', '/记忆 删除 11111');
  assert.match(replies.at(-1), /只能管理自己/);
  assert.equal(memory.getMember(key, '11111').impressions.length, 1);
  assert.equal(await command('11111', '/记忆 删除', [{ type: 'reply', data: { id: '9' } }]), false);
  await command('11111', '/资料 删除');
  const token = /确认 ([a-f0-9]{10})/.exec(replies.at(-1))[1];
  await command('22222', '/资料 确认 ' + token);
  assert.match(replies.at(-1), /管理员/);
  orchestrator.runningChats.add(key);
  await command('99999', '/资料 确认 ' + token);
  assert.match(replies.at(-1), /正在处理/);
  assert.equal(manager.state.generation, 0);
  orchestrator.runningChats.clear();
  run = sessions.create({ chatKey: key, trigger: [] }); sessions.finish(run.id, 'done');
  await command('99999', '/资料 确认 ' + token);
  assert.equal(manager.state.generation, 1);
  assert.equal(manager.state.onlineAppliedGeneration, 1);
  assert.equal(memory.members(key).length, 0);
  assert.equal(fs.existsSync(internal), false);
  assert.equal(sessions.get(run.id), null);
  assert.equal(store.recent(key, { limit: 100 }).some(m => m.text === 'delete-sentinel'), false);
  assert.ok(store.recent(key, { limit: 100 }).some(m => m.text === 'keep-other-original'));
  assert.ok(store.recent('group:67890', { limit: 10 }).some(m => m.text === 'other-group'));
  assert.equal(manager.accepts(key, '11111', now - 1), false);
  assert.equal(manager.accepts(key, '11111', Date.now() + 1000), true);
  const snap = manager.snapshot(path.join(base, 'staging'));
  const snapDir = path.join(base, 'staging', snap.id);
  assert.ok(fs.existsSync(path.join(snapDir, 'config.json')));
  message('22222', 'after-snapshot', Date.now());
  const saved = JSON.parse(fs.readFileSync(path.join(snapDir, 'messages/group_12345.json')));
  assert.equal(saved.messages.some(m => m.text === 'after-snapshot'), false);
  assert.throws(() => manager.snapshot(path.join(dataDir, 'unsafe')), /outside data/);
  // Restart recovery: a persisted deletion job is replayed before a new snapshot.
  const state = JSON.parse(fs.readFileSync(manager.file));
  state.generation = 2; state.deletions.push({ generation: 2, chatKey: key, userId: '22222', at: Date.now() });
  fs.writeFileSync(manager.file, JSON.stringify(state));
  const restarted = new DataManagement({ ...manager, state: undefined });
  restarted.maintain();
  assert.equal(restarted.state.onlineAppliedGeneration, 2);
  assert.equal(store.recent(key, { limit: 100 }).length, 0);
  console.log('PASS: expiry, QQ ownership, quoted-command rejection, admin confirmation, busy protection, mixed-data purge, cache clearing, restart replay, coherent snapshot.');
} finally {
  manager.stop();
  sessions.flushIndexCache();
  // Resolve and check the exact generated test directory before recursive cleanup.
  if (path.basename(base).startsWith('qq-data-management-') && fs.realpathSync(base) === path.resolve(base)) fs.rmSync(base, { recursive: true, force: true });
}
