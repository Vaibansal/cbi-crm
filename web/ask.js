// The assistant: a centred question box to start; then history on the left, the conversation in the
// middle and whatever it produced on the right.
import { h, api, ask, store, newId, currentRm } from './lib.js';
import { icon } from './icons.js';
import { step, contextLine } from './flow.js';
import { artifactsOf, artifactPanel } from './artifacts.js';

const MAIN = 'Give me a list of the top 5 high-value customers who have a likelihood to buy a personal loan this month, and create a personalized WhatsApp message for them.';
const STARTERS = [
  ['list', 'Find and message leads', MAIN],
  ['person', 'Find auto loan prospects', 'Top customers likely to buy an auto loan'],
  ['search', 'Explain a decision', "Why isn't Karan Malhotra on my loan list?"],
  ['tasks', 'Plan my day', 'What should I do today?'],
];

const fresh = () => ({ session: null, turns: [], history: null, busy: false, text: '', picked: null, view: {} });
let state = fresh();
export function resetAsk() { state = fresh(); }

function loadHistory(redraw) {
  state.history ??= [];
  api('/conversations').then((rows) => { state.history = rows; redraw(); });
}

export function openAsk(question, redraw) {
  if (state.busy) return;
  newChat();
  submit(question, redraw);
}

export const followUp = (question, redraw) => submit(question, redraw);

function newChat() {
  state.session = null;
  state.turns = [];
  state.picked = null;
  state.view = {};
  state.text = '';
}

async function submit(question, redraw) {
  if (!question.trim() || state.busy) return;
  state.session ??= newId();
  const turn = { question, steps: [], notices: [], context: [], answer: '', showFlow: true };
  state.turns.forEach((t) => { t.showFlow = false; });
  state.turns.push(turn);
  state.busy = true;
  state.text = '';
  redraw();
  try {
    await ask(state.session, question, (event) => {
      if (event.type === 'context') turn.context = event.items;
      if (event.type === 'step') turn.steps.push(event);
      if (event.type === 'notice') turn.notices.push(event.text);
      if (event.type === 'error') turn.answer = event.text;
      if (event.type === 'answer') turn.answer = event.text;
      if (event.type === 'result') {
        turn.steps[turn.steps.length - 1].data = event.data;
        const made = artifactsOf(turn, state.turns.length - 1);
        if (made.length) state.picked = made[made.length - 1].id;
      }
      redraw();
      scrollDown();
    });
  } catch (error) {
    turn.answer = error.message;
  }
  state.busy = false;
  loadHistory(redraw);
  redraw();
  scrollDown();
}

const scrollDown = () => { const t = document.querySelector('[data-scroll="thread"]'); if (t) t.scrollTop = t.scrollHeight; };

// Rebuilds a saved conversation, including what it produced.
async function reopen(sessionId, redraw) {
  if (state.busy) return;
  const rows = await api(`/conversations/${sessionId}`);
  newChat();
  state.session = sessionId;
  state.turns = rows.map((r, i) => {
    const results = [...r.results];
    return {
      question: r.question, answer: r.answer, showFlow: i === rows.length - 1,
      notices: r.trace.filter((e) => e.type === 'notice').map((e) => e.text),
      context: r.trace.find((e) => e.type === 'context')?.items ?? [],
      steps: r.trace.filter((e) => e.type === 'step').map((e) => ({ ...e, data: e.ok ? results.shift()?.data : undefined })),
    };
  });
  const made = state.turns.flatMap(artifactsOf);
  state.picked = made.length ? made[made.length - 1].id : null;
  redraw();
  scrollDown();
}

function composer(redraw, placeholder) {
  const box = h('textarea', {
    id: 'ask', rows: 1, placeholder, 'aria-label': 'Ask the assistant',
    onInput: (e) => { state.text = e.target.value; },
    onKeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(e.target.value, redraw); } },
  }, state.text);
  return h('div', { class: 'composer' }, box,
    h('button', { class: 'send', 'aria-label': 'Ask', disabled: state.busy, onClick: () => submit(box.value, redraw) }, icon('send')));
}

export function askPage(redraw) {
  if (state.history === null) loadHistory(redraw);
  if (state.turns.length === 0) return landing(redraw);

  const artifacts = state.turns.flatMap(artifactsOf);
  const picked = artifacts.find((a) => a.id === state.picked);

  return h('div', { class: `chat ${picked ? 'with-artifact' : ''}` },
    historyColumn(redraw),
    h('section', { class: 'conversation', 'aria-label': 'Conversation' },
      h('div', { class: 'thread', 'data-scroll': 'thread', 'aria-live': 'polite' },
        state.turns.map((turn, i) => turnView(turn, i, redraw))),
      !state.busy && h('div', { class: 'suggest' }, followUps().map((q) => h('button', { class: 'chip', onClick: () => submit(q, redraw) }, q))),
      composer(redraw, 'Ask a follow-up')),
    picked && artifactPanel(picked, artifacts, state.view, (id) => { state.picked = id; redraw(); }, redraw));
}

function landing(redraw) {
  const rm = currentRm().name.split(' ')[0];
  const recent = (state.history ?? []).slice(0, 4);
  return h('div', { class: 'landing' },
    h('h1', {}, `Good morning, ${rm}`),
    h('p', { class: 'muted' }, 'Ask about your customers in your own words.'),
      h('p', { class: 'muted small' }, 'Demonstration with made-up customers. Nothing is sent.'),
    composer(redraw, 'For example: top 5 high-value customers likely to take a personal loan this month'),
    h('div', { class: 'starters' }, STARTERS.map(([glyph, title, question]) => h('button', { class: 'starter', onClick: () => submit(question, redraw) },
      icon(glyph), h('b', {}, title), h('span', { class: 'muted' }, question === MAIN ? 'Top 5 personal-loan leads, with WhatsApp messages' : question)))),
    recent.length > 0 && h('div', { class: 'recent' }, h('span', { class: 'muted small' }, 'Recent'),
      recent.map((c) => h('button', { class: 'link', title: c.title, onClick: () => reopen(c.session_id, redraw) }, c.title))));
}

function historyColumn(redraw) {
  return h('nav', { class: 'history', 'aria-label': 'Conversations', 'data-scroll': 'history' },
    h('button', { class: 'secondary new', disabled: state.busy, onClick: () => { newChat(); redraw(); } }, icon('plus', 16), 'New chat'),
    h('p', { class: 'muted small' }, 'History'),
    (state.history ?? []).map((c) => h('button', { class: 'past', title: c.title, 'aria-current': c.session_id === state.session ? 'true' : null, onClick: () => reopen(c.session_id, redraw) },
      h('span', {}, c.title), c.turns > 1 && h('em', {}, c.turns))));
}

function turnView(turn, index, redraw) {
  const live = state.busy && index === state.turns.length - 1;
  const made = artifactsOf(turn, index);
  return h('article', { class: 'turn' },
    h('div', { class: 'said' }, turn.question),
    turn.notices.map((n) => h('div', { class: 'private small' }, n)),
    contextLine(turn.context),
    turn.steps.length > 0 && h('div', { class: 'flow' },
      h('button', { class: 'flow-head', 'aria-expanded': String(turn.showFlow), onClick: () => { turn.showFlow = !turn.showFlow; redraw(); } },
        h('b', {}, live ? 'Working' : 'How I got this'),
        h('span', { class: 'muted' }, turn.steps.map((s) => s.title).join(' → ')),
        h('span', { class: 'caret' }, turn.showFlow ? '−' : '+')),
      turn.showFlow && h('ol', { class: 'steps' }, turn.steps.map((s, i) => step(s, i + 1)))),
    turn.answer ? h('div', { class: 'reply' }, turn.answer)
      : live && h('div', { class: 'working' }, h('i'), h('i'), h('i'), turn.steps.length ? 'Working' : 'Understanding your request'),
    made.length > 0 && h('div', { class: 'row' }, made.map((a) => h('button', {
      class: 'artifact-chip', 'aria-pressed': String(a.id === state.picked), onClick: () => { state.picked = a.id; redraw(); },
    }, icon(a.icon, 16), a.title))));
}

function followUps() {
  const last = state.turns[state.turns.length - 1];
  const used = last.steps.map((s) => s.tool);
  if (used.includes('find_leads')) {
    const first = last.steps.find((s) => s.tool === 'find_leads').data?.leads[0]?.name;
    return ['Only business owners', first && `What should I discuss with ${first}?`, 'Who else is worth exploring?'].filter(Boolean);
  }
  if (used.includes('recommend_products')) {
    const name = last.steps.find((s) => s.tool === 'recommend_products').data?.name;
    return [name && `Draft a message for ${name}`, 'What should I do today?'].filter(Boolean);
  }
  return ['Top 5 for a personal loan with messages', 'Top customers likely to buy an auto loan', 'What should I do today?'];
}
