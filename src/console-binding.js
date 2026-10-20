// A wildcard bind is opt-in and requires console authentication.
export function consoleBindAddress(config, env = process.env) {
  const host = String(env.QQ_AGENT_BIND_HOST || '127.0.0.1').trim();
  if (host !== '127.0.0.1' && host !== '0.0.0.0') {
    throw new Error('QQ_AGENT_BIND_HOST must be 127.0.0.1 or 0.0.0.0');
  }
  if (host === '0.0.0.0' && String(config.server?.token || '').trim().length < 32) {
    throw new Error('A wildcard console bind requires a console token of at least 32 characters');
  }
  return host;
}
