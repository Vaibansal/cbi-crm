// The portfolio at a glance. Every figure is computed from the filtered customers.
import { h, load, money, shortDate, monthName, sentence, badge, avatar, aProduct, INTENT, PRODUCT, TIER, WORK } from './lib.js';
import { donut, bars, line, counter, COLOURS } from './charts.js';
import { noFilters, apply, filterBar } from './filters.js';
import { taskList, exploreList, planList } from './artifacts.js';

const filters = noFilters();
let product = 'PL';

const count = (rows, of) => rows.reduce((out, r) => { const k = of(r); out[k] = (out[k] ?? 0) + 1; return out; }, {});
const sorted = (counts) => Object.entries(counts).sort((a, b) => b[1] - a[1]);
const card = (title, note, ...body) => h('section', { class: 'card' }, h('div', { class: 'spread' }, h('h2', {}, title), note && h('span', { class: 'muted small' }, note)), body);
const open = (id) => () => { location.hash = `customer/${id}`; };

export function dashboardPage(redraw) {
  const found = load('portfolio', '/portfolio', redraw);
  if (found.loading) return h('p', { class: 'muted page' }, 'Loading your portfolio…');
  if (found.error) return h('p', { class: 'problem' }, found.error);
  const { customers, months, tasks, explore, plan } = found.data;
  const rows = apply(customers, filters, product);
  const ids = new Set(rows.map((c) => c.customer_id));

  const suitable = rows.filter((c) => c.products[product].this_month);   // suitable, and wanted this month
  const bands = count(suitable, (c) => c.products[product].band);
  const highValue = rows.filter((c) => c.tier === '1');
  const maturing = rows.filter((c) => c.maturity).sort((a, b) => a.maturity.on.localeCompare(b.maturity.on));
  const held = months.map((m, i) => ({ label: monthName(m), value: rows.reduce((sum, c) => sum + c.balances[i], 0) }));
  const spend = rows.reduce((out, c) => { for (const [k, v] of Object.entries(c.spend)) out[k] = (out[k] ?? 0) + v; return out; }, {});
  const blockers = sorted(count(rows.filter((c) => !['recommendable', 'no_current_recommendation'].includes(c.products[product].status)), (c) => c.products[product].reason));
  const mine = tasks.filter((t) => ids.has(t.customer_id));

  const total = (field) => rows.reduce((sum, c) => sum + c[field], 0);
  const kpi = (title, value, note, format) => h('section', { class: 'card kpi' }, h('span', {}, title), counter(value, format), h('span', { class: 'muted small' }, note));
  const funnel = [
    { label: 'Customers', value: rows.length },
    { label: 'High value', value: highValue.length },
    { label: 'Suitable this month', value: highValue.filter((c) => c.products[product].this_month).length },
    { label: 'May be messaged', value: highValue.filter((c) => c.products[product].this_month && c.products[product].reachable).length },
  ];

  return h('div', { class: 'page dashboard' },
    h('header', {}, h('div', {}, h('h1', {}, 'Your portfolio'), h('p', { class: 'muted' }, `${rows.length} of ${customers.length} customers · as of ${shortDate(found.data.today)}`)),
      h('button', { class: 'primary', onClick: () => window.dispatchEvent(new CustomEvent('ask', { detail: `Top 5 customers for ${aProduct(product)} this month with WhatsApp messages` })) }, 'Get this month’s top 5')),
    filterBar(customers, filters, product, (p) => { product = p; }, redraw),
    h('div', { class: 'grid kpis' },
      kpi('Relationship value', total('relationship_value'), `${money(total('deposits') + total('investments'))} deposits and investments`, money),
      kpi('High-value customers', highValue.length, 'top tenth by relationship value'),
      kpi(`Leads for ${aProduct(product)}`, suitable.length, `${suitable.filter((c) => c.products[product].intent === 'asked').length} asked, ${suitable.filter((c) => c.products[product].intent === 'likely').length} likely`),
      kpi('Open promises', mine.length, `${mine.filter((t) => t.urgency !== 'upcoming').length} due now`),
      kpi('Deposits maturing', maturing.length, 'in the next 60 days')),
    h('div', { class: 'grid two-one' },
      card('What to do next', 'across your whole book, most urgent first', planList(plan)),
      h('div', { class: 'column' },
      card('Leads by product', 'this month · click to switch', h('div', {}, Object.keys(PRODUCT).map((code) => {
        const leads = rows.filter((c) => c.products[code].this_month);
        const asked = leads.filter((c) => c.products[code].intent === 'asked').length;
        return h('button', { class: `by-product ${code === product ? 'on' : ''}`, onClick: () => { product = code; redraw(); } },
          h('span', {}, PRODUCT[code]), h('b', {}, leads.length), h('span', { class: 'muted small' }, `${asked} asked · ${leads.length - asked} likely`));
      }))),
      card('Likelihood to buy', PRODUCT[product], donut([
        { label: 'High', value: bands.high ?? 0, colour: COLOURS[0] },
        { label: 'Medium', value: bands.medium ?? 0, colour: COLOURS[1] },
        { label: 'Low', value: bands.low ?? 0, colour: COLOURS[2] },
      ], suitable.length, 'leads')))),
    h('div', { class: 'grid two-one' },
      card('Relationship value, month by month', 'last 12 months', line(held, money)),
      card('From portfolio to leads', PRODUCT[product], bars(funnel))),
    h('div', { class: 'grid two' },
      card('Who cannot be offered it, and why', null, bars(blockers.slice(0, 6).map(([label, value]) => ({ label, value })), COLOURS[4])),
      card('What they are paying for', 'last 90 days', bars(sorted(spend).slice(0, 6).map(([label, value]) => ({ label: sentence(label), value, text: money(value) })), COLOURS[2]))),
    h('div', { class: 'grid two-one' },
      card('Best opportunities now', PRODUCT[product], table(['Customer', 'Why', 'Source', 'Likelihood', 'Value'],
        suitable.slice().sort((a, b) => b.products[product].points - a.products[product].points).slice(0, 8).map((c) => ({
          onClick: open(c.customer_id),
          cells: [h('span', { class: 'cell-name' }, avatar(c.name, 'small'), c.name), c.products[product].reason,
            badge(`intent-${c.products[product].intent}`, INTENT[c.products[product].intent]), badge(c.products[product].band, c.products[product].band), money(c.relationship_value)],
        })))),
      card('Customer mix', null, donut(Object.keys(TIER).map((t, i) => ({ label: TIER[t], value: rows.filter((c) => c.tier === t).length, colour: COLOURS[i] })), rows.length, 'customers'),
        bars(Object.entries(WORK).map(([k, label]) => ({ label, value: rows.filter((c) => c.work_type === k).length })), COLOURS[3]))),
    h('div', { class: 'grid three' },
      card('Promises and follow-ups', null, taskList(mine)),
      card('Deposits maturing soon', null, maturing.length === 0 ? h('p', { class: 'muted' }, 'None in the next 60 days.')
        : table(['Customer', 'Matures', 'Amount'], maturing.slice(0, 6).map((c) => ({ onClick: open(c.customer_id), cells: [c.name, shortDate(c.maturity.on), money(c.maturity.amount)] })))),
      card('Worth a question', null, exploreList(explore.filter((e) => ids.has(e.customer_id))))));
}

export function table(head, rows) {
  return h('table', {}, h('thead', {}, h('tr', {}, head.map((t) => h('th', {}, t)))),
    h('tbody', {}, rows.map((r) => h('tr', { class: r.onClick ? 'clickable' : null, tabindex: r.onClick ? 0 : null, onClick: r.onClick, onKeydown: r.onClick && ((e) => { if (e.key === 'Enter') r.onClick(); }) },
      r.cells.map((c) => h('td', {}, c))))));
}
