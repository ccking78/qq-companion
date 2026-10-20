import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const root = fs.mkdtempSync(path.join(process.env.QQ_TEST_TEMP_ROOT || os.tmpdir(), 'qq-companion-'));
process.env.QQ_AGENT_DATA_DIR = path.join(root, 'app');
const { CompanionPolicy, companionPolicy, withCompanionSendGuard, checkCompanionSend } = await import('../src/companion-policy.js');
const { updateConfig } = await import('../src/config.js');
const { chatCompletion, chatCompletionWithRetry, isRetryableError } = await import('../src/llm.js');
const api = { baseUrl: 'https://api.deepseek.com', apiKey: 'test-only', model: 'deepseek-flash', provider: '', fallbackModels: [] };
let now = Date.parse('2026-10-20T09:00:00+08:00');
const cfg = { companion: { enabled: true, stopYuan: 18 } };
const make = name => new CompanionPolicy({ dataDir: path.join(root, name), config: () => cfg, clock: () => now });
const body = () => ({ model: api.model, messages: [{ role: 'user', content: 'hello' }] });
try {
  const p = make('unit');
  const b = body(), ticket = p.reserve(api, b);
  assert.equal(b.max_tokens, 768); assert.deepEqual(b.thinking, { type: 'disabled' });
  assert.ok(make('unit').status().months['2026-10'] > 0, 'crash reservation persists');
  const reserved = p.status().months['2026-10'];
  p.settle(ticket, { status: 200 }); assert.equal(p.status().months['2026-10'], reserved, 'missing usage charged');
  p.settle(ticket, { status: 400 }); assert.equal(p.status().months['2026-10'], reserved, 'settle once');
  const t2 = p.reserve(api, body());
  p.settle(t2, { status: 200, usage: { prompt_tokens: 1000, completion_tokens: 100 } });
  assert.ok(Math.abs(p.status().months['2026-10'] - reserved - .0028) < 1e-9);
  const denied = p.reserve(api, body()); p.settle(denied, { status: 401 });
  assert.ok(Math.abs(p.status().months['2026-10'] - reserved - .0028) < 1e-9);
  for (const bad of [{ ...api, baseUrl: 'http://api.deepseek.com' }, { ...api, baseUrl: 'https://api.deepseek.com.evil' }, { ...api, baseUrl: 'https://u:p@api.deepseek.com' }]) assert.throws(() => p.reserve(bad, body()));
  assert.throws(() => p.reserve(api, { ...body(), model: 'other' }));
  assert.throws(() => p.reserve(api, { ...body(), messages: [{ content: 'x'.repeat(140000) }] }));
  const tinyCfg = { companion: { enabled: true, stopYuan: .02 } };
  const small = new CompanionPolicy({ dataDir: path.join(root, 'small'), config: () => tinyCfg, clock: () => now });
  const results = await Promise.allSettled(Array.from({length: 10}, async () => small.reserve(api, body())));
  assert.ok(results.some(r => r.status === 'rejected'));
  assert.ok(small.load().months['2026-10'] <= .02, 'concurrent reservations share cap');
  const old = p.reserve(api, body()); now = Date.parse('2026-11-01T09:00:00+08:00');
  assert.equal(p.status().months['2026-11'], undefined);
  p.settle(old, { status: 200, usage: { prompt_tokens: 1, completion_tokens: 1 } });
  assert.equal(p.status().months['2026-11'], undefined, 'settle original month');
  const q = make('topics'); q.beginTopic();
  assert.equal(q.canStartTopic(), false, 'cooldown');
  const session = {}; q.claimTopic(session); q.claimTopic(session); assert.equal(q.load().topics, 1);
  now += 2 * 3600000; make('topics').claimTopic({});
  assert.equal(make('topics').canStartTopic(), false, 'two topics across restart');
  assert.throws(() => make('topics').claimTopic({}));
  now = Date.parse('2026-11-01T23:00:00+08:00'); assert.throws(() => q.claimTopic(session));
  now = Date.parse('2026-11-02T00:00:00+08:00'); assert.equal(q.canStartTopic(), false);
  now = Date.parse('2026-11-02T09:00:00+08:00'); assert.equal(q.canStartTopic(), true);
  const attempts = make('attempts');
  for (let i = 0; i < 4; i++) { attempts.beginTopic(); now += 2 * 3600000; }
  assert.equal(attempts.canStartTopic(), false, 'silence attempts bounded');
  const broken = make('broken'); fs.mkdirSync(path.dirname(broken.file)); fs.writeFileSync(broken.file, '{}');
  assert.throws(() => broken.reserve(api, body()), /账本损坏/);
  assert.equal(isRetryableError(Object.assign(new Error('模型请求失败'), { code: 'COMPANION_POLICY' })), false);

  updateConfig({ api, companion: { enabled: true, stopYuan: 18 } });
  let calls = [], script = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({ url, body: JSON.parse(options.body), options });
    const next = script.shift(); if (next instanceof Error) throw next;
    return new Response(JSON.stringify(next || { choices: [{ message: { role: 'assistant', content: '好' } }], usage: { prompt_tokens: 100, completion_tokens: 10 } }), { status: next?.errorStatus || 200 });
  };
  try {
    await chatCompletion({ messages: body().messages });
    assert.equal(calls[0].url, api.baseUrl + '/chat/completions');
    assert.deepEqual(calls[0].body.thinking, { type: 'disabled' }); assert.equal(calls[0].options.redirect, 'error');
    const before = companionPolicy.load().months[Object.keys(companionPolicy.load().months)[0]];
    script = [new Error('network timeout')];
    await assert.rejects(chatCompletion({ messages: body().messages }));
    assert.ok(Object.values(companionPolicy.load().months)[0] > before, 'unknown timeout retains reservation');
    // Memory overrides and every fallback are constrained by the same transport.
    const n = calls.length;
    await assert.rejects(chatCompletion({ messages: body().messages, overrides: { ...api, baseUrl: 'http://localhost:9999' } }), e => e.code === 'COMPANION_POLICY');
    updateConfig({ api: { ...api, baseUrl: 'http://localhost:9999', fallbackModels: [{ model: api.model }] } });
    await assert.rejects(chatCompletionWithRetry({ messages: body().messages }), e => e.code === 'COMPANION_POLICY');
    assert.equal(calls.length, n, 'policy failure never sends or retries');
    updateConfig({ api });
    const { detectModelVision } = await import('../src/vision-scan.js');
    const { testModelChat } = await import('../src/providers.js');
    assert.equal((await detectModelVision(api)).verdict, 'vision');
    assert.equal((await testModelChat(api)).ok, true);
    assert.deepEqual(calls.at(-2).body.thinking, { type: 'disabled' });
    // Queued callbacks inherit the guard; midnight blocks queued active sends only.
    let guardCalls = 0;
    await withCompanionSendGuard(() => { guardCalls++; throw Error('quiet'); }, async () => {
      await assert.rejects(Promise.resolve().then(() => checkCompanionSend()), /quiet/);
    });
    checkCompanionSend(); assert.equal(guardCalls, 1, 'ordinary night chat unaffected');
    const { SendQueue } = await import('../src/sender.js');
    updateConfig({ send: { minGapMs: 30, maxGapMs: 30, byLengthMs: 0 } });
    let sends = 0, allowed = true;
    const sender = new SendQueue({ onebot: { sendText: async () => { sends++; return { message_id: 1 }; } }, store: { appendSelf() {} } });
    await withCompanionSendGuard(() => { if (!allowed) throw Error('quiet'); }, async () => {
      const pending = sender.sendTextBatch('group:123', ['queued']);
      allowed = false;
      await assert.rejects(pending, /quiet/);
    });
    assert.equal(sends, 0, 'queue rechecks time after its human delay');
    await sender.sendTextBatch('group:123', ['ordinary']);
    assert.equal(sends, 1, 'ordinary response still sends at night');
  } finally { globalThis.fetch = originalFetch; }
  console.log('PASS companion journal, cap, transport, probes, restart, calendar and send guard');
} finally { fs.rmSync(root, { recursive: true, force: true }); }
