"""Eğitim günlüğüne, odanın başından başlayan denemelerin sonucunu yazar."""

from __future__ import annotations

from collections import deque

from stable_baselines3.common.callbacks import BaseCallback


class Progress(BaseCallback):
    """İleri noktalardan başlayan denemeler genel başarı oranını yüksek gösterir, burada sayılmazlar."""

    def _init_callback(self) -> None:
        self.recent = deque(maxlen=100)  # (bitti mi, çıkışa kalan en son uzaklık)
        self.wins = 0
        self.best = None

    def _on_step(self) -> bool:
        for info in self.locals["infos"]:
            if "episode" not in info or not info["from_start"]:
                continue
            self.recent.append((info["is_success"], 0 if info["is_success"] else info["dist"]))
            if info["is_success"]:
                self.wins += 1
                self.best = min(self.best or info["frames"], info["frames"])
        return True

    def _on_rollout_end(self) -> None:
        if not self.recent:
            return
        n = len(self.recent)
        self.logger.record("bastan/basari", sum(w for w, _ in self.recent) / n)
        self.logger.record("bastan/kalan_yol", sum(d for _, d in self.recent) / n)
        self.logger.record("bastan/toplam_bitiren", self.wins)
        if self.best:
            self.logger.record("bastan/en_iyi_saniye", self.best / 60)
