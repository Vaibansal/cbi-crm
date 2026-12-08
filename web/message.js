// One WhatsApp draft: read it, edit it, check it, approve it. Nothing is ever sent.
import { h, api, store, badge } from './lib.js';

export function messageBox(draft, redraw) {
  if (!draft) return null;
  if (draft.status === 'refused') return h('div', { class: 'problem' }, draft.reason);
  const done = draft.status === 'simulated_sent';
  const template = draft.route_kind === 'template';
  const act = async (body) => {
    try {
      Object.assign(draft, await api(`/drafts/${draft.draft_id}`, { ...body, use_ai: store.useAi }), { editing: false, error: null });
    } catch (error) {
      draft.error = error.message;
    }
    redraw();
  };
  const startEdit = () => { draft.editing = true; draft.edit = template ? draft.name.split(' ')[0] : draft.message; redraw(); };

  return h('div', { class: 'message' },
    h('div', { class: 'spread' }, h('h3', {}, 'WhatsApp message'),
      done ? badge('recommendable', 'approved') : draft.status === 'blocked' ? badge('blocked', 'blocked') : badge('', 'waiting for you')),
    h('p', { class: 'muted small' }, draft.route),
    draft.editing && !template
      ? h('textarea', { 'aria-label': 'Message text', onInput: (e) => { draft.edit = e.target.value; } }, draft.edit)
      : h('div', {}, h('div', { class: 'bubble' }, draft.message), draft.opt_out && h('div', { class: 'wa-button' }, 'Stop promotions')),
    draft.editing && template && h('label', {}, 'Name used (approved wording is fixed)',
      h('input', { class: 'field', value: draft.edit, onInput: (e) => { draft.edit = e.target.value; } })),
    (draft.problems ?? []).map((p) => h('div', { class: 'problem' }, p.detail)),
    draft.error && h('div', { class: 'problem' }, draft.error),
    h('div', { class: 'row' },
      draft.editing
        ? [h('button', { class: 'primary', onClick: () => act(template ? { action: 'edit', slots: { name: draft.edit } } : { action: 'edit', body: draft.edit }) }, 'Check and save'),
          h('button', { class: 'secondary', onClick: () => { draft.editing = false; redraw(); } }, 'Cancel')]
        : [h('button', { class: 'primary', disabled: done || draft.status === 'blocked', onClick: () => act({ action: 'simulate_send' }) }, done ? 'Approved' : 'Approve'),
          !done && h('button', { class: 'secondary', onClick: startEdit }, 'Edit')]),
    h('p', { class: 'muted small' }, 'Demo: approving records your decision. Nothing is sent.'));
}
