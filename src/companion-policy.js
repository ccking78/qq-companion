// One agent process owns this journal. Reservations survive crashes as conservative spend.
import fs from 'node:fs';
import { AsyncLocalStorage } from 'node:async_hooks';
import path from 'node:path';
import { DATA_DIR, getConfig } from './config.js';

export class CompanionPolicyError extends Error {
  constructor(message) { super(message); this.code = 'COMPANION_POLICY'; }
}
const fail = message => { throw new CompanionPolicyError(message); };
const finite = n => typeof n === 'number' && Number.isFinite(n) && n >= 0;
export function beijingTime(now) {
  const d = new Date(Number(now) + 8 * 3600000);
  return { month: d.toISOString().slice(0, 7), day: d.toISOString().slice(0, 10), hour: d.getUTCHours() };
}
export class CompanionPolicy {
  constructor({ dataDir, config, clock = Date.now }) {
    this.file = path.join(dataDir, 'companion-policy.json');
    this.config = config; this.clock = clock; this.state = null; this.broken = false;
  }
  enabled() { return this.config()?.companion?.enabled === true; }
  load() {
    if (this.broken) fail('群友策略账本不可用，已停止模型调用');
    if (this.state) return this.state;
    try {
      const s = fs.existsSync(this.file) ? JSON.parse(fs.readFileSync(this.file, 'utf8'))
        : { version: 1, months: {}, day: '', topics: 0, attempts: 0, lastAttempt: 0 };
      if (s.version !== 1 || !s.months || Array.isArray(s.months) || typeof s.day !== 'string'
        || !finite(s.topics) || !finite(s.attempts) || !finite(s.lastAttempt)
        || !Object.entries(s.months).every(([k, v]) => /^\d{4}-\d{2}$/.test(k) && finite(v))) throw Error('invalid journal');
      this.state = s; return s;
    } catch { this.broken = true; fail('群友策略账本损坏，已停止模型调用'); }
  }
  save() {
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const tmp = this.file + '.tmp';
      const fd = fs.openSync(tmp, 'w', 0o600);
      try { fs.writeFileSync(fd, JSON.stringify(this.state)); fs.fsyncSync(fd); } finally { fs.closeSync(fd); }
      fs.renameSync(tmp, this.file); fs.chmodSync(this.file, 0o600);
    } catch { this.broken = true; fail('群友策略账本写入失败，已停止模型调用'); }
  }
  limit() {
    const v = Number(this.config()?.companion?.stopYuan ?? 18);
    if (!Number.isFinite(v) || v <= 0 || v > 18) fail('预算停止线配置无效');
    return v;
  }
  assertBudget() {
    if (!this.enabled()) return;
    const month = beijingTime(this.clock()).month;
    if ((this.load().months[month] || 0) >= this.limit()) fail('本月模型预算已到停止线');
  }
  reserve(api, body) {
    if (!this.enabled()) return null;
    let u; try { u = new URL(api.baseUrl); } catch { fail('仅允许 DeepSeek 官方端点'); }
    if (u.origin !== 'https://api.deepseek.com' || !['', '/', '/v1', '/v1/'].includes(u.pathname)
      || u.search || u.hash || u.username || u.password || body.model !== 'deepseek-flash') fail('仅允许 DeepSeek 官方 Flash 模型');
    body.stream = false;
    body.thinking = { type: 'disabled' };
    delete body.reasoning_effort; delete body.thinking_budget;
    body.max_tokens = Math.min(Math.max(1, Number(body.max_tokens) || 768), 768);
    body.max_tokens = Math.floor(body.max_tokens);
    // UTF-8 bytes bound text tokens conservatively; media gets a separate reservation.
    let images = 0;
    const plain = JSON.stringify(body, (k, v) => {
      if (k === 'video_url') fail('当前预算方案未开启原生视频');
      if (k === 'image_url') { images++; return { url: '[image]' }; }
      return v;
    });
    const input = Buffer.byteLength(plain, 'utf8') + 2048 + images * 16384;
    if (input > 131072 || images > 4) fail('本次上下文或图片过多，请缩短后重试');
    const amount = (input * 2 + body.max_tokens * 8) / 1e6; // Peak price, no cache discount.
    const month = beijingTime(this.clock()).month, s = this.load();
    if ((s.months[month] || 0) + amount > this.limit()) fail('剩余模型预算不足以预留本次请求');
    s.months[month] = (s.months[month] || 0) + amount;
    this.save();
    return { month, amount, settled: false };
  }
  settle(ticket, { status = 0, usage = null } = {}) {
    if (!ticket || ticket.settled) return;
    let amount = ticket.amount;
    if ([400, 401, 402, 403, 404, 405, 413, 415, 422, 429].includes(status)) amount = 0;
    else if (status >= 200 && status < 300 && finite(usage?.prompt_tokens) && finite(usage?.completion_tokens)) {
      amount = (usage.prompt_tokens * 2 + usage.completion_tokens * 8) / 1e6;
    }
    // Unknown responses/timeouts retain the full reservation. Never refund unknown spend.
    const s = this.load();
    s.months[ticket.month] = Math.max(0, s.months[ticket.month] - ticket.amount + amount);
    ticket.settled = true; this.save();
  }
  daily() {
    const t = beijingTime(this.clock()), s = this.load();
    if (s.day !== t.day) { s.day = t.day; s.topics = 0; s.attempts = 0; this.save(); }
    return { ...t, s };
  }
  canStartTopic() {
    if (!this.enabled()) return true;
    this.assertBudget();
    const { hour, s } = this.daily();
    return hour >= 9 && hour < 23 && s.topics < 2 && s.attempts < 4
      && this.clock() - s.lastAttempt >= 2 * 3600000;
  }
  beginTopic() {
    if (!this.enabled()) return;
    if (!this.canStartTopic()) fail('主动话题当前不在允许时间、冷却期内或次数已用完');
    const { s } = this.daily(); s.attempts++; s.lastAttempt = this.clock(); this.save();
  }
  claimTopic(session) {
    if (!this.enabled()) return;
    const { hour, day, s } = this.daily();
    if (hour < 9 || hour >= 23) fail('安静时段不主动发言');
    if (session.companionTopicDay === day) return;
    if (s.topics >= 2) fail('今日主动话题次数已用完');
    s.topics++; this.save(); // Claim before sending, including uncertain OneBot receipts.
    session.companionTopicDay = day;
  }
  summary() {
    if (!this.enabled()) return { enabled: false };
    try {
      const { month, day, hour } = beijingTime(this.clock()), s = this.load(), stopYuan = this.limit();
      return { enabled: true, month, estimatedYuan: s.months[month] || 0, stopYuan,
        blocked: (s.months[month] || 0) >= stopYuan, topicsToday: s.day === day ? s.topics : 0,
        attemptsToday: s.day === day ? s.attempts : 0, quietHours: hour < 9 || hour >= 23 };
    } catch { return { enabled: true, blocked: true, error: 'policy_journal_unavailable' }; }
  }
  status() { this.assertBudget(); return this.enabled() ? structuredClone(this.load()) : { enabled: false }; }
}
export const companionPolicy = new CompanionPolicy({ dataDir: DATA_DIR, config: getConfig });

// Central transport for every metered API request, including probes and retry attempts.
export async function companionFetch(api, body, options) {
  const ticket = companionPolicy.reserve(api, body);
  const response = await fetch(`${String(api.baseUrl).replace(/\/+$/, '')}/chat/completions`, {
    ...options, redirect: 'error', body: JSON.stringify(body)
  });
  const text = await response.text().catch(() => '');
  let usage; try { usage = JSON.parse(text).usage; } catch {}
  companionPolicy.settle(ticket, { status: response.status, usage });
  return { ok: response.ok, status: response.status, text, contentType: response.headers.get('content-type') || '' };
}

const sendGuards = new AsyncLocalStorage();
export const withCompanionSendGuard = (guard, fn) => sendGuards.run(guard, fn);
export function checkCompanionSend() { sendGuards.getStore()?.(); }
