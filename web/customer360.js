// One customer, all that the bank knows and may use: money, products, activity, conversations, links.
import { h, api, load, forget, store, money, shortDate, longDate, monthName, words, sentence, badge, avatar, WORK, PRODUCT, TIER } from './lib.js';
import { icon } from './icons.js';
import { productCard, products, actionCard } from './artifacts.js';
import { messageBox } from './message.js';
import { line, bars, COLOURS } from './charts.js';
import { table } from './dashboard.js';
import { callCapture, resetCall } from './callcapture.js';

let tab = 'overview';
let drafts = {};
let shownFor = null;
export const resetCustomer = () => { drafts = {}; };

const TABS = { overview: 'Overview', transactions: 'Transactions', conversations: 'Conversations', relationships: 'Relationships' };
const card = (title, ...body) => h('section', { class: 'card' }, h('h2', {}, title), body);
const fact = (label, value) => h('div', { class: 'fact-row' }, h('span', { class: 'muted' }, label), h('b', {}, value ?? '—'));

export function customerPage(redraw, id) {
  if (shownFor !== id) { shownFor = id; tab = 'overview'; drafts = {}; resetCall(); }
  const found = load(`customer:${id}`, `/customers/${encodeURIComponent(id)}`, redraw);
  const back = h('a', { class: 'more', href: '#customers' }, icon('back', 16), 'All customers');
  if (found.loading) return h('div', { class: 'page' }, back, h('p', { class: 'muted' }, 'Loading…'));
  if (found.error) return h('div', { class: 'page' }, back, h('p', { class: 'problem' }, found.error));
  const d = found.data;
  const { profile, money: m } = d;
  const last = profile.conversations[0];
  const kpi = (label, value, note) => h('section', { class: 'card kpi' }, h('span', {}, label), h('strong', {}, value), h('span', { class: 'muted small' }, note));

  return h('div', { class: 'page customer' },
    back,
    h('header', {},
      h('div', { class: 'identity' }, avatar(profile.name, 'large'), h('div', {},
        h('h1', {}, profile.name),
        h('div', { class: 'row' }, [TIER[m.tier], WORK[profile.work_type], sentence(m.segment), `Age ${profile.age}`, profile.language === 'hinglish' ? 'Prefers Hinglish' : 'Prefers English', last && `Last contact ${shortDate(last.occurred_at)}`].filter(Boolean)
          .map((t) => h('span', { class: 'tag' }, t))))),
      h('div', { class: 'row' },
        h('button', { class: 'secondary', onClick: () => { tab = 'conversations'; redraw(); } }, icon('calls', 16), 'Add a call'),
        h('button', { class: 'primary', onClick: () => window.dispatchEvent(new CustomEvent('ask', { detail: `What should I discuss with ${profile.name}?` })) }, icon('ask', 16), 'Ask the assistant'))),
    h('div', { class: 'grid kpis four' },
      kpi('Relationship value', money(m.relationship_value), 'all accounts, loans and cards today'),
      kpi('Deposits and investments', money(m.deposits + m.investments), `average of last 3 month ends: ${money(m.average_balance)}`),
      kpi('Loans and card dues', money(m.loans + m.cards), `repaying ${money(m.monthly_debt)} a month`),
      kpi('Credit score', m.credit_score ?? '—', m.credit_checked_on ? `checked ${longDate(m.credit_checked_on)}` : 'no check on file')),
    h('div', { class: 'tabs', role: 'tablist' }, Object.entries(TABS).map(([key, label]) =>
      h('button', { role: 'tab', 'aria-selected': String(tab === key), onClick: () => { tab = key; redraw(); } }, label))),
    ({ overview, transactions, conversations, relationships })[tab](d, redraw, id));
}

function overview(d, redraw, id) {
  const { advice, profile, money: m, permissions } = d;
  const write = async (product) => {
    drafts[product] = { loading: true };
    redraw();
    try { drafts[product] = await api(`/customers/${encodeURIComponent(id)}/draft`, { product, use_ai: store.useAi }); } catch (error) { drafts[product] = { status: 'refused', reason: error.message }; }
    redraw();
  };
  const action = (p) => {
    if (p.status !== 'recommendable') return null;
    const draft = drafts[p.product];
    if (draft?.loading) return h('p', { class: 'muted' }, 'Writing and checking…');
    if (draft) return messageBox(draft, redraw);
    return d.can_message[p.product] ? h('button', { class: 'primary', onClick: () => write(p.product) }, icon('message', 16), 'Write WhatsApp message')
      : null;
  };

  const changed = () => { forget(`customer:${id}`); redraw(); };
  const [first, ...later] = advice.next_actions;

  return h('div', { class: 'grid halves' },
    h('div', { class: 'stack' },
      card('Next best action', first ? actionCard(id, first, redraw, changed) : h('p', { class: 'muted' }, 'Nothing needs doing now.'),
        later.length > 0 && h('details', {}, h('summary', {}, `Then (${later.length})`), later.map((a) => h('div', { class: 'item' }, actionCard(id, a, redraw, changed))))),
      advice.rm_notes.map((n) => h('div', { class: 'private' }, h('b', {}, 'For you only. '), n.text)),
      card('Products', products(advice.products, (p) => productCard(first?.product === p.product ? { ...p, next_best: null } : p, action(p), { customerId: id, redraw, onChanged: changed })))),
    h('div', { class: 'stack' },
      card('Deposits and investments, month by month', line(d.balances.map((b) => ({ label: monthName(b.month), value: b.held })), money)),
      card('Accounts and products', table(['Product', 'Since', 'Balance'], d.holdings.map((a) => ({
        cells: [h('span', {}, a.product, a.closed_on ? h('span', { class: 'muted' }, ' · closed') : a.matures_on ? h('span', { class: 'muted' }, ` · matures ${longDate(a.matures_on)}`) : null, a.role === 'joint' ? h('span', { class: 'muted' }, ' · joint') : null),
          longDate(a.opened_on), a.balance === null ? '—' : money(a.balance)],
      })))),
      card('Held at other institutions',
        profile.held_elsewhere.items.length === 0 && h('p', { class: 'muted' }, profile.held_elsewhere.reviewed_on ? 'Nothing besides the accounts with us.' : 'Not gone through with them yet. Ask what else they hold.'),
        profile.held_elsewhere.items.map((x) => fact(sentence(x.what), [x.amount, x.source].filter(Boolean).join(' · '))),
        h('p', { class: 'muted small' }, profile.held_elsewhere.reviewed_on ? `Last gone through on ${longDate(profile.held_elsewhere.reviewed_on)}.` : 'Only what a credit check shows, such as cards.')),
      card('Income, credit and consent',
        m.salary_net_monthly !== null && fact('Net salary', `${money(m.salary_net_monthly)} a month`),
        m.salary_net_monthly !== null && fact('Salary proof', m.salary_credit_months >= 3 ? 'Credited to their account with us' : `Paid elsewhere · slips dated ${longDate(m.salary_verified_on)}`),
        Object.entries(m.owner_income).map(([year, value]) => fact(`Income ${year}`, money(value))),
        m.business_since && fact('In business since', longDate(m.business_since)),
        fact('Monthly repayments', money(m.monthly_debt)),
        fact('KYC valid until', m.kyc_valid_until ? longDate(m.kyc_valid_until) : '—'),
        fact('WhatsApp offers', permissions.marketing ? 'Agreed' : 'Not agreed'),
        profile.open_applications.map((a) => fact(`Open application: ${PRODUCT[a.product] ?? a.product}`, `${a.case_owner}: ${a.next_action ?? 'in progress'}`)))));
}

function transactions(d) {
  const { activity } = d;
  const spend = {};
  for (const t of d.transactions) if (t.amount < 0) spend[t.category] = (spend[t.category] ?? 0) - t.amount;
  return h('div', { class: 'grid two-one' },
    card('Latest transactions', d.transactions.length === 0 ? h('p', { class: 'muted' }, 'No transactions on file.')
      : table(['Date', 'Who', 'Kind', 'Amount'], d.transactions.map((t) => ({
        cells: [shortDate(t.posted_on), t.counterparty, sentence(t.category), h('span', { class: t.amount > 0 ? 'in' : '' }, `${t.amount > 0 ? '+' : ''}${money(t.amount)}`)],
      })))),
    h('div', { class: 'stack' },
      card('Where the money goes', h('p', { class: 'muted small' }, 'In the transactions listed'), bars(Object.entries(spend).sort((a, b) => b[1] - a[1]).slice(0, 7).map(([label, value]) => ({ label: sentence(label), value, text: money(value) })), COLOURS[2])),
      card('What stands out',
        activity.income_last_3_months.credits > 0 && fact('Income, last 3 months', `${activity.income_last_3_months.credits} credits, ${activity.income_last_3_months.average} on average`),
        activity.current_repayments.map((r) => fact(`Repaying ${r.to}`, r.amount)),
        activity.finished_repayments.map((r) => fact(`${r.what} finished`, shortDate(r.last_paid))),
        activity.larger_payments.map((p) => fact(`${p.payee} (${p.category})`, p.amount)),
        h('p', { class: 'muted small' }, 'A payment is a reason to ask a question. It never proves a need.'))));
}

function conversations(d, redraw, id) {
  return h('div', { class: 'grid halves' },
    h('div', { class: 'stack' },
      card('What they have said', d.statements.length === 0 && h('p', { class: 'muted' }, 'Nothing recorded yet.'),
        d.statements.map((s) => h('div', { class: 'item' },
          h('div', { class: 'spread' }, h('b', {}, `${sentence(s.kind)} · ${PRODUCT[s.product] ?? s.product}`), badge(s.status === 'confirmed' ? 'recommendable' : s.status === 'rejected' ? 'blocked' : 'medium', s.status)),
          h('blockquote', {}, `“${s.quote}”`, h('cite', {}, `${sentence(s.channel)}, ${longDate(s.said_at)}`))))),
      card('Conversations', d.profile.conversations.map((c) => h('div', { class: 'item' },
        h('b', {}, `${longDate(c.occurred_at)} · ${words(c.channel)}`), h('p', { class: 'pre' }, c.body)))),
      d.messages.length > 0 && card('Messages drafted', d.messages.map((m) => h('div', { class: 'item' },
        h('div', { class: 'spread' }, h('span', { class: 'muted small' }, longDate(m.created_at)), badge(m.status === 'blocked' ? 'blocked' : '', words(m.status))), h('p', {}, m.message))))),
    callCapture(id, redraw, () => { forget(`customer:${id}`); forget('portfolio'); }));
}

function relationships(d) {
  const { links, profile } = d;
  if (links.length === 0) return card('Relationships', h('p', { class: 'muted' }, 'No links that may be used in a sales conversation.'));
  const others = links.slice(0, 8).map((l) => {
    const outgoing = l.from_name === profile.name;
    return { id: outgoing ? l.to_party_id : l.from_party_id, name: outgoing ? l.to_name : l.from_name, link: words(l.link) };
  });
  const centre = { x: 400, y: 160 };
  const placed = others.map((o, i) => {
    const angle = (i / others.length) * 2 * Math.PI - Math.PI / 2;
    return { ...o, x: centre.x + 270 * Math.cos(angle), y: centre.y + 118 * Math.sin(angle) };
  });
  return card('Relationships', h('p', { class: 'muted small' }, 'Context only. A link never makes anyone eligible and is never mentioned in a message.'),
    h('svg', { class: 'graph', viewBox: '0 0 800 320', role: 'img', 'aria-label': others.map((o) => `${o.link} ${o.name}`).join(', ') },
      placed.map((p) => h('line', { x1: centre.x, y1: centre.y, x2: p.x, y2: p.y })),
      placed.map((p) => h('text', { class: 'link-label', x: (centre.x + p.x) / 2, y: (centre.y + p.y) / 2 - 4, 'text-anchor': 'middle' }, p.link)),
      placed.map((p) => h('g', {}, h('circle', { cx: p.x, cy: p.y, r: 8 }), h('text', { x: p.x, y: p.y + 24, 'text-anchor': 'middle' }, p.name))),
      h('circle', { class: 'centre', cx: centre.x, cy: centre.y, r: 13 }),
      h('text', { x: centre.x, y: centre.y + 30, 'text-anchor': 'middle' }, profile.name)));
}
