"""Eğitim için oyunun birkaç kopyasını açar ve iş bitince kapatır."""

from __future__ import annotations

import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from .client import GameClient, GameError


@contextmanager
def games(command: list[str], count: int, first_port: int, save_root: Path, timeout: float = 180):
    """`command` programını `count` kez açar, hepsi bağlantı kabul edene kadar bekler.

    Her kopya kendi portunu dinler. Kopyalar birbirinin ve oyuncunun kayıtlarını bozmasın
    diye her birine Everest'in EVEREST_SAVEPATH ayarıyla ayrı bir kayıt klasörü verilir.
    """
    procs = []
    try:
        for i in range(count):
            port = first_port + i
            if _ready(port):
                raise GameError(f"{port} portunda zaten bir oyun açık. Önce onu kapat ya da --launch kullanma.")
            saves = (save_root / f"oyun{i}").resolve()
            saves.mkdir(parents=True, exist_ok=True)
            env = {**os.environ, "S301_PORT": str(port), "EVEREST_SAVEPATH": str(saves)}
            procs.append(subprocess.Popen(command, env=env, cwd=Path(command[0]).parent))
        deadline = time.monotonic() + timeout
        for i, proc in enumerate(procs):
            while not _ready(first_port + i):
                if proc.poll() is not None:
                    raise GameError(f"{i + 1}. oyun kopyası açılırken kapandı (kod {proc.returncode}).")
                if time.monotonic() > deadline:
                    raise GameError(f"{i + 1}. oyun kopyası {timeout:.0f} saniyede hazır olmadı.")
                time.sleep(0.5)
        yield
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()


def _ready(port: int) -> bool:
    try:
        GameClient(port, timeout=5).close()
        return True
    except GameError:
        return False
