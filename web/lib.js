// Small helpers: build elements without innerHTML, talk to the API, and format values.

const SVG_TAGS = new Set(['svg', 'line', 'circle', 'text', 'rect', 'g', 'path', 'polyline']);

export function h(tag, props, ...children) {
  const node = SVG_TAGS.has(tag) ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === 'value' || key === 'checked' || key === 'disabled' || key === 'open') node[key] = value;
    else if (value !== false && value !== null && value !== undefined) node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) {
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
  }
  return node;
}

export const store = { rm: 'RM01', useAi: true, info: null };
export const newId = () => Math.random().toString(36).slice(2, 10);
export const currentRm = () => store.info.rms.find((r) => r.rm_id === store.rm);

export async function api(path, body) {
  const response = await fetch('/api' + path, {
    method: body ? 'POST' : 'GET',
    headers: { 'X-RM-ID': store.rm, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 401) location.assign('/login');
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request failed.');
  return data;
}

// Reads the server's event stream from a POST request.
export async function ask(sessionId, question, onEvent) {
  const response = await fetch('/api/ask', {
    method: 'POST',
    headers: { 'X-RM-ID': store.rm, 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, question, use_ai: store.useAi }),
  });
  if (response.status === 401) location.assign('/login');
  if (!response.ok) throw new Error('The request failed.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split('\n\n');
    buffer = parts.pop();
    for (const part of parts) if (part.startsWith('data: ')) onEvent(JSON.parse(part.slice(6)));
  }
}

// Loads something once and redraws when it arrives. `forget` drops it so it is read again.
const cache = new Map();
export function load(key, path, redraw) {
  const id = `${store.rm}:${key}`;
  if (!cache.has(id)) {
    cache.set(id, { loading: true });
    api(path).then((data) => cache.set(id, { data })).catch((error) => cache.set(id, { error: error.message })).then(redraw);
  }
  return cache.get(id);
}
export const forget = (key) => { for (const id of cache.keys()) if (!key || id.startsWith(`${store.rm}:${key}`)) cache.delete(id); };

const IST = { timeZone: 'Asia/Kolkata' };
export const shortDate = (iso) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', ...IST });
export const longDate = (iso) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', ...IST });
export const monthName = (iso) => new Date(iso).toLocaleDateString('en-IN', { month: 'short', year: '2-digit', ...IST });
export const seconds = (ms) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
export const words = (text) => String(text ?? '').replaceAll('_', ' ');
export const sentence = (text) => { const t = words(text).replace(/\b(emi|upi|kyc)\b/gi, (w) => w.toUpperCase()); return t ? t[0].toUpperCase() + t.slice(1) : ''; };
export const initials = (name) => name.split(' ').map((w) => w[0]).slice(0, 2).join('');

export function money(value) {
  if (value === null || value === undefined) return '—';
  const size = Math.abs(value);
  const sign = value < 0 ? '−' : '';
  if (size >= 1e7) return `${sign}₹${(size / 1e7).toFixed(2)} Cr`;
  if (size >= 1e5) return `${sign}₹${(size / 1e5).toFixed(1)} L`;
  return `${sign}₹${Math.round(size).toLocaleString('en-IN')}`;
}

export const WORK = { salaried: 'Salaried', professional: 'Professional', business_owner: 'Business owner' };
export const PRODUCT = { PL: 'Personal loan', AL: 'Auto loan', HL: 'Home loan', CC: 'Credit card', TD: 'Term deposit', OD: 'Overdraft against deposit' };
export const NOUN = { PL: 'personal loan', AL: 'auto loan', HL: 'home loan', CC: 'credit card', TD: 'term deposit', OD: 'overdraft' };
export const aProduct = (code) => `${'aeiou'.includes(NOUN[code][0]) ? 'an' : 'a'} ${NOUN[code]}`;
// Where a lead comes from: the customer said so, or their records suggest it.
export const INTENT = { asked: 'Asked', likely: 'Likely' };
export const TIER = { 1: 'High value', 2: 'Mid value', 3: 'Standard', insufficient_history: 'New' };
export const STATUS = {
  recommendable: 'Suitable', needs_information: 'Needs information', exclude: 'Not suitable', defer: 'Asked to wait',
  no_current_recommendation: 'No current need', service_existing: 'Application open',
};
export const badge = (kind, text) => h('span', { class: `badge ${kind}` }, text);
export const avatar = (name, size = '') => h('span', { class: `avatar ${size}`, 'aria-hidden': 'true' }, initials(name));
