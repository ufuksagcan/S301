// Oynanış videosundan karakterin her odada geçtiği yolu çıkarır. Video sayfasında (YouTube) çalışır,
// kareleri sayfanın içinde işler, dosya indirmez. Sıra:
//   odalar = odaKur(HAM)            HAM: `python -m s301.maps bölüm.bin` çıktısı
//   await yakala(baş, son, 0.1)     saniye; reklam çıkarsa durur, reklam bitince yeniden çağrılır
//   eslestir(kare)                  karedeki odayı ve kameranın yerini bulur, [oda, puan, x, y]; 1.4 altı güvenilmez
//   iz("oda", baş, son)             o odadaki yol: [saniye, x, y] listesi, odaya göre piksel, ayak hizası
// Saç rengi kırmızı ya da mavi olduğu sürece çalışır (iki atılmada pembe olur, 6. bölümden sonrası için renk eklenmeli).
const G = 320, Y = 180, kareler = new Map();
let odalar = [];

function odaKur(ham) {
  return ham.map(([ad, x, y, w, h, sutun, b64]) => {
    const b = atob(b64), satir = Math.ceil(h / 8), duvar = new Uint8Array(satir * sutun), kenar = [], bos = [];
    for (let i = 0; i < duvar.length; i++) duvar[i] = (b.charCodeAt(i >> 3) >> (7 - (i & 7))) & 1;
    const al = (r, c) => (r < 0 || c < 0 || r >= satir || c >= sutun ? -1 : duvar[r * sutun + c]);
    for (let r = 0; r < satir; r++) for (let c = 0; c < sutun; c++) {
      if (al(r, c)) {
        if ([al(r - 1, c), al(r + 1, c), al(r, c - 1), al(r, c + 1)].includes(0)) kenar.push([c * 8, r * 8]);
        continue;
      }
      let uzak = 9; // duvara bitişik kareler sayılmaz, orada diken olabilir
      for (let i = -3; i < 4; i++) for (let j = -3; j < 4; j++)
        if (al(r + i, c + j) == 1) uzak = Math.min(uzak, Math.max(Math.abs(i), Math.abs(j)));
      if (uzak == 2 || uzak == 3) bos.push([c * 8, r * 8]);
    }
    return { ad, x, y, w, h, sutun, satir, duvar, kenar, bos };
  });
}

async function yakala(bas, son, adim) {
  const v = document.querySelector("video"), oynatici = document.getElementById("movie_player");
  const tuval = Object.assign(document.createElement("canvas"), { width: G, height: Y });
  const g = tuval.getContext("2d", { willReadFrequently: true });
  v.muted = true;
  v.pause();
  for (let k = Math.round(bas / adim); k * adim < son; k++) {
    const t = +(k * adim).toFixed(3);
    if (kareler.has(t)) continue;
    if (oynatici.classList.contains("ad-showing")) return "reklam " + t;
    await new Promise((tamam) => {
      v.addEventListener("seeked", tamam, { once: true });
      v.currentTime = t;
      setTimeout(tamam, 15000);
    });
    if (v.readyState < 2 || Math.abs(v.currentTime - t) > 0.05) return "takıldı " + t;
    g.drawImage(v, 0, 0, G, Y);
    const d = g.getImageData(0, 0, G, Y).data, o = new Uint8Array(G * Y * 3);
    for (let i = 0, j = 0; i < d.length; i += 4) { o[j++] = d[i]; o[j++] = d[i + 1]; o[j++] = d[i + 2]; }
    kareler.set(t, o);
  }
  return "bitti";
}

// Her noktadan başlayan 8x8 karonun ortalama parlaklığı
function parlaklik(o) {
  const W = G + 1, t = new Float64Array(W * (Y + 1)), b = new Float32Array(313 * 173);
  for (let y = 0; y < Y; y++) for (let x = 0, s = 0; x < G; x++) {
    const i = 3 * (y * G + x);
    s += o[i] + o[i + 1] + o[i + 2];
    t[(y + 1) * W + x + 1] = t[y * W + x + 1] + s;
  }
  for (let y = 0; y < 173; y++) for (let x = 0; x < 313; x++)
    b[y * 313 + x] = Math.min(200, (t[(y + 8) * W + x + 8] - t[y * W + x + 8] - t[(y + 8) * W + x] + t[y * W + x]) / 64);
  return b;
}

// Duvar kenarları boşluktan ne kadar parlak: kamera doğru yerdeyse yüksek çıkar
function puan(b, oda, cx, cy) {
  const olc = (karolar) => {
    let n = 0, s = 0, k = 0;
    for (const [x, y] of karolar) {
      const X = x - cx, Z = y - cy;
      if (X >= 0 && X < 313 && Z >= 0 && Z < 173) { const v = b[Z * 313 + X]; n++; s += v; k += v * v; }
    }
    return [n, s / n, k / n - (s / n) ** 2];
  };
  const [n1, m1, v1] = olc(oda.kenar), [n2, m2, v2] = olc(oda.bos);
  return n1 < 25 || n2 < 25 ? -9 : (m1 - m2) / Math.sqrt((v1 + v2) / 2 + 100);
}

function kamera(b, oda, onceki) {
  const mx = Math.max(0, oda.w - G), my = Math.max(0, oda.h - Y);
  let en = [-9, 0, 0];
  const dene = (x, y) => {
    if (x < 0 || y < 0 || x > mx || y > my) return;
    const p = puan(b, oda, x, y);
    if (p > en[0]) en = [p, x, y];
  };
  if (onceki) for (let y = -12; y <= 12; y += 2) for (let x = -12; x <= 12; x += 2) dene(onceki[1] + x, onceki[2] + y);
  else for (let y = 0; y <= my + 2; y += 3) for (let x = 0; x <= mx + 2; x += 3) dene(Math.min(x, mx), Math.min(y, my));
  const [, x0, y0] = en;
  for (let y = y0 - 2; y <= y0 + 2; y++) for (let x = x0 - 2; x <= x0 + 2; x++) dene(x, y);
  return en;
}

function eslestir(o) {
  const b = parlaklik(o);
  return odalar.map((oda) => [oda.ad, ...kamera(b, oda)]).sort((p, q) => q[1] - p[1])[0];
}

const kirmizi = (r, g, b) => r > 185 && g > 35 && g < 118 && b > 50 && b < 145 && r - g > 105 && r - b > 75;
const mavi = (r, g, b) => b > 225 && g > 165 && r > 50 && r < 172 && b - r > 80 && g - r > 45;
const ten = (r, g, b) => r > 232 && g > 188 && g < 246 && b > 165 && b < 240 && r - b > 8 && r - g > 3;

// Saç rengindeki lekeler; yanında ten rengi varsa karakter olma olasılığı yüksek
function adaylar(o, oda, [, cx, cy]) {
  const sonuc = [];
  for (const renk of [kirmizi, mavi]) {
    const m = new Uint8Array(G * Y), lekeler = [];
    for (let i = 0; i < m.length; i++) m[i] = renk(o[3 * i], o[3 * i + 1], o[3 * i + 2]) ? 1 : 0;
    for (let s = 0; s < m.length; s++) {
      if (m[s] != 1) continue;
      const yigin = [s], l = { n: 0, x: 0, y: 0, x0: G, x1: 0, y0: Y, y1: 0 };
      m[s] = 2;
      while (yigin.length) {
        const p = yigin.pop(), x = p % G, y = (p / G) | 0;
        l.n++; l.x += x; l.y += y;
        l.x0 = Math.min(l.x0, x); l.x1 = Math.max(l.x1, x); l.y0 = Math.min(l.y0, y); l.y1 = Math.max(l.y1, y);
        for (let j = Math.max(0, y - 1); j <= Math.min(Y - 1, y + 1); j++)
          for (let i = Math.max(0, x - 1); i <= Math.min(G - 1, x + 1); i++)
            if (m[j * G + i] == 1) { m[j * G + i] = 2; yigin.push(j * G + i); }
      }
      if (l.n >= 5) lekeler.push(l);
    }
    for (const l of lekeler.sort((p, q) => q.n - p.n).slice(0, 4)) {
      const c = Math.floor((l.x / l.n + cx) / 8), r = Math.floor((l.y / l.n + cy) / 8);
      if ([r - 1, r, r + 1].every((s) => oda.duvar[s * oda.sutun + c])) continue;
      let n = 0, sx = 0, sy = 0;
      for (let y = Math.max(0, l.y0 - 3); y <= Math.min(Y - 1, l.y1 + 6); y++)
        for (let x = Math.max(0, l.x0 - 6); x <= Math.min(G - 1, l.x1 + 6); x++) {
          const i = 3 * (y * G + x);
          if (ten(o[i], o[i + 1], o[i + 2])) { n++; sx += x; sy += y; }
        }
      sonuc.push({
        x: cx + (n > 3 ? sx / n : l.x / l.n), y: cy + (n > 3 ? sy / n + 8 : l.y / l.n + 11),
        p: Math.min(l.n, 60) / 20 + (n > 3 ? 2.5 : 0) + Math.min(n, 15) / 10,
      });
    }
  }
  return sonuc;
}

function iz(ad, bas, son) {
  const oda = odalar.find((r) => r.ad == ad), hepsi = [];
  const anlar = [...kareler.keys()].filter((t) => t >= bas - 0.01 && t <= son + 0.01).sort((p, q) => p - q);
  let k = null;
  anlar.forEach((t, i) => {
    const b = parlaklik(kareler.get(t));
    let yeni = k && kamera(b, oda, k);
    if (!yeni || yeni[0] < 1.6) { const g = kamera(b, oda); if (!yeni || g[0] > yeni[0] + 0.15) yeni = g; }
    k = yeni;
    for (const a of adaylar(kareler.get(t), oda, k)) hepsi.push({ ...a, i });
  });
  // Uzun süre aynı yerde görülen leke süstür
  for (const a of hepsi) {
    const n = hepsi.filter((e) => Math.abs(a.i - e.i) > 15 && Math.abs(a.x - e.x) < 2 && Math.abs(a.y - e.y) < 2).length;
    a.p -= Math.min(3, n / 8);
  }
  // Karakterin hızıyla gidilebilecek noktalardan geçen en iyi iz
  let en = null;
  hepsi.forEach((a, z) => {
    a.v = a.p - 0.3 * Math.min(a.i, 20);
    for (let y = z - 1; y >= 0; y--) {
      const e = hepsi[y], ara = a.i - e.i;
      if (!ara) continue;
      if (ara > 25) break;
      const d = Math.hypot(a.x - e.x, a.y - e.y);
      if (d > 34 * ara + 6) continue;
      const v = e.v + a.p - 0.3 * (ara - 1) - d * 0.01 - (d > 26 * ara ? 1 : 0);
      if (v > a.v) { a.v = v; a.once = e; }
    }
    const v = a.v - 0.3 * Math.min(anlar.length - 1 - a.i, 20);
    if (!en || v > en.v) en = { v, a };
  });
  const yol = [];
  for (let a = en?.a; a; a = a.once) yol.unshift([anlar[a.i], Math.round(a.x), Math.round(a.y)]);
  return yol;
}
