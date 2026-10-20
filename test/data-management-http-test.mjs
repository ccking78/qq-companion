import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { bootApp, waitFor } from './_harness.mjs';
process.env.QQ_AGENT_BACKUP_STAGING_DIR = path.join(process.env.TEMP || os.tmpdir(), 'qq-snapshot-http-' + Date.now());
const token = 'isolated-console-token';
const ctx = await bootApp({ config: {
  server: { port: 0, token },
  dataManagement: { enabled: true, adminQq: ['99999'], chatDays: 30, sessionDays: 7 }
}});
try {
  assert.equal((await ctx.request('GET','/api/data-management/status')).status,401);
  const headers = { 'x-console-token': token };
  assert.equal((await ctx.request('GET','/api/data-management/status',{ headers })).data.enabled,true);
  ctx.app.memory.append('group:456','memberImpression','owned-secret',{ userId:'11111',target:'A' });
  ctx.pushGroupMsg(22222,'B','/记忆 删除 11111',101);
  await waitFor(() => ctx.app.store.recent('group:456',{limit:50}).some(m => m.self && m.text.includes('只能管理自己')));
  assert.equal(ctx.app.memory.getMember('group:456','11111').impressions.length,1);
  assert.equal(ctx.llm.state.requests.length,0,'Administrative commands must not call the LLM');
  ctx.app.orchestrator.promptAnchors.set('group:456', { secret: 'stale' });
  ctx.app.orchestrator.activeTopics.set('group:456', { topic: 'stale' });
  ctx.app.orchestrator.reminders.add({chatKey:'group:456', text:'stale', dueAt:Date.now()+3600000});
  ctx.app.orchestrator.reminders.add({chatKey:'group:789', text:'keep', dueAt:Date.now()+3600000});
  ctx.app.dataManagement.purge('group:456', '11111', '99999');
  assert.equal(ctx.app.orchestrator.promptAnchors.has('group:456'),false);
  assert.equal(ctx.app.orchestrator.activeTopics.has('group:456'),false);
  assert.equal(ctx.app.orchestrator.reminders.pending('group:456').length,0);
  assert.equal(ctx.app.orchestrator.reminders.pending('group:789').length,1);
  const response = await ctx.request('POST','/api/data-management/snapshot',{ headers, body:{} });
  assert.equal(response.status,200);
  assert.ok(fs.existsSync(path.join(process.env.QQ_AGENT_BACKUP_STAGING_DIR,response.data.id,'config.json')));
  console.log('PASS: real HTTP authorization, real OneBot command path, ownership denial without LLM, authenticated snapshot route.');
} finally {
  await ctx.teardown();
  const root=process.env.QQ_AGENT_BACKUP_STAGING_DIR;
  if (path.dirname(root)===path.resolve(process.env.TEMP || os.tmpdir()) && path.basename(root).startsWith('qq-snapshot-http-')) fs.rmSync(root,{recursive:true,force:true});
}
