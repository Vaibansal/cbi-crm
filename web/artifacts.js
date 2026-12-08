// What the assistant produced, shown beside the conversation: a ranked list, a customer's advice, drafts, tasks.
import { h, api, forget, words, sentence, shortDate, money, badge, avatar, aProduct, INTENT, PRODUCT, STATUS, WORK } from './lib.js';
import { icon } from './icons.js';
import { messageBox } from './message.js';
import { nextStep } from './nextstep.js';

export function artifactsOf(turn, index) {
  const data = (tool) => turn.steps.filter((s) => s.tool === tool && s.ok && s.data).map((s) => s.data);
  const out = [];
  const add = (key, title, glyph, body) => out.push({ id: `${index}:${key}`, title, icon: glyph, body });

  const leads = data('find_leads')[0];
  const drafts = data('draft_messages').flatMap((d) => d.drafts);
  if (leads) add('leads', `Top ${leads.leads.length} for ${aProduct(leads.filters.product)}`, 'list', (view, redraw) => leadList(leads, drafts, view, redraw));
  const advice = data('recommend_products')[0];
  if (advice) add('customer', advice.name, 'person', (view, redraw) => customerCard(advice, data('get_transaction_insights')[0], drafts, redraw));
  if (!leads && !advice && drafts.length) add('drafts', 'Messages', 'message', (view, redraw) => h('div', { class: 'stack' },
    drafts.map((d) => h('div', {}, h('h3', {}, d.name), messageBox(d, redraw)))));
  const plan = data('plan_my_day')[0];
  if (plan) add('plan', 'What to do next', 'tasks', () => planList(plan));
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
          h('span', { class: 'score' }, badge(`intent-${lead.intent}`, INTENT[lead.intent]), badge(lead.band, `${lead.band} likelihood`))),
        open && h('div', { class: 'lead-body' },
          lead.evidence && h('blockquote', {}, `“${lead.evidence.quote}”`, h('cite', {}, `${lead.evidence.channel}, ${lead.evidence.date}`)),
          reasons(lead.breakdown, lead.intent),
          lead.ask && h('p', { class: 'ask-this' }, h('b', {}, 'Ask them: '), lead.ask),
          lead.notes.map((n) => h('div', { class: 'private' }, h('b', {}, 'For you only. '), n.text)),
          messageBox(draft, redraw),
          outcome(lead, view, redraw),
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

const OUTCOMES = { spoke: 'Spoke', interested: 'Interested', not_interested: 'Not interested', bought: 'Bought' };

// What happened next. "Not interested" keeps the product off the list; the rest is the record to learn from.
function outcome(lead, view, redraw) {
  const key = `outcome:${lead.recommendation_id}`;
  const record = async (code) => {
    try { view[key] = (await api(`/recommendations/${lead.recommendation_id}/outcome`, { outcome: code })).done; forget('portfolio'); forget('customer:'); } catch (error) { view[key] = error.message; }
    redraw();
  };
  return h('div', { class: 'row' }, h('span', { class: 'small muted' }, 'After you speak:'),
    view[key] ? h('span', { class: 'ok-note' }, `✓ ${view[key]}`)
      : Object.entries(OUTCOMES).map(([code, label]) => h('button', { class: 'chip', onClick: () => record(code) }, label)));
}

export function reasons(parts, intent) {
  return h('div', {}, h('h3', {}, intent === 'likely' ? 'What their records show' : 'Why now'), h('ul', { class: 'facts' },
    parts.map((p) => h('li', {}, p.label, p.detail && h('span', { class: 'muted' }, ` · ${p.detail}`)))));
}

export function productCard(p, extra, { customerId, redraw, onChanged } = {}) {
  const suitable = p.status === 'recommendable';
  return h('section', { class: 'product' },
    h('div', { class: 'spread' }, h('b', {}, p.name), h('span', { class: 'row' }, p.intent && badge(`intent-${p.intent}`, INTENT[p.intent]),
      badge(suitable ? p.band : p.status, suitable ? `${p.band} likelihood` : STATUS[p.status] ?? words(p.status)))),
    h('p', { class: 'muted' }, p.reason),
    suitable && p.held_back && h('p', { class: 'problem' }, `Not on this month's list: ${p.held_back.toLowerCase()}`),
    redraw && p.next_best && nextStep(customerId, p.next_best, redraw, onChanged),
    suitable && p.evidence && h('blockquote', {}, `“${p.evidence.quote}”`, h('cite', {}, `${p.evidence.channel}, ${p.evidence.date}`)),
    p.illustration && h('p', { class: 'small' }, `${p.illustration.amount} over ${p.illustration.months} months: ${p.illustration.emi} a month at ${p.illustration.annual_rate_pct}%. ${p.illustration.note}.`),
    h('details', {}, h('summary', {}, 'What was checked'), h('ul', { class: 'checks' },
      p.checks.map((c) => h('li', { class: c.passed === true ? 'ok' : c.passed === false ? 'no' : 'unknown' }, icon(c.passed === true ? 'check' : c.passed === false ? 'cross' : 'search', 13), c.detail)))),
    suitable && p.ask && h('p', { class: 'ask-this' }, h('b', {}, 'Ask them: '), p.ask),
    suitable && p.breakdown && h('details', {}, h('summary', {}, 'Why'), reasons(p.breakdown, p.intent)),
    extra);
}

function customerCard(advice, activity, drafts, redraw) {
  return h('div', { class: 'stack' },
    advice.promises_due.map((p) => h('div', { class: 'private' }, h('b', {}, 'Your promise. '), `${p.what}, due ${shortDate(p.due_on)}.`)),
    advice.rm_notes.map((n) => h('div', { class: 'private' }, h('b', {}, 'For you only. '), n.text)),
    drafts.map((d) => messageBox(d, redraw)),
    advice.next_actions?.[0] && h('div', {}, h('h3', {}, 'Next best action'), actionCard(advice.customer_id, advice.next_actions[0], redraw)),
    h('h3', {}, 'Products'), products(advice.products, (p) => productCard(p, null, { customerId: advice.customer_id, redraw })),
    activity && h('div', {}, h('h3', {}, 'What their account shows'),
      activity.larger_payments.length + activity.finished_repayments.length === 0 && h('p', { class: 'muted' }, 'Nothing notable in the last 90 days.'),
      activity.larger_payments.map((p) => h('div', { class: 'item spread' }, h('span', {}, `${p.payee} `, h('span', { class: 'muted' }, `· ${p.category} · ${shortDate(p.date)}`)), h('b', {}, p.amount))),
      activity.finished_repayments.map((r) => h('div', { class: 'item' }, `${r.what} finished, last paid ${shortDate(r.last_paid)}`))),
    h('a', { class: 'more', href: `#customer/${advice.customer_id}` }, 'Open customer 360', icon('arrow', 16)));
}

// Products with a reason on record first; the rest are folded away.
export function products(all, card) {
  const live = all.filter((p) => p.status === 'recommendable' || p.raised);
  const rest = all.filter((p) => !live.includes(p));
  return h('div', {}, live.length === 0 && h('p', { class: 'muted' }, 'Nothing to offer right now.'), live.map(card),
    rest.length > 0 && h('details', {}, h('summary', {}, `Other products, with no reason now (${rest.length})`), rest.map(card)));
}

const HOW = { call: 'Call them', message: 'A WhatsApp message is fine' };

export function actionCard(customerId, action, redraw, onChanged) {
  action.info ??= { facts: action.why, next: action.title, buttons: action.buttons, say: action.say };
  return h('div', {},
    h('div', { class: 'row' }, h('span', { class: 'tag' }, action.group), action.product && h('span', { class: 'tag' }, PRODUCT[action.product]),
      h('span', { class: 'muted small' }, HOW[action.how])),
    nextStep(customerId, action.info, redraw, onChanged));
}

export function planList(plan) {
  return h('div', {},
    h('div', { class: 'row tags' }, Object.entries(plan.counts).map(([group, count]) => h('span', { class: 'tag' }, `${group}: ${count}`))),
    plan.actions.map((a) => h('a', { class: 'person', href: `#customer/${a.customer_id}` }, avatar(a.name),
      h('span', {}, h('b', {}, a.name), h('span', {}, a.title), h('span', { class: 'muted' }, a.why[0])),
      badge(['promise', 'application'].includes(a.kind) ? 'medium' : '', a.group))));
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
