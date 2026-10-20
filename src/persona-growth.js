// Learned observations are separate from administrator-owned role rules.
import fs from 'node:fs';
import path from 'node:path';
const KINDS = new Set(['preference', 'groupMeme', 'speakingHabit']);
const FIELDS = new Set(['kind', 'key', 'content', 'sourceMessageIds']);
const COOLDOWN = 10 * 60000;
function file(dataDir, chatKey) {
  if (!/^(group|private):\d{1,15}$/.test(String(chatKey))) throw new Error('Invalid persona chat');
  const dir = path.join(dataDir, 'memory', chatKey.replace(':', '_'));
  if (fs.existsSync(dir) && fs.lstatSync(dir).isSymbolicLink()) throw new Error('Persona directory symlink refused');
  const dest = path.join(dir, '_persona.json');
  if (fs.existsSync(dest) && fs.lstatSync(dest).isSymbolicLink()) throw new Error('Persona file symlink refused');
  return dest;
}
export function loadPersonaGrowth(dataDir, chatKey) {
  const dest = file(dataDir, chatKey);
  if (!fs.existsSync(dest)) return {version: 1, updatedAt: 0, items: []};
  const state = JSON.parse(fs.readFileSync(dest, 'utf8'));
  if (state.version !== 1 || !Array.isArray(state.items) || state.items.length > 12) throw new Error('Invalid persona growth state');
  return state;
}
export function evolvePersona(dataDir, chatKey, args, sourceMessages, now = Date.now()) {
  if (!args || Object.keys(args).some(k => !FIELDS.has(k))) throw new Error('只能更新偏好、群梗和表达习惯，不能修改底层规则。');
  const {kind, key, content, sourceMessageIds} = args;
  if (!KINDS.has(kind) || !/^[a-z0-9_-]{1,32}$/.test(String(key))) throw new Error('无效成长分类或条目标识。');
  if (typeof content !== 'string' || !content.trim() || content.trim().length > 100 || /[\r\n\x00-\x1f]/.test(content)) throw new Error('成长记录须为1至100字的单行观察。');
  if (!Array.isArray(sourceMessageIds) || sourceMessageIds.length < 1 || sourceMessageIds.length > 3) throw new Error('需要1至3条真实聊天消息作为依据。');
  const mids = sourceMessageIds.map(String);
  if (new Set(mids).size !== mids.length || mids.some(mid => !/^-?\d{1,20}$/.test(mid))) throw new Error('无效消息来源。');
  const sources = mids.map(mid => (sourceMessages || []).find(m => String(m?.mid) === mid));
  if (sources.some(m => !m || m.self || m.recalled || !/^\d{1,15}$/.test(String(m.senderId)) || !Number.isFinite(m.ts) || m.ts < now - 30 * 86400000 || m.ts > now + 60000)) throw new Error('消息来源不存在、已撤回或已过期，不能凭空修改成长记忆。');
  const state = loadPersonaGrowth(dataDir, chatKey);
  const old = state.items.find(item => item.kind === kind && item.key === key);
  if (old?.content === content.trim()) return {saved: false, unchanged: true};
  if (state.updatedAt && now - state.updatedAt < COOLDOWN) throw new Error('成长记忆最多10分钟更新一次；没有稳定变化就不必记录。');
  const item = {kind, key, content: content.trim(), updatedAt: now,
    sources: sources.map(m => ({messageId: String(m.mid), userId: String(m.senderId), at: m.ts}))};
  const items = state.items.filter(e => !(e.kind === kind && e.key === key));
  items.push(item);
  const next = {version: 1, updatedAt: now, items: items.slice(-12)};
  const dest = file(dataDir, chatKey);
  fs.mkdirSync(path.dirname(dest), {recursive: true, mode: 0o700});
  fs.writeFileSync(dest + '.tmp', JSON.stringify(next, null, 2), {mode: 0o600});
  fs.renameSync(dest + '.tmp', dest);
  return {saved: true, kind, key, total: next.items.length};
}
export function formatPersonaGrowth(dataDir, chatKey) {
  const state = loadPersonaGrowth(dataDir, chatKey);
  if (!state.items.length) return '';
  return JSON.stringify(state.items.filter(e => KINDS.has(e.kind)).map(({kind, key, content}) => ({kind, key, content})), null, 1);
}
