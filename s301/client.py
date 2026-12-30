"""Oyunun içindeki S301Bridge moduyla konuşan istemci.

Protokol satır tabanlıdır. Python komut gönderir, oyun cevap verene kadar bekler:

    RESET <bölüm> <taraf> <oda> <x|-> <y|-> <vx> <vy> <rüya> <geçilenler|->
                                               -> room satırı, ardından state satırı
    STEP <tuşlar> <kare>                       -> state satırı
    ROOM                                       -> room satırı

Rüya 1 ise oyuncu rüya bloklarının içinden atılabilir. Geçilenler, virgülle ayrılmış oda adlarıdır:
oyun bazı olayları (Badeline'ın peşe takılması gibi) onlara bakarak başlatır.

Cevaplar JSON'dur. Konumlar piksel, hızlar piksel/saniyedir.
"""

from __future__ import annotations

import json
import socket
from dataclasses import dataclass

PROTOCOL = 5
BASE_PORT = 33010
FPS = 60

LEFT, RIGHT, UP, DOWN, JUMP, DASH, GRAB = (1 << i for i in range(7))

# state/room mesajlarındaki [tür, x, y, en, boy, yatay hız, dikey hız, değer] satırlarının türleri.
# Modelin gördüğü kanalların numaralarıdır, bir nesne birden çok satır gönderebilir.
# Değerlerin anlamı modun Mechanics.cs dosyasında yazar.
SOLID, HAZARD, JUMPTHRU, OTHER = range(4)
AWAY, SPEED_X, SPEED_Y = range(4, 7)  # bu üçünü oyun göndermez, env.py hesaplar
DREAM, CRYSTAL, PUSH_X, PUSH_Y, BOUNCE, CARRY, FEATHER, HOLD, GOAL, DASHED, RIDDEN, GOES_X, GOES_Y, SWIM, WALL = range(7, 22)
KINDS = 22


FINISH = "bitis"  # rotanın sonuna yazılırsa hedef, bölümün bitişidir


class GameError(RuntimeError):
    """Oyun komutu yerine getiremedi."""


@dataclass
class Room:
    name: str
    x: int
    y: int
    w: int
    h: int
    tiles: list[str]
    spawns: list[tuple[float, float]]
    neighbors: list[dict]
    entities: list[list[float]]
    finish: list[float] | None = None  # girince bölümü bitiren alan: x, y, en, boy


@dataclass
class State:
    room: str
    x: float
    y: float
    vx: float
    vy: float
    stamina: float
    dashes: int
    ground: bool
    facing: int
    st: int
    riding: bool  # hareket edebilen bir bloğun üstünde ya da ona tutunuyor
    lx: float  # taşıyan bloğun hızı, zıplayınca oyuncuya eklenir
    ly: float
    dx: float  # son atılmanın yönü
    dy: float
    maxdashes: int
    holding: bool  # elinde bir şey taşıyor
    wx: float  # rüzgâr
    wy: float
    core: int  # çekirdek bölümünde 1: sıcak, -1: soğuk
    dream: bool  # rüya bloklarının içinden atılabiliyor
    goals: int  # odada kalan anahtar, kilit ve düğme
    dead: bool
    completed: bool
    frames: int
    entities: list[list[float]]


class GameClient:
    def __init__(self, port: int = BASE_PORT, timeout: float = 60.0):
        try:
            self._sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        except OSError as e:
            raise GameError(
                f"{port} portunda oyun bulunamadı. Celeste açık mı, S301Bridge modu yüklü mü?"
            ) from e
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._file = self._sock.makefile("r", encoding="utf-8", newline="\n")
        hello = self._read("hello")
        if hello["protocol"] != PROTOCOL:
            raise GameError(f"Mod protokolü {hello['protocol']}, beklenen {PROTOCOL}. Modu yeniden derle.")

    def reset(self, area: int, mode: int, room: str, pos: tuple[float, float] | None = None,
              speed: tuple[float, float] = (0.0, 0.0), dream: bool = False, passed: list[str] = ()) -> tuple[Room, State]:
        x, y = (f"{pos[0]:.3f}", f"{pos[1]:.3f}") if pos else ("-", "-")
        self._send(f"RESET {area} {mode} {room} {x} {y} {speed[0]:.1f} {speed[1]:.1f} {int(dream)} {",".join(passed) or "-"}")
        return self._room(), self._state()

    def step(self, buttons: int, frames: int) -> State:
        self._send(f"STEP {buttons} {frames}")
        return self._state()

    def room(self) -> Room:
        self._send("ROOM")
        return self._room()

    def close(self) -> None:
        self._file.close()
        self._sock.close()

    def _send(self, line: str) -> None:
        self._sock.sendall(line.encode() + b"\n")

    def _read(self, kind: str) -> dict:
        line = self._file.readline()
        if not line:
            raise GameError("Oyun bağlantıyı kapattı.")
        msg = json.loads(line)
        got = msg.pop("type")
        if got == "error":
            raise GameError(msg["message"])
        if got != kind:
            raise GameError(f"Beklenmeyen cevap: {got}, beklenen {kind}")
        return msg

    def _room(self) -> Room:
        return Room(**self._read("room"))

    def _state(self) -> State:
        return State(**self._read("state"))
