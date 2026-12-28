// video_yolu.js'in 3. bölümden sonraki hâli: karanlık ve açık hava odalarında da çalışır. Video sayfasında
// (YouTube) çalışır, dosya indirmez. Odayı parlaklıkla değil duvar kenarlarıyla bulur, renklere oranla bakar.
//   odaKur(HAM)                       HAM: `python -m s301.maps bölüm.bin` çıktısı
//   await stream([[baş, son], ...])   saniye; st.err "ad" ise reklam bitince yeniden çağrılır
//   segs(4)                           hangi saniyelerde hangi oda ("?" konuşma sahnesi ya da geçiş)
//   cleanM(multi("oda", [[a, b], ...], [[x, y], ...]))   yol; konuşma sahneleri aralıktan çıkarılır,
//                                     girip aynı yerden çıkılan odalar anahtarda ikiye bölünür,
//                                     üçüncü değer oyuncuya benzeyen süslerin yeri
// Uzun aralıkta tarayıcı eski kareleri bırakır: önce tara, sonra yalnız kötü çıkan parçaları yeniden oku.
var RM = [], CAM = new Map(), CD = new Map(), st = {}, stopCap = false;
var V = document.querySelector("video"), P = document.getElementById("movie_player");

function odaKur(ham) {
  RM = ham.map(([n, x, y, w, h, c, b64]) => {
    const b = atob(b64), R = Math.ceil(h / 8), S = new Uint8Array(R * c), H = [], Vv = [];
    for (let i = 0; i < S.length; i++) S[i] = (b.charCodeAt(i >> 3) >> (7 - (i & 7))) & 1;
    for (let r = 0; r < R; r++) for (let k = 0; k < c; k++) {
      if (r && S[r * c + k] != S[(r - 1) * c + k]) H.push([k * 8, r * 8]);
      if (k && S[r * c + k] != S[r * c + k - 1]) Vv.push([k * 8, r * 8]);
    }
    return { n, x, y, w, h, c, R, S, H, Vv };
  });
}

// saç kırmızı, saç mavi (atılma harcanmış), ten
const hR = (r, g, b) => r > 112 && r > 1.55 * g && r > 1.4 * b && g > .24 * r && b > .27 * r && b > .82 * g && b < 1.7 * g;
const hB = (r, g, b) => b > 140 && r < .68 * b && r > .2 * b && g > .62 * b && g < .93 * b && g > 1.25 * r;
const sk = (r, g, b) => r > 160 && g > .7 * r && g < .96 * r && b > .56 * r && b < .94 * r && b < 1.03 * g;

function blobs2(o, test, min, max, keep) {
  const W = 320, H = 180, m = new Uint8Array(W * H), out = [], yigin = [];
  for (let i = 0; i < W * H; i++) if (test(o[3 * i], o[3 * i + 1], o[3 * i + 2])) m[i] = 1;
  for (let s = 0; s < W * H; s++) if (m[s] == 1) {
    yigin.push(s); m[s] = 2;
    let n = 0, sx = 0, sy = 0, x0 = 999, x1 = 0, y0 = 999, y1 = 0;
    while (yigin.length) {
      const p = yigin.pop(), x = p % W, y = (p / W) | 0;
      n++; sx += x; sy += y;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
      for (let dy = -1; dy < 2; dy++) for (let dx = -1; dx < 2; dx++) {
        const X = x + dx, Y = y + dy;
        if (X >= 0 && X < W && Y >= 0 && Y < H && m[Y * W + X] == 1) { m[Y * W + X] = 2; yigin.push(Y * W + X); }
      }
    }
    if (n >= min && n <= max) out.push([sx / n, sy / n, n, x0, y0, x1, y1]);
  }
  return out.sort((a, b) => b[2] - a[2]).slice(0, keep);
}

// Karede oyuncu olabilecek yerler: [x, y (ayak), saç, ten, tür]
function cands(o, c) {
  const r = c && RM.find((r) => r.n == c[0]), out = [];
  const sol = (x, y) => {
    if (!r) return false;
    const q = Math.floor((x + c[1]) / 8), w = Math.floor((y + c[2]) / 8);
    return r.S[w * r.c + q] && r.S[(w + 1) * r.c + q] && r.S[(w - 1) * r.c + q];
  };
  const cnt = (x0, y0, x1, y1, f) => {
    let n = 0, sx = 0, sy = 0;
    for (let y = Math.max(0, y0); y <= Math.min(179, y1); y++) for (let x = Math.max(0, x0); x <= Math.min(319, x1); x++) {
      const i = 3 * (y * 320 + x);
      if (f(o[i], o[i + 1], o[i + 2])) { n++; sx += x; sy += y; }
    }
    return [n, sx / n, sy / n];
  };
  for (const [f, k] of [[hR, 0], [hB, 1]]) for (const b of blobs2(o, f, 5, 220, 7)) {
    if (sol(b[0], b[1])) continue;
    const [n, x, y] = cnt(b[3] - 6, b[4] - 3, b[5] + 6, b[6] + 6, sk);
    out.push(n > 3 && n < 60 ? [x, y + 8, b[2], n, k] : [b[0], b[1] + 11, b[2], 0, k]);
  }
  for (const b of blobs2(o, sk, 4, 45, 8)) {
    if (sol(b[0], b[1])) continue;
    const say = (f) => cnt(b[3] - 7, b[4] - 8, b[5] + 7, b[6] + 3, f)[0], a = say(hR), d = say(hB), h = Math.max(a, d);
    if (h >= 6 && h < 120 && !out.some((q) => q[3] && Math.hypot(q[0] - b[0], q[1] - 8 - b[1]) < 6))
      out.push([b[0], b[1] + 8, h, b[2], a > d ? 0 : 1]);
  }
  return out;
}

// Karedeki 8 piksellik yatay ve dikey kenarların gücü
function edges(o) {
  const W = 320, H = 180, gx = new Float32Array(W * H), gy = new Float32Array(W * H);
  const fark = (i, j) => Math.min(90, Math.abs(o[i] - o[j]) + Math.abs(o[i + 1] - o[j + 1]) + Math.abs(o[i + 2] - o[j + 2]));
  for (let y = 1; y < H; y++) for (let x = 1; x < W; x++) {
    const i = 3 * (y * W + x);
    gy[y * W + x] = fark(i, i - 960);
    gx[y * W + x] = fark(i, i - 3);
  }
  const h = new Float32Array(W * H), v = new Float32Array(W * H);
  const yat = (y, x) => Math.max(gy[y * W + x], gy[(y + 1) * W + x], gy[(y - 1) * W + x]);
  const dik = (y, x) => Math.max(gx[y * W + x], gx[y * W + x + 1], gx[y * W + x - 1]);
  for (let y = 1; y < H - 1; y++) for (let x = 0, s = 0; x < W; x++) {
    s += yat(y, x); if (x >= 8) s -= yat(y, x - 8); if (x >= 7) h[y * W + x - 7] = s / 8;
  }
  for (let x = 1; x < W - 1; x++) for (let y = 0, s = 0; y < H; y++) {
    s += dik(y, x); if (y >= 8) s -= dik(y - 8, x); if (y >= 7) v[(y - 7) * W + x] = s / 8;
  }
  const ist = (a) => { let m = 0, q = 0; for (const z of a) { m += z; q += z * z; } m /= a.length; return [m, Math.sqrt(q / a.length - m * m) + 3]; };
  return { h, v, sh: ist(h), sv: ist(v) };
}

function eScore(e, r, cx, cy) {
  let s = 0, n = 0;
  for (const [x, y] of r.H) { const X = x - cx, Y = y - cy; if (X >= 0 && X <= 312 && Y >= 1 && Y < 179) { s += (e.h[Y * 320 + X] - e.sh[0]) / e.sh[1]; n++; } }
  for (const [x, y] of r.Vv) { const X = x - cx, Y = y - cy; if (X >= 1 && X < 319 && Y >= 0 && Y <= 172) { s += (e.v[Y * 320 + X] - e.sv[0]) / e.sv[1]; n++; } }
  return n < 25 ? -9 : s / n * Math.min(1, Math.sqrt(n / 80));
}

// Kameranın odadaki yeri: [puan, x, y]; 1.2 üstü güvenilir
function regE(e, r, prev) {
  let b = [-9, 0, 0];
  const mx = Math.max(0, r.w - 320), my = Math.max(0, r.h - 180);
  const t = (x, y) => { if (x < 0 || y < 0 || x > mx || y > my) return; const s = eScore(e, r, x, y); if (s > b[0]) b = [s, x, y]; };
  if (prev) { for (let y = prev[2] - 12; y <= prev[2] + 12; y += 2) for (let x = prev[1] - 12; x <= prev[1] + 12; x += 2) t(x, y); }
  else for (let y = 0; y <= my + 1; y += 2) for (let x = 0; x <= mx + 1; x += 2) t(Math.min(x, mx), Math.min(y, my));
  const [, x0, y0] = b;
  for (let y = y0 - 1; y <= y0 + 1; y++) for (let x = x0 - 1; x <= x0 + 1; x++) t(x, y);
  return b;
}
const allE = (e) => RM.map((r) => [r.n, ...regE(e, r)]).sort((a, b) => b[1] - a[1]);

const goTo = (t) => new Promise((r) => {
  let bitti = false;
  const f = () => { if (!bitti) { bitti = true; r(); } };
  V.addEventListener("seeked", f, { once: true });
  V.currentTime = t;
  setTimeout(f, 15000);
});

// yeniden = true: kamerası bilinen karelerde yalnız oyuncuyu yeniden arar
async function stream(list, yeniden = false) {
  const g = Object.assign(document.createElement("canvas"), { width: 320, height: 180 }).getContext("2d", { willReadFrequently: true });
  st = { run: true, n: 0 };
  V.pause();
  for (const [a, b] of list) {
    let prev = null, lost = 0;
    for (let k = Math.round(a * 10); k <= b * 10; k++) {
      if (stopCap) { st.run = false; return; }
      const t = k / 10, eski = CAM.get(t);
      if (eski && !yeniden) { prev = eski; continue; }
      let ok = false;
      for (let d = 0; d < 6 && !ok; d++) {
        if (P.classList.contains("ad-showing")) { st.err = "ad"; st.run = false; return; }
        await goTo(t);
        for (let w = 0; w < 100 && V.readyState < 2; w++) await new Promise((r) => setTimeout(r, 100));
        ok = V.readyState >= 2 && Math.abs(V.currentTime - t) < .05;
      }
      if (!ok) { st.err = "stall " + t; st.run = false; return; }
      g.drawImage(V, 0, 0, 320, 180);
      const d = g.getImageData(0, 0, 320, 180).data, o = new Uint8Array(172800);
      for (let i = 0, j = 0; i < d.length; i += 4) { o[j++] = d[i]; o[j++] = d[i + 1]; o[j++] = d[i + 2]; }
      let q = eski;
      if (!q) {
        const e = edges(o);
        if (prev) { const s = regE(e, RM.find((r) => r.n == prev[0]), [0, prev[1], prev[2]]); q = [prev[0], s[1], s[2], s[0]]; }
        if (!q || (q[3] < 1.2 && lost % 3 == 0) || k % 50 == 0) { const u = allE(e)[0]; if (!q || u[1] > q[3] + .2) q = [u[0], u[2], u[3], u[1]]; }
        lost = q[3] < 1.2 ? lost + 1 : 0;
        CAM.set(t, q);
      }
      prev = q;
      CD.set(t, cands(o, q[3] > 1.1 ? q : null));
      st.t = t; st.n++;
    }
  }
  st.run = false; st.done = true;
}

function segs(min) {
  const out = [];
  for (const t of [...CAM.keys()].sort((a, b) => a - b)) {
    const c = CAM.get(t), n = c[3] > 1.1 ? c[0] : "?", s = out.at(-1);
    if (s && s[0] == n) { s[2] = t; s[3]++; } else out.push([n, t, t, 1]);
  }
  return out.filter((s) => s[3] >= min);
}

// Adaylardan hız sınırına uyan en iyi yolu seçer; uzun süre yerinde duran lekeler (lamba, süs) ceza alır
function track2(n, a, b) {
  const ts = [...CAM.keys()].filter((t) => t >= a - .01 && t <= b + .01).sort((x, y) => x - y), all = [], cell = new Map();
  ts.forEach((t, i) => {
    const c = CAM.get(t);
    if (c[0] != n || c[3] < 1.1) return;
    for (const d of CD.get(t)) {
      if (d[2] < 6 && !d[3]) continue;
      all.push([i, { x: d[0] + c[1], y: d[1] + c[2], s: Math.min(d[2], 60) / 40 + (d[3] > 2 ? 2.8 : 0) + Math.min(d[3], 12) / 12 - .6 }]);
    }
  });
  for (const [i, d] of all) {
    const k = Math.round(d.x / 3) + "," + Math.round(d.y / 3);
    if (!cell.has(k)) cell.set(k, new Set());
    cell.get(k).add(i);
  }
  for (const [i, d] of all) {
    const X = Math.round(d.x / 3), Y = Math.round(d.y / 3), s = new Set();
    for (let u = -1; u < 2; u++) for (let v = -1; v < 2; v++) for (const j of cell.get((X + u) + "," + (Y + v)) || []) s.add(j);
    let uzak = 0;
    for (const j of s) if (Math.abs(i - j) > 20) uzak++;
    d.s -= Math.min(6, uzak / 5);
  }
  let best = null;
  all.forEach((q, z) => {
    const [i, d] = q;
    d.v = d.s - .3 * Math.min(i, 20); d.p = null;
    for (let y = z - 1; y >= 0; y--) {
      const [j, e] = all[y], g = i - j;
      if (!g) continue;
      if (g > 40) break;
      const D = Math.hypot(d.x - e.x, d.y - e.y);
      if (D > 30 * g + 8) continue;
      const v = e.v + d.s - .15 * (g - 1) - D * .012 - (D > 26 * g ? 1 : 0);
      if (v > d.v) { d.v = v; d.p = all[y]; }
    }
    const v = d.v - .3 * Math.min(ts.length - 1 - i, 20);
    if (!best || v > best[0]) best = [v, q];
  });
  const path = [];
  for (let q = best && best[1]; q; q = q[1].p) path.push([ts[q[0]], Math.round(q[1].x), Math.round(q[1].y)]);
  return { n, a, b, frames: ts.length, path: path.reverse() };
}

function multi(n, parts, ex = [], rad = 7) {
  const yedek = [];
  if (ex.length) for (const [a, b] of parts) for (const [t, c] of CAM) if (t >= a && t <= b && c[0] == n) {
    const l = CD.get(t) || [];
    yedek.push([t, l]);
    CD.set(t, l.filter((d) => !ex.some((e) => Math.hypot(d[0] + c[1] - e[0], d[1] + c[2] - e[1]) < rad)));
  }
  const ts = parts.map((p) => track2(n, p[0], p[1]));
  yedek.forEach(([t, l]) => CD.set(t, l));
  return { n, a: parts[0][0], b: parts.at(-1)[1], ts };
}

// Duvar içindeki noktaları, geçişten kalan uçları ve geri dönülen halkaları siler
function clean(tr) {
  const r = RM.find((r) => r.n == tr.n), D = (a, b) => Math.hypot(a[1] - b[1], a[2] - b[2]);
  let p = tr.path.slice();
  for (let e = 0; e < 2; e++) {
    for (let i = 1; i < Math.min(4, p.length); i++) if (Math.abs(p[i][0] - p[i - 1][0]) > .35 && D(p[i], p[i - 1]) > 40) { p = p.slice(i); break; }
    p.reverse();
  }
  const dolu = (q) => !!r.S[Math.floor((q[2] - 6) / 8) * r.c + Math.floor(q[1] / 8)];
  p = p.filter((q) => !dolu(q) && q[1] >= 0 && q[1] <= r.w && q[2] >= -8 && q[2] <= r.h + 12);
  const out = [];
  for (const q of p) { const k = out.findIndex((o) => D(o, q) < 10); if (k >= 0) out.length = k + 1; else out.push(q); }
  const son = p.at(-1);
  if (out.length && D(out.at(-1), son) >= 4) out.push(son);
  return out;
}

function cleanM(m) {
  const pts = [];
  for (const p of m.ts.flatMap(clean)) { const l = pts.at(-1); if (!l || Math.hypot(l[1] - p[1], l[2] - p[2]) >= 4) pts.push(p); }
  const kare = m.ts.reduce((s, t) => s + t.frames, 0);
  return { n: m.n, a: m.a, cov: m.ts.reduce((s, t) => s + t.path.length, 0) / kare, pts };
}
