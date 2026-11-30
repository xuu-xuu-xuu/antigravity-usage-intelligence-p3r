import { readFileSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createStatsHandler, injectSidecarBridge } from './bridge.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const DASHBOARD_PATH = join(HERE, 'dashboard.html');
const HOST = '127.0.0.1';
const PORT = parseInt(process.env.ANTIGRAVITY_SIDECAR_WEB_PORT || '0', 10) || 8095;
const SIDECAR_TOKEN = process.env.ANTIGRAVITY_SIDECAR_UI_TOKEN || '';

const handleStatsQuery = createStatsHandler();

function localToday() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function sendBuffer(res, status, contentType, text) {
  const buf = Buffer.from(text, 'utf8');
  res.writeHead(status, {
    'Content-Type': contentType,
    'Content-Length': buf.length,
    'Cache-Control': 'no-store',
  });
  res.end(buf);
}

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url || '/', `http://${HOST}:${PORT}`);
    if (req.method === 'GET' && (url.pathname === '/' || url.pathname === '/index.html' || url.pathname === '/ui.html')) {
      const reqToken =
        url.searchParams.get('token')?.trim() ||
        (typeof req.headers['x-sidecar-token'] === 'string' ? req.headers['x-sidecar-token'].trim() : '') ||
        SIDECAR_TOKEN;
      const activePort = server.address()?.port || PORT;
      const html = injectSidecarBridge(readFileSync(DASHBOARD_PATH, 'utf8'), {
        token: reqToken,
        localUrl: `http://${HOST}:${activePort}/`,
      });
      console.log(`[sidecar] GET ${url.pathname} -> 200 (hasToken=${Boolean(reqToken)})`);
      sendBuffer(res, 200, 'text/html; charset=utf-8', html);
      return;
    }
    if (req.method === 'GET' && url.pathname === '/api/ping') {
      console.log(`[sidecar] CLIENT_PING stage=${url.searchParams.get('stage') || ''}`);
      sendBuffer(res, 200, 'application/json; charset=utf-8', '{"ok":true}');
      return;
    }
    if (req.method === 'GET' && url.pathname === '/api/stats') {
      const query = {};
      for (const [k, v] of url.searchParams.entries()) {
        if (k.toLowerCase() !== 'token') query[k] = v;
      }
      const out = await handleStatsQuery(query);
      console.log(`[sidecar] GET /api/stats action=${query.action || 'fetchStats'} -> 200 (err=${Boolean(out.error)})`);
      sendBuffer(res, 200, 'application/json; charset=utf-8', JSON.stringify(out));
      return;
    }
    if (req.method === 'GET' && url.pathname === '/healthz') {
      sendBuffer(res, 200, 'application/json; charset=utf-8', '{"ok":true}');
      return;
    }
    if (req.method === 'GET' && url.pathname === '/api/version') {
      sendBuffer(res, 200, 'application/json; charset=utf-8', JSON.stringify({ mtime: statSync(DASHBOARD_PATH).mtimeMs }));
      return;
    }
    if (req.method === 'GET' && url.pathname === '/favicon.ico') {
      res.writeHead(204, { 'Cache-Control': 'max-age=86400' });
      res.end();
      return;
    }
    console.log(`[sidecar] ${req.method} ${url.pathname} -> 404`);
    sendBuffer(res, 404, 'text/plain; charset=utf-8', 'Not found');
  } catch (err) {
    console.error(`[sidecar] 500 error:`, err);
    sendBuffer(res, 500, 'application/json; charset=utf-8', JSON.stringify({ error: err.message || String(err) }));
  }
});

server.listen(PORT, HOST, () => {
  const boundPort = server.address().port;
  console.log(`[sidecar] listening on ${HOST}:${boundPort} (hasEnvToken=${Boolean(SIDECAR_TOKEN)})`);
  void handleStatsQuery({ action: 'init' });
});
