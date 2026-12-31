'use strict';
// The globe and the flat map of a weak device, drawn on a plain canvas from country outlines (WORLD) and rounded places.
const RAD = Math.PI / 180;

function prepare(canvas, width, height, scale) {
  const w = Math.round(width * scale), ht = Math.round(height * scale);
  const same = canvas.width === w && canvas.height === ht;   // a new size allocates anew: not in every frame
  if (!same) { canvas.width = w; canvas.height = ht; }
  canvas.style.width = width + 'px';
  canvas.style.height = height + 'px';
  const g = canvas.getContext('2d');
  g.setTransform(scale, 0, 0, scale, 0, 0);
  if (same) g.clearRect(0, 0, width, height);
  return g;
}

function dot(g, x, y, radius) {
  g.beginPath();
  g.arc(x, y, radius, 0, 2 * Math.PI);
  g.fillStyle = '#6db3ee';
  g.fill();
  g.strokeStyle = '#0f0f0f';
  g.lineWidth = 2;
  g.stroke();
}

// Two canvases over each other: the globe costs the most and is drawn every LAND_MS (it turns that slowly), the pulses
// over it every FRAME_MS. One turn in TURN_S. A pulse flies FLY_S; the country with the most attacks sends one
// every EVERY_S, another one as often as its count says (half the count, half as often).
const TURN_S = 180, LAND_MS = 200, FRAME_MS = 66, FLY_S = 2.4, EVERY_S = .8, TILT = 25, STEPS = 24, ABOVE = 40, MARGIN = 130;

const vector = (lon, lat) => [Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.sin(lat * RAD)];
let land = null;                  // the outlines as vectors, computed once: a turn is then only a few multiplications
const outlines = () => land || (land = WORLD.map(([iso, rings]) => [iso, rings.map(ring => (
  { ring: Float32Array.from(ring.flatMap(([lon, lat]) => vector(lon, lat))), points: new Float32Array(ring.length * 2) }))]));

// The view from above longitude lon0: (vector) -> [x right, y down, how much it faces the viewer], in radii.
function view(lon0) {
  const sl = Math.sin(lon0 * RAD), cl = Math.cos(lon0 * RAD), sq = Math.sin(TILT * RAD), cq = Math.cos(TILT * RAD);
  return (a, b, c) => { const z = b * cl + a * sl; return [a * cl - b * sl, sq * z - cq * c, sq * c + cq * z]; };
}

// The great circle from one place to another, lifted off the surface: STEPS + 1 vectors.
const arcs = new Map();
function arc(from, to) {
  const key = `${from} ${to}`;
  if (!arcs.has(key)) {
    const a = vector(from[1], from[0]), b = vector(to[1], to[0]);
    const angle = Math.acos(Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))) || .001;
    if (arcs.size > 200) arcs.clear();
    arcs.set(key, Array.from({ length: STEPS + 1 }, (_, i) => {
      const t = i / STEPS, lift = 1 + (.04 + .1 * angle / Math.PI) * Math.sin(Math.PI * t);
      const p = Math.sin((1 - t) * angle), q = Math.sin(t * angle);
      return a.map((v, k) => (v * p + b[k] * q) / Math.sin(angle) * lift);
    }));
  }
  return arcs.get(key);
}
const radius = (s, most) => 6 + 9 * Math.sqrt(s.n / most);
const outside = p => p[2] > 0 || p[0] * p[0] + p[1] * p[1] > 1;          // not hidden behind the globe

// The listed country that is nearest to the middle of the view, '' when all of them are behind.
function frontOf(places, lon0) {
  const at = view(lon0);
  let best = '', most = .35;
  for (const p of places) {
    const seen = at(...vector(p.lon, p.lat))[2];
    if (seen > most) { most = seen; best = p.code; }
  }
  return best;
}

// Both canvases have the same size: the globe, a margin at the sides for the name and one above for the arcs.
function layer(canvas, size, scale) {
  const g = prepare(canvas, size + 2 * MARGIN, size + ABOVE, scale);
  g.translate(MARGIN, ABOVE);
  return g;
}

function drawGlobe(canvas, size, scale, places, home, lon0, focus, countryName) {
  const g = layer(canvas, size, scale), r = size / 2 - 4, o = size / 2, margin = MARGIN;
  const sl = Math.sin(lon0 * RAD), cl = Math.cos(lon0 * RAD), sq = Math.sin(TILT * RAD), cq = Math.cos(TILT * RAD);
  const hot = new Set(places.map(p => p.code));
  g.beginPath();
  g.arc(o, o, r, 0, 2 * Math.PI);
  g.fillStyle = '#171c20';
  g.fill();
  g.strokeStyle = '#4a5560';
  g.lineWidth = 2;
  g.stroke();
  g.lineWidth = 1;
  g.strokeStyle = '#0f0f0f';
  for (const [colour, wanted] of [['#2b3136', false], ['#2c4f6e', true]]) {      // one path for each colour
    g.beginPath();
    for (const [iso, rings] of outlines()) {
      if (hot.has(iso) !== wanted) continue;
      for (const { ring, points } of rings) {                // the same as view(), written out: no arrays in a frame
        let visible = false;
        for (let i = 0, j = 0; i < ring.length; i += 3, j += 2) {
          const z = ring[i + 1] * cl + ring[i] * sl;
          let x = ring[i] * cl - ring[i + 1] * sl, y = sq * z - cq * ring[i + 2];
          if (sq * ring[i + 2] + cq * z > 0) visible = true;
          else { const k = 1 / Math.sqrt(x * x + y * y); x *= k; y *= k; }   // the far side lies on the edge
          points[j] = x * r + o;
          points[j + 1] = y * r + o;
        }
        if (!visible) continue;
        g.moveTo(points[0], points[1]);
        for (let i = 2; i < points.length; i += 2) g.lineTo(points[i], points[i + 1]);
        g.closePath();
      }
    }
    g.fillStyle = colour;
    g.fill();
    g.stroke();
  }
  const at = view(lon0), most = Math.max(1, ...places.map(p => p.n));
  if (home) {
    const paths = places.map(s => arc([s.lat, s.lon], home).map(v => at(...v)));
    g.strokeStyle = 'rgba(109,179,238,.45)';
    g.lineWidth = 2;
    g.beginPath();
    for (const path of paths) {
      let drawing = false;
      for (const p of path) {
        const show = outside(p);
        if (show) g[drawing ? 'lineTo' : 'moveTo'](p[0] * r + o, p[1] * r + o);
        drawing = show;
      }
    }
    g.stroke();
  }
  let named = null;
  for (const s of places) {
    const p = at(...vector(s.lon, s.lat));
    if (p[2] <= .12) continue;
    const x = p[0] * r + o, y = p[1] * r + o;
    dot(g, x, y, radius(s, most));
    if (s.code === focus) named = { s, x, y };
  }
  if (home) {
    const p = at(...vector(home[1], home[0]));
    if (p[2] > 0) {
      const x = p[0] * r + o, y = p[1] * r + o;
      g.beginPath();
      [[0, -15], [13, -2], [13, 13], [-13, 13], [-13, -2]].forEach(([a, b], i) => (i ? g.lineTo(x + a, y + b) : g.moveTo(x + a, y + b)));
      g.closePath();
      g.fillStyle = '#fff';
      g.fill();
      g.strokeStyle = '#0f0f0f';
      g.lineWidth = 2;
      g.stroke();
    }
  }
  if (named) {
    const { s, x, y } = named;
    g.beginPath();
    g.arc(x, y, radius(s, most) + 5, 0, 2 * Math.PI);
    g.strokeStyle = '#fff';
    g.lineWidth = 3;
    g.stroke();
    g.font = '500 28px Rob, sans-serif';
    g.lineJoin = 'round';
    const label = `${countryName(s.code)} ${s.n}`, width = g.measureText(label).width;
    const tx = Math.max(-margin + 4, Math.min(size + margin - width - 4, x < o ? x - radius(s, most) - 14 - width : x + radius(s, most) + 14));
    g.strokeStyle = '#0f0f0f';
    g.lineWidth = 7;
    g.strokeText(label, tx, y + 10);
    g.fillStyle = '#fff';
    g.fillText(label, tx, y + 10);
  }
}

// What moves on its own over the globe. home: [lat, lon] or null. Without home there are no lines: on a public display
// they would point at it; the places then send out rings. lon0: what drawGlobe was last drawn with. time: seconds.
function drawPulses(canvas, size, scale, places, home, lon0, time) {
  const g = layer(canvas, size, scale), at = view(lon0), r = size / 2 - 4, o = size / 2;
  const most = Math.max(1, ...places.map(p => p.n));
  // progress 0..1 of every pulse of a place that is under way now
  const pulses = (s, draw) => {
    if (!s.n) return;
    const every = EVERY_S * most / s.n, shift = (s.lon + 180) / 360 * every;     // not all of them at one moment
    for (let age = (time + shift) % every; age < FLY_S; age += every) draw(age / FLY_S);
  };
  if (home) {
    g.beginPath();
    for (const s of places) {
      const path = arc([s.lat, s.lon], home);
      pulses(s, t => {
        const i = Math.min(STEPS - 1, Math.floor(t * STEPS)), f = t * STEPS - i, a = path[i], b = path[i + 1];
        const p = at(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f);
        if (!outside(p)) return;
        g.moveTo(p[0] * r + o + 6, p[1] * r + o);
        g.arc(p[0] * r + o, p[1] * r + o, 6, 0, 2 * Math.PI);
      });
    }
    g.fillStyle = '#fff';
    g.fill();
    return;
  }
  g.lineWidth = 3;
  for (const s of places) {
    const p = at(...vector(s.lon, s.lat));
    if (p[2] <= .12) continue;
    pulses(s, t => {
      g.beginPath();
      g.arc(p[0] * r + o, p[1] * r + o, radius(s, most) + 26 * t, 0, 2 * Math.PI);
      g.strokeStyle = `rgba(109,179,238,${(1 - t).toFixed(2)})`;
      g.stroke();
    });
  }
}

function drawFlat(canvas, width, scale, places) {
  const k = width / 360, height = Math.round(136 * k), g = prepare(canvas, width, height, scale);
  const hot = new Set(places.map(p => p.code));
  g.fillStyle = '#171c20';
  g.fillRect(0, 0, width, height);
  g.strokeStyle = '#0f0f0f';
  for (const [iso, rings] of WORLD) {
    for (const ring of rings) {
      g.beginPath();
      ring.forEach(([lon, lat], i) => g[i ? 'lineTo' : 'moveTo']((lon + 180) * k, (80 - lat) * k));
      g.closePath();
      g.fillStyle = hot.has(iso) ? '#2c4f6e' : '#2b3136';
      g.fill();
      g.stroke();
    }
  }
  const most = Math.max(1, ...places.map(p => p.n));
  for (const p of places) dot(g, (p.lon + 180) * k, (80 - p.lat) * k, 5 + 9 * Math.sqrt(p.n / most));
}
