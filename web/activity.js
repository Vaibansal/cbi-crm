// Activity: every request the system handled, how it was carried out, why each customer was shown,
// and how the system scores on its tests. For the team that runs it.
import { h, api, load, forget, shortDate, seconds, words, badge, PRODUCT } from './lib.js';
import { traceList } from './flow.js';
import { table } from './dashboard.js';

let picked = null;
let tab = 'runs';
let open = {};
export const resetActivity = () => { picked = null; open = {}; forget('ops'); };

const money = (usd) => `$${usd.toFixed(4)}`;
const MODE = { claude: 'AI model', keyword: 'No model', fallback: 'Model failed, fallback' };

export function activityPage(redraw) {
  const found = load('ops', '/ops/summary', redraw);
  if (found.loading) return h('p', { class: 'muted page' }, 'Loading…');
  if (found.error) return h('p', { class: 'problem' }, found.error);
  const { totals: t, runs, evaluation } = found.data;
  if (!picked && runs.length) picked = runs[0].run_id;
  const tile = (label, value, note) => h('section', { class: 'card kpi' }, h('span', {}, label), h('strong', {}, value), h('span', { class: 'muted small' }, note));
  const drafts = Object.values(t.drafts).reduce((a, b) => a + b, 0);

  return h('div', { class: 'page' },
    h('header', {}, h('div', {}, h('h1', {}, 'System log'), h('p', { class: 'muted' }, 'For the team running the assistant: every request, the tools it used, and test results.')),
      h('div', { class: 'tabs' }, [['runs', 'Requests'], ['evaluation', 'Evaluation']].map(([key, label]) =>
        h('button', { 'aria-selected': String(tab === key), onClick: () => { tab = key; redraw(); } }, label)),
        h('button', { onClick: () => { resetActivity(); redraw(); } }, 'Refresh'))),
    h('div', { class: 'grid kpis' },
      tile('Questions', t.questions, `${t.calls_read} calls read`),
      tile('Median time', seconds(t.median_ms), `95th percentile ${seconds(t.p95_ms)}`),
      tile('Tool calls', t.tool_calls, `${t.tool_failures} refused or failed`),
      tile('Model cost', money(t.cost_usd), `${t.model_calls} model calls, ${t.fallbacks} fallbacks`),
      tile('Drafts', drafts, `${t.drafts.simulated_sent ?? 0} approved, ${t.drafts.blocked ?? 0} blocked`)),
    tab === 'evaluation' ? evaluationView(evaluation) : h('div', { class: 'grid runs-layout' },
      h('section', { class: 'card runs', 'data-scroll': 'runs' }, h('h2', {}, 'Requests'),
        runs.length === 0 && h('p', { class: 'muted' }, 'Nothing yet.'),
        runs.map((r) => h('button', { class: 'past', 'aria-current': picked === r.run_id ? 'true' : null, onClick: () => { picked = r.run_id; open = {}; redraw(); } },
          h('span', {}, r.question, h('span', { class: 'muted small block' }, `${r.rm_name} · ${MODE[r.mode]} · ${seconds(r.duration_ms)}`)),
          r.had_refusal && badge('blocked', 'refused')))),
      h('div', { class: 'stack' }, detail(redraw))));
}

function detail(redraw) {
  if (!picked) return null;
  const found = load(`ops:run:${picked}`, `/ops/runs/${picked}`, redraw);
  if (found.loading) return h('p', { class: 'muted' }, 'Loading…');
  if (found.error) return h('p', { class: 'problem' }, found.error);
  const r = found.data;
  // The saved results belong to the successful steps, in order.
  const results = [...(r.results ?? [])];
  const trace = r.trace.map((e) => (e.type === 'step' && e.ok ? { ...e, data: results.shift()?.data } : e));
  const leftOut = r.trace.find((e) => e.evidence?.left_out)?.evidence;
  return [
    h('section', { class: 'card stack' },
      h('h2', {}, r.question),
      h('p', { class: 'muted small' }, `${r.run_id} · ${r.rm_name} · ${shortDate(r.asked_at)} · ${MODE[r.mode]}${r.model_version ? ` (${r.model_version})` : ''} · rules ${r.rule_version} · ${seconds(r.duration_ms)} · ${money(r.cost_usd)}`),
      h('div', { class: 'reply' }, r.answer),
      traceList(trace, open, redraw)),
    r.customers.length > 0 && h('section', { class: 'card' }, h('h2', {}, 'Why each customer was shown'),
      r.customers.map((c) => h('details', { class: 'item' },
        h('summary', {}, `${c.position ? `${c.position}. ` : ''}${c.name} · ${PRODUCT[c.product_id]} · ${words(c.reason_code)}${c.explanation.points ? ` · ${c.explanation.points} points` : ''}${c.draft_status ? ` · draft ${words(c.draft_status)}` : ''}`),
        h('div', { class: 'stack' },
          c.evidence.map((f) => h('blockquote', {}, `“${f.quote}”`, h('cite', {}, `${f.channel}, ${shortDate(f.said_at)} · ${f.status}`))),
          h('ul', { class: 'checks' }, c.explanation.checks.map((k) => h('li', { class: k.passed === false ? 'no' : k.passed ? 'ok' : 'unknown' }, `${k.passed === true ? '✓' : k.passed === false ? '✕' : '?'} ${k.detail}`))),
          c.message && h('div', { class: 'bubble' }, c.message))))),
    leftOut?.left_out?.length > 0 && h('section', { class: 'card' }, h('h2', {}, 'Closest to qualifying, and why they were left out'),
      table(['Customer', 'Reason'], leftOut.left_out.map((x) => ({ cells: [x.name, x.reason] })))),
  ];
}

function evaluationView(reports) {
  if (reports.length === 0) return h('section', { class: 'card' }, h('p', {}, 'No evaluation has been run. Run: python -m evals'));
  return h('div', { class: 'stack' }, reports.map((report) => h('section', { class: 'card' },
    h('div', { class: 'spread' }, h('h2', {}, report.mode_label), badge(report.passed ? 'recommendable' : 'blocked', report.passed ? 'release gates pass' : 'release gate failed')),
    h('p', { class: 'muted small' }, `Run ${new Date(report.run_at).toLocaleString('en-IN')} · ${report.model ?? 'no model'}`),
    report.suites.map((s) => h('details', { class: 'item' },
      h('summary', {}, `${s.gate ? 'Gate' : 'Quality'} · ${s.title}: ${s.passed} of ${s.total}`),
      h('p', { class: 'muted small' }, `${s.question}${s.note ? ` (${s.note})` : ''}`),
      s.failures.length === 0 ? h('p', { class: 'small' }, 'No failures.') : h('ul', { class: 'checks' }, s.failures.map((f) => h('li', {}, f))))))));
}
