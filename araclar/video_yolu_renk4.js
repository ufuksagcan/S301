// video_yolu_kenar.js'e ek, 4. bölüm ve sonrası: gün batımında saç ve ten rengi her yerde olduğu için oyuncu,
// çevresindeki koyu çizgiden ve hareketinden tanınır. video_yolu_kenar.js'ten sonra sayfaya yüklenir;
// cands ve track2 yerine cands5 ve track4 kullanılır (tarayıcı gizliyken video karesi donabiliyor:
// art arda aynı kare gelirse taramayı durdurup kareyi yeniden iste).
const SAC = [
  (r, g, b) => r > 120 && g < .52 * r && b < .72 * r && b > .2 * r,        // kırmızı
  (r, g, b) => b > 150 && r < .68 * b && g > .5 * b && g < .95 * b,        // mavi
  (r, g, b) => r > 170 && g < .66 * r && b >= .72 * r && b < 1.15 * r,     // pembe (iki atılma)
];
const ten4 = (r, g, b) => r > 170 && g > .68 * r && b > .5 * r && b < 1.06 * r && g <= 1.03 * r;

// Saç lekeleri ve çevrelerinin ne kadarının koyu olduğu
function lekeler(o, test) {
  const W = 320, H = 180, m = new Uint8Array(W * H), out = [];
  const koyu = (k) => Math.max(o[k], o[k + 1], o[k + 2]) < 95 || o[k] + o[k + 1] + o[k + 2] < 190;
  for (let i = 0; i < W * H; i++) if (test(o[3 * i], o[3 * i + 1], o[3 * i + 2])) m[i] = 1;
  for (let s = 0; s < W * H; s++) if (m[s] == 1) {
    const L = [s]; m[s] = 2;
    let x0 = 999, x1 = 0, y0 = 999, y1 = 0, sx = 0, sy = 0;
    for (let q = 0; q < L.length; q++) {
      const p = L[q], x = p % W, y = (p / W) | 0;
      sx += x; sy += y; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
      for (const n of [x ? p - 1 : -1, x < W - 1 ? p + 1 : -1, p - W, p + W]) if (n >= 0 && n < W * H && m[n] == 1) { m[n] = 2; L.push(n); }
    }
    if (L.length < 7 || L.length > 170 || x1 - x0 > 28 || y1 - y0 > 24) continue;
    const S = new Set(L);
    let cevre = 0, siyah = 0;
    for (const p of L) for (const n of [p - 1, p + 1, p - W]) {
      if (n < 0 || S.has(n)) continue;
      cevre++;
      if (koyu(3 * n) || (n == p - W && n > W && koyu(3 * (n - W)))) siyah++;
    }
    out.push([sx / L.length, sy / L.length, L.length, x0, y0, x1, y1, siyah / cevre]);
  }
  return out;
}

const renkPuani = (q) => q[5] * 3 + Math.min(q[2], 40) / 40 + (q[3] >= 5 && q[3] < 70 ? 1 : 0) + (q[4] ? -.3 : 0) + q[6] * .6 - 1.2;
const puan4 = (q) => { const t = q[8] ? Math.max(0, (q[8] - 2.4) * 2.2) : 0; return q[4] == 9 ? t + .5 : renkPuani(q) * .8 + t * .6; };

// Başın koyu çizgisi: tepe, iki yan; dışı açık, içi açık ve tenli. [puan, x, tepe y]
function baslar(o) {
  const W = 320, H = 180, D = new Uint8Array(W * H), out = [], sec = [];
  for (let i = 0, k = 0; i < W * H; i++, k += 3) D[i] = Math.max(o[k], o[k + 1], o[k + 2]) < 112 && o[k] + o[k + 1] + o[k + 2] < 235 ? 1 : 0;
  for (let y = 2; y < H - 12; y++) for (let x = 8; x < W - 8; x++) {
    const p = y * W + x;
    if (!D[p] || (!D[p - 1] && !D[p + 1]) || D[p + 2 * W] || D[p + 3 * W]) continue;
    let L = 0, R = 0, dis = 0, ic = 0, ten = 0, sac = 0, ak = 0;
    for (let v = 2; v <= 7; v++) {
      const q = p + v * W;
      L += D[q - 4] | D[q - 5] | D[q - 3]; R += D[q + 4] | D[q + 5] | D[q + 3];
      dis += D[q - 7] + D[q - 8] + D[q + 7] + D[q + 8];
      for (let u = -2; u <= 2; u++) ic += D[q + u];
    }
    if (L < 4 || R < 4 || ic > 8) continue;
    for (let u = -3; u <= 3; u++) dis += D[p - 2 * W + u];
    if (dis > 13) continue;
    for (let v = 1; v <= 9; v++) for (let u = -3; u <= 3; u++) {
      const k = 3 * (p + v * W + u), r = o[k], g = o[k + 1], b = o[k + 2];
      if (v >= 3 && ten4(r, g, b)) ten++;
      if (v <= 6 && ((r > 120 && g < .72 * r && b < .8 * r) || (b > 150 && r < .7 * b))) sac++;
      if (v <= 6 && r > 215 && g > 205 && b > 195) ak++;
    }
    if (ten < 4) continue;
    out.push([(L + R) / 10 + (1 - dis / 31) + (1 - ic / 30) * .5 + Math.min(ten, 12) * .05 + Math.min(1, Math.max(sac / 12, ak / 14)) * .7, x, y]);
  }
  for (const c of out.sort((a, b) => b[0] - a[0])) { if (sec.length >= 6) break; if (!sec.some((q) => Math.hypot(q[1] - c[1], q[2] - c[2]) < 9)) sec.push(c); }
  return sec;
}

// [x, y (ayak), saç, ten, tür, koyu çevre, doluluk, hareket, baş puanı]
let ONCEKI = null;
function cands5(o, c) {
  let a = [];
  SAC.forEach((f, k) => {
    for (const b of lekeler(o, f)) {
      if (b[7] < .3) continue;
      let n = 0;
      for (let y = Math.max(0, b[4]); y <= Math.min(179, b[6] + 6); y++) for (let x = Math.max(0, b[3] - 4); x <= Math.min(319, b[5] + 4); x++) {
        const i = 3 * (y * 320 + x); if (ten4(o[i], o[i + 1], o[i + 2])) n++;
      }
      a.push([b[0], b[4] + 16, b[2], n, k, b[7], b[2] / ((b[5] - b[3] + 1) * (b[6] - b[4] + 1)), 0, 0]);
    }
  });
  a = a.sort((p, q) => renkPuani(q) - renkPuani(p)).slice(0, 10).filter((q) => renkPuani(q) > .6);
  for (const [s, x, y] of baslar(o)) {
    const e = a.find((q) => Math.hypot(q[0] - x, q[1] - y - 17) < 9);
    if (e) e[8] = s; else a.push([x, y + 17, 0, 0, 9, 0, 0, 0, s]);
  }
  const r = c && RM.find((r) => r.n == c[0]);
  if (r) a = a.filter((q) => {
    const X = Math.floor((q[0] + c[1]) / 8), Y = Math.floor((q[1] - 8 + c[2]) / 8);
    return !(r.S[Y * r.c + X] && r.S[(Y + 1) * r.c + X] && r.S[(Y - 1) * r.c + X]);
  });
  const p = ONCEKI && c && ONCEKI.c && ONCEKI.c[0] == c[0] ? ONCEKI : null;
  for (const q of a) { // bir önceki kareye göre, kamera kayması çıkarılınca değişen kısım
    let n = 0, d = 0;
    if (p) for (let y = (q[1] - 14) | 0; y < q[1] - 2; y++) for (let x = (q[0] - 5) | 0; x <= q[0] + 5; x++) {
      const X = x + c[1] - p.c[1], Y = y + c[2] - p.c[2];
      if (x < 0 || y < 0 || x > 319 || y > 179 || X < 0 || Y < 0 || X > 319 || Y > 179) continue;
      const i = 3 * (y * 320 + x), j = 3 * (Y * 320 + X);
      n++;
      if (Math.abs(o[i] - p.o[j]) + Math.abs(o[i + 1] - p.o[j + 1]) + Math.abs(o[i + 2] - p.o[j + 2]) > 90) d++;
    }
    q[7] = n ? d / n : .3;
  }
  ONCEKI = { o, c };
  return a.sort((x, y) => puan4(y) - puan4(x)).slice(0, 10);
}

// track2 ile aynı; adayın puanı puan4 ve hareketten gelir, kamera eşiği 0.8 (kar ve su puanı düşürüyor)
const track4 = eval("(" + String(track2)
  .replace("function track2", "function")
  .replace("c[3] < 1.1", "c[3] < .8")
  .replace("if (d[2] < 6 && !d[3]) continue;", "")
  .replace(/s: Math\.min\(d\[2\], 60\).*?- \.6 \}/, "s: puan4(d) + Math.min(1, d[7] * 1.6) - 1.6 }") + ")");
