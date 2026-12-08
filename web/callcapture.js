// A call becomes the next action: the assistant proposes what was said, the RM decides, the list changes.
import { h, api, load, store, shortDate, badge, PRODUCT } from './lib.js';

const fresh = () => ({ transcript: '', heard: null, result: null, error: '', busy: false });
let state = fresh();
export const resetCall = () => { state = fresh(); };

const KINDS = { interest: 'Interest', need: 'Need', refusal: 'Refusal', deferral: 'Asked to wait', withdrawal: 'Withdrawn', secured_preference: 'Prefers borrowing against deposit', enquiry_closed: 'Enquiry closed' };

export function callCapture(customerId, redraw, changed) {
  const samples = load('samples', '/sample-calls', redraw).data ?? [];
  const mine = samples.filter((s) => !s.customer_id || s.customer_id === customerId);
  const run = async (work) => {
    state.error = '';
    state.busy = true;
    redraw();
    try { await work(); } catch (error) { state.error = error.message; }
    state.busy = false;
    redraw();
  };
  const read = () => run(async () => {
    const heard = await api('/calls', { customer_id: customerId, transcript: state.transcript, use_ai: store.useAi });
    heard.facts.forEach((f) => { f.accept = true; f.changes = {}; });
    heard.promises.forEach((p) => { p.accept = true; });
    state.heard = heard;
  });
  const confirm = () => run(async () => {
    state.result = await api(`/calls/${state.heard.interaction_id}/confirm`, {
      decisions: state.heard.facts.map((f) => ({ fact_id: f.fact_id, accept: f.accept, changes: f.changes })),
      promises: state.heard.promises.filter((p) => p.accept).map(({ product, what, due_on }) => ({ product, what, due_on })),
    });
    changed();
  });

  const { heard, result } = state;
  return h('section', { class: 'card stack' },
    h('h2', {}, result ? 'What changed' : heard ? 'Check what was heard' : 'Add a call'),
    !heard && [
      mine.length > 0 && h('label', {}, 'Sample calls', h('select', { class: 'field', onChange: (e) => { state.transcript = mine.find((s) => s.id === e.target.value)?.transcript ?? ''; redraw(); } },
        h('option', { value: '' }, 'Choose one, or paste your own'), mine.map((s) => h('option', { value: s.id }, s.label)))),
      h('label', {}, 'Transcript', h('textarea', { id: 'transcript', onInput: (e) => { state.transcript = e.target.value; } }, state.transcript)),
      h('div', { class: 'row' }, h('button', { class: 'primary', disabled: state.busy, onClick: () => (state.transcript.trim() ? read() : (state.error = 'Paste a transcript first.', redraw())) }, state.busy ? 'Reading…' : 'Read the call')),
      h('p', { class: 'muted small' }, 'Nothing counts until you confirm it.'),
    ],
    heard && !result && [
      heard.notices.map((n) => h('div', { class: 'private small' }, n)),
      heard.facts.length === 0 && h('p', {}, 'No statement about a loan or a deposit was found.'),
      heard.facts.map((f) => factCard(f, redraw)),
      heard.promises.map((p) => h('div', { class: 'heard' },
        h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: p.accept, onChange: (e) => { p.accept = e.target.checked; } }), 'You promised'),
        h('div', { class: 'fields' },
          h('label', { class: 'wide' }, 'What', h('input', { class: 'field', value: p.what, onInput: (e) => { p.what = e.target.value; } })),
          h('label', {}, 'Due', h('input', { class: 'field', type: 'date', value: p.due_on, onInput: (e) => { p.due_on = e.target.value; } }))))),
      h('div', { class: 'row' }, h('button', { class: 'primary', disabled: state.busy, onClick: confirm }, 'Confirm'),
        h('button', { class: 'secondary', onClick: () => { resetCall(); redraw(); } }, 'Start again')),
    ],
    result && [
      h('p', {}, h('b', {}, result.rank_after
        ? `${result.name} is now number ${result.rank_after} on your personal-loan list${result.rank_before ? ` (was ${result.rank_before})` : ' (was not on it)'}.`
        : `${result.name} is not in the personal-loan top five.`), result.displaced.length ? ` ${result.displaced.map((d) => d.name).join(', ')} dropped out.` : ''),
      result.tasks.map((t) => h('div', { class: 'private' }, h('b', {}, 'New task. '), `${t.what}, due ${shortDate(t.due_on)}.`)),
      h('h3', {}, 'Personal-loan top five now'),
      result.top_five.map((l) => h('a', { class: 'item spread', href: `#customer/${l.customer_id}` },
        h('span', {}, h('b', {}, `${l.rank}. ${l.name}`), l.new ? ' (new)' : '', h('span', { class: 'muted small block' }, l.why)), badge(l.band, l.band))),
      h('div', { class: 'row' }, h('button', { class: 'secondary', onClick: () => { resetCall(); redraw(); } }, 'Add another call')),
    ],
    state.error && h('div', { class: 'problem' }, state.error));
}

function factCard(f, redraw) {
  const field = (label, key, type) => h('label', {}, label, h('input', {
    class: 'field', type, value: f.changes[key] ?? f[key] ?? '',
    onInput: (e) => { f.changes[key] = e.target.value === '' ? null : type === 'number' ? Number(e.target.value) : e.target.value; },
  }));
  return h('div', { class: `heard ${f.accept ? '' : 'off'}` },
    h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: f.accept, onChange: (e) => { f.accept = e.target.checked; redraw(); } }), `${KINDS[f.kind]} · ${PRODUCT[f.product]}`),
    h('blockquote', {}, `“${f.quote}”`),
    ['interest', 'need'].includes(f.kind) && h('div', { class: 'fields' },
      field('Amount (₹)', 'amount', 'number'), field('Term (months)', 'term_months', 'number'),
      f.product === 'TD' ? null : field('Needed by', 'needed_on', 'date')));
}
