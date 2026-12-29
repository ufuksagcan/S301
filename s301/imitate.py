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

BATCHES = 40  # her turdan sonra en çok bu kadar küçük güncelleme. 4 iken deneme oyununda neredeyse hiç işe yaramadı
BATCH = 256
RATE = 3e-4
ENOUGH = 0.9  # tuşa bu olasılıkla basılıyorsa daha fazla zorlanmaz, denemeye yer kalsın
DONE = 0.5  # örnekle çalışılan oda bir kez bu başarıya ulaşınca gerisi ödüle bırakılır
OWN = 0.05  # eğitim sürerken zaten açık olan odayı bu kadar geçebilen model kendi yolunu bulmuştur, örnek onu bozuyor
CLOSE = 0.9  # tuşlar bu kadar benziyorsa o tur bırakılır. 0,93 iken hiç bırakmıyor, eğitimi üçte bir yavaşlatıyordu
DRIFT = 0.02  # öteki odalardaki davranış bu kadar değiştiyse o tur örnek göstermeye devam edilmez
WORTH = 0.05  # puan tahmini aynı katmanları kullanır, onun da değişmemesinin ağırlığı
KEEP = 20.0  # son turda oynanan öteki odalardaki davranışın değişmemesinin ağırlığı
AHEAD = 2  # sırada bekleyen bu kadar odanın yolu da önceden gösterilir


class Imitate(BaseCallback):
    def __init__(self, progress, rooms: list[str]):
        super().__init__()
        self.progress, self.rooms = progress, rooms
        self.shown: dict[str, tuple] = {}
        self.where: list[list[str]] = []  # turun her adımında oyunların bulunduğu odalar
        self.own: set[str] = set()  # modelin kendi geçmeye başladığı odalar

    def _on_training_start(self) -> None:
        self.optimizer = torch.optim.Adam(self.model.policy.parameters(), lr=RATE)
        self.rng = np.random.default_rng(0)
        policy = self.model.policy
        self.before = type(policy)(**policy._get_constructor_parameters()).to(self.model.device)  # turun başındaki model, davranışı ona göre korunur
        self.early = set(self.progress.rooms[:self.progress.legs])

    def gather(self, envs) -> None:
        """Yolları oynatıp her andaki gözlemi ve basılan tuşları toplar. Eğitim başlamadan önce çağrılır."""
        for room in self.rooms:
            found = envs.env_method("show", room, indices=0)[0]
            if found:
                self.shown[room] = tuple(torch.as_tensor(part) for part in found)
        print(f"{len(self.shown)} odanın yolu örnek gösterilecek", flush=True)

    def wanted(self) -> list[str]:
        p = self.progress
        full = {room for room in p.rooms[:p.legs] if len(p.recent[room]) == p.recent[room].maxlen}
        self.own |= {room for room in full if room in p.learned or p._rate(room) >= (OWN if room in self.early else DONE)}
        # Baştan açık olan odaların durumu bilinene kadar beklenir: kayıttan sürerken sayaçlar boştur
        self.early -= full  # durumu belli oldu: ya kendi yolu var ya da bundan sonra örnekle çalışılır
        ahead = 0 if p.only else AHEAD
        return [room for room in p.rooms[:p.legs + ahead]
                if room not in p.idle and room in self.shown and room not in self.own and room not in self.early]

    def _on_rollout_end(self) -> None:
        played = self.model.rollout_buffer.observations
        self.rooms_played = np.array(self.where).reshape(-1)
        self.where = []
        self.played = {name: part.reshape(-1, *part.shape[2:]) for name, part in played.items()}

    def _on_rollout_start(self) -> None:
        # PPO güncellemesi bitti, yeni tur başlamadı: burada değişen model PPO'nun ölçülerini bozmaz
        rooms = self.wanted()
        if not rooms or not hasattr(self, "played"):
            return
        # Örnek gösterilen odanın kendi eski davranışı korunmaz, yoksa iki istek birbirini götürür
        others = np.flatnonzero(~np.isin(self.rooms_played, rooms))
        if len(others) == 0:
            others = np.arange(len(self.rooms_played))
        policy, device = self.model.policy, self.model.device
        policy.set_training_mode(True)
        sizes = [int(n) for n in self.model.action_space.nvec]
        self.before.load_state_dict(policy.state_dict())
        likely = []
        each = BATCH // len(rooms) + 1
        for some in self.rng.choice(others, size=(BATCHES, BATCH)):
            part = {name: torch.as_tensor(value[some], device=device) for name, value in self.played.items()}
            with torch.no_grad():
                goal, worth = answers(self.before, part)
            grids, vecs, keys = [], [], []
            for room in rooms:
                grid, vec, action = self.shown[room]
                some = torch.as_tensor(self.rng.integers(len(vec), size=each))
                grids.append(grid[some])
                vecs.append(vec[some])
                keys.append(action[some])
            now, value = answers(policy, part)
            kept = (goal.exp() * (goal - now)).sum(1).mean()
            if kept.item() > DRIFT:
                break
            logits = answers(policy, {"grid": torch.cat(grids).float().to(device), "vec": torch.cat(vecs).float().to(device)})[0]
            action = torch.cat(keys).to(device)
            chosen = torch.stack([key.gather(1, action[:, i:i + 1])[:, 0]
                                  for i, key in enumerate(logits.split(sizes, dim=1))], dim=1)
            loss = (np.log(ENOUGH) - chosen).clamp(min=0).sum(1).mean() + KEEP * kept + WORTH * torch.nn.functional.mse_loss(value, worth)
            self.optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), 0.5)
            self.optimizer.step()
            likely.append(chosen.detach().exp().view(len(rooms), each, -1).mean((1, 2)).tolist())
            if min(likely[-1]) > CLOSE:  # ortalamaya bakılırsa kolay odalar zor odanın örneğini erken bitirir
                break
        policy.set_training_mode(False)
        self.logger.record("ornek/oda", len(rooms))
        self.logger.record("ornek/benzerlik", float(np.mean(likely)))
        for room, last in zip(rooms, likely[-1] if likely else ()):
            self.logger.record(f"oda {room}/benzerlik", last)
        self.logger.record("ornek/adim", len(likely))

    def _on_step(self) -> bool:
        self.where.append([info["room"] for info in self.locals["infos"]])
        return True
