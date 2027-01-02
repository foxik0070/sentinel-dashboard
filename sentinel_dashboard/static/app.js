'use strict';
// The page asks the service every 10 s; everything from it is shown as text (textContent), never as HTML.
const stage = document.getElementById('stage'), strip = document.getElementById('strip');
const ASK_MS = 10000, STRIP_S = 45, WIPE_S = 3600, TAB_S = 20, SHIFT_S = 180;
const COLOURS = ['var(--accent)', 'var(--purple)', 'var(--teal)', 'var(--sand)'];
const SEV = { critical: 'var(--red)', high: 'var(--orange)', medium: 'var(--yellow)', low: 'var(--low)', ok: 'var(--green)', off: 'var(--red)', mute: 'var(--muted)', waiting: 'var(--muted)' };

let data = null, etag = '', pageSeen = '', offset = 0, answered = Date.now(), scale = 1, portrait = false, extraX = 0, extraY = 0;
let tab = 0, tabSince = 0, turns = 0, pairing = null, alarmSeen = null, alarmUntil = 0, wakeUntil = 0, lastTone = 0, slow = false;
let changing = null, globeBox = null, faded = null;
const landCanvas = h('canvas'), skyCanvas = h('canvas', { class: 'sky' });     // the globe and the pulses over it, for good
const globeNode = h('div', {}, landCanvas, skyCanvas);
const still = window.matchMedia('(prefers-reduced-motion: reduce)');   // then the globe only moves every few minutes
let globeDrawn = '', globeTimer = 0, front = '', frames = 0, late = 0, landAt = 0, landLon = 0, landKey = '';

const now = () => Date.now() + offset;
const two = n => String(n).padStart(2, '0');
const hhmm = unix => { const d = new Date(unix * 1000); return `${two(d.getHours())}:${two(d.getMinutes())}`; };
function age(unix) {
  const s = Math.max(0, Math.round(now() / 1000 - unix));
  return s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} d`;
}

function h(tag, attrs, ...children) {
  const e = document.createElement(tag);
  const { style, class: cls, ...rest } = attrs || {};
  if (cls) e.className = cls;
  Object.assign(e.style, style || {});              // the content security policy forbids style attributes in markup
  Object.assign(e, rest);
  e.append(...children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false));
  return e;
}
function svg(tag, attrs, ...children) {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  e.append(...children);
  return e;
}
// The shape says the same as the colour: octagon, triangle, cross, tick, dashes.
const SHAPES = {
  critical: ['M8 2.8h8L21.2 8v8L16 21.2H8L2.8 16V8z', 'M12 7v6', 'M12 16.4v.1'],
  high: ['M12 3 22 20.5H2z', 'M12 9.5v5', 'M12 17.4v.1'],
  ok: ['M12 2.6a9.4 9.4 0 1 0 .1 0z', 'm7.6 12.4 3 3 5.8-6.4'],
  off: ['M5 5l14 14M19 5 5 19'], mute: ['M4 12h4m3 0h2m3 0h4'], waiting: ['M12 2.6a9.4 9.4 0 1 0 .1 0z', 'M12 7v5l4 2'],
};
function icon(kind, size, colour) {
  return svg('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: colour || SEV[kind], 'stroke-width': kind === 'off' ? 3 : 2.2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' },
    ...SHAPES[kind].map(d => svg('path', { d })));
}
const tag = i => h('span', { class: 'tag', style: { background: COLOURS[i % COLOURS.length] } }, data.sentinels[i].name);
const box = (x, y, w, height, ...children) => h('div', { class: 'p', style: { left: x + 'px', top: y + 'px', width: w + 'px', height: height + 'px' } }, ...children);
const free = (x, y, w, ...children) => h('div', { class: 'abs', style: { left: x + 'px', top: y + 'px', width: w + 'px' } }, ...children);
const hidden = panel => !!data.hide && data.hide.includes(panel);     // switched off in the Displays window of Sentinel
const gone = s => data.sentinels[s].status !== 'ok' && data.sentinels[s].read;
const noData = part => data.stale[part] ? h('div', { class: 'm' }, tr('noData', { time: hhmm(data.stale[part]) })) : null;

// ── header ─────────────────────────────────────────────────────────────────
function links() {
  const all = data.sentinels, many = all.length > 2;
  return all.map((s, i) => {
    const bad = s.status !== 'ok' && s.status !== 'waiting';
    let mark = s.status === 'ok' ? 'ok' : s.status === 'waiting' ? 'waiting' : 'off';
    const old = s.read && now() / 1000 - s.read > 120;
    if (old && mark === 'ok') mark = 'high';
    let words = '';
    if (s.status === 'silent') words = tr('notAnswering', { time: hhmm(s.since) });
    else if (bad) words = tr(s.status === 'key' ? 'keyShort' : 'certShort');
    else if (s.status === 'waiting') words = tr('connecting');
    else words = tr(many ? 'age' : 'connected', { age: age(s.read) });
    const written = all.length < 4 || bad;
    return h('div', { class: 'link' }, tag(i), icon(mark, 32), written ? h('span', { class: bad || old ? 'b' : '' }, many && bad ? '' : words) : null);
  });
}
let clockNode, dateNode, linksNode;
function header() {
  clockNode = h('div', { class: 't' });
  dateNode = h('div', { class: 'd' });
  linksNode = h('div', { style: { display: 'contents' } });
  // one more Sentinel is added from here only: somebody who is at this screen, not anybody in the network
  const add = data.mode === 'full' ? h('button', { class: 'add', type: 'button', title: tr('addSentinel'), ariaLabel: tr('addSentinel'), onclick: () => addSentinel() }, '+') : null;
  clockNode.hidden = dateNode.hidden = hidden('clock');
  return h('div', { class: 'hd' }, clockNode, dateNode, h('div', { class: 'sp' }), linksNode, add);
}
function tickHeader() {
  if (!clockNode) return;
  const d = new Date(now());
  clockNode.textContent = `${two(d.getHours())}:${two(d.getMinutes())}`;
  dateNode.replaceChildren(d.toLocaleDateString(LANG, { weekday: 'long' }), h('br'), d.toLocaleDateString(LANG, { day: 'numeric', month: 'long' }));
  linksNode.replaceChildren(...links());
}

// ── the state: the strongest thing after the globe ─────────────────────────
function stateContent() {
  const head = data.headline, c = data.counts;
  const out = [];
  const word = (text, long) => h('div', { class: long ? 'w long' : 'w' }, ...text.split('\n').flatMap((t, i) => (i ? [h('br'), t] : [t])));
  if (head.type === 'critical') {
    // "kritických" is wider than "kritické", and two digits take the place of the symbol
    const size = portrait || head.n < 5 ? 150 : head.n < 10 ? 108 : 80;
    out.push(h('div', { class: head.n < 5 ? 'big' : 'big five' }, icon('critical', size), h('div', { class: head.n > 9 ? 'n two' : 'n' }, String(head.n)), word(plural('critical', head.n))));
    const others = c.medium + c.low;
    out.push(h('div', { class: 'sub' }, c.high ? [icon('high', 34), h('span', { class: 'b' }, String(c.high)), plural('highWord', c.high)] : null,
      others ? h('span', { class: 'm' }, plural('others', others)) : null));
    return out;
  }
  if (head.type === 'ok' || head.type === 'waiting') {
    out.push(h('div', { class: 'big' }, icon(head.type, 140), word(tr(head.type), true)));
  } else if (['silent', 'key', 'cert'].includes(head.type)) {
    const name = data.sentinels[head.s].name;
    const text = head.type === 'silent' && head.n > 1 ? tr('silentMany', { n: head.n }) : tr(head.type, { name });
    out.push(h('div', { class: 'big short' }, icon('off', 110), word(text, true)));
    if (c.critical) out.push(h('div', { class: 'sub' }, icon('critical', 34), h('span', { class: 'b' }, String(c.critical)), plural('elsewhere', c.critical)));
    const s = data.sentinels[head.s];
    if (s.read) out.push(h('div', { class: 'sub m' }, tr('lastState', { name, time: hhmm(s.read) })));
    return out;
  } else {
    const shape = head.type === 'high' ? 'high' : 'off';
    // two digits and more need the room the big symbol takes: without this the words were cut off
    const many = !portrait && head.n > 9;
    out.push(h('div', { class: many ? 'big five tight' : 'big' }, icon(shape, many ? 64 : portrait || head.n < 5 ? 140 : 108), h('div', { class: many ? (head.n > 99 ? 'n two three' : 'n two') : 'n' }, String(head.n)), word(plural(head.type, head.n))));
  }
  if (c.medium || c.low) out.push(h('div', { class: 'sub m' }, tr('rest', { medium: plural('medium', c.medium), low: plural('low', c.low) })));
  return out;
}

// ── findings ───────────────────────────────────────────────────────────────
function findingRow(f) {
  const title = data.mode === 'public' ? TEXTS[LANG].kinds[f.kind] : f.title;
  return h('div', { class: 'f' }, icon(f.sev, 40), h('div', { class: 'x' }, h('div', { class: 't' }, title),
    h('div', { class: 'w' }, tag(f.s), f.new ? h('span', { class: 'new' }, tr('isNew')) : null,
      h('span', { class: 'clip grow' }, f.stale ? tr('stateFrom', { time: hhmm(f.stale) }) : (f.host || '')),
      f.since ? h('span', {}, age(f.since)) : null)));
}
function findingsContent() {
  // upright the panel is low: with larger text one finding less
  const list = portrait && data.size === 'larger' ? data.findings.slice(0, 2) : data.findings;
  return [h('h2', {}, tr('serious')), noData('overview'),
    list.length ? list.map(findingRow) : data.headline.type === 'waiting' ? null : h('div', { class: 'm', style: { marginTop: '26px' } }, tr('none'))];
}

// ── duty, machines ─────────────────────────────────────────────────────────
function dutyContent() {
  const many = data.duty.length > 1;
  const who = d => (d.names.length ? d.names.map(n => n[1]).join(' / ') : d.note || tr('nobody'));
  const out = [h('h2', {}, tr('duty'))];
  for (const d of data.duty.slice(0, 2)) {
    const line = (...c) => h('div', { class: 'row clip', style: { gap: '14px', fontSize: many ? '32px' : '36px', fontWeight: '700', marginTop: '2px' } }, ...c);
    if (data.mode === 'public') out.push(line(tag(d.s), h('span', {}, tr(d.filled ? 'taken' : 'nobody'))));
    else if (!d.read) out.push(line(tag(d.s), h('span', { class: 'm' }, tr('unread'))));
    else if (many) out.push(line(tag(d.s), h('span', { class: 'clip' }, who(d.today))));
    else {
      if (d.today.names.length) out.push(...d.today.names.map(([level, name]) => line(h('span', { class: 'm' }, level), h('span', { class: 'clip' }, name))));
      else out.push(line(h('span', {}, who(d.today))));
      out.push(h('div', { class: 'm clip', style: { fontSize: '28px' } }, tr('tomorrow', { name: who(d.tomorrow) })));
    }
  }
  out.push(noData('duty'));
  return out;
}

const RANK = { critical: 0, off: 1, high: 2, ok: 4, mute: 3 };
// Squares from 30 px down to 16 px; above what fits, one square stands for a group and shows its worst state.
function cells(list, width, height) {
  let size = 30, gap = 8, cols, fits = false;
  for (; size >= 16; size -= 2) {
    gap = size > 22 ? 8 : 5;
    cols = Math.floor((width + gap) / (size + gap));
    if (Math.ceil(list.length / cols) * (size + gap) - gap <= height) { fits = true; break; }
  }
  let states = list.map(m => m.state);
  if (!fits) {
    size = 16; gap = 5; cols = Math.floor((width + gap) / (size + gap));
    const room = cols * Math.floor((height + gap) / (size + gap)), per = Math.ceil(states.length / room);
    states = Array.from({ length: Math.ceil(states.length / per) }, (_, i) => states.slice(i * per, (i + 1) * per).sort((a, b) => RANK[a] - RANK[b])[0]);
  }
  return h('div', { class: 'cells', style: { gap: gap + 'px' } }, states.map(s => h('div', { class: s === 'ok' ? 'c' : 'c bad', style: { width: size + 'px', height: size + 'px' } }, s === 'ok' ? null : icon(s, size))));
}
function machinesContent(width, height) {
  const m = data.machines;
  if (!m) return [noData('agents')];
  const off = m.list.filter(x => x.state === 'off').length;
  const bad = m.list.filter(x => x.state === 'critical' || x.state === 'off').sort((a, b) => RANK[a.state] - RANK[b.state]);
  let foot;
  const old = data.sentinels.findIndex((_, i) => gone(i));
  if (old >= 0) foot = h('span', { class: 'm clip' }, `${data.sentinels[old].name}: ${tr('stateFrom', { time: hhmm(data.sentinels[old].read) })}`);
  else if (data.stale.agents) foot = noData('agents');
  else if (!bad.length) foot = h('span', { class: 'm' }, m.list.some(x => x.state === 'high') ? '' : tr('allFine'));
  else if (data.mode === 'public') foot = off ? [icon('off', 28), plural('silentCount', off)] : null;
  else foot = [bad.slice(0, 2).map(x => h('span', { class: 'row b', style: { gap: '8px', minWidth: '0', maxWidth: '190px' } }, icon(x.state, 28), h('span', { class: 'clip' }, x.name))), bad.length > 2 ? h('span', { class: 'm' }, `+${bad.length - 2}`) : null];
  return [h('h2', {}, tr('machines', { on: m.online, total: m.total })), cells(m.list, width, height),
    h('div', { class: 'row', style: { gap: '14px', fontSize: '28px', marginTop: '14px', whiteSpace: 'nowrap', overflow: 'hidden' } }, foot)];
}
// Without Alert the middle belongs to the machines, with their names.
function namesContent(count) {
  const m = data.machines;
  const wide = 684 + extraX, high = 700 + extraY;
  if (!m || data.mode === 'public') return machinesContent(wide, high);
  const list = [...m.list].sort((a, b) => RANK[a.state] - RANK[b.state]);
  if (list.length > count) return machinesContent(wide, high);
  return [h('h2', {}, tr('machines', { on: m.online, total: m.total })), h('div', { class: 'names' }, list.map(x => h('div', { class: `name ${x.state}` }, x.state === 'ok' ? icon('ok', 30) : icon(x.state, 30), h('span', { class: x.state === 'mute' ? 'clip m' : 'clip' }, x.name)))), noData('agents')];
}

// ── the changing panel ─────────────────────────────────────────────────────
function meter(label, value, unit, warn, crit) {
  const kind = value >= crit ? 'critical' : value >= warn ? 'high' : null;
  return h('div', { class: 'mt' }, h('div', { class: 'l' }, h('span', { class: 'clip' }, label), h('span', { class: 'row', style: { gap: '10px', fontWeight: '500', whiteSpace: 'nowrap' } }, kind ? icon(kind, 28) : null, `${Math.round(value)} ${unit}`)),
    h('div', { class: 'bar' }, h('div', { style: { width: Math.min(100, Math.max(0, value)) + '%', background: kind ? SEV[kind] : 'var(--chart)' } })));
}
const marked = d => gone(d.s) ? `${d.name} · ${tr('stateFrom', { time: hhmm(data.sentinels[d.s].read) })}` : d.name;
function line(values, width, height) {
  const low = Math.max(0, Math.min(...values) - 1), high = Math.max(...values) + 1, left = 70, bottom = 40, top = 14, right = 12;
  const x = i => left + i * (width - left - right) / Math.max(1, values.length - 1), y = v => top + (high - v) * (height - top - bottom) / (high - low);
  const path = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const word = (text, at, ay, anchor) => svg('text', { x: at, y: ay, 'text-anchor': anchor, 'font-size': 28 }, text);
  const last = values.length - 1;
  return svg('svg', { width, height },
    ...[low + 1, high - 1].flatMap(v => [svg('path', { d: `M${left} ${y(v)}H${width - right}`, stroke: '#3a3a3a', 'stroke-width': 2 }), word(String(v), left - 12, y(v) + 10, 'end')]),
    svg('path', { d: path, fill: 'none', stroke: 'var(--chart)', 'stroke-width': 4, 'stroke-linejoin': 'round' }),
    svg('circle', { cx: x(last), cy: y(values[last]), r: 8, fill: 'var(--chart)' }),
    word(tr('ago24'), left, height - 4, 'start'), word(tr('now'), width - right, height - 4, 'end'));
}
function contents() {
  const pub = data.mode === 'public', out = [];
  const s = data.services;
  if (s) out.push({ part: 'services', trouble: s.up < s.total ? 'off' : null, make: () => pub ? [h('div', { class: 'b', style: { fontSize: '56px', marginTop: '40px' } }, tr('running', { up: s.up, total: s.total }))]
    : s.list.map(v => h('div', { class: 'row', style: { gap: '16px', height: '49px' } }, icon(v.up ? 'ok' : 'off', 32), h('span', { class: v.up ? 'clip grow' : 'clip grow b' }, v.name),
      h('span', { class: v.up ? 'm' : '', style: { whiteSpace: 'nowrap' } }, v.up ? (v.uptime === null ? '' : `${v.uptime.toLocaleString(LANG)} %`) : v.since ? tr('serviceDownFor', { age: age(v.since) }) : tr('serviceDown')))) });
  const worst = (list, warn, crit) => list.some(x => x.v >= crit) ? 'critical' : list.some(x => x.v >= warn) ? 'high' : null;
  if (data.disks?.length) out.push({ part: 'disks', trouble: worst(data.disks, 85, 90), make: () => data.disks.map((d, i) => meter(pub ? tr('disk', { n: i + 1 }) : marked(d), d.v, '%', 85, 90)) });
  if (data.temps?.length) out.push({ part: 'temps', trouble: worst(data.temps, 75, 85), make: () => data.temps.map((d, i) => meter(pub ? tr('machine', { n: i + 1 }) : marked(d), d.v, '°C', 75, 85)) });
  if (data.online24?.length > 1) out.push({ part: 'online', trouble: null, make: () => [line(data.online24, changing.clientWidth - 40, portrait ? 190 : 210)] });
  return out;
}
function showTab(fade) {
  if (!changing || !changing.isConnected) return;
  const all = contents();
  changing.hidden = !all.length;
  if (!all.length) return;
  const at = tab % all.length;
  const body = h('div', { class: fade ? 'fade out' : 'fade' }, all[at].make());
  changing.replaceChildren(h('div', { class: 'tabs' }, all.map((c, i) => h('span', { class: i === at ? 'on' : '' }, c.trouble ? icon(c.trouble, 24) : null, tr(c.part)))), body);
  if (fade) requestAnimationFrame(() => requestAnimationFrame(() => body.classList.remove('out')));
}

// ── attacks and the globe ──────────────────────────────────────────────────
function bars(values, width, height) {
  const most = Math.max(1, ...values), bottom = 40, top = 34, w = width / values.length, room = height - bottom - top, peak = values.indexOf(Math.max(...values));
  const out = [svg('path', { d: `M0 ${height - bottom}H${width}`, stroke: '#3a3a3a', 'stroke-width': 2 })];
  values.forEach((v, i) => {
    const q = Math.max(3, v / most * room);
    out.push(svg('rect', { x: i * w + 1.5, y: height - bottom - q, width: w - 3, height: q, rx: 3, fill: 'var(--chart)' }));
    if (i === peak && v) out.push(svg('text', { x: Math.min(width - 30, Math.max(30, i * w + w / 2)), y: height - bottom - q - 8, 'text-anchor': 'middle', 'font-size': 28 }, String(v)));
  });
  out.push(svg('text', { x: 0, y: height - 4, 'font-size': 28 }, tr('ago24')), svg('text', { x: width, y: height - 4, 'text-anchor': 'end', 'font-size': 28 }, tr('now')));
  return svg('svg', { width, height }, ...out);
}
const detail = a => h('div', { class: 'm', style: { fontSize: '28px' } }, tr('attacksDetail', { hour: a.last_hour, yesterday: a.yesterday_same }));
const total = a => [h('div', { class: 'b', style: { fontSize: '76px', lineHeight: '1' } }, String(a.today)), h('div', { class: 'm', style: { fontSize: '28px' } }, tr('attacks'))];
const names = new Map();
function countryName(code) {
  if (!names.has(LANG)) names.set(LANG, new Intl.DisplayNames([LANG], { type: 'region' }));
  return names.get(LANG).of(code) || code;
}
const LISTED = 6;
// The globe turns while it can be seen. Turning is by the clock, so a new drawing does not jump.
const rotates = () => data.globe !== false, pulsing = () => data.pulses !== false;
const moving = () => !still.matches && !document.hidden && (rotates() || pulsing());
function paintGlobe() {
  if (!globeBox || !globeBox.node.isConnected) return;
  if (moving()) { if (!globeTimer) frame(); return; }
  if (document.hidden) return;
  const places = data.places || [], sharp = scale * (window.devicePixelRatio || 1);
  const turn = [0, 10, 0, -10][turns % 4], home = data.mode === 'full' ? data.home : null;
  const picture = JSON.stringify([globeBox.size, sharp, places, home, turn, LANG]);
  if (picture === globeDrawn) return;                        // between two changes the canvas rests
  globeDrawn = picture;
  landKey = '';
  draw((home ? home[1] + 34 : 48) + turn, sharp, null);
}
function frame() {
  globeTimer = 0;
  if (!globeBox || !globeBox.node.isConnected || !moving()) return;      // night, weak, hidden, wiped: nothing runs
  const time = performance.now() / 1000, home = data.mode === 'full' ? data.home : null;
  globeDrawn = '';
  // at the pixels of the screen; a device for which that is too much draws less often, then the flat map
  const sharp = scale * (window.devicePixelRatio || 1);
  const ms = draw((home ? home[1] : 15) - (rotates() ? time * 360 / TURN_S : 0), sharp, time);
  if (!slow) globeTimer = setTimeout(frame, Math.max((pulsing() ? FRAME_MS : LAND_MS * Math.max(1, sharp)) - ms, 3 * ms));
}
// lon0: the middle of the view now; the pulses are drawn over the globe as it was last drawn.
// The globe costs by its pixels, so a sharper screen redraws it less often (4K: every 400 ms, it turns 2° a second).
function draw(lon0, sharp, time) {
  const places = data.places || [], home = data.mode === 'full' ? data.home : null, started = performance.now();
  const key = `${globeBox.size} ${sharp} ${LANG} ${places.map(p => `${p.code}${p.n}`)} ${rotates() || lon0}`;
  if (time === null || key !== landKey || rotates() && started - landAt >= LAND_MS * Math.max(1, sharp) - FRAME_MS / 2) {
    landKey = key;
    landAt = started;
    landLon = lon0;
    const found = frontOf(places.slice(0, LISTED), lon0);
    if (found !== front) {
      front = found;
      for (const e of stage.querySelectorAll('.from')) e.classList.toggle('on', e.dataset.code === front);
    }
    drawGlobe(landCanvas, globeBox.size, sharp, places, home, lon0, front, countryName);
  }
  if (time === null || !pulsing()) skyCanvas.width = 0;       // a still picture has no pulses
  else drawPulses(skyCanvas, globeBox.size, sharp, places, home, landLon, time);
  frames++;
  const ms = performance.now() - started;
  // too weak for a globe: several slow ones in a row, the first of a page is always slower
  late = ms > 200 ? late + 1 : 0;
  if (late === (time === null ? 2 : 5)) { slow = true; render(); }
  return ms;
}
function fromRow(code, name, n) {
  const row = h('div', { class: code && code === front ? 'from on' : 'from' }, h('span', { class: 'clip grow' }, name), h('span', { class: 'b' }, String(n)));
  row.dataset.code = code;
  return row;
}
// The countries with the most attacks, readable also while they are behind the globe.
function fromList(x, y, width, columns) {
  const places = data.places || [];
  const rows = places.length ? places.map(p => [p.code, countryName(p.code), p.n]) : (data.countries || []).map(c => ['', c.country, c.n]);
  if (!rows.length) return null;
  return free(x, y, width, h('h2', {}, tr(places.length ? 'from24' : 'from7')),
    h('div', { class: 'froms', style: { gridTemplateRows: `repeat(${Math.ceil(LISTED / columns)}, 40px)` } }, rows.slice(0, LISTED).map(([code, name, n]) =>
      fromRow(code, name, n))));
}
function globeAt(x, y, size) {
  const node = globeNode;
  globeBox = { node, size };
  const holder = free(x - 130, y - ABOVE, size + 260, node);                // margins for the name and the arcs
  holder.classList.add('globe');
  return holder;
}
function flatContent(x, y, width, listY, most_rows) {
  const places = data.places || [], node = h('canvas', { style: { borderRadius: '10px', display: 'block' } });
  const rows = places.length ? places.map(p => [countryName(p.code), p.n]).slice(0, most_rows) : (data.countries || []).map(c => [c.country, c.n]).slice(0, most_rows);
  const most = Math.max(1, ...rows.map(r => r[1]));
  drawFlat(node, width, scale * (window.devicePixelRatio || 1), places);
  return [free(x, y, width, node), free(x, listY, width, rows.length ? h('h2', {}, tr(places.length ? 'from24' : 'from7')) : null,
    rows.map(([name, n]) => h('div', { class: 'row', style: { height: '48px', gap: '16px' } }, h('span', { class: 'clip', style: { width: '220px' } }, name),
      h('div', { class: 'grow' }, h('div', { style: { height: '16px', background: 'var(--chart)', width: (n / most * 100) + '%' } })), h('span', { style: { width: '90px', textAlign: 'right' } }, String(n)))))];
}
function alarmBand(x, y, width, height) {
  const a = data.alarm, f = a.finding, first = faded !== a.id;      // it fades in once, the next drawing is still
  faded = a.id;
  return h('div', { class: first ? 'alarm in' : 'alarm', style: { left: x + 'px', top: y + 'px', width: width + 'px', height: height + 'px' } }, icon('critical', 110, '#1a0505'),
    h('div', { class: 'grow' }, h('div', { class: 'k' }, a.n > 1 ? plural('newCriticals', a.n) : tr('newCritical')),
      h('div', { class: 'g' }, data.mode === 'public' ? TEXTS[LANG].kinds[f.kind] : f.title),
      h('div', { class: 'w' }, tag(f.s), h('span', { class: 'clip' }, f.host || ''))));
}

// ── the whole picture ──────────────────────────────────────────────────────
function isNight() {
  if (!data || data.night === 'off' || now() < wakeUntil) return false;
  const [from, to] = data.night.split('-').map(Number), hour = new Date(now()).getHours();
  return from < to ? hour >= from && hour < to : hour >= from || hour < to;
}
function layout() {
  // not innerWidth: a mobile WebView widens that to whatever overflows, here the stage before it is scaled
  const { clientWidth: width, clientHeight: tall } = document.documentElement;
  portrait = data && data.layout !== 'auto' ? data.layout === 'portrait' : tall > width;
  const w = portrait ? 1080 : 1920, height = portrait ? 1920 : 1080;
  scale = Math.min(width / w, tall / height);
  stage.classList.toggle('portrait', portrait);
  // 1920x1080 (1080x1920) is only the unit of measure: the stage takes the shape of the screen, without bars.
  // A layout forced across the screen keeps the design shape.
  const fills = portrait === tall > width;
  extraX = fills ? Math.round(width / scale - w) : 0;
  extraY = fills ? Math.round(tall / scale - height) : 0;
  Object.assign(stage.style, { width: w + extraX + 'px', height: height + extraY + 'px',
    left: (width - (w + extraX) * scale) / 2 + 'px', top: (tall - (height + extraY) * scale) / 2 + 'px' });
  shift();
  for (const e of stage.querySelectorAll('canvas.qr')) e.draw();
}
let drift = [0, 0];
function shift() { stage.style.transform = `translate(${drift[0]}px,${drift[1]}px) scale(${scale})`; }

// Over the screen that adds a Sentinel only a new alarm is drawn, and adding goes on.
function pairAlarm() {
  if (!data) return;
  stage.querySelector('.alarm')?.remove();
  const on = !!data.alarm && Date.now() < alarmUntil;
  stage.querySelector('.pair')?.classList.toggle('alarmed', on);        // makes room above for the banner
  if (!on) return;
  stage.classList.toggle('night', isNight());            // an alarm ends the dim picture here too
  stage.append(alarmBand(44, 24, (portrait ? 992 : 1832) + extraX, 180));
}

function render() {
  if (pairing) return pairAlarm();
  if (!data) return;
  LANG = data.lang;
  document.documentElement.lang = LANG;
  layout();
  const night = isNight(), alarm = !!data.alarm && Date.now() < alarmUntil;
  const attacks = data.attacks, alert = !hidden('attacks') && !!(attacks || data.places || data.countries);
  const hasDuty = !!data.duty && !hidden('duty');
  const weak = data.weak || slow;
  stage.classList.toggle('night', night);
  stage.classList.toggle('text-larger', data.size === 'larger');
  stage.classList.toggle('text-smaller', data.size === 'smaller');
  globeBox = null;
  changing = null;
  const parts = [header()];
  const dx = extraX, dy = extraY, mid = Math.round(dx / 2);
  const state = (x, y, w, ht) => box(x, y, w, ht, stateContent()), finds = (x, y, w, ht) => hidden('findings') ? null : box(x, y, w, ht, findingsContent());
  const machines = (x, y, w, ht, content) => hidden('machines') ? null : box(x, y, w, ht, content());
  const flatHeight = w => Math.round(w * 136 / 360);
  const panel = (x, y, width, height, padding) => h('div', { class: 'p', style: { left: x + 'px', top: y + 'px', width: width + 'px', height: height + 'px', padding } });
  // more height than the design has: in portrait it is shared by the findings and the bottom row
  const up = Math.round(dy / 2), down = dy - up;
  if (night) {
    parts.push(...(portrait ? [state(44, 230 + up, 992 + dx, 320), finds(44, 570 + up, 992 + dx, 440)] : [state(380 + mid, 150 + up, 560, 380), finds(960 + mid, 150 + up, 580, 600)]));
  } else {
    changing = hidden('details') ? null : portrait ? panel(548 + dx, 1620 + up, 488, 268 + down, '18px 14px 0 28px') : panel(1360 + dx, 726 + dy, 516, 310, '22px 20px 0 28px');
    let duty = null;
    if (hasDuty) duty = portrait ? panel(548 + dx, 1396 + up, 488, 214, '16px 28px') : panel(1360 + dx, 140, 516, 218);
    if (duty) duty.append(...dutyContent().filter(Boolean));
    if (portrait) {
      parts.push(state(44, 190, 992 + dx, 270), finds(44, 478, 992 + dx, 390 + up));
      if (alert) {
        if (weak) parts.push(...flatContent(44, 888 + up, 560 + dx, 1108 + up + flatHeight(dx), 5));
        else parts.push(globeAt(162 + mid, 890 + up, 370), fromList(44, 1270 + up, 992 + dx, 3));
        if (attacks) parts.push(free(700 + dx, 888 + up, 336, total(attacks), h('div', { style: { marginTop: '8px' } }, attacks.spark.length ? bars(attacks.spark, 336, 170) : null), h('div', { style: { marginTop: '10px' } }, detail(attacks)), noData('summary')));
        parts.push(machines(44, 1396 + up, 486 + dx, 492 + down, () => machinesContent(430 + dx, 330 + down)));
      } else parts.push(machines(44, 888 + up, 992 + dx, 490, () => machinesContent(936 + dx, 340)));
      parts.push(duty, changing);
    } else {
      parts.push(state(44, 140, 516, 310), finds(44, 468, 516, 588 + dy));
      if (alert) {
        if (weak) parts.push(...flatContent(576, 140, 768 + dx, 468 + flatHeight(dx), 6));
        else parts.push(globeAt((alarm ? 760 : 670) + mid, (alarm ? 372 : 140) + up, alarm ? 400 : 580), fromList(576, (alarm ? 778 : 724) + dy, 768 + dx, 2));
        if (attacks) parts.push(h('div', { class: 'abs', style: { left: '590px', width: 750 + dx + 'px', bottom: '24px' } },
          h('div', { class: 'row', style: { gap: '0' } }, h('div', { style: { width: '230px' } }, total(attacks)), weak || alarm || !attacks.spark.length ? detail(attacks) : bars(attacks.spark, 520 + dx, 130)), noData('summary')));
        parts.push(machines(1360 + dx, hasDuty ? 374 : 140, 516, (hasDuty ? 336 : 564) + dy, () => machinesContent(460, (hasDuty ? 190 : 420) + dy)));
      } else parts.push(machines(590, alarm ? 376 : 140, 740 + dx, (alarm ? 680 : 916) + dy, () => namesContent(alarm ? 24 : 36)));
      if (!alert && changing) changing.style.top = (hasDuty ? 374 : 140) + 'px';
      parts.push(duty, changing);
    }
    if (alarm) parts.push(alarmBand(portrait ? 44 : 576, portrait ? 888 + up : 140, portrait ? 992 + dx : 768 + dx, 220));
  }
  stage.replaceChildren(...parts.filter(Boolean));
  tickHeader();
  showTab(false);
  paintGlobe();
}

// ── asking ─────────────────────────────────────────────────────────────────
function wipe() {
  data = null; etag = ''; clockNode = null; globeBox = null; changing = null; alarmSeen = null;
  stage.className = '';
  stage.replaceChildren();
  layout();
}
function tone() {
  if (!(data.sound || data.alarm.sound) || isNight() || Date.now() - lastTone < 300000) return;
  lastTone = Date.now();
  try {
    const audio = new AudioContext(), osc = audio.createOscillator(), gain = audio.createGain();
    osc.frequency.value = 660;
    gain.gain.setValueAtTime(0.0001, audio.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.15, audio.currentTime + 0.1);
    gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + 1.2);
    osc.connect(gain).connect(audio.destination);
    osc.start();
    osc.stop(audio.currentTime + 1.3);
    osc.onended = () => audio.close();
  } catch (e) { /* no sound on this device */ }
}
async function ask() {
  if (pairing && !data) return;                  // while one more Sentinel is added the asking goes on
  try {
    const r = await fetch('/v1/state', { headers: etag ? { 'If-None-Match': etag, 'X-Page': pageSeen } : {}, cache: 'no-store', signal: AbortSignal.timeout(8000) });
    const date = Date.parse(r.headers.get('Date'));
    if (date) offset = date - Date.now();
    if (r.status === 401) { if (!pairing) { wipe(); pair(); } return; }      // two late answers, one code
    if (r.status !== 200 && r.status !== 304) return;
    answered = Date.now();
    if (r.status === 200) {
      etag = r.headers.get('ETag') || '';
      data = await r.json();
      if (data.alarm && data.alarm.id !== alarmSeen) {
        alarmSeen = data.alarm.id;
        alarmUntil = Date.now() + 60000;
        wakeUntil = now() + 300000;
        setTimeout(render, 60500);
        tone();
      }
      pageSeen = pageSeen || data.page;
    }
    render();                                   // also on 304: the ages move on
    if (data && !pairing && data.page !== pageSeen) update();
  } catch (e) {
    if (e.name !== 'TimeoutError' && e.name !== 'AbortError' && !(e instanceof TypeError && /fetch|network/i.test(e.message))) throw e;
  }
}
async function update() {
  const last = Number(sessionStorage.getItem('updated') || 0);
  if (Date.now() - last < 600000 || Date.now() < alarmUntil) return;
  if ((await fetch('/', { cache: 'no-store' })).ok) {
    sessionStorage.setItem('updated', String(Date.now()));
    location.reload();
  }
}

// ── pairing: the display shows a code and waits; it cannot choose anything ──
// A new dashboard shows what hands it a Sentinel; a further display what approves it. Both as a QR code and a short code.
// The library only computes the modules: its own drawing needs a data: picture, which the security policy refuses.
function qrPicture(text) {
  const qr = new QRCode(document.createElement('div'), { correctLevel: QRCode.CorrectLevel.M });
  qr._oDrawing = { draw() {}, clear() {} };
  qr.makeCode(text);
  const n = qr._oQRCode.getModuleCount(), quiet = 4, canvas = h('canvas', { class: 'qr' });
  // a whole number of screen pixels for each module, about 420 units wide
  canvas.draw = () => {
    const sharp = scale * (window.devicePixelRatio || 1), cell = Math.max(1, Math.floor(420 * sharp / (n + 2 * quiet))), side = (n + 2 * quiet) * cell;
    canvas.width = canvas.height = side;
    canvas.style.width = canvas.style.height = side / sharp + 'px';
    const g = canvas.getContext('2d');
    g.fillStyle = '#fff';
    g.fillRect(0, 0, side, side);
    g.fillStyle = '#000';
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr._oQRCode.isDark(r, c)) g.fillRect((c + quiet) * cell, (r + quiet) * cell, cell, cell);
  };
  canvas.draw();
  return canvas;
}
function offerScreen(title, ...c) {
  layout();
  stage.replaceChildren(h('div', { class: 'pair' }, h('h2', {}, title), ...c));
  pairAlarm();
}
function claimContent(a) {
  if (a.console) return [h('div', {}, tr('claimConsole')), h('code', {}, 'sudo sentinel-dashboard claim-code')];
  return [a.qr ? qrPicture(a.qr) : null, h('div', { class: 'code' }, a.code), h('div', {}, tr('claimText')), a.qr ? null : h('div', {}, tr('claimNoQr'))];
}
// Asks until the code is used (true) or gone (false), or until this screen stops waiting for it.
async function waitFor(a, mine) {
  const until = Date.now() + (a.expires_in + 30) * 1000;   // a code used at the last moment is still collected (410 ends it)
  while (Date.now() < until) {
    await new Promise(done => setTimeout(done, 3000));
    if (pairing !== mine) return null;
    let p;
    try { p = await fetch('/v1/pair/poll', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ poll: a.poll }) }); }
    catch (e) { continue; }                         // one question lost on the way: the code still holds
    if (p.status === 200) return true;
    if (p.status === 410) break;
  }
  return false;
}
async function pair() {
  const mine = pairing = {};
  let claim = false;
  const show = (...c) => offerScreen(tr(claim ? 'claimTitle' : 'pairTitle'), ...c);
  show(h('div', {}, tr('pairWait')));
  const again = ms => setTimeout(() => { if (pairing === mine) pairing = null; if (!data) pair(); }, ms);
  try {
    const r = await fetch('/v1/pair', { method: 'POST' });
    if (!r.ok) { show(h('div', {}, tr('pairFull'))); return again(60000); }
    const a = await r.json();
    claim = a.claim;
    if (claim) show(...claimContent(a));
    else {
      const command = h('code', {}, `sentinel-dashboard pair ${a.code} --name … --mode full|public`);
      if (a.sentinel) show(qrPicture(`sentinel-dashboard:pair?v=1&code=${a.code.replace('-', '')}`), h('div', { class: 'code' }, a.code), h('div', {}, tr('pairSentinel')), command);
      else show(h('div', { class: 'code' }, a.code), h('div', {}, tr('pairCode')), command);
    }
    if (await waitFor(a, mine)) { pairing = null; answered = Date.now(); return ask(); }
    again(0);
  } catch (e) { again(10000); }
}
async function addSentinel() {
  const mine = pairing = {};
  const back = () => { if (pairing === mine) { pairing = null; etag = ''; render(); ask(); } };
  const button = h('button', { type: 'button', class: 'back', onclick: back }, tr('back'));
  const show = (...c) => offerScreen(tr('addSentinel'), ...c, button);
  show(h('div', {}, tr('pairWait')));
  try {
    const r = await fetch('/v1/add', { method: 'POST' });
    if (!r.ok) { show(h('div', {}, tr(r.status === 409 ? 'addFull' : 'pairFull'))); return setTimeout(back, 30000); }
    const a = await r.json();
    if (pairing !== mine) return;
    show(...claimContent(a));
    await waitFor(a, mine);
  } catch (e) { /* the old picture comes back */ }
  back();
}

// A page that shows something stays until the service answers: a reload into the error page of a proxy never comes back.
let reloading = false;
async function reload() {
  if (reloading) return;
  reloading = true;
  try {
    if ((await fetch('/', { cache: 'no-store', signal: AbortSignal.timeout(8000) })).ok) return location.reload();
  } catch (e) { /* not now */ }
  setTimeout(() => { reloading = false; reload(); }, 60000);
}

// ── one timer ──────────────────────────────────────────────────────────────
const loaded = Date.now();
let seconds = 0, wasNight = false;
function tick() {
  seconds++;
  if (seconds % (ASK_MS / 1000) === 0) ask();
  const quiet = (Date.now() - answered) / 1000;
  strip.hidden = !data || quiet < STRIP_S;
  if (!strip.hidden) strip.textContent = tr('offlineStrip', { time: hhmm(answered / 1000 + offset / 1000) });
  if (data && quiet > WIPE_S) wipe();
  if (!data) return;
  tickHeader();
  const night = isNight();
  if (night !== wasNight) { wasNight = night; render(); }
  const all = contents(), current = all[tab % (all.length || 1)];
  if (all.length > 1 && seconds - tabSince >= (current.trouble ? 2 * TAB_S : TAB_S)) { tab++; tabSince = seconds; showTab(true); }
  if (seconds % SHIFT_S === 0) {                              // against burn-in: the picture moves, the globe turns
    drift = [Math.round(Math.random() * 16 - 8), Math.round(Math.random() * 16 - 8)];
    turns++;
    shift();
    paintGlobe();
  }
  const d = new Date(now());
  if (d.getHours() === 4 && d.getMinutes() === 7 && Date.now() - loaded > 3600000) reload();     // once a day
}

let broke = false;
function failed(message) {
  if (broke) return;
  broke = true;
  const times = Number(sessionStorage.getItem('broke') || 0);
  sessionStorage.setItem('broke', String(times + 1));
  fetch('/v1/error', { method: 'POST', body: String(message).slice(0, 200) }).catch(() => {});
  setTimeout(reload, Math.min(600000, 30000 * 2 ** times));
}
window.addEventListener('error', e => failed(`${e.message} ${e.lineno}:${e.colno}`));
window.addEventListener('unhandledrejection', e => failed(e.reason && e.reason.name));
window.addEventListener('resize', () => (data ? render() : layout()));
document.addEventListener('visibilitychange', () => data && paintGlobe());
still.addEventListener('change', () => data && paintGlobe());
setInterval(tick, 1000);
document.fonts.ready.then(ask);
