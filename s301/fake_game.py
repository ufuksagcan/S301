"""Celeste'nin yerine geçen küçük deneme oyunu.

Gerçek modla aynı protokolü konuşur, böylece eğitim kodu oyun kurulu olmadan denenebilir.
Fizik yalnızca kabaca benzer ve odalar uydurmadır: burada eğitilen model Celeste oynayamaz.
"""

from __future__ import annotations

import json
import socket
import threading

from . import client as c

DT = 1 / c.FPS
W, H = 8, 11
MAX_DIST = 160  # bu uzaklıktan ötedeki nesneler state mesajına girmez

LIFT = 48  # yükselen bloğun yolu, piksel

# '#' katı, '^' diken, 'S' başlangıç
ROOMS = {
    "1": """
########################################
#......................................#
#......................................#
#......................................#
#......................................#
#......................................#
#......................................#
#.......................................
#.......................................
#.......................................
#...............................########
#...............................########
#...............................########
#.........................##############
#.........................##############
#...............#####.....##############
#...............#####.....##############
#..S............#####.....##############
##########..#########.....##############
##########..#########.....##############
##########^^#########^^^^^##############
########################################
########################################
""",
    "2": """
########################################
#......................................#
#......................................#
#......................................#
#......................................#
#......................................#
#......................................#
........................................
........................................
.S......................................
########....############################
########....############################
########....############################
########^^^^############################
########################################
########################################
########################################
########################################
########################################
########################################
########################################
########################################
########################################
""",
    "3": "\n".join(["." * 40] * 9 + [".S" + "." * 38] + ["#" * 40] * 13),
    # 'B' bloğuna binince yukarı fırlar. Sağdaki çıkışa ancak onun hızıyla zıplayan yetişir
    "4": """
########################################
#......................................#
#......................................#
#.......................................
#.......................................
#.......................................
#.............##########################
#.............##########################
#.............##########################
#............^##########################
#............^##########################
#............^##########################
#............^##########################
#............^##########################
#.......BB...^##########################
#.......BB...^##########################
#.......BB...^##########################
#..S....BB...^##########################
######..BB...^##########################
######.......^##########################
######.......^##########################
######^^^^^^^^##########################
########################################
""",
    "5": "\n".join(["." * 40] * 5 + [".S" + "." * 38] + ["#" * 40] * 17),
    # Çıkışa yalnızca zıplayıp atılmayı havada, zamanında kullanan yetişir
    "6": """
########################################
#......................................#
#......................................#
#......................................#
#......................................#
#......................................#
#......................................#
#.......................................
#.......................................
#.......................................
#............###########################
#...........^###########################
#...........^###########################
#...........^###########################
#...........^###########################
#...........^###########################
#...........^###########################
#..S........^###########################
########....^###########################
########....^###########################
########....^###########################
########^^^^^###########################
########################################
""",
    "7": "\n".join(["." * 40] * 9 + [".S" + "." * 38] + ["#" * 40] * 13),
}


class FakeRoom:
    def __init__(self, index: int, name: str, text: str):
        rows = text.strip("\n").split("\n")
        self.name = name
        self.x, self.y = index * 320, 0
        self.w, self.h = len(rows[0]) * 8, len(rows) * 8
        self.tiles = ["".join("1" if ch == "#" else "0" for ch in row) for row in rows]
        self.spikes = [
            [c.HAZARD, self.x + k * 8, r * 8 + 4, 8, 4, 0, 0, 1]
            for r, row in enumerate(rows) for k, ch in enumerate(row) if ch == "^"
        ]
        cells = [(self.x + k * 8, r * 8) for r, row in enumerate(rows) for k, ch in enumerate(row) if ch == "B"]
        self.block = (*cells[0], cells[-1][0] + 8 - cells[0][0], cells[-1][1] + 8 - cells[0][1]) if cells else None
        r, k = next((r, row.index("S")) for r, row in enumerate(rows) if "S" in row)
        self.spawn = (self.x + k * 8 + 4, (r + 1) * 8)

    def solid(self, x: float, y: float) -> bool:
        """Sol üst köşesi (x, y) olan oyuncu duvara giriyor mu?"""
        c0, c1 = int((x - self.x) // 8), int((x + W - 0.001 - self.x) // 8)
        r0, r1 = int(y // 8), int((y + H - 0.001) // 8)
        for r in range(max(r0, 0), min(r1, len(self.tiles) - 1) + 1):
            for k in range(max(c0, 0), min(c1, len(self.tiles[0]) - 1) + 1):
                if self.tiles[r][k] == "1":
                    return True
        return False


def approach(v: float, target: float, step: float) -> float:
    return min(v + step, target) if v < target else max(v - step, target)


class FakeGame:
    def __init__(self):
        self.rooms = {n: FakeRoom(i, n, t) for i, (n, t) in enumerate(ROOMS.items())}

    def reset(self, room: str, pos=None, speed=(0.0, 0.0)) -> None:
        if room not in self.rooms:
            raise ValueError(f"oda yok: {room}")
        self.room = self.rooms[room]
        x, y = pos or self.room.spawn
        self.x, self.y = x - W / 2, y - H  # sol üst köşe
        self.vx, self.vy = speed
        self.stamina, self.dashes, self.facing = 110.0, 1, 1
        self.ground, self.dead = True, False
        self.dash_time = self.var_jump = self.grace = 0.0
        self.prev = 0
        self.st = 0
        self._place_block()

    def _place_block(self) -> None:
        self.block = list(self.room.block) if self.room.block else None
        self.block_time = self.block_vy = self.boost = self.boost_time = 0.0
        self.riding = False

    def solid(self, x: float, y: float) -> bool:
        return self.room.solid(x, y) or self._in_block(x, y)

    def _in_block(self, x: float, y: float) -> bool:
        if not self.block:
            return False
        bx, by, bw, bh = self.block
        return x < bx + bw and bx < x + W and y < by + bh and by < y + H

    def _move_block(self) -> None:
        """Oyuncu binince 0,1 sn bekler, 0,5 sn hızlanarak yükselir, 0,5 sn durur, 2 sn'de geri iner."""
        if not self.block:
            return
        self.riding = self._in_block(self.x, self.y + 1) or (
            self.st == 1 and self._in_block(self.x + 2 * self.facing, self.y))
        if self.riding or self.block_time:
            self.block_time += DT
        t = self.block_time
        part = min(max(t - 0.1, 0) * 2, 1) if t < 1.1 else max(1 - (t - 1.1) / 2, 0)
        if t >= 3.1:
            self.block_time = 0.0
        y = self.room.block[1] - LIFT * part ** 2
        step, self.block[1] = y - self.block[1], y
        self.block_vy = step / DT
        if self.riding:
            if not self.room.solid(self.x, self.y + step):
                self.y += step
            if step < 0:
                self.boost, self.boost_time = max(self.block_vy, -130.0), 0.16
        elif self._in_block(self.x, self.y):
            self.y = self.block[1] - H if step < 0 else self.block[1] + self.block[3]
        self.boost_time -= DT
        if self.boost_time <= 0:
            self.boost = 0.0

    def frame(self, b: int) -> None:
        pressed, self.prev = b & ~self.prev, b
        mx = bool(b & c.RIGHT) - bool(b & c.LEFT)
        my = bool(b & c.DOWN) - bool(b & c.UP)
        self._move_block()
        self.ground = self.vy >= 0 and self.solid(self.x, self.y + 1)
        if self.ground:
            self.grace, self.stamina = 0.1, 110.0
            if self.dash_time <= 0:
                self.dashes = 1
        else:
            self.grace -= DT
        if mx:
            self.facing = mx

        if pressed & c.DASH and self.dashes:
            self.dashes -= 1
            dx, dy = (mx, my) if mx or my else (self.facing, 0)
            n = (dx * dx + dy * dy) ** 0.5
            self.vx, self.vy = 240 * dx / n, 240 * dy / n
            self.dash_time, self.var_jump = 0.15, 0.0

        wall = next((d for d in (1, -1) if self.solid(self.x + 2 * d, self.y)), 0)
        if self.dash_time > 0:
            self.st = 2
            self.dash_time -= DT
            if self.dash_time <= 0:
                self.vx, self.vy = self.vx * 2 / 3, min(self.vy, self.vy * 2 / 3)
        elif b & c.GRAB and wall and self.stamina > 0 and self.var_jump <= 0:
            self.st = 1
            self.vx = 0.0
            self.vy = approach(self.vy, (-45, 0, 80)[my + 1], 900 * DT)
            self.stamina -= DT * (45.45 if my < 0 else 10 if my == 0 else 0)
        else:
            self.st = 0
            self.vx = approach(self.vx, 90 * mx, (1000 if self.ground else 650) * DT)
            half = abs(self.vy) < 40 and b & c.JUMP
            self.vy = approach(self.vy, 160, 900 * DT * (0.5 if half else 1))

        if pressed & c.JUMP and self.dash_time <= 0:
            if self.grace > 0:
                self.vx += 40 * mx
                self.vy, self.var_jump, self.grace = -105.0 + self.boost, 0.2, 0.0
                self.jump_vy = self.vy
            elif wall:
                self.vx = 0.0 if self.st == 1 else -130.0 * wall
                self.vy, self.var_jump = -105.0 + self.boost, 0.2
                self.jump_vy = self.vy
        elif self.var_jump > 0:
            if b & c.JUMP:
                self.vy = min(self.vy, self.jump_vy)
                self.var_jump -= DT
            else:
                self.var_jump = 0.0

        self._move()

    def _move(self) -> None:
        room = self.room
        self.dream |= room.name == "5" and self.x > room.x + 200  # aynanın yerine
        for axis in (0, 1):
            left = (self.vx, self.vy)[axis] * DT
            while left:
                step = max(-1.0, min(1.0, left))
                nx, ny = self.x + step * (axis == 0), self.y + step * (axis == 1)
                if self.solid(nx, ny):
                    # bir pikselden kısa boşluğu kapat
                    if axis == 0:
                        self.x, self.vx = float(round(self.x)), 0.0
                    else:
                        self.y, self.vy = float(round(self.y)), 0.0
                    break
                self.x, self.y = nx, ny
                left -= step
        for _, sx, sy, sw, sh, *_ in room.spikes:
            if self.vy >= 0 and self.x < sx + sw and sx < self.x + W and self.y < sy + sh and sy < self.y + H:
                self.dead = True
        if self.y > room.h:
            self.dead = True
        mid = self.x + W / 2
        if not room.x <= mid < room.x + room.w:
            new = next((r for r in self.rooms.values() if r.x <= mid < r.x + r.w), None)
            if new:
                self.room = new
                self._place_block()
            else:
                self.x = min(max(self.x, room.x), room.x + room.w - W)
                self.vx = 0.0

    def room_msg(self) -> dict:
        r = self.room
        near = [n for n in self.rooms.values() if n.x + n.w == r.x or r.x + r.w == n.x]
        return {
            "type": "room", "name": r.name, "x": r.x, "y": r.y, "w": r.w, "h": r.h, "tiles": r.tiles,
            "finish": [r.x + 200, 0, 40, r.h] if r.name == "7" else None,
            "spawns": [r.spawn], "entities": r.spikes + ([[c.SOLID, *r.block, 0, 0, 1]] if r.block else []),
            "neighbors": [{"name": n.name, "x": n.x, "y": n.y, "w": n.w, "h": n.h} for n in near],
        }

    def state_msg(self, frames: int) -> dict:
        x, y = self.x + W / 2, self.y + H
        near = [e for e in self.room.spikes if abs(e[1] - x) < MAX_DIST and abs(e[2] - y) < MAX_DIST]
        if self.block:
            goes = self.room.block[1] - LIFT - self.block[1]
            for kind, value in ((c.SOLID, 1), (c.RIDDEN, 1), (c.GOES_Y, goes / 160)):
                near.append([kind, *self.block, 0, self.block_vy, value])
        return {
            "type": "state", "room": self.room.name, "x": x, "y": y, "vx": self.vx, "vy": self.vy,
            "stamina": self.stamina, "dashes": self.dashes, "ground": self.ground, "facing": self.facing,
            "st": self.st, "riding": self.riding, "lx": 0, "ly": self.boost,
            "dx": 0, "dy": 0, "maxdashes": 1, "holding": False, "wx": 0, "wy": 0, "core": 0,
            "dream": self.dream, "goals": 0, "dead": self.dead,
            "completed": self.room.name == "7" and x > self.room.x + 200, "frames": frames, "entities": near,
        }

    def handle(self, line: str) -> list[dict]:
        cmd, *args = line.split()
        if cmd == "RESET":
            _, _, room, x, y, vx, vy, dream, _ = args
            self.dream = dream == "1"
            self.reset(room, None if x == "-" else (float(x), float(y)), (float(vx), float(vy)))
            return [self.room_msg(), self.state_msg(0)]
        if cmd == "STEP":
            bits, frames = int(args[0]), int(args[1])
            start, done = self.room, 0
            while done < frames and not self.dead and self.room is start:
                self.frame(bits)
                done += 1
            return [self.state_msg(done)]
        if cmd == "ROOM":
            return [self.room_msg()]
        raise ValueError(f"bilinmeyen komut: {cmd}")


def serve(port: int = 0) -> int:
    """Oyunu arka planda başlatır, dinlediği portu döndürür."""
    listener = socket.create_server(("127.0.0.1", port))

    def run():
        while True:
            conn, _ = listener.accept()
            threading.Thread(target=_talk, args=(conn,), daemon=True).start()

    threading.Thread(target=run, daemon=True).start()
    return listener.getsockname()[1]


def _talk(conn: socket.socket) -> None:
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    game = FakeGame()

    def send(msgs):
        conn.sendall("".join(json.dumps(m) + "\n" for m in msgs).encode())

    with conn, conn.makefile("r", encoding="utf-8") as lines:
        send([{"type": "hello", "protocol": c.PROTOCOL}])
        try:
            for line in lines:
                try:
                    send(game.handle(line))
                except ValueError as e:
                    send([{"type": "error", "message": str(e)}])
        except OSError:
            pass  # istemci bağlantıyı kapattı
