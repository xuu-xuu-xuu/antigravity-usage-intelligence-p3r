import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createStatsHandler, findPython, injectSidecarBridge } from './bridge.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));

const rawHtml = readFileSync(join(HERE, 'dashboard.html'), 'utf8');
const bridgedHtml = injectSidecarBridge(rawHtml, { token: 'test-token-123', localUrl: 'http://127.0.0.1:8095/' });
assert.ok(!bridgedHtml.includes('src="/preload.js"'), 'Should not rely on external /preload.js');
assert.ok(bridgedHtml.includes('test-token-123'), 'Should embed sidecar token');
assert.ok(bridgedHtml.includes('X-Sidecar-Token'), 'Should attach X-Sidecar-Token header');
assert.ok(bridgedHtml.includes('window.acquireVsCodeApi'), 'Missing acquireVsCodeApi shim');
assert.ok(bridgedHtml.includes('--vscode-editor-background: var(--background'), 'Missing CSS var bridge');
assert.ok(bridgedHtml.includes('id="p3r-theme-style"'), 'Missing P3R theme stylesheet');
assert.ok(bridgedHtml.includes('id="w-stage-bg"'), 'Missing P3R dual-buffer stage container');
assert.ok(bridgedHtml.includes('id="p3r-viewport"') && bridgedHtml.includes('id="p3r-intro-splash"'), 'Missing 16:9 stage viewport or Memento Mori intro');
assert.ok(bridgedHtml.includes('data-out-pose="main"') && bridgedHtml.includes('data-in-pose="main"'), 'Missing 4-layer pre-decoded stage pose images');
assert.ok(bridgedHtml.includes('id="w-edge-ribbon"'), 'Missing P3R diagonal edge ribbon transition layer');
assert.ok(bridgedHtml.includes('id="w-tab-cursor"') && bridgedHtml.includes('id="w-shard-cursor"'), 'Missing P3R shard cursors');
assert.ok(bridgedHtml.includes('id="panel-main"') && bridgedHtml.includes('id="panel-status"') && bridgedHtml.includes('id="panel-models"') && bridgedHtml.includes('id="panel-chronicle"'), 'Missing 4 P3R scene panels');
assert.ok(bridgedHtml.includes('data:image/webp;base64,'), 'Missing inline WebP sprite assets');
assert.equal((bridgedHtml.match(/data:image\/webp;base64,/g) || []).length, 4, 'Should inline all 4 unique character poses without duplicates');
assert.ok(bridgedHtml.includes('function setTab('), 'Missing per-tab dynamic scene & pose switcher');
for (const m of bridgedHtml.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/gi)) {
  new Function(m[1]);
}
assert.ok(bridgedHtml.indexOf('window.acquireVsCodeApi') < bridgedHtml.indexOf('const vscode ='), 'Shim must run before dashboard script');

const py = await findPython();
assert.ok(py && py.cmd, 'Python 3 interpreter should resolve');

function verifyReconciliation(data, label) {
  const s = data.summary;
  assert.equal(s.total_input_tokens + s.total_cached_tokens + s.total_output_tokens, s.total_tokens, `${label}: token components must sum to total_tokens`);
  assert.ok(s.total_thinking_tokens <= s.total_output_tokens, `${label}: thinking_tokens (${s.total_thinking_tokens}) must be <= output_tokens (${s.total_output_tokens})`);
  const dailySum = (data.daily || []).reduce((a, d) => a + d.total, 0);
  const modelSum = (data.models_list || []).reduce((a, m) => a + m.total, 0);
  const projSum = (data.projects || []).reduce((a, p) => a + p.total, 0);
  assert.equal(dailySum, s.total_tokens, `${label}: daily sum (${dailySum}) !== summary (${s.total_tokens})`);
  assert.equal(modelSum, s.total_tokens, `${label}: models sum (${modelSum}) !== summary (${s.total_tokens})`);
  assert.equal(projSum, s.total_tokens, `${label}: projects sum (${projSum}) !== summary (${s.total_tokens})`);
  for (const sess of data.recent_sessions || []) {
    assert.ok(sess.total_tokens > 0 && sess.turn_count > 0, `${label}: phantom 0-token session ${sess.convo_id}`);
  }
}

const t0 = Date.now();
const handleStats = createStatsHandler();
const allTimeRes = await handleStats({ action: 'fetchStats' });
const coldMs = Date.now() - t0;
assert.ok(!allTimeRes.error, `Unexpected error: ${allTimeRes.error}`);
verifyReconciliation(allTimeRes.data, 'AllTime');
assert.equal(allTimeRes.data.live_quota?.is_live, true, 'live_quota should resolve cleanly');
assert.ok((allTimeRes.data.models_list || []).length >= 3, 'Should detect multiple distinct models');
assert.ok((allTimeRes.data.models_list || []).some((m) => m.name.includes('Claude')), 'Should detect Claude usage');
assert.ok((allTimeRes.data.models_list || []).some((m) => m.name.includes('Gemini 4')), 'Should detect Gemini 4 usage');
assert.ok(allTimeRes.data.quota.window_tokens < allTimeRes.data.summary.total_tokens, '5h window must not include all historical tokens');

const t1 = Date.now();
const initRes = await handleStats({ action: 'init', start: '2026-11-19', end: '2026-11-19' });
const warmMs = Date.now() - t1;
assert.equal(initRes.defaultRange, 'all');

const todayRes = await handleStats({ action: 'fetchStats', start: '2026-11-19', end: '2026-11-19' });
assert.equal(todayRes.data.time_range.start, '2026-11-19');
verifyReconciliation(todayRes.data, 'Today');
assert.ok(todayRes.data.summary.total_tokens < allTimeRes.data.summary.total_tokens, 'Today tokens should be strictly less than All Time');

const yesterdayRes = await handleStats({ action: 'fetchStats', start: '2026-11-18', end: '2026-11-18' });
verifyReconciliation(yesterdayRes.data, 'Yesterday');
assert.ok(yesterdayRes.data.summary.total_tokens > 0, 'Yesterday (2026-11-18) must have non-zero tokens');

const refreshRes = await handleStats({ action: 'refresh' });
assert.equal(refreshRes.data.time_range.start, '2026-11-18', 'refresh should preserve lastRange');

console.log(
  JSON.stringify(
    {
      ok: true,
      cold_ms: coldMs,
      warm_ms: warmMs,
      all_time: allTimeRes.data.summary,
      today_tokens: todayRes.data.summary.total_tokens,
      yesterday_tokens: yesterdayRes.data.summary.total_tokens,
      daily: allTimeRes.data.daily.map((d) => ({ date: d.date, total: d.total, turns: d.turns, sessions: d.sessions })),
      models: allTimeRes.data.models_list,
      quota_5h: {
        window_tokens: allTimeRes.data.quota.window_tokens,
        window_turns: allTimeRes.data.quota.window_turns,
        gemini: allTimeRes.data.quota.gemini,
        claude: allTimeRes.data.quota.claude,
      },
      live_quota: allTimeRes.data.live_quota,
      projects: allTimeRes.data.projects.map((p) => ({ name: p.name, total: p.total, sessions: p.sessions })),
      sample_sessions: allTimeRes.data.recent_sessions.slice(0, 10).map((s) => ({
        date: s.date,
        project: s.project,
        title: s.title,
        model: s.model,
        turns: s.turn_count,
        total: s.total_tokens,
        duration_sec: s.duration_sec,
      })),
    },
    null,
    2
  )
);
