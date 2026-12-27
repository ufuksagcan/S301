"""Celeste odalarını Gymnasium ortamı olarak sunar."""

from __future__ import annotations

from dataclasses import dataclass, field

import gymnasium as gym
import numpy as np

from . import client as c
from .navigation import TILE, distance_field, paint, solid_grid

GRID = 21  # modelin gördüğü kare alanın kenarı, karo cinsinden
CHANNELS = 5  # katı, tehlike, tek yönlü platform, diğer nesne, çıkışa uzaklık
VEC = 22


@dataclass
class Reward:
    finish: float = 10.0
    frame: float = -0.005
    tile: float = 0.1  # çıkışa bir karo yaklaşmak, ölünce geri alınır
    death: float = -3.0  # süre dolana kadar beklemekten daha kötü olmalı


@dataclass
class EnvConfig:
    route: list[str] = field(default_factory=lambda: ["1", "2"])
    area: int = 1  # 1 = Forsaken City
    mode: int = 0  # 0 = A yüzü
    port: int = c.BASE_PORT
    frames_per_action: int = 4
    max_frames: int = 900  # oda başına
    start_jitter: int = 12  # başlangıcı en çok kaç piksel kaydıralım
    explore: float = 0.0  # denemelerin bu kadarı, modelin daha önce ulaştığı bir noktadan başlar
    chain: bool = False  # True: rotayı tek seferde oyna, False: her deneme tek oda
    reward: Reward = field(default_factory=Reward)


class CelesteEnv(gym.Env):
    """Bir deneme ölümle, hedef odaya geçişle ya da süre dolunca biter."""

    metadata = {"render_modes": []}

    def __init__(self, config: EnvConfig | None = None, game: c.GameClient | None = None):
        self.cfg = config or EnvConfig()
        if len(self.cfg.route) < 2:
            raise ValueError("Rota en az iki oda içermeli: başlangıç ve hedef")
        self.game = game or c.GameClient(self.cfg.port)
        # yatay (yok, sol, sağ), dikey (yok, yukarı, aşağı), zıpla, atıl, tutun
        self.action_space = gym.spaces.MultiDiscrete([3, 3, 2, 2, 2])
        self.observation_space = gym.spaces.Dict(
            grid=gym.spaces.Box(-1, 1, (CHANNELS, GRID, GRID), np.float32),
            vec=gym.spaces.Box(-5, 5, (VEC,), np.float32),
        )
        self._fields: dict[tuple[str, str], np.ndarray] = {}
        self._starts: dict[str, list[tuple[float, float]]] = {}
        # oda -> karo -> [x, y, buradan kaç kez başlandı]
        self._reached: dict[str, dict[tuple[int, int], list]] = {}
        self._leg_odds: np.ndarray | None = None  # None: bütün odalar eşit

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.leg = 0 if self.cfg.chain else self._pick_leg()
        name = self.cfg.route[self.leg]
        pos = None
        reached = self._reached.setdefault(name, {})
        self.from_start = not (reached and self.np_random.random() < self.cfg.explore)
        if not self.from_start:
            pos = self._pick_reached(list(reached.values()))
        elif name in self._starts:
            starts = self._starts[name]
            pos = starts[self.np_random.integers(len(starts))]
        room, self.state = self.game.reset(self.cfg.area, self.cfg.mode, name, pos)
        if self.from_start and name not in self._starts:
            entry = self._entry(room)
            if entry and abs(entry[0] - self.state.x) + abs(entry[1] - self.state.y) > TILE:
                room, self.state = self.game.reset(self.cfg.area, self.cfg.mode, name, entry)
        self._enter(room)
        if name not in self._starts and self.from_start:
            self._starts[name] = self._find_starts(room)
        self.last = np.zeros(5, dtype=np.int64)
        self.frames = self.room_frames = 0
        return self._obs(), {}

    def set_leg_weights(self, weights: list[float]) -> None:
        """Rotanın ilk odalarının ne sıklıkla çalışılacağı. Listede olmayan odalar kapalıdır."""
        self._leg_odds = np.array(weights) / sum(weights)

    def _pick_leg(self) -> int:
        if self._leg_odds is None:
            return int(self.np_random.integers(len(self.cfg.route) - 1))
        return int(self.np_random.choice(len(self._leg_odds), p=self._leg_odds))

    def step(self, action):
        cfg, rw = self.cfg, self.cfg.reward
        self.last = np.asarray(action)
        before = self.dist
        self.state = s = self.game.step(buttons(action), cfg.frames_per_action)
        self.frames += s.frames
        self.room_frames += s.frames
        reward = rw.frame * s.frames
        done, success = False, False

        if s.dead:
            # Yaklaşma ödülü geri alınmazsa çukura koşup ölmek kârlı oluyor
            reward += rw.death - rw.tile * max(self.begin - before, 0)
            done = True
        elif s.room == self.cfg.route[self.leg + 1]:
            reward += rw.finish + rw.tile * before
            if cfg.chain and self.leg + 2 < len(cfg.route):
                self.leg += 1
                self.room_frames = 0
                self._enter(self.game.room())
            else:
                done = success = True
        elif s.room != self.room.name:
            done = True  # rotadan çıktı
        else:
            self.dist = self._distance()
            reward += rw.tile * (before - self.dist)
            if cfg.explore:
                self._remember()

        truncated = not done and self.room_frames >= cfg.max_frames
        info = {
            "is_success": success, "frames": self.frames, "room": self.cfg.route[self.leg],
            "dead": s.dead, "from_start": self.from_start, "dist": self.dist,
        }
        return self._obs(), float(reward), done, truncated, info

    def close(self):
        self.game.close()

    def _enter(self, room: c.Room) -> None:
        self.room = room
        self.solid = solid_grid(room)
        self.floor = self.solid.copy()
        paint(self.floor, room.entities, c.JUMPTHRU, room.x, room.y)
        key = (room.name, self.cfg.route[self.leg + 1])
        if key not in self._fields:
            self._fields[key] = distance_field(room, key[1])
        self.field = self._fields[key]
        self.dist = float(np.max(self.field[np.isfinite(self.field)]))
        self.dist = self.begin = self._distance()

    def _cell(self) -> tuple[int, int]:
        # Oyunun konumu ayak hizasıdır, gövdenin ortasını kullanırız
        return int((self.state.y - 6 - self.room.y) // TILE), int((self.state.x - self.room.x) // TILE)

    def _distance(self) -> float:
        """Çıkışa uzaklık. Oyuncu duvara değen bir karodaysa en yakın açık karoya bakar."""
        r, col = self._cell()
        h, w = self.field.shape
        r, col = min(max(r, 0), h - 1), min(max(col, 0), w - 1)
        near = self.field[max(r - 1, 0):r + 2, max(col - 1, 0):col + 2]
        d = self.field[r, col]
        if not np.isfinite(d):
            d = near.min()
        return float(d) if np.isfinite(d) else self.dist

    def _remember(self) -> None:
        """Oyuncu sabit zeminde duruyorsa yerini ileride başlangıç olarak kullanmak üzere saklar."""
        s = self.state
        if not s.ground or s.st != 0:
            return
        x, y = round(s.x), round(s.y)
        row = (y - self.room.y) // TILE
        cols = {(x + e - self.room.x) // TILE for e in (-4, 3)}
        h, w = self.solid.shape
        # Hareketli zemin sayılmaz: oda yeniden açılınca orada olmayabilir
        if not 0 <= row < h or min(cols) < 0 or max(cols) >= w or not all(self.floor[row, k] for k in cols):
            return
        self._reached[self.room.name].setdefault(self._cell(), [x, y, 0])

    def _pick_reached(self, points: list[list]) -> tuple[float, float]:
        """Az denenmiş noktaları daha sık seçer."""
        weights = np.array([1 / np.sqrt(n + 1) for *_, n in points])
        point = points[self.np_random.choice(len(points), p=weights / weights.sum())]
        point[2] += 1
        return point[0], point[1]

    def _entry(self, room: c.Room) -> tuple[float, float] | None:
        """Oyuncunun önceki odadan gelince doğacağı nokta: o odaya en yakın doğuş yeri."""
        if self.leg == 0:
            return None
        prev = next((n for n in room.neighbors if n["name"] == self.cfg.route[self.leg - 1]), None)
        if prev is None:
            return None

        def away(spawn):
            dx = max(prev["x"] - spawn[0], 0, spawn[0] - prev["x"] - prev["w"])
            dy = max(prev["y"] - spawn[1], 0, spawn[1] - prev["y"] - prev["h"])
            return dx + dy

        return min(room.spawns, key=away, default=None)

    def _find_starts(self, room: c.Room) -> list[tuple[float, float]]:
        """Oyunun seçtiği noktanın çevresinde, zemini olan boş başlangıçlar."""
        x0, y0 = self.state.x, self.state.y
        danger = np.zeros_like(self.solid)
        paint(danger, room.entities, c.HAZARD, room.x, room.y)
        starts = [(x0, y0)]
        j = self.cfg.start_jitter
        for dx in range(-j, j + 1):
            cols = {int((x0 + dx + e - room.x) // TILE) for e in (-4, 3)}
            body = {int((y0 - e - room.y) // TILE) for e in (1, 11)}
            floor = int((y0 - room.y) // TILE)
            h, w = self.solid.shape
            if dx == 0 or min(cols) < 0 or max(cols) >= w or min(body) < 0 or floor >= h:
                continue
            free = not any(self.solid[r, k] or danger[r, k] for r in body for k in cols)
            if free and all(self.solid[floor, k] for k in cols):
                starts.append((x0 + dx, y0))
        return starts

    def _obs(self):
        s, half = self.state, GRID // 2
        r, col = self._cell()
        x0 = self.room.x + (col - half) * TILE
        y0 = self.room.y + (r - half) * TILE
        grid = np.zeros((CHANNELS, GRID, GRID), dtype=np.float32)
        grid[c.SOLID] = window(self.solid, r - half, col - half, 0)
        for kind in (c.SOLID, c.HAZARD, c.JUMPTHRU, c.OTHER):
            paint(grid[kind], s.entities, kind, x0, y0, 1)
        away = window(self.field, r - half, col - half, np.inf) - self.dist
        grid[4] = np.clip(np.nan_to_num(away, posinf=20, neginf=-20), -20, 20) / 20

        h, v = self.last[0], self.last[1]
        vec = np.array([
            s.vx / 240, s.vy / 240,
            (s.x - self.room.x) / TILE % 1, (s.y - self.room.y) / TILE % 1,
            s.stamina / 110, s.dashes, s.ground, s.facing,
            s.st == 0, s.st == 1, s.st == 2, s.st > 2,
            h == 1, h == 2, v == 1, v == 2, *self.last[2:],
            self.dist / 50, self.room_frames / self.cfg.max_frames, 1,
        ], dtype=np.float32)
        return {"grid": grid, "vec": np.clip(vec, -5, 5)}


def window(a: np.ndarray, r0: int, c0: int, fill) -> np.ndarray:
    """`a` dizisinden GRID x GRID parça alır, dışarıda kalan yerleri `fill` ile doldurur."""
    out = np.full((GRID, GRID), fill, dtype=np.float32)
    h, w = a.shape
    r1, r2 = max(r0, 0), min(r0 + GRID, h)
    c1, c2 = max(c0, 0), min(c0 + GRID, w)
    if r1 < r2 and c1 < c2:
        out[r1 - r0:r2 - r0, c1 - c0:c2 - c0] = a[r1:r2, c1:c2]
    return out


def buttons(action) -> int:
    h, v, jump, dash, grab = (int(a) for a in action)
    return (
        (0, c.LEFT, c.RIGHT)[h] | (0, c.UP, c.DOWN)[v]
        | c.JUMP * jump | c.DASH * dash | c.GRAB * grab
    )
