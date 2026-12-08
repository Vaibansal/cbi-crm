// What the records show, what to do next, and the steps that can be taken from here.
import { h, api, forget } from './lib.js';

const HOW = ['on a call', 'at the branch', 'in writing'];

// `info` is {facts, next, buttons, say}. What the RM does is remembered on it, so redraws keep it.
export function nextStep(customerId, info, redraw, onChanged) {
  info.done ??= [];
  const take = async (button, extra = {}) => {
    try {
      const out = await api(`/customers/${encodeURIComponent(customerId)}/action`, { kind: button.kind, task: button.task, due_on: button.due_on, ...extra });
      info.done.push({ kind: button.kind, text: out.done, changes: out.changes_eligibility });
      info.asking = false;
      info.error = null;
      forget('portfolio');
      if (out.changes_eligibility) onChanged?.();
    } catch (error) {
      info.error = error.message;
    }
    redraw();
  };
  const taken = new Set(info.done.map((d) => d.kind));

  return h('div', { class: 'next' },
    info.facts.length > 0 && h('ul', { class: 'facts' }, info.facts.map((f) => h('li', {}, f))),
    h('p', { class: 'do' }, h('b', {}, 'Next step: '), info.next),
    info.say && h('div', { class: 'say' }, h('span', {}, info.say),
      h('button', { class: 'link', onClick: () => { navigator.clipboard?.writeText(info.say); info.copied = true; redraw(); } }, info.copied ? 'Copied' : 'Copy')),
    info.asking
      ? h('div', { class: 'row' }, h('span', { class: 'small muted' }, 'How did they agree?'),
        HOW.map((how) => h('button', { class: 'secondary', onClick: () => take({ kind: 'consent' }, { how }) }, how[0].toUpperCase() + how.slice(1))),
        h('button', { class: 'link', onClick: () => { info.asking = false; redraw(); } }, 'Cancel'))
      : h('div', { class: 'row' }, info.buttons.filter((b) => !taken.has(b.kind)).map((b, i) => h('button', {
        class: i === 0 ? 'primary' : 'secondary',
        onClick: () => { if (b.kind === 'consent') { info.asking = true; redraw(); } else take(b); },
      }, b.label))),
    info.done.map((d) => h('p', { class: 'ok-note' }, `✓ ${d.text}`)),
    info.error && h('div', { class: 'problem' }, info.error));
}
