// Deterministic lifecycle commands; authorization never comes from model output.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const DAY = 86400000;
const qq = id => /^\d{1,15}$/.test(String(id));
const chat = id => /^(group|private):\d{1,15}$/.test(String(id));
function read(file, fallback) {
  return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : fallback;
}
function write(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file + '.tmp', JSON.stringify(value, null, 2), { mode: 0o600 });
  fs.renameSync(file + '.tmp', file);
}
export class DataManagement {
  constructor(deps) {
    Object.assign(this, deps);
    this.file = path.join(this.dataDir, 'data-management.json');
    this.state = read(this.file, { version: 1, generation: 0, onlineAppliedGeneration: 0, deletions: [] });
    if (this.state.version !== 1 || !Array.isArray(this.state.deletions)) throw new Error('Invalid lifecycle state');
    this.pending = new Map();
  }
  enabled() { return this.getConfig().dataManagement?.enabled === true; }
  isAdmin(id) { return (this.getConfig().dataManagement?.adminQq || []).map(String).includes(String(id)); }
  busy(key) { return this.orchestrator.runningChats.has(key) || this.orchestrator.consolidating.has(key); }
  accepts(key, id, timestamp) {
    if (!this.enabled()) return true;
    const cutoff = Math.max(0, ...this.state.deletions.filter(d => d.chatKey === key && d.userId === String(id)).map(d => d.at));
    return Number(timestamp) > cutoff;
  }
  audit(action, actor, chatKey, target = '') {
    fs.appendFileSync(path.join(this.dataDir, 'data-management-audit.jsonl'),
      JSON.stringify({ at: Date.now(), action, actor, chatKey, target }) + '\n', { mode: 0o600 });
  }
  status() { return { enabled: this.enabled(), policy: this.getConfig().dataManagement,
    generation: this.state.generation, onlineAppliedGeneration: this.state.onlineAppliedGeneration }; }
  maintain(now = Date.now()) {
    if (!this.enabled()) return { enabled: false };
    for (const job of this.state.deletions) {
      if (job.generation <= this.state.onlineAppliedGeneration) continue;
      if (this.busy(job.chatKey)) break;
      this.applyOnline(job);
    }
    const cfg = this.getConfig().dataManagement;
    const messages = this.store.pruneBefore(now - Math.max(1, Number(cfg.chatDays) || 30) * DAY);
    const sessions = this.sessions.pruneBefore(now - Math.max(1, Number(cfg.sessionDays) || 7) * DAY);
    this.logger?.prune?.();
    const auditFile = path.join(this.dataDir, 'data-management-audit.jsonl');
    if (fs.existsSync(auditFile)) {
      const rows = fs.readFileSync(auditFile, 'utf8').split('\n').filter(Boolean);
      const recent = rows.filter(row => Number(JSON.parse(row).at) >= now - 7 * DAY);
      if (recent.length !== rows.length) fs.writeFileSync(auditFile, recent.join('\n') + (recent.length ? '\n' : ''), { mode: 0o600 });
    }
    const prune = dir => {
      if (!fs.existsSync(dir)) return;
      for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
        const file = path.join(dir, ent.name);
        if (ent.isSymbolicLink()) throw new Error('Symlink in memory backup');
        if (ent.isDirectory()) prune(file);
        else if (fs.statSync(file).mtimeMs < now - 7 * DAY) fs.rmSync(file);
      }
    };
    prune(path.join(this.dataDir, 'memory', 'backups'));
    for (const [id, req] of this.pending) if (req.expiresAt < now) this.pending.delete(id);
    return { messages, sessions };
  }
  start() {
    if (!this.enabled()) return;
    this.maintain();
    this.timer = setInterval(() => {
      try { this.maintain(); } catch (e) { this.logger?.error?.('data-management', e.message); }
    }, 5 * 60000);
    this.timer.unref?.();
  }
  stop() { if (this.timer) clearInterval(this.timer); }
  async reply(key, text) { await this.sender.sendTextBatch(key, [String(text)], {}); }
  async handleCommand({ chatKey, senderId, senderName, event }) {
    if (!this.enabled() || !chat(chatKey) || !qq(senderId)) return false;
    if (String(event.user_id ?? event.sender?.user_id ?? '') !== String(senderId)) return false;
    const parts = Array.isArray(event.message) ? event.message : null;
    if (!parts?.length || parts.some(s => s.type !== 'text')) return false;
    const text = parts.map(s => String(s.data?.text ?? '')).join('').trim();
    if (!/^\/(?:记忆|资料)(?:\s|$)/.test(text)) return false;
    try {
      const w = text.split(/\s+/), cmd = w[0], action = w[1] || '';
      if (cmd === '/资料' && action === '状态') {
        if (!this.isAdmin(senderId)) throw new Error('此操作仅管理员可用。');
        const cloud = read(path.join(this.dataDir, 'backup-status.json'), {});
        const local = read(path.join(this.dataDir, 'backup-sync-ack.json'), {});
        const gen = this.state.generation;
        await this.reply(chatKey, [
          '在线资料清理：' + (this.state.onlineAppliedGeneration >= gen ? '已完成' : '处理中'),
          '最近云端备份：' + (cloud.lastBackupAt || '尚未完成'),
          '云端旧备份清理：' + ((cloud.appliedGeneration ?? -1) >= gen ? '已完成' : '处理中'),
          '本机副本：' + ((local.generation ?? -1) >= gen ? '已同步确认' : '等待电脑同步'),
          ...(cloud.error ? ['备份任务出现异常，请管理员检查。'] : [])
        ].join('\n'));
        return true;
      }
      if (cmd === '/资料' && action === '确认') {
        if (!this.isAdmin(senderId)) throw new Error('只有管理员可以确认彻底删除。');
        const req = this.pending.get(w[2]);
        if (!req || req.chatKey !== chatKey || req.expiresAt < Date.now()) throw new Error('确认码无效或已过期，请重新申请。');
        this.purge(chatKey, req.userId, senderId);
        this.pending.delete(w[2]);
        await this.reply(chatKey, '在线清理已完成。旧备份正在清理并重建；本机同步确认之前，不会标记为全部完成。可用 /资料 状态 查看。');
        return true;
      }
      const target = qq(w[2]) ? w[2] : String(senderId);
      if (target !== String(senderId) && !this.isAdmin(senderId)) throw new Error('你只能管理自己的资料。');
      if (cmd === '/资料' && action === '删除') {
        const token = crypto.randomBytes(5).toString('hex');
        this.pending.set(token, { chatKey, userId: target, expiresAt: Date.now() + 10 * 60000 });
        this.audit('purge-request', senderId, chatKey, target);
        await this.reply(chatKey, '删除预览：QQ ' + target + ' 在本群的本人消息；本群机器人发言、全部群友印象及内部副本、模型运行记录及提醒；可定位的本地收藏图片；应用日志、本人的全局备注及包含本群资料的已纳管旧备份。其他群友的原始发言保留。QQ客户端缓存、QQ收藏和模型服务商记录不在此范围。管理员须在10分钟内发送 /资料 确认 ' + token + ' 才会执行。');
        return true;
      }
      if (cmd === '/记忆' && action === '查看') {
        const member = this.memory.getMember(chatKey, target);
        await this.reply(chatKey, 'QQ ' + target + ' 的记忆：\n' +
          (member.impressions.map((e, i) => (i + 1) + '. ' + e.content).join('\n') || '暂时没有。'));
      } else if (cmd === '/记忆' && action === '修改') {
        if (this.busy(chatKey)) throw new Error('本群正在处理消息，请稍后重试，避免旧结果覆盖修改。');
        const content = w.slice(qq(w[2]) ? 3 : 2).join(' ').trim();
        if (!content || content.length > 300) throw new Error('用法：/记忆 修改 [QQ号] 新的记忆内容（1至300字）。');
        const old = this.memory.getMember(chatKey, target);
        this.memory.editMemberImpression(chatKey, { userId: target, name: old.name || senderName, note: null, impressions: [content] });
        this.memory.removeMemberBackup(chatKey, target);
        this.audit('memory-edit', senderId, chatKey, target);
        await this.reply(chatKey, '已更新这份记忆。');
      } else if (cmd === '/记忆' && action === '删除') {
        if (this.busy(chatKey)) throw new Error('本群正在处理消息，请稍后重试。');
        this.memory.removeMember(chatKey, target);
        this.memory.removeMemberBackup(chatKey, target);
        this.audit('memory-delete', senderId, chatKey, target);
        await this.reply(chatKey, '已删除当前印象及内部副本。聊天仍在，今后可能再次形成印象；清理历史资料请用 /资料 删除。');
      } else {
        await this.reply(chatKey, '用法：/记忆 查看、/记忆 修改 内容、/记忆 删除、/资料 删除。管理员可在操作后指定QQ号；彻底删除须管理员确认。');
        return true;
      }
      this.emit('memory-update', { chatKey });
    } catch (e) { await this.reply(chatKey, e.message); }
    return true;
  }
  purge(chatKey, userId, actor) {
    if (!this.isAdmin(actor) || !chat(chatKey) || !qq(userId)) throw new Error('Purge authorization failed');
    if (this.busy(chatKey)) throw new Error('本群正在处理消息，请稍后用同一确认码重试。');
    const job = { generation: this.state.generation + 1, chatKey, userId: String(userId), at: Date.now() };
    this.state.generation = job.generation;
    this.state.deletions.push(job);
    write(this.file, this.state);
    this.applyOnline(job);
    this.audit('purge-online', actor, chatKey, userId);
    return { generation: job.generation };
  }
  applyOnline(job) {
    const { chatKey, userId } = job;
    const removed = this.store.purgeMember(chatKey, userId, job.at);
    this.orchestrator.forgetChat?.(chatKey);
    this.memory.removeChat(chatKey);
    this.sessions.removeChat(chatKey);
    this.orchestrator.reminders?.removeChat?.(chatKey);
    this.stickers?.purgeMessages?.(removed.messageIds, chatKey, userId);
    const notes = { ...(this.getConfig().memberNotes || {}) };
    delete notes[userId];
    this.updateConfig({ memberNotes: { __replace__: notes } });
    this.logger?.clear?.();
    this.state.onlineAppliedGeneration = job.generation;
    write(this.file, this.state);
    this.emit('chat-update', chatKey);
    this.emit('memory-update', { chatKey });
  }
  snapshot(stagingRoot) {
    if (!this.enabled()) throw new Error('Data management is disabled');
    this.maintain();
    if (this.state.onlineAppliedGeneration !== this.state.generation) throw new Error('Deletion is still pending');
    this.sessions.flushCurrent();
    this.sessions.flushIndexCache();
    const root = path.resolve(stagingRoot || ''), data = path.resolve(this.dataDir);
    if (!stagingRoot || root === data || root.startsWith(data + path.sep)) throw new Error('Staging must be outside data');
    fs.mkdirSync(root, { recursive: true, mode: 0o700 });
    const id = 's_' + crypto.randomBytes(12).toString('hex'), dest = path.join(root, id);
    fs.mkdirSync(dest, { mode: 0o700 });
    try {
      const names = fs.readdirSync(this.dataDir).filter(name =>
        name !== 'logs' && name !== 'session-index-cache.json' && !name.endsWith('.tmp'));
      for (const name of names) {
        const source = path.join(this.dataDir, name);
        if (fs.existsSync(source)) fs.cpSync(source, path.join(dest, name), { recursive: true,
          filter: p => { if (fs.lstatSync(p).isSymbolicLink()) throw new Error('Snapshot symlink refused'); return !p.endsWith('.tmp'); } });
      }
      write(path.join(dest, 'snapshot-manifest.json'), { version: 1, generation: this.state.generation,
        createdAt: new Date().toISOString(), chats: this.store.listChats(), files: names });
      return { id, generation: this.state.generation };
    } catch (e) { fs.rmSync(dest, { recursive: true, force: true }); throw e; }
  }
}
