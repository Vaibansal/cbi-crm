// Line icons, drawn at 24 x 24.
const SHAPES = {
  ask: 'M4 5h16v11h-9l-5 4v-4H4z M8.5 10.5h.01 M12 10.5h.01 M15.5 10.5h.01',
  dashboard: 'M4 4h6v8H4z M14 4h6v5h-6z M14 13h6v7h-6z M4 16h6v4H4z',
  customers: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6 M16 4.5a3.5 3.5 0 0 1 0 6.5 M18 14.5c2.2.8 3.5 2.8 3.5 5.5',
  activity: 'M3 12h4l3-8 4 16 3-8h4',
  send: 'M12 19V5 M5.5 11.5 12 5l6.5 6.5',
  plus: 'M12 5v14 M5 12h14',
  check: 'M5 12.5 10 17.5 19 7',
  cross: 'M6 6l12 12 M18 6 6 18',
  list: 'M9 6h11 M9 12h11 M9 18h11 M4 6h.01 M4 12h.01 M4 18h.01',
  person: 'M12 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4.5 20.5c0-4 3.4-6.5 7.5-6.5s7.5 2.5 7.5 6.5',
  message: 'M5 19l1.2-3.6A8 8 0 1 1 9 18z',
  tasks: 'M5 6h14v14H5z M5 10h14 M9 3.5V7 M15 3.5V7 M9 15l2 2 4-4',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M16.2 16.2 20.5 20.5',
  arrow: 'M5 12h14 M13 6l6 6-6 6',
  back: 'M19 12H5 M11 6l-6 6 6 6',
  calls: 'M6.5 3.5h3l1.5 4.5-2 1.5a12 12 0 0 0 5.5 5.5l1.5-2 4.5 1.5v3a2 2 0 0 1-2 2A16 16 0 0 1 4.5 5.5a2 2 0 0 1 2-2z',
};

export function icon(name, size = 20) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  const path = document.createElementNS(NS, 'path');
  const props = { class: 'icon', viewBox: '0 0 24 24', width: size, height: size, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.7, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' };
  for (const [key, value] of Object.entries(props)) svg.setAttribute(key, value);
  path.setAttribute('d', SHAPES[name] ?? SHAPES.ask);
  svg.append(path);
  return svg;
}
