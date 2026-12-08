// Every customer in the portfolio, filtered and sorted. A row opens the 360 view.
import { h, load, money, badge, avatar, sentence, words, INTENT, PRODUCT, STATUS, TIER, WORK } from './lib.js';
import { noFilters, apply, filterBar } from './filters.js';

let filters = noFilters();
let product = 'PL';
let sort = ['points', -1];
let shown = 50;
export const resetCustomers = () => { filters = noFilters(); shown = 50; };

export function customersPage(redraw) {
  const found = load('portfolio', '/portfolio', redraw);
  if (found.loading) return h('p', { class: 'muted page' }, 'Loading your customers…');
  if (found.error) return h('p', { class: 'problem' }, found.error);
  const all = found.data.customers;
  const columns = [
    ['name', 'Customer', (c) => c.name],
    ['tier', 'Value', (c) => c.tier],
    ['work', 'Work', (c) => c.work_type],
    ['value', 'Relationship value', (c) => c.relationship_value],
    ['deposits', 'Deposits and investments', (c) => c.deposits + c.investments],
    ['loans', 'Loans and cards', (c) => c.loans + c.cards],
    ['points', `${PRODUCT[product]}`, (c) => c.products[product].points ?? (c.products[product].status === 'needs_information' ? -1 : -2)],
    ['contact', 'Last contact', (c) => c.days_since_contact ?? 9999],
    ['whatsapp', 'WhatsApp', (c) => (c.whatsapp ? 1 : 0)],
  ];
  const by = columns.find(([key]) => key === sort[0])[2];
  const rows = apply(all, filters, product).sort((a, b) => {
    const x = by(a), y = by(b);
    return (x > y ? 1 : x < y ? -1 : a.name.localeCompare(b.name)) * sort[1];
  });

  return h('div', { class: 'page' },
    h('header', {}, h('div', {}, h('h1', {}, 'Customers'), h('p', { class: 'muted' }, `${rows.length} of ${all.length}`)),
      h('input', { id: 'search', class: 'field search', type: 'search', placeholder: 'Search by name', 'aria-label': 'Search by name', value: filters.text, onInput: (e) => { filters.text = e.target.value; shown = 50; redraw(); } })),
    filterBar(all, filters, product, (p) => { product = p; }, redraw, (select) => [
      select('Suitability', 'status', Object.entries(STATUS)),
      select('Likelihood', 'band', [['high', 'High'], ['medium', 'Medium'], ['low', 'Low']]),
      select('Source', 'intent', Object.entries(INTENT)),
    ]),
    h('section', { class: 'card' },
      h('table', {},
        h('thead', {}, h('tr', {}, columns.map(([key, label]) => h('th', { 'aria-sort': sort[0] === key ? (sort[1] > 0 ? 'ascending' : 'descending') : null },
          h('button', { onClick: () => { sort = [key, sort[0] === key ? -sort[1] : key === 'name' ? 1 : -1]; redraw(); } }, label, sort[0] === key ? (sort[1] > 0 ? ' ↑' : ' ↓') : ''))))),
        h('tbody', {}, rows.slice(0, shown).map((c) => {
          const p = c.products[product];
          const go = () => { location.hash = `customer/${c.customer_id}`; };
          return h('tr', { class: 'clickable', tabindex: 0, onClick: go, onKeydown: (e) => { if (e.key === 'Enter') go(); } },
            h('td', {}, h('span', { class: 'cell-name' }, avatar(c.name, 'small'), h('span', {}, h('b', {}, c.name), h('span', { class: 'muted small' }, `${c.age} · ${sentence(c.segment)}`)))),
            h('td', {}, badge(c.tier === '1' ? 'recommendable' : '', TIER[c.tier])),
            h('td', {}, WORK[c.work_type] ?? words(c.work_type)),
            h('td', { class: 'num-cell' }, money(c.relationship_value)),
            h('td', { class: 'num-cell' }, money(c.deposits + c.investments)),
            h('td', { class: 'num-cell' }, c.loans + c.cards ? money(c.loans + c.cards) : '—'),
            h('td', {}, p.status === 'recommendable' ? h('span', { class: 'row' }, badge(p.band, p.band), badge(`intent-${p.intent}`, INTENT[p.intent])) : h('span', { class: 'muted' }, STATUS[p.status])),
            h('td', {}, c.days_since_contact === null ? 'Never' : c.days_since_contact === 0 ? 'Today' : c.days_since_contact === 1 ? 'Yesterday' : `${c.days_since_contact} days ago`),
            h('td', {}, c.whatsapp ? 'Yes' : h('span', { class: 'muted' }, 'No')));
        }))),
      rows.length === 0 && h('p', { class: 'muted' }, 'No customer matches these filters.'),
      rows.length > shown && h('button', { class: 'secondary', onClick: () => { shown += 100; redraw(); } }, `Show more (${rows.length - shown} left)`)));
}
