// The filter bar shared by the dashboard and the customer list.
import { h, WORK, PRODUCT, TIER, sentence } from './lib.js';

export const noFilters = () => ({ tier: '', work: '', segment: '', status: '', band: '', intent: '', whatsapp: false, text: '' });

export function apply(rows, f, product) {
  const text = f.text.trim().toLowerCase();
  return rows.filter((c) => (!f.tier || c.tier === f.tier) && (!f.work || c.work_type === f.work) && (!f.segment || c.segment === f.segment)
    && (!f.status || c.products[product].status === f.status) && (!f.band || c.products[product].band === f.band) && (!f.intent || c.products[product].intent === f.intent)
    && (!f.whatsapp || c.whatsapp) && (!text || c.name.toLowerCase().includes(text)));
}

export function filterBar(rows, f, product, setProduct, redraw, extra) {
  const select = (label, key, options) => h('label', {}, label, h('select', { class: 'field', onChange: (e) => { f[key] = e.target.value; redraw(); } },
    h('option', { value: '' }, 'All'), options.map(([value, text]) => h('option', { value, selected: f[key] === value ? 'selected' : null }, text))));
  const segments = [...new Set(rows.map((c) => c.segment))].sort();
  return h('div', { class: 'filters' },
    h('label', {}, 'Product', h('select', { class: 'field', onChange: (e) => { setProduct(e.target.value); redraw(); } },
      Object.entries(PRODUCT).map(([value, text]) => h('option', { value, selected: product === value ? 'selected' : null }, text)))),
    select('Value', 'tier', Object.entries(TIER)),
    select('Work', 'work', Object.entries(WORK)),
    select('Segment', 'segment', segments.map((s) => [s, sentence(s)])),
    extra && extra(select),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: f.whatsapp, onChange: (e) => { f.whatsapp = e.target.checked; redraw(); } }), 'WhatsApp consent'),
    h('button', { class: 'link', onClick: () => { Object.assign(f, noFilters()); redraw(); } }, 'Clear'));
}
