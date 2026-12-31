'use strict';
// The globe and the flat map of a weak device, drawn on a plain canvas from country outlines (WORLD) and rounded places.
const RAD = Math.PI / 180;

function project(lon, lat, lon0, lat0, r) {
  const x = (lon - lon0) * RAD, p = lat * RAD, q = lat0 * RAD;
  const seen = Math.sin(q) * Math.sin(p) + Math.cos(q) * Math.cos(p) * Math.cos(x);
  return [r * Math.cos(p) * Math.sin(x), -r * (Math.cos(q) * Math.sin(p) - Math.sin(q) * Math.cos(p) * Math.cos(x)), seen];
}

function prepare(canvas, width, height, scale) {
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  canvas.style.width = width + 'px';
  canvas.style.height = height + 'px';
  const g = canvas.getContext('2d');
  g.setTransform(scale, 0, 0, scale, 0, 0);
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

// home: [lat, lon] or null. Without home there are no lines: on a public display they would point at it.
function drawGlobe(canvas, size, scale, places, home, turn, countryName) {
  const margin = 130;                                       // room for the names beside the globe
  const g = prepare(canvas, size + 2 * margin, size, scale);
  g.translate(margin, 0);
  const lat0 = 25, lon0 = (home ? home[1] + 34 : 48) + turn, r = size / 2 - 4, o = size / 2;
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
  for (const [iso, rings] of WORLD) {
    for (const ring of rings) {
      let visible = false;
      const points = ring.map(([lon, lat]) => {
        let [x, y, seen] = project(lon, lat, lon0, lat0, r);
        if (seen > 0) visible = true;
        else { const k = r / Math.hypot(x, y); x *= k; y *= k; }   // the far side lies on the edge
        return [x + o, y + o];
      });
      if (!visible) continue;
      g.beginPath();
      points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
      g.closePath();
      g.fillStyle = hot.has(iso) ? '#2c4f6e' : '#2b3136';
      g.fill();
      g.stroke();
    }
  }
  const shown = places.map(s => ({ s, p: project(s.lon, s.lat, lon0, lat0, r) })).filter(e => e.p[2] > .12);
  const most = Math.max(1, ...places.map(p => p.n));
  const radius = s => 6 + 9 * Math.sqrt(s.n / most);
  const at = home && project(home[1], home[0], lon0, lat0, r);
  if (at && at[2] > 0) {
    g.strokeStyle = 'rgba(109,179,238,.75)';
    g.lineWidth = 3;
    for (const { p } of shown) {
      const mx = (p[0] + at[0]) / 2, my = (p[1] + at[1]) / 2, k = .45 * Math.hypot(p[0] - at[0], p[1] - at[1]) / r;
      const len = Math.hypot(mx, my) || 1;
      g.beginPath();
      g.moveTo(p[0] + o, p[1] + o);
      g.quadraticCurveTo(mx + mx / len * k * r * .6 + o, my - k * r * .55 + o, at[0] + o, at[1] + o);
      g.stroke();
    }
  }
  for (const { s, p } of shown) dot(g, p[0] + o, p[1] + o, radius(s));
  g.font = '500 28px Rob, sans-serif';
  g.lineJoin = 'round';
  const taken = [];
  for (const { s, p } of shown) {                          // at most two names, not over each other
    if (taken.length === 2) break;
    const x = p[0] + o, y = p[1] + o;
    if (taken.some(t => Math.abs(t - y) < 40)) continue;
    taken.push(y);
    const label = `${countryName(s.code)} ${s.n}`, left = p[0] < (at ? at[0] : 0), width = g.measureText(label).width;
    const tx = Math.max(-margin + 4, Math.min(size + margin - width - 4, left ? x - radius(s) - 10 - width : x + radius(s) + 10));
    g.strokeStyle = '#0f0f0f';
    g.lineWidth = 7;
    g.strokeText(label, tx, y + 10);
    g.fillStyle = '#fff';
    g.fillText(label, tx, y + 10);
  }
  if (at && at[2] > 0) {
    const x = at[0] + o, y = at[1] + o;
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
