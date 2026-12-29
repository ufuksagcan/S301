"""Eğitim günlüğüne odaların başarısını yazar ve sırası gelen odayı açar."""

from __future__ import annotations

import copy
import time
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
from stable_baselines3.common.callbacks import BaseCallback

from .env import playable

WINDOW = 100
HEALTHY = 0.85  # öğrenilmiş odaların hepsi bu başarıdayken model "sağlam" diye saklanır
BROKEN = 0.3  # öğrenilmiş bir oda bunun altına düşerse bozulmuş sayılır
BROKEN_STEPS = 400_000  # bu kadar adımda toparlanmazsa sağlam modele dönülür
STUCK_LIMIT = 3  # aynı anda en çok bu kadar öğrenilmemiş oda açık durur
FOCUS_LIMIT = 6  # `focus` ile korunacak eski oda azdır, bu kadarı birlikte çalışılır. Zor oda ötekileri bekletmez


class Progress(BaseCallback):
    """Yalnızca odanın başından başlayan denemeleri sayar.

    İleri noktalardan başlayanlar genel başarı oranını yüksek gösterir. `unlock` verilirse en
    yeni odanın son 100 denemedeki başarısı bu orana ulaşınca rotadaki sıradaki oda açılır.
    Model bir odada `patience` adım boyunca takılırsa sıradaki oda yine açılır, ama öğrenilmemiş
    çok oda birikmişse açılmaz: hepsi birden çalışılınca eski odalar unutuluyor. Başarısı düşük
    odalar daha sık çalışılır. Öğrenilmiş bir oda gerilemişse toparlanana kadar yeni oda açılmaz.

    Öğrenilmiş odaların hepsi iyiyken modelin bir kopyası saklanır. Bir oda bozulur ve
    toparlanmazsa eğitim kendiliğinden o kopyaya döner. `out` verilirse kopya diske de yazılır.

    `focus` verilirse rotanın ilk `focus` odası çalışılmaz ve unutulabilir: onları daha önce dondurulmuş bir
    model bilir, `merge` ikisini birleştirir. Oda çoğaldıkça zamanın çoğu bilinen odaların tekrarına gidiyordu.
    `known` verilirse açık odalar baştan öğrenilmiş sayılır: bitmiş bir model sağlamlaştırılıp hızlandırılırken
    odanın başından ve önceki odadan koşarak başlanır. Yarısından azı geçilen oda sonra yine öğrenilmemiş sayılır.
    `only` verilirse yalnızca adı geçen odalar çalışılır, yeni oda açılmaz.
    """

    def __init__(self, route: list[str], unlock: float | None = None, legs: int = 1, patience: int = 1_500_000,
                 out: Path | None = None, focus: int = 0,
                 only: list[str] | None = None, known: bool = False):
        super().__init__()
        self.out = out
        self.rooms = [route[i] for i in playable(route)]
        self.unlock, self.legs, self.patience = unlock, max(legs, focus + 1), patience
        self.focus = focus or bool(only)  # odaların bir kısmını dondurulmuş modeller biliyor
        self.only, self.known = only, known
        if only:
            if missing := set(only) - set(self.rooms):
                raise ValueError(f"Rotada olmayan oda: {', '.join(sorted(missing))}")
            self.legs = max(self.rooms.index(room) for room in only) + 1
        self.idle = {room for i, room in enumerate(self.rooms) if i < focus or only and room not in only}

    def _on_training_start(self) -> None:
        self.opened = self.num_timesteps
        self._share()

    def _on_rollout_start(self) -> None:
        now = time.perf_counter()
        self.logger.record("sure/ogrenme", now - self.clock)
        self.clock = now

    def _init_callback(self) -> None:
        # oda -> (bitti mi, çıkışa kalan en son uzaklık)
        self.recent = defaultdict(lambda: deque(maxlen=WINDOW))
        self.wins: dict[str, int] = defaultdict(int)
        self.best: dict[str, int] = {}
        self.inside = defaultdict(lambda: deque(maxlen=5 * WINDOW))  # içeriden başlayan denemeler: (uzaklık, bitti mi)
        self.pieces = defaultdict(lambda: deque(maxlen=WINDOW))  # içeriden başlayanlar yolun sıradaki parçasını geçti mi
        self.no_dash = defaultdict(lambda: deque(maxlen=WINDOW))  # ölürken atılma hakkı bitmiş miydi
        self.dashes = defaultdict(lambda: deque(maxlen=WINDOW))  # baştan başlayan denemeler: (atılma sayısı, ilk atılmanın karesi)
        self.flowed = defaultdict(lambda: deque(maxlen=WINDOW))  # önceki odadan koşarak girilen denemeler
        self.learned: set[str] = set(self.rooms[:self.legs] if self.known else self.idle)
        self.healthy: tuple[frozenset, dict, dict] | None = None  # odalar, ağ, eniyileyici
        self.broken: dict[str, int] = {}  # oda -> bozulduğu adım
        self.clock = time.perf_counter()

    def _on_step(self) -> bool:
        for info in self.locals["infos"]:
            if "episode" not in info:
                continue
            room, won = info["room"], info["is_success"]
            if info["begin"] is not None:
                self.inside[room].append((info["begin"], won))
                self.pieces[room].append(info["piece"])
            if not info["from_start"]:
                continue
            if info["flowed"]:
                self.flowed[room].append(won)
            self.recent[room].append((won, 0 if won else info["dist"]))
            self.dashes[room].append((info["dashes"], info["first_dash"]))
            if info["dead"]:
                self.no_dash[room].append(info["no_dash"])
            if won:
                self.wins[room] += 1
                self.best[room] = min(self.best.get(room, info["frames"]), info["frames"])
        return True

    def _on_rollout_end(self) -> None:
        now = time.perf_counter()
        self.logger.record("sure/oyun", now - self.clock)
        self.clock = now
        for room, tries in self.recent.items():
            if not tries:
                continue  # oda yeni açıldı ya da sağlam modele yeni dönüldü
            self.logger.record(f"oda {room}/basari", self._rate(room))
            self.logger.record(f"oda {room}/kalan_yol", sum(d for _, d in tries) / len(tries))
            self.logger.record(f"oda {room}/bitiren", self.wins[room])
            if self.flowed[room]:
                self.logger.record(f"oda {room}/kosarak_giris", sum(self.flowed[room]) / len(self.flowed[room]))
            if self.no_dash[room]:
                self.logger.record(f"oda {room}/atilmasiz_olum", sum(self.no_dash[room]) / len(self.no_dash[room]))
            if self.dashes[room]:
                self.logger.record(f"oda {room}/atilma_sayisi", sum(n for n, _ in self.dashes[room]) / len(self.dashes[room]))
                first = [at for _, at in self.dashes[room] if at is not None]
                if first:
                    self.logger.record(f"oda {room}/ilk_atilma_karesi", float(np.median(first)))
            if room not in self.learned and self.inside[room]:
                self.logger.record(f"oda {room}/cozulen_uzaklik", self._solved(room))
                self.logger.record(f"oda {room}/parca_gecen", sum(self.pieces[room]) / len(self.pieces[room]))
            if room in self.best:
                self.logger.record(f"oda {room}/en_iyi_saniye", self.best[room] / 60)
        if self.unlock is None:
            return
        self.logger.record("rota/acik_oda", self.legs)
        self._protect()
        newest = self.rooms[self.legs - 1]
        learned = self._learned(newest)
        waiting = sum(not self._learned(room) for room in self._worked())
        if self.focus:
            stuck = waiting < FOCUS_LIMIT
        else:
            stuck = self.num_timesteps - self.opened >= self.patience and waiting < STUCK_LIMIT
        # Eskiler gerilerken yeni oda açılırsa unutma hızlanıyor
        # `focus` ile zorluk sınırında gidip gelen bir oda ötekileri bekletmesin
        least = self.unlock - (0.15 if self.focus else 0)
        steady = all(self._rate(room) >= least for room in self._worked() if room in self.learned)
        if (learned or stuck) and steady and self.legs < len(self.rooms) and not self.only:
            self.legs += 1
            self.opened = self.num_timesteps
            why = "öğrenildi" if learned else "sürüyor"
            print(f"{newest} odası {why}, {self.rooms[self.legs - 1]} odası açıldı ({self.num_timesteps} adım)")
        self._share()

    def _solved(self, room: str) -> int:
        """Çıkışa en çok bu kadar karo kala başlayınca denemelerin en az yarısı bitiyor."""
        far = 0
        tries = np.array(self.inside[room])
        for at in range(0, int(tries[:, 0].max()) + 1, 5):
            near = tries[(tries[:, 0] >= at) & (tries[:, 0] < at + 5), 1]
            if len(near) >= 5 and near.mean() >= 0.5:
                far = at + 5
        return far

    def _protect(self) -> None:
        policy, now = self.model.policy, self.num_timesteps
        # Yeni öğrenilen oda bir süre bu sınırın altında kalır, eski odaların saklanmasını engellemesin
        rooms = frozenset(r for r in self._worked()
                          if self._learned(r) and len(self.recent[r]) == WINDOW and self._rate(r) >= HEALTHY)
        known = self.healthy[0] if self.healthy else frozenset()
        if rooms and rooms >= known:
            self.healthy = rooms, copy.deepcopy(policy.state_dict()), copy.deepcopy(policy.optimizer.state_dict())
            if self.out:
                self.model.save(self.out / "saglam")
        for room in known:
            if len(self.recent[room]) < WINDOW or self._rate(room) >= BROKEN:
                self.broken.pop(room, None)
            elif now - self.broken.setdefault(room, now) >= BROKEN_STEPS:
                policy.load_state_dict(self.healthy[1])
                policy.optimizer.load_state_dict(copy.deepcopy(self.healthy[2]))
                self.recent.clear()
                self.broken.clear()
                self.learned |= known
                print(f"{room} odası bozuldu ve toparlanmadı, sağlam modele dönüldü ({now} adım)", flush=True)
                return

    def _share(self) -> None:
        if self.unlock is not None:
            open_rooms = self.rooms[:self.legs]
            learned = [self._learned(room) for room in open_rooms]
            # Öğrenilmiş odalar çoğaldıkça denemelerin çoğunu almasın. Başarısı biraz düşen oda yine sık oynanır
            weights = np.array([(1.15 if done else 1.25) - self._rate(room) for room, done in zip(open_rooms, learned)])
            idle = np.array([room in self.idle for room in open_rooms])
            weights[idle] = 0
            learned = [done or skip for done, skip in zip(learned, idle.tolist())]  # onlardan koşarak girilir
            new = ~np.array(learned)
            fine = np.array([self._rate(room) >= HEALTHY for room in open_rooms]) & ~new & (weights > 0)
            if fine.any() and new.any():
                # Oda sayısı arttıkça iyi durumdaki odalar denemelerin en çok üçte ikisini alsın. Yarısı az geldi,
                # odalar unutuldu. `focus` ile korunan oda azdır, onlara yarısı yeter. Gerileyenin payı kısılmaz
                most = 0.5 if self.only else 1 if self.focus else 2
                weights[fine] *= min(1, most * weights[new].sum() / weights[fine].sum())
            self.training_env.env_method("set_legs", weights.tolist(), learned)

    def _worked(self) -> list[str]:
        return [room for room in self.rooms[:self.legs] if room not in self.idle]

    def _learned(self, room: str) -> bool:
        """Oda bir kez öğrenilince, başarısı belirgin düşmedikçe öğrenilmiş sayılır."""
        rate = self._rate(room)
        if len(self.recent[room]) == WINDOW and rate >= self.unlock:
            self.learned.add(room)
        elif len(self.recent[room]) == WINDOW and rate < self.unlock - 0.2:
            self.learned.discard(room)
        return room in self.learned

    def _rate(self, room: str) -> float:
        tries = self.recent[room]
        return sum(won for won, _ in tries) / len(tries) if tries else 0.0
