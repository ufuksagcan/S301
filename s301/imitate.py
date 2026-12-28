"""Arama programının bulduğu yollardaki tuşları, henüz öğrenilmemiş odalarda modele örnek gösterir.

Yalnızca ödülle öğrenen model uzun bir odada doğru tuş dizisini kendi bulana kadar saatler geçiyor. Oysa
`search` bir yolu dakikalar içinde, insan kaydı kullanmadan, kendi denemeleriyle buluyor. Burada her turda
model o yoldaki hareketlere biraz yaklaştırılır, gerisini yine ödülle öğrenir (DAPG benzeri,
https://arxiv.org/abs/1709.10087). Yalnız ezberlemek yetmiyor: yoldan biraz sapan model ne yapacağını bilmez.
Model odayı geçmeye başlayınca örnek bırakılır, daha hızlısını bulmakta serbesttir.
"""

from __future__ import annotations

import numpy as np
import torch
from stable_baselines3.common.callbacks import BaseCallback

from .merge import answers

BATCHES = 40  # her turdan sonra bu kadar küçük güncelleme. 4 iken deneme oyununda neredeyse hiç işe yaramadı
BATCH = 256
RATE = 3e-4
ENOUGH = 0.9  # tuşa bu olasılıkla basılıyorsa daha fazla zorlanmaz, denemeye yer kalsın
OWN = 0.3  # odayı bu kadar geçebilen model kendi yolunu bulmuştur, başka yolun tuşları onu bozuyor
KEEP = 1.0  # son turda oynanan yerlerdeki davranışın değişmemesinin ağırlığı
AHEAD = 2  # sırada bekleyen bu kadar odanın yolu da önceden gösterilir


class Imitate(BaseCallback):
    def __init__(self, progress, rooms: list[str]):
        super().__init__()
        self.progress, self.rooms = progress, rooms
        self.shown: dict[str, tuple] = {}

    def _on_training_start(self) -> None:
        self.optimizer = torch.optim.Adam(self.model.policy.parameters(), lr=RATE)
        self.rng = np.random.default_rng(0)

    def gather(self, envs) -> None:
        """Yolları oynatıp her andaki gözlemi ve basılan tuşları toplar. Eğitim başlamadan önce çağrılır."""
        for room in self.rooms:
            found = envs.env_method("show", room, indices=0)[0]
            if found:
                self.shown[room] = tuple(torch.as_tensor(part) for part in found)
        print(f"{len(self.shown)} odanın yolu örnek gösterilecek", flush=True)

    def wanted(self) -> list[str]:
        p = self.progress
        return [room for i, room in enumerate(p.rooms[:p.legs + AHEAD])
                if i >= p.focus and room in self.shown and (i >= p.legs or not p._learned(room) and not self._passes(room))]

    def _passes(self, room: str) -> bool:
        tries = self.progress.recent[room]
        return len(tries) == tries.maxlen and self.progress._rate(room) >= OWN

    def _on_rollout_end(self) -> None:
        played = self.model.rollout_buffer.observations
        self.played = {name: part.reshape(-1, *part.shape[2:]) for name, part in played.items()}

    def _on_rollout_start(self) -> None:
        # PPO güncellemesi bitti, yeni tur başlamadı: burada değişen model PPO'nun ölçülerini bozmaz
        rooms = self.wanted()
        if not rooms or not hasattr(self, "played"):
            return
        policy, device = self.model.policy, self.model.device
        policy.set_training_mode(True)
        sizes = [int(n) for n in self.model.action_space.nvec]
        rows = self.rng.integers(len(self.played["vec"]), size=(BATCHES, BATCH))
        old = [{name: torch.as_tensor(part[some], device=device) for name, part in self.played.items()} for some in rows]
        with torch.no_grad():
            goals = [answers(policy, part)[0] for part in old]
        likely = []
        for part, goal in zip(old, goals):
            grids, vecs, keys = [], [], []
            for room in rooms:
                grid, vec, action = self.shown[room]
                some = torch.as_tensor(self.rng.integers(len(vec), size=BATCH // len(rooms) + 1))
                grids.append(grid[some])
                vecs.append(vec[some])
                keys.append(action[some])
            kept = (goal.exp() * (goal - answers(policy, part)[0])).sum(1).mean()
            logits = answers(policy, {"grid": torch.cat(grids).float().to(device), "vec": torch.cat(vecs).float().to(device)})[0]
            action = torch.cat(keys).to(device)
            chosen = torch.stack([key.gather(1, action[:, i:i + 1])[:, 0]
                                  for i, key in enumerate(logits.split(sizes, dim=1))], dim=1)
            loss = (np.log(ENOUGH) - chosen).clamp(min=0).sum(1).mean() + KEEP * kept
            self.optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), 0.5)
            self.optimizer.step()
            likely.append(chosen.detach().exp().mean().item())
        policy.set_training_mode(False)
        self.logger.record("ornek/oda", len(rooms))
        self.logger.record("ornek/benzerlik", float(np.mean(likely)))

    def _on_step(self) -> bool:
        return True
