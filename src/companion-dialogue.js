// Short-lived routing state only: no message bodies, no extra model calls.
export function chatActiveTtlMs(config = {}, fallback = 30) {
  const minutes = Number(config.ttlMinutes);
  return Math.max(1, Math.min(30, Number.isFinite(minutes) && minutes > 0 ? minutes : fallback)) * 60000;
}
export class CompanionDialogue {
  constructor({ clock = Date.now } = {}) { this.clock = clock; this.turns = new Map(); }
  prune() {
    const now = this.clock();
    for (const [key, until] of this.turns) if (until <= now) this.turns.delete(key);
  }
  remember(chatKey, entries, config = {}) {
    this.prune();
    const until = this.clock() + chatActiveTtlMs(config, 3);
    for (const entry of entries || []) {
      const sender = String(entry?.senderId || '');
      if (!sender || entry.self || (entry.atMe !== true && entry.atNames?.length)) continue;
      const key = `${chatKey}/${sender}`;
      this.turns.delete(key); this.turns.set(key, until);
    }
    while (this.turns.size > 128) this.turns.delete(this.turns.keys().next().value);
  }
  matches(chatKey, entries) {
    this.prune();
    return (entries || []).some(entry => !entry?.self && entry?.senderId
      && !(entry.atMe !== true && entry.atNames?.length)
      && this.turns.has(`${chatKey}/${String(entry.senderId)}`));
  }
  clear(chatKey) {
    for (const key of this.turns.keys()) if (key.startsWith(`${chatKey}/`)) this.turns.delete(key);
  }
}
