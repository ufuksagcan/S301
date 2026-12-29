"""Eğitimde unutulan odaları, onları bilen dondurulmuş modellere bakarak geri kazandırır.

Bitmiş model hızlansın diye ödülle eğitilirken bazı odalar geriliyor. En uzun oda en çok zarar görüyor: rastgele
tuşlarla az bitiyor, ödül de az geliyor. Başarısı düşen odada model, o odanın öğretmeninin olasılıklarına
yaklaştırılır. İyi giden odalarda öğretmene bakılmaz, yoksa model ondan daha hızlı olamaz.
"""

from __future__ import annotations

from collections import deque

import numpy as np
import torch
from stable_baselines3.common.callbacks import BaseCallback

from .merge import answers, assign, judge
from .model import load

WEAK = 0.75  # başarısı bunun altına düşen oda öğretmene sorulur
ENOUGH = 20  # odanın başarısı en az bu kadar denemeyle ölçülür
MEMORY = 8  # zayıf odalarda son bu kadar turda görülenler çalışılır
STEPS = 24  # her turdan sonra en çok bu kadar küçük güncelleme
BATCH = 512
RATE = 3e-4
KEEP = 5.0  # öteki odalardaki davranışın değişmemesinin ağırlığı
DRIFT = 0.01  # öteki odalarda davranış bu kadar değiştiyse o tur bırakılır


class Remind(BaseCallback):
    def __init__(self, progress, teachers: list[str], area: int):
        super().__init__()
        self.progress = progress
        self.who, files = assign(progress.rooms, teachers, area)
        self.teachers = [load(file).policy for file in files]
        self.where: list[list[str]] = []  # turun her adımında oyunların bulunduğu odalar
        self.turn: dict | None = None
        self.memory: deque = deque(maxlen=MEMORY)  # (odalar, gözlemler, öğretmenin olasılıkları)

    def _on_training_start(self) -> None:
        self.optimizer = torch.optim.Adam(self.model.policy.parameters(), lr=RATE)
        self.rng = np.random.default_rng(0)
        self.teachers = [teacher.to(self.model.device) for teacher in self.teachers]

    def _on_step(self) -> bool:
        self.where.append([info["room"] for info in self.locals["infos"]])
        return True

    def _on_rollout_end(self) -> None:
        played = self.model.rollout_buffer.observations
        self.rooms = np.array(self.where).reshape(-1)
        self.where = []
        self.turn = {name: torch.as_tensor(part.reshape(-1, *part.shape[2:]).copy()) for name, part in played.items()}

    def weak(self) -> list[str]:
        p = self.progress
        return [room for room in p.rooms[:p.legs] if room in self.who and room not in p.idle
                and len(p.recent[room]) >= ENOUGH and p._rate(room) < WEAK]

    def _on_rollout_start(self) -> None:
        # PPO güncellemesi bitti, yeni tur başlamadı: burada değişen model PPO'nun ölçülerini bozmaz
        if self.turn is None:
            return
        asked = np.flatnonzero(np.isin(self.rooms, self.weak()))
        if len(asked) == 0:
            return
        others = np.setdiff1d(np.arange(len(self.rooms)), asked)
        policy, device = self.model.policy, self.model.device
        part = {name: value[asked] for name, value in self.turn.items()}
        # Öğretmen değişmediği için eski turlarda verdiği cevaplar geçerli kalır
        part = judge(self.teachers, {**part, "guide": torch.tensor([self.who[r] for r in self.rooms[asked]])}, device)
        self.memory.append((self.rooms[asked], part))
        weak = self.weak()
        seen = [(np.isin(rooms, weak), part) for rooms, part in self.memory]
        data = {name: torch.cat([part[name][torch.as_tensor(mine)] for mine, part in seen]) for name in ("grid", "vec", "goal")}
        policy.set_training_mode(False)
        with torch.no_grad():
            old = torch.cat([answers(policy, self._part(rows))[0] for rows in np.array_split(others, len(others) // 2048 + 1)]) \
                if len(others) else None
        gaps = []
        for _ in range(STEPS):
            some = self.rng.integers(len(data["goal"]), size=BATCH)
            now = answers(policy, {name: data[name][some].float().to(device) for name in ("grid", "vec")})[0]
            want = data["goal"][some].to(device)
            loss = gap = (want.exp() * (want - now)).sum(1).mean()
            if old is not None:
                some = self.rng.integers(len(others), size=BATCH)
                kept = (old[some].exp() * (old[some] - answers(policy, self._part(others[some]))[0])).sum(1).mean()
                if kept.item() > DRIFT:
                    break
                loss = gap + KEEP * kept
            self.optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), 0.5)
            self.optimizer.step()
            gaps.append(gap.item())
        self.logger.record("hatirlatma/oda", len(set(self.rooms[asked])))
        if gaps:
            self.logger.record("hatirlatma/fark", gaps[0])

    def _part(self, rows) -> dict:
        return {name: value[rows].float().to(self.model.device) for name, value in self.turn.items()}
