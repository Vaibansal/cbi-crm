// The shell: a slim menu on the left and one page beside it. Pages build their own content from state.
import { h, api, store, forget, currentRm, initials } from './lib.js';
import { icon } from './icons.js';
import { askPage, resetAsk, openAsk, followUp } from './ask.js';
import { dashboardPage } from './dashboard.js';
import { customersPage, resetCustomers } from './customers.js';
import { customerPage, resetCustomer } from './customer360.js';
import { activityPage, resetActivity } from './activity.js';

const PAGES = {
  ask: ['Assistant', askPage],
  dashboard: ['Dashboard', dashboardPage],
  customers: ['Customers', customersPage],
  activity: ['System log', activityPage],
};
const root = document.getElementById('app');
const route = () => {
  const [name, id] = location.hash.slice(1).split('/');
  if (name === 'customer' && id) return { name: 'customer', id: decodeURIComponent(id) };
  return { name: PAGES[name] ? name : 'ask' };
};

function redraw() {
  // Keep the caret and the scroll positions while the page is rebuilt.
  const active = document.activeElement;
  const mark = active?.id ? [active.id, active.selectionStart] : null;
  const scrolls = [...root.querySelectorAll('[data-scroll]')].map((n) => [n.dataset.scroll, n.scrollTop, n.scrollHeight - n.scrollTop - n.clientHeight < 40]);
  const { name, id } = route();
  const current = name === 'customer' ? 'customers' : name;

  const rail = h('aside', { class: 'rail' },
    h('div', { class: 'logo', role: 'img', 'aria-label': store.info.bank }, h('i'), h('i'), h('i'), h('i')),
    h('nav', { 'aria-label': 'Main' }, Object.entries(PAGES).map(([key, [label]]) =>
      h('a', { href: `#${key}`, 'aria-current': key === current ? 'page' : null }, icon(key), h('span', {}, label)))),
    h('div', { class: 'who' },
      h('span', { class: 'avatar', 'aria-hidden': 'true' }, initials(currentRm().name)),
      h('select', { 'aria-label': 'Relationship manager', onChange: (e) => { store.rm = e.target.value; reset(); location.hash = 'ask'; redraw(); } },
        store.info.rms.map((r) => h('option', { value: r.rm_id, selected: r.rm_id === store.rm ? 'selected' : null }, r.name.split(' ')[0])))));

  const page = name === 'customer' ? customerPage(redraw, id) : PAGES[name][1](redraw);
  root.className = `page-${name}`;
  root.replaceChildren(rail, h('main', {}, page));

  for (const [key, top, atEnd] of scrolls) {
    const node = root.querySelector(`[data-scroll="${key}"]`);
    if (node) node.scrollTop = key === 'thread' && atEnd ? node.scrollHeight : top;
  }
  if (mark) {
    const again = document.getElementById(mark[0]);
    if (again) { again.focus(); again.setSelectionRange?.(mark[1], mark[1]); }
  }
}

function reset() {
  forget();
  resetAsk();
  resetCustomers();
  resetCustomer();
  resetActivity();
}

// Any page can hand a question to the assistant.
window.addEventListener('followup', (e) => followUp(e.detail, redraw));
window.addEventListener('ask', (e) => { location.hash = 'ask'; openAsk(e.detail, redraw); });
window.addEventListener('hashchange', () => {
  const { name } = route();
  if (name === 'activity') resetActivity();
  if (name === 'dashboard' || name === 'customers') forget('portfolio');
  if (name === 'customer') forget('customer');
  resetCustomer();
  redraw();
});
store.info = await api('/session');
redraw();
