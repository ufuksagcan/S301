"""Eğitim için oyunun birkaç kopyasını açar ve iş bitince kapatır."""

from __future__ import annotations

import os
import re
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from .client import GameClient, GameError

STEAM_APP_ID = "504230"  # Celeste
COPY_SETTINGS = {"Fullscreen": "false", "WindowScale": "3", "VSync": "false", "MusicVolume": "0", "SFXVolume": "0"}


@contextmanager
def games(command: list[str], count: int, first_port: int, save_root: Path,
          timeout: float = 180, settle: float = 15):
    """`command` programını `count` kez açar, hepsi bağlantı kabul edene kadar bekler.

    Her kopya kendi portunu dinler. Kopyalar birbirinin ve oyuncunun kayıtlarını bozmasın
    diye her birine Everest'in EVEREST_SAVEPATH ayarıyla ayrı bir kayıt klasörü verilir.
    Steam açık olmalı. Uygulama numarası verilmezse oyun kapanıp kendini Steam'den yeniden
    açar ve bu ayarlar kaybolur.
    """
    procs = []
    game_dir = Path(command[0]).parent
    try:
        for i in range(count):
            port = first_port + i
            if _ready(port):
                raise GameError(f"{port} portunda zaten bir oyun açık. Önce onu kapat ya da --launch kullanma.")
            saves = (save_root / f"oyun{i}").resolve()
            saves.mkdir(parents=True, exist_ok=True)
            _copy_settings(game_dir / "Saves" / "settings.celeste", saves / "Saves" / "settings.celeste")
            env = {
                **os.environ, "S301_PORT": str(port), "EVEREST_SAVEPATH": str(saves),
                "SteamAppId": STEAM_APP_ID, "SteamGameId": STEAM_APP_ID,
            }
            procs.append(subprocess.Popen(command, env=env, cwd=game_dir))
        deadline = time.monotonic() + timeout
        for i, proc in enumerate(procs):
            while not _ready(first_port + i):
                if proc.poll() is not None:
                    raise GameError(f"{i + 1}. oyun kopyası açılırken kapandı (kod {proc.returncode}).")
                if time.monotonic() > deadline:
                    raise GameError(f"{i + 1}. oyun kopyası {timeout:.0f} saniyede hazır olmadı.")
                time.sleep(0.5)
        time.sleep(settle)  # port, oyun haritaları yüklemeyi bitirmeden açılıyor
        yield
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()


def _copy_settings(source: Path, target: Path) -> None:
    """Oyuncunun tuş ayarlarını kopyaya taşır, kopyayı küçük pencerede ve sessiz açtırır."""
    if not source.exists():
        return
    text = source.read_text(encoding="utf-8-sig")
    for name, value in COPY_SETTINGS.items():
        text = re.sub(rf"<{name}>[^<]*</{name}>", f"<{name}>{value}</{name}>", text)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _ready(port: int) -> bool:
    try:
        GameClient(port, timeout=5).close()
        return True
    except GameError:
        return False
