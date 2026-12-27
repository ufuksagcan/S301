"""Eğitim günlüğüne odaların başarısını yazar ve sırası gelen odayı açar."""

from __future__ import annotations

from collections import defaultdict, deque

from stable_baselines3.common.callbacks import BaseCallback

WINDOW = 100


class Progress(BaseCallback):
    """Yalnızca odanın başından başlayan denemeleri sayar.

    İleri noktalardan başlayanlar genel başarı oranını yüksek gösterir. `unlock` verilirse en
    yeni odanın son 100 denemedeki başarısı bu orana ulaşınca rotadaki sıradaki oda açılır.
    """

    def __init__(self, route: list[str], unlock: float | None = None, legs: int = 1):
        super().__init__()
        self.route, self.unlock, self.legs = route, unlock, legs

    def _init_callback(self) -> None:
        # oda -> (bitti mi, çıkışa kalan en son uzaklık)
        self.recent = defaultdict(lambda: deque(maxlen=WINDOW))
        self.wins: dict[str, int] = defaultdict(int)
        self.best: dict[str, int] = {}

    def _on_step(self) -> bool:
        for info in self.locals["infos"]:
            if "episode" not in info or not info["from_start"]:
                continue
            room, won = info["room"], info["is_success"]
            self.recent[room].append((won, 0 if won else info["dist"]))
            if won:
                self.wins[room] += 1
                self.best[room] = min(self.best.get(room, info["frames"]), info["frames"])
        return True

    def _on_rollout_end(self) -> None:
        for room, tries in self.recent.items():
            self.logger.record(f"oda {room}/basari", self._rate(room))
            self.logger.record(f"oda {room}/kalan_yol", sum(d for _, d in tries) / len(tries))
            self.logger.record(f"oda {room}/bitiren", self.wins[room])
            if room in self.best:
                self.logger.record(f"oda {room}/en_iyi_saniye", self.best[room] / 60)
        if self.unlock is None:
            return
        self.logger.record("rota/acik_oda", self.legs)
        newest = self.route[self.legs - 1]
        ready = len(self.recent[newest]) == WINDOW and self._rate(newest) >= self.unlock
        if ready and self.legs < len(self.route) - 1:
            self.legs += 1
            self.training_env.env_method("open_legs", self.legs)
            print(f"{newest} odası öğrenildi, {self.route[self.legs - 1]} odası açıldı ({self.num_timesteps} adım)")

    def _rate(self, room: str) -> float:
        tries = self.recent[room]
        return sum(won for won, _ in tries) / len(tries) if tries else 0.0
