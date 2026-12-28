"""Celeste'in bölüm dosyalarını (Content/Maps/*.bin) okur: odaların yeri, duvarları ve içindeki nesneler."""

from __future__ import annotations

import base64
import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TILE = 8


@dataclass
class Room:
    name: str
    x: int
    y: int
    w: int
    h: int
    solids: np.ndarray  # [satır, sütun], True: duvar
    entities: list[dict] = field(default_factory=list)  # "tur" ile birlikte, x ve y odaya göre
    triggers: list[dict] = field(default_factory=list)  # aynı biçimde, görünmez alanlar


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.at = data, 0
        if self.text() != "CELESTE MAP":
            raise ValueError("Celeste bölüm dosyası değil")
        self.text()  # paket adı
        self.words = [self.text() for _ in range(self.take("<h"))]

    def take(self, fmt: str):
        value, = struct.unpack_from(fmt, self.data, self.at)
        self.at += struct.calcsize(fmt)
        return value

    def text(self) -> str:
        size = shift = 0
        while True:
            b = self.take("<B")
            size |= (b & 127) << shift
            shift += 7
            if b < 128:
                break
        self.at += size
        return self.data[self.at - size:self.at].decode("utf-8")

    def value(self):
        kind = self.take("<B")
        if kind == 5:
            return self.words[self.take("<h")]
        if kind == 6:
            return self.text()
        if kind == 7:  # art arda aynı harfler: sayı, harf
            size = self.take("<h")
            raw = self.data[self.at:self.at + size]
            self.at += size
            return "".join(chr(raw[i + 1]) * raw[i] for i in range(0, size, 2))
        return self.take(("<?", "<B", "<h", "<i", "<f")[kind])

    def element(self) -> tuple[str, dict, list]:
        name = self.words[self.take("<h")]
        attrs = {self.words[self.take("<h")]: self.value() for _ in range(self.take("<B"))}
        return name, attrs, [self.element() for _ in range(self.take("<h"))]


def load(path: str | Path) -> dict[str, Room]:
    """Bölümün bütün odaları, dosyadaki sırayla."""
    _, _, children = _Reader(Path(path).read_bytes()).element()
    rooms = {}
    for _, a, parts in next(kids for name, _, kids in children if name == "levels"):
        room = Room(a["name"].removeprefix("lvl_"), a["x"], a["y"], a["width"], a["height"],
                    np.zeros((-(-a["height"] // TILE), -(-a["width"] // TILE)), bool))
        for kind, attrs, kids in parts:
            if kind == "solids":
                for row, line in enumerate(attrs.get("innerText", "").replace("\r", "").split("\n")[:len(room.solids)]):
                    for col, ch in enumerate(line[:room.solids.shape[1]]):
                        room.solids[row, col] = ch != "0"
            elif kind in ("entities", "triggers"):
                getattr(room, kind)[:] = [{**e, "tur": name} for name, e, _ in kids]
        rooms[room.name] = room
    return rooms


if __name__ == "__main__":  # araclar/video_yolu.js için duvar haritası
    print(json.dumps([[r.name, r.x, r.y, r.w, r.h, r.solids.shape[1],
                       base64.b64encode(np.packbits(r.solids).tobytes()).decode()] for r in load(sys.argv[1]).values()],
                     separators=(",", ":")))
