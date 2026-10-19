import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
process.env.QQ_AGENT_DATA_DIR=path.join(root,'data-local');
const {createApp}=await import('./src/app.js');const {getConfig}=await import('./src/config.js');
let resume=false;try{const group=JSON.parse(fs.readFileSync(path.join(root,'selected-test-group.private.json'),'utf8'));const enabled=JSON.parse(fs.readFileSync(path.join(root,'group-enablement-result.json'),'utf8'));const cfg=getConfig();resume=enabled.connected===true&&enabled.paused===false&&group.length===1&&cfg.allow?.groups?.length===1&&String(cfg.allow.groups[0])===String(group[0].id)&&cfg.allowAllWhenEmpty===false&&!cfg.allow.private.length;}catch{}
const app=createApp();app.orchestrator.paused=!resume;app.orchestrator.pauseReason=resume?null:'首次接入：选定测试群后手动恢复';
let stopping=false;async function stop(){if(stopping)return;stopping=true;await app.stop();process.exit(0);}process.on('SIGINT',stop);process.on('SIGTERM',stop);process.on('uncaughtException',()=>process.exit(1));await app.start();
