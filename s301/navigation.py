"""Odanın çıkışına kalan yolu hesaplar.

Uzaklık, duvarların ve dikenlerin çevresinden dolaşan en kısa yoldur. Fizik kurallarını
bilmez, yalnızca modele hangi yönün ilerleme sayıldığını söyler.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from .client import HAZARD, Room

TILE = 8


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


def exit_cells(room: Room, target: str) -> list[tuple[int, int]]:
    """Hedef odaya değen kenar karoları."""
    nb = next((n for n in room.neighbors if n["name"] == target), None)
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
    blocked = solid_grid(room)
    paint(blocked, room.entities, HAZARD, room.x, room.y)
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
