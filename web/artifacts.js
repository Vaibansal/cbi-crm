// What the assistant produced, shown beside the conversation: a ranked list, a customer's advice, drafts, tasks.
import { h, api, words, sentence, shortDate, money, badge, avatar, PRODUCT, STATUS, WORK } from './lib.js';
import { icon } from './icons.js';
import { messageBox } from './message.js';
import { nextStep } from './nextstep.js';

const SHORT = { PL: 'personal loan', TD: 'term deposit', OD: 'overdraft' };

export function artifactsOf(turn, index) {
  const data = (tool) => turn.steps.filter((s) => s.tool === tool && s.ok && s.data).map((s) => s.data);
  const out = [];
  const add = (key, title, glyph, body) => out.push({ id: `${index}:${key}`, title, icon: glyph, body });

  const leads = data('find_leads')[0];
  const drafts = data('draft_messages').flatMap((d) => d.drafts);
  if (leads) add('leads', `Top ${leads.leads.length} for a ${SHORT[leads.filters.product]}`, 'list', (view, redraw) => leadList(leads, drafts, view, redraw));
  const advice = data('recommend_products')[0];
  if (advice) add('customer', advice.name, 'person', (view, redraw) => customerCard(advice, data('get_transaction_insights')[0], drafts, redraw));
  if (!leads && !advice && drafts.length) add('drafts', 'Messages', 'message', (view, redraw) => h('div', { class: 'stack' },
    drafts.map((d) => h('div', {}, h('h3', {}, d.name), messageBox(d, redraw)))));
  const tasks = data('get_todays_tasks')[0];
  if (tasks) add('tasks', 'Promises and follow-ups', 'tasks', () => taskList(tasks.tasks));
  const explore = data('find_worth_exploring')[0];
  if (explore) add('explore', 'Worth a question', 'search', () => exploreList(explore.customers));
  const notes = data('search_notes')[0];
  if (notes) add('notes', 'Matching notes', 'search', () => h('div', {}, notes.matches.map((n) => h('div', { class: 'item' },
    h('a', { href: `#customer/${n.customer_id}` }, n.name), h('p', { class: 'muted small' }, `${shortDate(n.occurred_at)} · ${n.channel}`), h('p', {}, n.body)))));
  const emi = data('calculate_emi')[0];
  if (emi) add('emi', 'Instalment', 'list', () => h('div', {}, h('p', { class: 'big' }, `${emi.emi} a month`), h('p', {}, `${emi.total_repaid} in total at ${emi.annual_rate_pct}% a year.`), h('p', { class: 'muted small' }, emi.note)));
  return out;
}

export function artifactPanel(picked, all, view, choose, redraw) {
  return h('aside', { class: 'artifact', 'aria-label': 'Result' },
    h('div', { class: 'artifact-head' }, h('h2', {}, picked.title),
      all.length > 1 && h('select', { class: 'field', 'aria-label': 'Earlier results', onChange: (e) => choose(e.target.value) },
        all.map((a, i) => h('option', { value: a.id, selected: a.id === picked.id ? 'selected' : null }, `${i + 1}. ${a.title}`)))),
    h('div', { class: 'artifact-body', 'data-scroll': `artifact-${picked.id}` }, picked.body(view, redraw)));
}

function leadList(found, drafts, view, redraw) {
  const byId = Object.fromEntries(drafts.map((d) => [d.customer_id, d]));
  const key = found.query_id;
  if (view[key] === undefined) view[key] = found.leads[0]?.customer_id ?? null;
  const f = found.filters;
  const filters = [f.tier ? 'High value' : 'Any value', PRODUCT[f.product], `By ${shortDate(f.period_end)}`,
    f.channel === 'whatsapp' ? 'Reachable on WhatsApp' : 'Any channel', f.work_types?.map((w) => WORK[w]).join(' or '),
    f.min_band === 'high' && 'High likelihood only', `Up to ${f.limit}`].filter(Boolean);

  return h('div', {},
    h('div', { class: 'row tags' }, filters.map((t) => h('span', { class: 'tag' }, t))),
    found.leads.length === 0 && h('p', {}, 'No one qualifies on these filters.'),
    found.leads.map((lead) => {
      const open = view[key] === lead.customer_id;
      const draft = byId[lead.customer_id];
      return h('section', { class: `lead ${open ? 'open' : ''}` },
        h('button', { class: 'lead-head', 'aria-expanded': String(open), onClick: () => { view[key] = open ? null : lead.customer_id; redraw(); } },
          h('span', { class: 'rank' }, lead.rank),
          h('span', { class: 'who' }, h('b', {}, lead.name), h('span', { class: 'muted' }, lead.why)),
          h('span', { class: 'score' }, badge(lead.band, `${lead.band} likelihood`))),
        open && h('div', { class: 'lead-body' },
          lead.evidence && h('blockquote', {}, `“${lead.evidence.quote}”`, h('cite', {}, `${lead.evidence.channel}, ${lead.evidence.date}`)),
          reasons(lead.breakdown),
          lead.notes.map((n) => h('div', { class: 'private' }, h('b', {}, 'For you only. '), n.text)),
          messageBox(draft, redraw),
          h('a', { class: 'more', href: `#customer/${lead.customer_id}` }, 'Open customer 360', icon('arrow', 16))));
    }),
    found.left_out_total > 0 && h('details', { class: 'leftout', open: view[`${key}:out`], onToggle: (e) => { view[`${key}:out`] = e.target.open; } },
      h('summary', {}, `Not on the list, and what to do (${found.left_out_total})`),
      found.left_out.map((m) => leftOut(m, view, `${key}:${m.customer_id}`, redraw)),
      found.left_out_total > found.left_out.length && h('p', { class: 'muted small' }, `The ${found.left_out.length} closest to qualifying are shown.`)));
}

function leftOut(m, view, key, redraw) {
  const open = !!view[key];
  const changed = m.done?.some((d) => d.changes);
  return h('div', { class: `held ${open ? 'open' : ''}` },
    h('button', { class: 'held-head', 'aria-expanded': String(open), onClick: () => { view[key] = !open; redraw(); } },
      h('b', {}, m.name), h('span', { class: 'muted' }, m.reason), h('span', { class: 'caret' }, open ? '−' : '+')),
    open && m.next && h('div', { class: 'held-body' },
      nextStep(m.customer_id, m, redraw),
      changed && h('button', { class: 'primary', onClick: () => window.dispatchEvent(new CustomEvent('followup', { detail: 'Run that list again' })) }, 'Run the list again'),
      h('a', { class: 'more', href: `#customer/${m.customer_id}` }, 'Open customer 360', icon('arrow', 16))));
}

export function reasons(parts) {
  return h('div', {}, h('h3', {}, 'Why they are likely'), h('ul', { class: 'facts' },
    parts.map((p) => h('li', {}, p.label, p.detail && h('span', { class: 'muted' }, ` · ${p.detail}`)))));
}

export function productCard(p, extra, { customerId, redraw, onChanged } = {}) {
  const suitable = p.status === 'recommendable';
  return h('section', { class: 'product' },
    h('div', { class: 'spread' }, h('b', {}, p.name), badge(suitable ? p.band : p.status, suitable ? `${p.band} likelihood` : STATUS[p.status] ?? words(p.status))),
    h('p', { class: 'muted' }, p.reason),
    suitable && p.held_back && h('p', { class: 'problem' }, `Not on this month's list: ${p.held_back.toLowerCase()}`),
    redraw && p.next_best && nextStep(customerId, p.next_best, redraw, onChanged),
    suitable && p.evidence && h('blockquote', {}, `“${p.evidence.quote}”`, h('cite', {}, `${p.evidence.channel}, ${p.evidence.date}`)),
    p.illustration && h('p', { class: 'small' }, `${p.illustration.amount} over ${p.illustration.months} months: ${p.illustration.emi} a month at ${p.illustration.annual_rate_pct}%. ${p.illustration.note}.`),
    h('details', {}, h('summary', {}, 'What was checked'), h('ul', { class: 'checks' },
      p.checks.map((c) => h('li', { class: c.passed === true ? 'ok' : c.passed === false ? 'no' : 'unknown' }, icon(c.passed === true ? 'check' : c.passed === false ? 'cross' : 'search', 13), c.detail)))),
    suitable && p.breakdown && h('details', {}, h('summary', {}, 'Why they are likely'), reasons(p.breakdown)),
    extra);
}

function customerCard(advice, activity, drafts, redraw) {
  return h('div', { class: 'stack' },
    advice.promises_due.map((p) => h('div', { class: 'private' }, h('b', {}, 'Your promise. '), `${p.what}, due ${shortDate(p.due_on)}.`)),
    advice.rm_notes.map((n) => h('div', { class: 'private' }, h('b', {}, 'For you only. '), n.text)),
    drafts.map((d) => messageBox(d, redraw)),
    h('h3', {}, 'Products'), advice.products.map((p) => productCard(p, null, { customerId: advice.customer_id, redraw })),
    activity && h('div', {}, h('h3', {}, 'What their account shows'),
      activity.larger_payments.length + activity.finished_repayments.length === 0 && h('p', { class: 'muted' }, 'Nothing notable in the last 90 days.'),
      activity.larger_payments.map((p) => h('div', { class: 'item spread' }, h('span', {}, `${p.payee} `, h('span', { class: 'muted' }, `· ${p.category} · ${shortDate(p.date)}`)), h('b', {}, p.amount))),
      activity.finished_repayments.map((r) => h('div', { class: 'item' }, `${r.what} finished, last paid ${shortDate(r.last_paid)}`))),
    h('a', { class: 'more', href: `#customer/${advice.customer_id}` }, 'Open customer 360', icon('arrow', 16)));
}

export function taskList(tasks) {
  if (!tasks.length) return h('p', { class: 'muted' }, 'Nothing is due.');
  return h('div', {}, tasks.map((t) => h('a', { class: 'person', href: `#customer/${t.customer_id}` }, avatar(t.name),
    h('span', {}, h('b', {}, t.name), h('span', { class: 'muted' }, `${t.description}, ${shortDate(t.due_on)}`)),
    badge(t.urgency === 'upcoming' ? '' : 'medium', sentence(t.urgency)))));
}

export function exploreList(rows) {
  return h('div', {}, h('p', { class: 'muted small' }, 'These are not leads: a question to ask, never a pitch.'),
    rows.map((r) => h('a', { class: 'person', href: `#customer/${r.customer_id}` }, avatar(r.name),
      h('span', {}, h('b', {}, r.name), h('span', { class: 'muted' }, r.signal), h('span', {}, r.question)))));
}
