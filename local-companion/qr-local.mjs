import path from 'node:path';import {fileURLToPath} from 'node:url';
import http from 'node:http';import fs from 'node:fs';import crypto from 'node:crypto';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..'),origin='http://127.0.0.1:19398';
let credential='';
async function call(action){
 if(!credential){const c=JSON.parse(fs.readFileSync(root+'/napcat-local/config/webui.json','utf8'));const a=await fetch('http://127.0.0.1:19399/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({hash:crypto.createHash('sha256').update(c.token+'.napcat').digest('hex')}),signal:AbortSignal.timeout(5000)}).then(r=>r.json());if(!a.data?.Credential)throw Error('本机登录组件认证失败');credential=a.data.Credential;}
 const r=await fetch('http://127.0.0.1:19399/api/QQLogin/'+action,{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+credential},body:'{}',signal:AbortSignal.timeout(5000)}).then(r=>r.json());
 if(r.code!==0){credential='';throw Error('本机登录组件暂未就绪');}return r.data;
}
const html=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>QQ 小号登录</title><style>body{margin:0;background:#f4f6f9;color:#182234;font:16px system-ui;display:grid;place-items:center;min-height:100vh}main{width:min(420px,85vw);padding:36px;border:1px solid #dce2ec;border-radius:18px;background:white;text-align:center}h1{font-size:25px}img{width:280px;height:280px;image-rendering:pixelated}p{line-height:1.7}small{display:block;color:#667}button{padding:12px 20px;border:0;border-radius:8px;background:#2366da;color:white;font-size:16px;cursor:pointer}#status{min-height:55px}</style><main><h1>QQ 小号登录</h1><p>请用专用小号扫码，并在手机 QQ 上确认。</p><img id="qr" src="/qr.png"><p id="status">正在检查登录状态…</p><button id="refresh">刷新二维码</button><p><small>二维码会持续更新。<br>登录后请在控制台核对授权测试群。</small></p></main><script>async function update(){try{const s=await fetch('/status',{cache:'no-store'}).then(r=>r.json());document.getElementById('status').textContent=s.connected?'已登录，QQ 群聊连接已就绪。':s.isLogin?'已扫码登录，正在连接群聊…':s.error||'请扫描当前二维码并确认登录。';if(!s.isLogin)document.getElementById('qr').src='/qr.png?t='+Date.now();}catch{document.getElementById('status').textContent='正在连接本机登录组件…';}}document.getElementById('refresh').onclick=async()=>{document.getElementById('status').textContent='正在刷新…';await fetch('/refresh',{method:'POST'});setTimeout(update,800);};setInterval(update,2500);update();</script></html>`;
http.createServer(async(req,res)=>{
 const send=(status,body,type='application/json')=>{res.writeHead(status,{'Content-Type':type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(body);};
 if(req.headers.host!=='127.0.0.1:19398'||(req.headers.origin&&req.headers.origin!==origin))return send(403,'{}');
 const url=new URL(req.url,origin);
 try{
 if(req.method==='GET'&&url.pathname==='/')return send(200,html,'text/html;charset=utf-8');
 if(req.method==='GET'&&url.pathname==='/qr.png')return send(200,fs.readFileSync(root+'/napcat-local/cache/qrcode.png'),'image/png');
 if(req.method==='POST'&&url.pathname==='/refresh'){await call('RefreshQRcode');return send(200,'{"ok":true}');}
 if(req.method==='GET'&&url.pathname==='/status'){const s=await call('CheckLoginStatus');const a=await fetch('http://127.0.0.1:19310/api/status',{signal:AbortSignal.timeout(3000)}).then(r=>r.json());return send(200,JSON.stringify({isLogin:s.isLogin,connected:!!a.onebot?.connected,error:(s.loginError||'').replace(/\d{6,}/g,'[账号]')}));}
 send(404,'{}');
 }catch{send(503,JSON.stringify({error:'本机登录组件暂未就绪，请稍候刷新。'}));}
}).listen(19398,'127.0.0.1',()=>console.log('Local QR page ready'));
