"""Odanın çıkışına kalan yolu hesaplar.

Uzaklık, duvarların ve dikenlerin çevresinden dolaşan en kısa yoldur. Fizik kurallarını
bilmez, yalnızca modele hangi yönün ilerleme sayıldığını söyler.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from .client import FINISH, HAZARD, JUMPTHRU, SOLID, Room

TILE = 8
STAGE = 12  # sırayla izlenen yol bu kadar karoluk aralıklara bölünür
ON_WAY = 10  # gösterilen yola bu kadar karodan yakın düğme ve anahtarlar yolun parçasıdır, ötekiler çilek içindir


def solid_grid(room: Room) -> np.ndarray:
    return np.array([[c == "1" for c in row] for row in room.tiles], dtype=bool)


def paint(grid: np.ndarray, rects, kind: int, x0: float, y0: float, value=True) -> None:
    """`kind` türündeki dikdörtgenlerin değdiği karoları işaretler. `value` dikdörtgenden hesaplanabilir."""
    h, w = grid.shape
    for rect in rects:
        k, x, y, rw, rh = rect[:5]
        if k != kind:
            continue
        c0, r0 = int((x - x0) // TILE), int((y - y0) // TILE)
        c1, r1 = int(-(-(x + rw - x0) // TILE)), int(-(-(y + rh - y0) // TILE))
        grid[max(r0, 0):max(min(r1, h), 0), max(c0, 0):max(min(c1, w), 0)] = value(rect) if callable(value) else value


def walkable_platforms(room: Room) -> np.ndarray:
    """Üstünde durulan karolar, yürüyerek ya da küçük bir zıplayışla gezilebilen parçalara numaralanır.

    Durulmayan karolar 0. İki parçanın arasında en az üç karoluk boşluk, diken ya da duvar vardır.
    """
    solid = solid_grid(room)
    floor, danger = solid.copy(), np.zeros_like(solid)
    for kind in (SOLID, JUMPTHRU):
        paint(floor, room.entities, kind, room.x, room.y)
    paint(solid, room.entities, SOLID, room.x, room.y)
    paint(danger, room.entities, HAZARD, room.x, room.y)
    stand = np.zeros_like(solid)
    stand[:-1] = floor[1:] & ~solid[:-1] & ~danger[:-1]
    parts = np.zeros(solid.shape, dtype=int)
    for start in zip(*np.nonzero(stand)):
        if parts[start]:
            continue
        number = parts.max() + 1
        parts[start], todo = number, [start]
        while todo:
            r, k = todo.pop()
            area = slice(max(r - 3, 0), r + 4), slice(max(k - 3, 0), k + 4)
            for dr, dk in zip(*np.nonzero(stand[area] & (parts[area] == 0))):
                cell = area[0].start + dr, area[1].start + dk
                parts[cell] = number
                todo.append(cell)
    return parts


def exit_cells(room: Room, target: str) -> list[tuple[int, int]]:
    """Hedef odaya değen kenar karoları. Hedef bölümün bitişiyse bitiş alanının karoları."""
    if target == FINISH:
        if not room.finish:
            raise ValueError(f"{room.name} odasında bölümün bitişi yok")
        area = np.zeros((len(room.tiles), len(room.tiles[0])), dtype=bool)
        paint(area, [[0, *room.finish]], 0, room.x, room.y)
        return list(zip(*np.nonzero(area)))
    nb = next((n for n in room.neighbors if n["name"] == target), None)
    if nb is None and room.finish:
        return exit_cells(room, FINISH)  # komşu olmayan odaya bir ara sahne götürür
    if nb is None:
        names = ", ".join(n["name"] for n in room.neighbors) or "yok"
        raise ValueError(f"{room.name} odasının {target} adlı komşusu yok (komşular: {names})")
    rows, cols = len(room.tiles), len(room.tiles[0])
    cells = []
    for r in range(rows):
        for c in range(cols):
            x, y = room.x + c * TILE, room.y + r * TILE
            for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                if 0 <= r + dr < rows and 0 <= c + dc < cols:
                    continue
                nx, ny = x + dc * TILE, y + dr * TILE
                if nb["x"] <= nx < nb["x"] + nb["w"] and nb["y"] <= ny < nb["y"] + nb["h"]:
                    cells.append((r, c))
                    break
    return cells


def distance_field(room: Room, target: str) -> np.ndarray:
    """Her karodan çıkışa kalan yol, karo cinsinden. Ulaşılamayan karolar sonsuzdur."""
    # Gezen ya da geçici engeller (değeri 1'den küçük olanlar) yolu kapatmaz
    fixed = [e for e in room.entities if e[0] == HAZARD and e[7] == 1]
    walls = solid_grid(room)
    blocked = walls.copy()
    paint(blocked, fixed, HAZARD, room.x, room.y)
    try:
        dist = _spread(room, target, blocked)
    except ValueError:
        return _spread(room, target, walls)
    # Yolu diken kapatıyorsa oda bir mekanikle geçiliyordur, yön yine de belli olsun
    return dist if _reaches_spawn(room, dist) else _spread(room, target, walls)


def with_goals(points: list[tuple[float, float]], goals) -> tuple[list[tuple[float, float]], dict[tuple, int]]:
    """Düğme ve anahtarları gösterilen yola ekler. Yolu ve her işin yoldaki sırasını döner.

    Video yolu düğmenin biraz ötesinden geçmiş görünebilir. O zaman yolun en yakın yerinden düğmeye gidip dönülür.
    """
    way, spots = [tuple(p) for p in points], []
    for goal in goals:
        best = None
        for i, (a, b) in enumerate(zip(way, way[1:])):
            a, b = np.array(a, dtype=float), np.array(b, dtype=float)
            part = np.clip(np.dot(np.subtract(goal, a), b - a) / max(np.dot(b - a, b - a), 1e-6), 0, 1)
            near = a + part * (b - a)
            gap = float(np.abs(near - goal).sum())
            if best is None or gap < best[0] - TILE:  # yol yanından iki kez geçiyorsa iş ilk geçişte biter
                best = gap, i + part, tuple(near)
        if best and best[0] <= ON_WAY * TILE:
            spots.append((best[1], tuple(goal), best[2]))
    places = {}
    for added, (at, goal, near) in enumerate(sorted(spots)):
        i = int(min(at, len(points) - 2)) + 1 + 3 * added
        way[i:i] = [near, goal, near]
        places[goal] = i + 1
    return way, places


def guided_field(room: Room, target: str, points: list[tuple[float, float]],
                 left: tuple[tuple[float, float], ...] = (), done: tuple[tuple[float, float], ...] = (),
                 around: list = ()) -> np.ndarray:
    """`guided_map` haritasının yalnızca uzaklıkları."""
    return guided_map(room, target, points, left, done, around)[0]


def guided_map(room: Room, target: str, points: list[tuple[float, float]],
               left: tuple[tuple[float, float], ...] = (), done: tuple[tuple[float, float], ...] = (),
               around: list = (), stage: int | None = None) -> tuple[np.ndarray, np.ndarray, float]:
    """Her karodan çıkışa kalan yol, gösterilen yolu izleyerek.

    En kısa yol her zaman oynanabilen yol değildir, bazen önce çıkıştan uzaklaşmak gerekir. `points`
    karakterin sırayla geçtiği yerlerdir (piksel, ayak hizası). Yolun dışındaki bir karo, duvarların
    çevresinden kendisine en yakın yol noktasına bağlanır: değeri oraya uzaklığı ile oradan kalan yoldur.

    `left` ve `done` kapıyı kapalı tutan düğmelerin, anahtarların kalanları ve bitenleridir. Yolun yalnızca
    son biten iş ile ilk kalan iş arası sayılır. Yoksa kapalı kapının önünde beklemek çıkışa yaklaşmak gibi
    görünür, yolun aynı yerden iki kez geçtiği odalarda da hangi geçişte olunduğu karışır.

    `around` odanın nesneleridir. Verilirse yola bağlanırken katı olanların da çevresinden dolaşılır. Yoksa
    3. bölümdeki eşya yığınının bir yanı, yolun öteki yanındaki yerine yakın görünür.

    `stage` verilirse yolun yalnızca o aralığı ile iki yanındaki aralıklar sayılır. Aynı yerden birkaç kez geçen
    uzun bir yolda, kesişme noktası yoksa yolun en ilerisine ait görünür ve aradaki kısım hiç ilerleme sayılmaz.

    Uzaklıkları, her karonun yola uzaklığını ve yolun bütün uzunluğunu döner.
    """
    walls = solid_grid(room)
    rows, cols = walls.shape
    points, places = with_goals(points, (*left, *done))
    way = [((y - 6 - room.y) / TILE, (x - room.x) / TILE) for x, y in points]
    try:
        ends = [cell for cell in exit_cells(room, target) if not walls[cell]]
    except ValueError:
        ends = []  # hedef oda içindeki bir olay, yolun son noktasıdır
    if ends:
        r, k = min(ends, key=lambda cell: abs(cell[0] + 0.5 - way[-1][0]) + abs(cell[1] + 0.5 - way[-1][1]))
        way.append((r + 0.5, k + 0.5))

    first = min((places[g] for g in left if g in places), default=len(way))  # yolun ilk kalan işi
    last = max((places[g] for g in done if places.get(g, first) < first), default=0)  # ondan önce biten son iş
    whole = float(sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(way, way[1:])))
    if stage is not None:
        last = 0  # hangi geçişte olunduğunu aralık söyler
    rest, near = 0.0, {}  # karo -> oradan çıkışa kalan yol
    for n in range(len(way) - 2, -1, -1):
        a, b = way[n + 1], way[n]
        size = abs(b[0] - a[0]) + abs(b[1] - a[1])
        parts = max(int(size * 2), 1)
        for i in range(parts + 1) if last <= n < first else ():
            if stage is not None and not -1 <= (whole - rest - size * i / parts) // STAGE - stage <= 1:
                continue
            cell = tuple(int((a[m] + (b[m] - a[m]) * i / parts) // 1) for m in (0, 1))
            if 0 <= cell[0] < rows and 0 <= cell[1] < cols and not walls[cell]:
                near.setdefault(cell, rest + size * i / parts)
        rest += size
    if not near and stage is not None:
        return guided_map(room, target, points[:], left, done, around)
    if not near:
        raise ValueError(f"{room.name} odasında gösterilen yol duvarların içinde")

    dist = np.full(walls.shape, np.inf, dtype=np.float32)
    away = np.full(walls.shape, -1)
    queue = deque(sorted(near, key=near.get))
    for cell in queue:
        dist[cell], away[cell] = near[cell], 0
    closed = walls.copy()
    paint(closed, around, SOLID, room.x, room.y)
    for shut in (closed, walls):  # nesnelerin arkasında kalan yerler en son bağlanır
        while queue:
            r, k = queue.popleft()
            for cell in ((r, k + 1), (r, k - 1), (r + 1, k), (r - 1, k)):
                if 0 <= cell[0] < rows and 0 <= cell[1] < cols and not shut[cell] and away[cell] < 0:
                    dist[cell], away[cell] = dist[r, k] + 1, away[r, k] + 1
                    queue.append(cell)
        queue = deque(sorted(zip(*np.nonzero(away >= 0)), key=lambda cell: away[cell]))
    return dist, away, whole


def _reaches_spawn(room: Room, dist: np.ndarray) -> bool:
    for x, y in room.spawns:
        r, c = int((y - 6 - room.y) // TILE), int((x - room.x) // TILE)
        if np.isfinite(dist[max(r - 1, 0):r + 2, max(c - 1, 0):c + 2]).any():
            return True
    return not room.spawns


def _spread(room: Room, target: str, blocked: np.ndarray) -> np.ndarray:
    dist = np.full(blocked.shape, np.inf, dtype=np.float32)
    queue = deque()
    for r, c in exit_cells(room, target):
        if not blocked[r, c]:
            dist[r, c] = 0
            queue.append((r, c))
    if not queue:
        raise ValueError(f"{room.name} odasından {target} odasına açık bir geçiş yok")
    rows, cols = blocked.shape
    while queue:
        r, c = queue.popleft()
        for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and not blocked[nr, nc] and dist[nr, nc] == np.inf:
                dist[nr, nc] = dist[r, c] + 1
                queue.append((nr, nc))
    return dist
