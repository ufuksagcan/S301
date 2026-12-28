"""Bir odanın yolunu arayarak bulur (Go-Explore, https://arxiv.org/abs/1901.10995).

Model her ölümde odanın başına döner, uzun bir hareket dizisini şansa bulması çok zordur. Arama ise
ulaştığı her yeni noktayı oraya götüren tuşlarla birlikte saklar. Sonra o noktalardan birine aynı
tuşlarla döner ve oradan rastgele devam eder. İnsan kaydı kullanmaz. Bulunan yol modele
`train --paths` ile gösterilir, model onu sondan başa doğru kendisi öğrenir.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

import numpy as np

from . import client as c
from .env import CelesteEnv, EnvConfig, buttons, room_of

BURST = 25  # bir noktadan sonra en çok bu kadar rastgele hareket denenir
KEEP = 0.8  # yön, zıplama ve tutunma tuşları her harekette bu olasılıkla aynı kalır
DASH = 0.06  # atılma tuşuna basma olasılığı


@dataclass
class Point:
    keys: list[int]  # odanın başından bu noktaya götüren tuşlar
    frames: int
    dist: float
    place: tuple[float, float]
    chosen: int = 0


@dataclass
class Search:
    """Bütün oyun kopyalarının ortak bulguları."""
    points: dict[tuple, Point] = field(default_factory=dict)
    best: Point | None = None
    tries: int = 0
    lost: int = 0  # aynı tuşlarla aynı yere varılamayan dönüşler
    lock: threading.Lock = field(default_factory=threading.Lock)

    def pick(self, rng) -> Point:
        """Az denenmiş ve çıkışa yakın noktalar daha sık seçilir."""
        with self.lock:
            points = list(self.points.values())
            near = min(p.dist for p in points)
            weights = np.array([(0.1 + 0.9 ** (p.dist - near)) / np.sqrt(p.chosen + 1) for p in points])
            point = points[rng.choice(len(points), p=weights / weights.sum())]
            point.chosen += 1
            self.tries += 1
            return point

    def add(self, key: tuple, point: Point) -> None:
        with self.lock:
            old = self.points.get(key)
            if old is None or point.frames < old.frames:
                point.chosen = old.chosen // 2 if old else 0
                self.points[key] = point

    def won(self, point: Point) -> None:
        with self.lock:
            if self.best is None or point.frames < self.best.frames:
                self.best = point


class Worker:
    """Tek oyun kopyasında arar."""

    def __init__(self, cfg: EnvConfig, leg: int, found: Search, seed: int):
        self.env, self.found = CelesteEnv(cfg), found
        self.rng = np.random.default_rng(seed)
        legs = self.env.legs
        self.env.set_legs([float(i == leg) for i in legs], [False] * len(legs))
        self.env.reset(seed=seed)
        self.room = room_of(cfg.route[leg])
        self.start = self.env._starts[cfg.route[leg]][0]
        self.begin()
        self.found.add(self._key(), Point([], 0, self.env.dist, self._place()))

    def begin(self) -> None:
        env = self.env
        _, env.state = env._open(self.start)
        env.dist = env._distance()

    def press(self, bits: int, times: int = 1) -> bool | None:
        """Tuşlara basar. True: odayı bitirdi, None: öldü ya da odadan çıktı, False: sürüyor."""
        env = self.env
        env.state = s = env.game.step(bits, times * env.cfg.frames_per_action)
        if env._reached(s):
            return True
        if s.dead or s.completed or s.room != self.room:
            return None
        env.dist = env._distance()
        return False

    def replay(self, keys: list[int]) -> bool | None:
        """Aynı tuşları baştan basar. Art arda aynı olanlar tek seferde yollanır."""
        self.begin()
        result = False
        env = self.env
        # Yapılacak iş varsa ya da yolun neresinde olunduğu izleniyorsa her hareketten sonra bakılır
        whole = env.cfg.route[env.leg] not in {*env.cfg.tasks, *env.cfg.ordered}
        for bits, same in ((bits, len(list(same))) for bits, same in groupby(keys)) if whole else ((k, 1) for k in keys):
            result = self.press(bits, same)
            if result is not False:
                break
        return result

    def explore(self) -> None:
        origin = self.found.pick(self.rng)
        if self.replay(origin.keys) is not False or np.abs(np.subtract(self._place(), origin.place)).max() > 1:
            self.found.lost += 1
            return
        rng, action = self.rng, self._random()
        keys, frames, limit = list(origin.keys), origin.frames, self.env.limit
        for _ in range(rng.integers(5, BURST + 1)):
            fresh = self._random()
            action = [old if rng.random() < KEEP else new for old, new in zip(action, fresh)]
            action[3] = fresh[3]
            keys.append(buttons(action))
            result = self.press(keys[-1])
            frames += self.env.state.frames
            if result:
                self.found.won(Point(keys, frames, 0.0, (0.0, 0.0)))
            if result is not False or frames >= limit:
                return
            self.found.add(self._key(), Point(list(keys), frames, self.env.dist, self._place()))

    def _random(self) -> list[int]:
        rng = self.rng
        return [int(rng.choice(3, p=(0.2, 0.4, 0.4))), int(rng.choice(3, p=(0.45, 0.4, 0.15))),
                int(rng.random() < 0.5), int(rng.random() < DASH), int(rng.random() < 0.4)]

    def _place(self) -> tuple[float, float]:
        return self.env.state.x, self.env.state.y

    def _key(self) -> tuple:
        s = self.env.state
        return *self.env._cell(), s.dashes, s.ground, s.st, s.riding, s.goals, s.holding


def search(cfgs: list[EnvConfig], leg: int, seconds: float, seed: int = 0, say=print) -> tuple[Point | None, tuple]:
    """Rotanın `leg` numaralı odasında arar, yolu ve oyuncunun başladığı yeri döner. Yol bulununca kalan sürede daha hızlısını arar."""
    found, end, errors = Search(), time.monotonic() + seconds, []
    workers = [Worker(cfg, leg, found, seed + i) for i, cfg in enumerate(cfgs)]

    def work(worker: Worker) -> None:
        try:
            while time.monotonic() < end and not errors:
                worker.explore()
        except Exception as e:  # iş parçacığının hatası ana programda görülsün
            errors.append(e)

    threads = [threading.Thread(target=work, args=(w,), daemon=True) for w in workers]
    for t in threads:
        t.start()
    while alive := [t for t in threads if t.is_alive()]:
        alive[0].join(30)
        with found.lock:
            near = min(p.dist for p in found.points.values())
            best = f"{found.best.frames / c.FPS:.2f} sn" if found.best else "yok"
            say(f"{found.tries} deneme, {len(found.points)} nokta, çıkışa en az {near:.0f} karo, "
                f"kayıp dönüş {found.lost}, bulunan yol: {best}")
    if errors:
        raise errors[0]
    if found.best and not workers[0].replay(found.best.keys):
        say("bulunan yol yeniden oynanınca tutmadı")
        found.best = None
    for w in workers:
        w.env.close()
    return found.best, workers[0].start


def trace(cfg: EnvConfig, leg: int, path: dict) -> list[list[int]] | None:
    """Bulunan yolu oynatıp karakterin geçtiği noktaları döner. Yol tutmazsa None."""
    worker = Worker(cfg, leg, Search(), 0)
    env, points = worker.env, [list(path["basla"])]
    try:
        for _ in range(2):  # başka odadan sonraki ilk açılış tam temiz olmuyor
            _, env.state = env._open(tuple(path["basla"]))
        env.dist = env._distance()
        for bits in path["tuslar"]:
            result = worker.press(bits)
            if result is None:
                return None
            if env.state.room == worker.room and not env.state.completed:
                spot = [round(env.state.x), round(env.state.y)]
                if abs(spot[0] - points[-1][0]) + abs(spot[1] - points[-1][1]) >= 4:
                    points.append(spot)
            if result:
                return points
        return None
    finally:
        env.close()


def save(file: Path, room: str, best: Point, start: tuple) -> None:
    """Odanın yolunu dosyaya ekler, öteki odalarınkini korur: oyuncunun başladığı yer ve her hareketin tuşları."""
    data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    data[room] = {"basla": list(start), "tuslar": best.keys, "kare": best.frames}
    file.write_text(json.dumps(data), encoding="utf-8")
