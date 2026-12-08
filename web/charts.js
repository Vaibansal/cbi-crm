// Hand-drawn charts in SVG and CSS. They grow into place; the numbers are always written out too.
import { h } from './lib.js';

export const COLOURS = ['#2C6E49', '#D39B2A', '#6F66C4', '#8FC1A0', '#C0674F', '#7A8B99'];

export function donut(parts, centre, caption) {
  const total = parts.reduce((sum, p) => sum + p.value, 0);
  const round = 2 * Math.PI * 70;
  let start = 0;
  const arcs = total === 0 ? [] : parts.filter((p) => p.value).map((p) => {
    const size = (p.value / total) * round;
    const arc = h('circle', { class: 'arc', cx: 100, cy: 100, r: 70, fill: 'none', stroke: p.colour, 'stroke-width': 30, 'stroke-dasharray': `${Math.max(size - 2, 1)} ${round - size + 2}`, 'stroke-dashoffset': -start, transform: 'rotate(-90 100 100)', style: `--round:${round}` });
    start += size;
    return arc;
  });
  return h('div', { class: 'donut' },
    h('svg', { viewBox: '0 0 200 200', role: 'img', 'aria-label': parts.map((p) => `${p.label} ${p.value}`).join(', ') },
      h('circle', { cx: 100, cy: 100, r: 70, fill: 'none', stroke: '#EFEEE9', 'stroke-width': 30 }), arcs,
      h('text', { x: 100, y: 104, 'text-anchor': 'middle', class: 'big-number' }, centre),
      h('text', { x: 100, y: 122, 'text-anchor': 'middle' }, caption)),
    h('ul', { class: 'legend' }, parts.map((p) => h('li', {}, h('i', { style: `background:${p.colour}` }), h('span', {}, p.label), h('b', {}, p.value)))));
}

// Horizontal bars: [{ label, value, text?, onClick? }]
export function bars(rows, colour = COLOURS[0]) {
  if (!rows.length) return h('p', { class: 'muted' }, 'Nothing to show for these filters.');
  const top = Math.max(...rows.map((r) => r.value), 1);
  return h('div', { class: 'bars' }, rows.map((r, i) => h(r.onClick ? 'button' : 'div', { class: 'bar-row', onClick: r.onClick, style: `--i:${i}` },
    h('span', { class: 'bar-label', title: r.label }, r.label),
    h('span', { class: 'track' }, h('i', { style: `width:${(r.value / top) * 100}%;background:${r.colour ?? colour}` })),
    h('b', {}, r.text ?? r.value))));
}

export function line(points, format) {
  if (points.length < 2) return h('p', { class: 'muted' }, 'Not enough history to draw.');
  const width = 640, height = 190, left = 8, bottom = 24, topPad = 22;
  const values = points.map((p) => p.value);
  const high = Math.max(...values), low = Math.min(...values);
  // Never zoom in so far that a small change looks like a large one.
  const floor = Math.max(0, Math.min(low - (high - low) * 0.6, high * 0.8));
  const x = (i) => left + (i / (points.length - 1)) * (width - left * 2);
  const y = (v) => topPad + (1 - (v - floor) / ((high - floor) || 1)) * (height - topPad - bottom);
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p.value).toFixed(1)}`).join(' ');
  const labelled = new Set([0, points.length - 1, values.indexOf(high)]);
  return h('svg', { class: 'linechart', viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': points.map((p) => `${p.label} ${format(p.value)}`).join(', ') },
    h('path', { class: 'area', d: `${path} L${x(points.length - 1)} ${height - bottom} L${x(0)} ${height - bottom} Z` }),
    h('path', { class: 'stroke', d: path, pathLength: 1 }),
    points.map((p, i) => h('g', {},
      h('circle', { cx: x(i), cy: y(p.value), r: 3.5 }),
      h('text', { x: x(i), y: height - 7, 'text-anchor': i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle' }, p.label),
      labelled.has(i) && h('text', { class: 'value', x: x(i), y: y(p.value) - 10, 'text-anchor': i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle' }, format(p.value)))));
}

// A figure that counts up when it first appears.
export function counter(value, format = (v) => Math.round(v).toLocaleString('en-IN')) {
  const node = h('strong', {}, format(0));
  const start = performance.now();
  const tick = (now) => {
    const t = Math.min(1, (now - start) / 600);
    node.textContent = format(value * (1 - (1 - t) ** 3));
    if (t < 1 && node.isConnected) requestAnimationFrame(tick);
    else node.textContent = format(value);
  };
  requestAnimationFrame(tick);
  setTimeout(() => { node.textContent = format(value); }, 800);   // background tabs pause animation frames
  return node;
}
