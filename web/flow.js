// How a request was carried out: the context carried in, each tool call with its stages, and what it cost.
// The same view is used live in the conversation and afterwards on the Activity page.
import { h, seconds, badge } from './lib.js';
import { icon } from './icons.js';

const json = (value) => h('pre', {}, JSON.stringify(value, null, 2));
const money = (usd) => `$${usd.toFixed(4)}`;

function modelCalls(list) {
  return (list ?? []).map((m) => h('div', { class: 'modelcall' }, m.ok
    ? `Model ${m.purpose}: ${m.served_by ?? m.model}, ${seconds(m.ms)}, ${m.input_tokens} tokens in (${m.cached_tokens ?? 0} cached), ${m.output_tokens} out, ${money(m.cost_usd)}`
    : `Model ${m.purpose}: ${m.model} failed after ${seconds(m.ms)} (${m.error})`));
}

// For the RM: what was done, in plain words. With `tech` (the system log) it also shows the tool, timing and data.
export function step(e, number, tech) {
  const key = `${number}:${e.tool}`;
  return h('li', { class: e.ok ? 'step' : 'step failed' },
    h('span', { class: 'num' }, e.ok ? number : icon('cross', 12)),
    h('div', {},
      h('div', { class: 'step-head' }, h('b', {}, e.title), tech && h('code', {}, e.tool), tech && h('span', { class: 'muted' }, seconds(e.ms))),
      (tech || !e.stages?.length) && h('p', { class: 'muted' }, e.summary),
      e.stages?.length > 0 && h('ol', { class: 'stages' }, e.stages.map((s, i) => h('li', { style: `--i:${i}` },
        h('span', { class: 'count' }, s.count), h('span', {}, h('b', {}, s.label), h('span', { class: 'muted' }, s.detail))))),
      tech && modelCalls(e.model_calls),
      tech && h('button', { class: 'link', 'aria-expanded': String(!!tech.open[key]), onClick: () => { tech.open[key] = !tech.open[key]; tech.redraw(); } }, tech.open[key] ? 'Hide input and output' : 'Input and output'),
      tech?.open[key] && [h('p', { class: 'muted small' }, 'Input'), json(e.input), e.data && [h('p', { class: 'muted small' }, 'Output'), json(e.data)]]));
}

export function contextLine(items) {
  if (!items?.length) return null;
  return h('div', { class: 'context' }, h('span', {}, 'Remembering'), items.map((i) => h('span', { class: 'tag' }, i)));
}

export function runLine(run) {
  if (!run) return null;
  const who = run.model ?? 'Keyword planner (AI off)';
  const cost = run.model ? ` · ${run.input_tokens + run.output_tokens} tokens · ${money(run.cost_usd)}` : ' · no model cost';
  return h('div', { class: 'runline' }, `${who} · ${run.tool_calls} tool ${run.tool_calls === 1 ? 'call' : 'calls'} · ${seconds(run.duration_ms)}${cost} · rules ${run.rule_version}`);
}

// A saved trace, event by event, for the Activity page.
export function traceList(trace, open, redraw) {
  let n = 0;
  return h('ol', { class: 'steps' }, trace.map((e) => {
    if (e.type === 'context') return h('li', { class: 'plain' }, contextLine(e.items));
    if (e.type === 'thought') {
      return h('li', { class: 'plain' }, h('p', { class: 'muted' }, `${e.by === 'claude' ? 'Model' : 'Keyword planner'} decided to ${e.tools.length ? `call ${e.tools.join(', ')}` : 'answer'} (${seconds(e.ms)})`), modelCalls(e.model_calls));
    }
    if (e.type === 'notice') return h('li', { class: 'plain' }, h('div', { class: 'problem' }, e.text));
    if (e.type === 'call') {
      return h('li', { class: 'plain' }, h('b', {}, `Read the call with ${e.read_by}`), h('p', { class: 'muted' }, `${e.heard} statements heard, ${e.kept} kept after checking each quote against the transcript.`), modelCalls(e.model_calls));
    }
    if (e.type === 'edit') {
      return h('li', { class: 'plain' }, h('b', {}, `Checked the RM's wording with ${e.checked_by} `), badge(e.problems.length ? 'blocked' : 'recommendable', e.problems.length ? 'blocked' : 'passed'),
        h('div', { class: 'bubble' }, e.text), e.problems.map((p) => h('div', { class: 'problem' }, p.detail)), modelCalls(e.model_calls));
    }
    n += 1;
    return step(e, n, { open, redraw });
  }));
}
