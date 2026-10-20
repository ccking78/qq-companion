import fs from 'node:fs';
const cfg = JSON.parse(fs.readFileSync(`${process.env.QQ_AGENT_DATA_DIR}/config.json`, 'utf8'));
try {
  const response = await fetch(`http://127.0.0.1:${process.env.QQ_AGENT_PORT || 19310}/api/status`, {
    headers: { 'x-console-token': cfg.server.token }, signal: AbortSignal.timeout(3500)
  });
  if (!response.ok) process.exit(1);
  const status = await response.json();
  // Login is a separate acceptance step; health only proves the control process responds.
  if (typeof status.paused !== 'boolean') process.exit(1);
} catch { process.exit(1); }
