import { execFile } from 'node:child_process';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const DEFAULT_SCRIPT = join(HERE, 'collector.py');
const require = createRequire(import.meta.url);
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

let cachedPython = null;
let cachedAssets = null;
let cachedAssetsKey = '';

function loadInlineAssets() {
  const names = ['pose_main.webp', 'pose_status.webp', 'pose_calendar.webp', 'pose_persona.webp'];
  const key = names.map((n) => {
    const p = join(HERE, 'assets', n);
    return existsSync(p) ? statSync(p).mtimeMs : 0;
  }).join(':');
  if (cachedAssets && cachedAssetsKey === key) return cachedAssets;
  const readDataUri = (name, mime) => {
    const p = join(HERE, 'assets', name);
    if (!existsSync(p)) return '';
    return `data:${mime};base64,${readFileSync(p).toString('base64')}`;
  };
  const statusPose = readDataUri('pose_status.webp', 'image/webp');
  const mainPose = readDataUri('pose_main.webp', 'image/webp') || statusPose;
  cachedAssets = {
    poses: {
      main: mainPose,
      status: statusPose,
      chronicle: readDataUri('pose_calendar.webp', 'image/webp') || statusPose,
      persona: readDataUri('pose_persona.webp', 'image/webp') || statusPose,
    },
  };
  cachedAssetsKey = key;
  return cachedAssets;
}

function pythonCandidates() {
  if (process.platform !== 'win32') {
    return [['python3', []], ['python', []], ['/usr/bin/python3', []], ['/usr/local/bin/python3', []]];
  }
  const userProfile = process.env.USERPROFILE || '';
  const winPaths = [
    join(userProfile, 'AppData', 'Local', 'Programs', 'Python', 'Python313', 'python.exe'),
    join(userProfile, 'AppData', 'Local', 'Programs', 'Python', 'Python312', 'python.exe'),
    join(userProfile, 'AppData', 'Local', 'Programs', 'Python', 'Python311', 'python.exe'),
    join(userProfile, 'AppData', 'Local', 'Programs', 'Python', 'Python310', 'python.exe'),
    join(userProfile, 'AppData', 'Local', 'Programs', 'Python', 'Python39', 'python.exe'),
    'C:\\Python312\\python.exe',
    'C:\\Python311\\python.exe',
    'C:\\Python310\\python.exe',
  ]
    .filter((p) => p && existsSync(p))
    .map((p) => [p, []]);
  return [...winPaths, ['python', []], ['py', ['-3']], ['python3', []]];
}

function runExec(cmd, args, timeout = 30000) {
  return new Promise((resolve, reject) => {
    execFile(
      cmd,
      args,
      { timeout, maxBuffer: 16 * 1024 * 1024, env: { ...process.env, PYTHONIOENCODING: 'utf-8' }, windowsHide: true },
      (err, stdout, stderr) => {
        if (err) {
          err.stderr = stderr;
          return reject(err);
        }
        resolve(stdout);
      }
    );
  });
}

/** Locate a working Python 3 interpreter, skipping broken Windows Store stubs. */
export async function findPython() {
  if (cachedPython) return cachedPython;
  for (const [cmd, pre] of pythonCandidates()) {
    try {
      const out = await runExec(cmd, [...pre, '--version'], 5000);
      if (/^Python 3\./.test(out.trim())) {
        cachedPython = { cmd, pre };
        return cachedPython;
      }
    } catch {
      // Try next candidate.
    }
  }
  throw new Error('Python 3 not found. Please install Python 3 and restart Antigravity.');
}

/**
 * Inject inline sidecar auth token, theme variable bridge, and acquireVsCodeApi()
 * shim directly into dashboard.html (zero external script requests so plugin://
 * gateway never blocks subresources).
 */
export function injectSidecarBridge(html, boot = {}) {
  const bootJson = JSON.stringify({
    token: boot.token || '',
    localUrl: boot.localUrl || '',
  }).replace(/</g, '\\u003c');
  const assetsJson = JSON.stringify(loadInlineAssets()).replace(/</g, '\\u003c');

  const injection = `
  <style id="ag-sidecar-bridge-style">
    :root {
      --vscode-editor-background: var(--background, #0f172a);
      --vscode-sideBar-background: var(--card, var(--background, #1e293b));
      --vscode-foreground: var(--foreground, #f8fafc);
      --vscode-descriptionForeground: var(--muted-foreground, #94a3b8);
      --vscode-widget-border: var(--border, rgba(255, 255, 255, 0.08));
    }
    @media (prefers-color-scheme: light) {
      :root {
        --vscode-editor-background: var(--background, #ffffff);
        --vscode-sideBar-background: var(--card, var(--background, #f8fafc));
        --vscode-foreground: var(--foreground, #0f172a);
        --vscode-descriptionForeground: var(--muted-foreground, #64748b);
        --vscode-widget-border: var(--border, #e2e8f0);
      }
    }
  </style>
  <script>
    window.__P3R_ASSETS = ${assetsJson};
    window.__P3R_ASSETS.cat = window.__P3R_ASSETS.poses.status;
    window.__P3R_ASSETS.poses.archive = window.__P3R_ASSETS.poses.main;
    (function () {
      const BOOT = ${bootJson};
      const urlParams = new URLSearchParams(window.location.search);
      const TOKEN = urlParams.get('token') || BOOT.token || '';
      let state = {};

      function ping(stage) {
        if (window.location.protocol === 'file:' && !BOOT.localUrl) return;
        const qs = new URLSearchParams({ stage });
        if (TOKEN) qs.set('token', TOKEN);
        const headers = {};
        if (TOKEN) headers['X-Sidecar-Token'] = TOKEN;
        fetch('/api/ping?' + qs.toString(), { method: 'GET', headers }).catch(() => {});
      }
      ping('head');

      window.addEventListener('message', (event) => {
        if (event.data && event.data.type === 'theme-change') {
          const vars = (event.data.payload && event.data.payload.cssVariables) || {};
          for (const [k, v] of Object.entries(vars)) {
            document.documentElement.style.setProperty(k, v);
          }
          requestAnimationFrame(() => {
            if (typeof window.syncThemeClass === 'function') window.syncThemeClass();
          });
        }
      });

      function triggerDownload(filename, content, mime) {
        const blob = new Blob([content], { type: mime });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }

      function exportCsv(data) {
        const sessions = (data && data.recent_sessions) ? data.recent_sessions : [];
        let csv = 'Date,Session ID,Project,Model,Turns,Duration (sec),Input Tokens,Cached Tokens,Output Tokens,Thinking Tokens,Total Tokens,Prompt Title\\n';
        for (const s of sessions) {
          const cleanTitle = String(s.title || '').replace(/"/g, '""');
          csv += \`"\${s.date}","\${s.convo_id}","\${s.project || 'General'}","\${s.model}","\${s.turn_count}","\${s.duration_sec}","\${s.input_tokens}","\${s.cached_tokens}","\${s.output_tokens}","\${s.thinking_tokens || 0}","\${s.total_tokens}","\${cleanTitle}"\\n\`;
        }
        triggerDownload('antigravity-usage-stats.csv', csv, 'text/csv;charset=utf-8');
      }

      function fallbackCopy(text) {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand('copy'); } catch (_) {}
        ta.remove();
      }

      async function callStats(action, msg) {
        if (window.location.protocol === 'file:' && !BOOT.localUrl) return;
        const qs = new URLSearchParams({ action });
        if (msg && msg.start) qs.set('start', msg.start);
        if (msg && msg.end) qs.set('end', msg.end);
        if (TOKEN) qs.set('token', TOKEN);
        const headers = { Accept: 'application/json' };
        if (TOKEN) headers['X-Sidecar-Token'] = TOKEN;
        try {
          const res = await fetch('/api/stats?' + qs.toString(), { method: 'GET', headers });
          if (!res.ok) {
            const errText = await res.text().catch(() => '');
            throw new Error('HTTP ' + res.status + (errText ? ': ' + errText.slice(0, 160) : ''));
          }
          const payload = await res.json();
          if (payload && payload.error) {
            ping('stats_error');
            window.postMessage({ command: 'error', message: payload.error }, '*');
          } else {
            ping('stats_ok');
            window.postMessage({ command: 'loadStats', ...payload }, '*');
          }
        } catch (err) {
          ping('fetch_err_' + encodeURIComponent(String(err && err.message ? err.message : err).slice(0, 60)));
          window.postMessage({ command: 'error', message: String(err && err.message ? err.message : err) }, '*');
        }
      }

      const isZh = () => document.documentElement.dataset.lang === 'zh-CN';

      window.acquireVsCodeApi = function () {
        return {
          getState: () => state,
          setState: (s) => { state = s || {}; },
          postMessage: (msg) => {
            if (!msg || !msg.command) return;
            switch (msg.command) {
              case 'init':
              case 'fetchStats':
              case 'refresh':
              case 'rebuild':
                callStats(msg.command, msg);
                break;
              case 'exportJSON':
                triggerDownload('antigravity-usage-stats.json', JSON.stringify(msg.data, null, 2), 'application/json;charset=utf-8');
                if (typeof window.showToast === 'function') window.showToast(isZh() ? '已导出 JSON' : 'JSON exported');
                break;
              case 'exportCSV':
                exportCsv(msg.data);
                if (typeof window.showToast === 'function') window.showToast(isZh() ? '已导出 CSV' : 'CSV exported');
                break;
              case 'copyToClipboard': {
                const text = msg.text || '';
                const done = () => { if (typeof window.showToast === 'function') window.showToast(msg.toast || (isZh() ? '已复制' : 'Copied!')); };
                if (navigator.clipboard && navigator.clipboard.writeText) {
                  navigator.clipboard.writeText(text).then(done).catch(() => { fallbackCopy(text); done(); });
                } else {
                  fallbackCopy(text);
                  done();
                }
                break;
              }
              case 'openFullDashboard': {
                const targetUrl = BOOT.localUrl || window.location.href;
                const w = window.open(targetUrl, '_blank', 'noopener,noreferrer');
                if (!w && typeof window.showToast === 'function') {
                  window.showToast((isZh() ? '请在浏览器打开链接：' : 'Open URL in browser: ') + targetUrl);
                }
                break;
              }
            }
          }
        };
      };

      window.addEventListener('DOMContentLoaded', () => {
        setTimeout(() => { if (typeof window.syncThemeClass === 'function') window.syncThemeClass(); }, 100);
      });
    })();
  </script>`;

  if (html.includes('</head>')) {
    return html.replace('</head>', () => `${injection}\n</head>`);
  }
  return `${injection}\n${html}`;
}

/** Create the stateful /api/stats handler backed by collector.py and quota_detector.js. */
export function createStatsHandler(opts = {}) {
  const scriptPath = opts.scriptPath || DEFAULT_SCRIPT;
  const getLiveQuota = opts.getLiveQuota || require(join(HERE, 'quota_detector.js')).getLiveQuota;
  let lastRange = { start: null, end: null };
  let collectorChain = Promise.resolve();

  function runCollectorSerialized(args, timeoutMs = 45000) {
    // Serialize writes to antigravity_stats_cache.json while staying non-blocking for callers.
    const next = collectorChain.then(async () => {
      const { cmd, pre } = await findPython();
      const stdout = await runExec(cmd, [...pre, scriptPath, '--json', ...args], timeoutMs);
      return JSON.parse(stdout.trim());
    });
    collectorChain = next.catch(() => {});
    return next;
  }

  return async function handleStatsQuery(query = {}) {
    try {
      const action = query.action || 'fetchStats';
      const validStart = DATE_RE.test(query.start || '') ? query.start : null;
      const validEnd = DATE_RE.test(query.end || '') ? query.end : null;

      if (action === 'init') {
        // Default to All Time on initial load so total lifetime token usage is visible immediately.
        lastRange = { start: null, end: null };
      } else if (action === 'fetchStats') {
        lastRange = { start: validStart, end: validEnd };
      }

      const range = (action === 'init' || action === 'refresh' || action === 'rebuild') ? lastRange : { start: validStart, end: validEnd };
      const args = [];
      if (action === 'rebuild') args.push('--force');
      if (range.start) args.push('--start', range.start);
      if (range.end) args.push('--end', range.end);

      const forceQuota = action === 'refresh' || action === 'rebuild';
      const timeoutMs = action === 'rebuild' ? 240000 : 45000;
      const [data, liveQuota] = await Promise.all([
        runCollectorSerialized(args, timeoutMs),
        getLiveQuota(forceQuota).catch(() => null),
      ]);
      if (liveQuota) {
        const lq = structuredClone(liveQuota);
        if (lq.gemini && data?.quota?.gemini?.active_model) {
          lq.gemini.label = data.quota.gemini.active_model;
        }
        if (lq.claude && data?.quota?.claude?.active_model) {
          lq.claude.label = data.quota.claude.active_model;
        }
        data.live_quota = lq;
      }

      return action === 'init' ? { data, defaultRange: 'all' } : { data };
    } catch (err) {
      return { error: err.stderr || err.message || String(err) };
    }
  };
}
