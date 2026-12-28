"""Celeste odalarını Gymnasium ortamı olarak sunar."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import partial
from itertools import groupby

import gymnasium as gym
import numpy as np

from . import client as c
from .navigation import STAGE, TILE, distance_field, guided_map, paint, solid_grid, walkable_platforms

GRID = 21  # modelin gördüğü kare alanın kenarı, karo cinsinden
CHANNELS = c.KINDS  # her nesne türü bir kanaldır, bkz. client.py
STATES = (3, 4, 5, 7, 9, 10, 19)  # yüzme, balonda, kırmızı balonda, fırlatılmış, rüya bloğunda, zirve fırlatması, uçuş
VEC = 33 + len(STATES)
LEAP_TILES = 2  # atılmayla varılan yer, denemede daha önce varılan sağlam yerlerden en az bu kadar yakın olmalı
BAND = 3  # içeriden başlangıçlar çıkışa uzaklıklarına göre bu kadar karoluk bantlara ayrılır
AREA_STAY = 30  # bölüm değişince oyun bölümü baştan yükler, bu kadar deneme aynı bölümde kalınır
GUIDE_FRAMES = 8  # yolu gösterilen odada karo başına en az bu kadar kare tanınır, uzun odalar süreye takılmasın
PATH_SHARE = 0.7  # yolu gösterilen odada, içeriden başlayan denemelerin bu kadarı o yoldan başlar
SPAWN_NEAR = 10  # yolun başına bu kadar karodan uzak doğuş yeri başka bir kapınındır
GROUND_LOOK = 12  # o zaman yolun ilk bu kadar noktasında zemin aranır
PATH_TRIES = 3  # yol üst üste bu kadar kez tutmazsa bırakılır
PATH_PART = 10  # yol bu kadar hareketlik parçalara bölünür, başarı her parça için ayrı tutulur
PIECE = 20  # yolu gösterilen odada bu kadar karo ilerleyen deneme, çıkışa varmasa da yolun o parçasını geçmiştir
LOST = 40  # o odada ölünce yalnızca son bu kadar karonun ödülü geri alınır
PIECE_FRAMES = 60  # ilerledikten sonra bu kadar kare daha yaşamalı, yoksa çukura düşmek de ilerleme olurdu
STRIDE = 6  # bir harekette bundan çok karo yaklaşmak yürümek değil, yolun ilerisine düşmektir
HOLD_STEPS = 11  # en uzun bekletme, hareket sayısı. 0,73 sn: blok 0,1 sn bekleyip 0,5 sn hızlanıyor


@dataclass
class Reward:
    finish: float = 10.0
    frame: float = -0.005
    frame_learned: float = -0.01  # öğrenilen odada hız daha önemli
    frame_new: float = -0.0025  # öğrenilmeyen odada yol aramaya zaman kalsın
    tile: float = 0.1  # çıkışa bir karo yaklaşmak, ölünce geri alınır. Uzun yolda yalnızca son kısmı, bkz. _lost
    goal: float = 1.0  # anahtar almak, düğmeye basmak, kilit açmak, ölünce geri alınır
    novelty: float = 0.0  # az gidilmiş bir yere basmak ya da tutunmak, gidildikçe azalır
    death: float = -1.0  # daha büyüğü modeli çekingen yapıyor
    dash: float = 0.0  # öğrenilmemiş odada yerden atılmanın bedeli, yoksa hak engele gelmeden harcanıyor
    leap: float = 0.0  # öğrenilmemiş odada atılıp bir engeli aşmanın ödülü, denemede bir kez
    same_death: float = 0.0  # son ölümlerin hepsi aynı yerdeyse eklenen ceza, azsa orantılı küçülür


@dataclass
class EnvConfig:
    # Başka bölümün odası "2:start" diye yazılır, rota "...,end,bitis,2:start,2:0,..." diye sürer
    # Aynı odadan ikinci geçiş "0#2" diye yazılır. "d3,d3#2": hedef oda değil, rüya bloklarını açan aynadır
    route: list[str] = field(default_factory=lambda: ["1", "2"])
    area: int = 1  # 1 = Forsaken City
    mode: int = 0  # 0 = A yüzü
    port: int = c.BASE_PORT
    frames_per_action: int = 4
    max_frames: int = 900  # oda başına
    start_jitter: int = 12  # başlangıcı en çok kaç piksel kaydıralım
    guides: dict[str, list] = field(default_factory=dict)  # oda -> karakterin sırayla geçeceği noktalar, bkz. guided_field
    ordered: set[str] = field(default_factory=set)  # yolu sırayla izlenecek odalar, bkz. guided_map
    deeds: dict[str, list[str]] = field(default_factory=dict)  # oda -> oraya gelene kadar yapılmış işler, bkz. Runner.Remember
    # Çıkmadan önce kapı işlerinin bitmesi şart olan odalar -> bu geçişte yapılmayacak işlerin yeri
    tasks: dict[str, list] = field(default_factory=dict)
    entries: dict[str, tuple] = field(default_factory=dict)  # oda -> elle verilen başlangıç, doğuş yeri uygun değilse
    paths: dict[str, dict] = field(default_factory=dict)  # oda -> gösterilen yol, bkz. search.save
    explore: float = 0.0  # öğrenilmemiş odada denemelerin bu kadarı odanın içindeki bir yerden başlar
    hold: float = 0.0  # o denemelerin bu kadarı odanın başından başlar, model bindiği blokta bekletilir
    flow: float = 0.0  # odanın başından başlayan denemelerin bu kadarına önceki odadan koşarak girilir
    chain: bool = False  # True: rotayı tek seferde oyna, False: her deneme tek oda
    reward: Reward = field(default_factory=Reward)


class CelesteEnv(gym.Env):
    """Bir deneme ölümle, hedef odaya geçişle ya da süre dolunca biter."""

    metadata = {"render_modes": []}

    def __init__(self, config: EnvConfig | None = None, game: c.GameClient | None = None):
        self.cfg = config or EnvConfig()
        if len(self.cfg.route) < 2:
            raise ValueError("Rota en az iki oda içermeli: başlangıç ve hedef")
        self.game = game or c.GameClient(self.cfg.port)
        # yatay (yok, sol, sağ), dikey (yok, yukarı, aşağı), zıpla, atıl, tutun
        self.action_space = gym.spaces.MultiDiscrete([3, 3, 2, 2, 2])
        self.observation_space = gym.spaces.Dict(
            grid=gym.spaces.Box(-1, 1, (CHANNELS, GRID, GRID), np.float32),
            vec=gym.spaces.Box(-5, 5, (VEC,), np.float32),
        )
        self._fields: dict[tuple, tuple[np.ndarray, np.ndarray | None, float]] = {}  # bkz. guided_map
        self._stage = 0  # `ordered` odada yolun kaçıncı aralığında olunduğu
        self._trails: dict[str, list[int]] = {}  # oda -> gösterilen yolun her hareketinden sonraki aralık
        self._asked: tuple | None = None  # kalan düğmelerin en son sorulduğu oda ve sayı
        self._goals_left: tuple = ()
        self._platforms: dict[tuple, np.ndarray] = {}
        self._starts: dict[str, list[tuple[float, float]]] = {}
        self._places: dict[str, dict[int, list[list]]] = {}  # oda -> odanın içindeki başlangıçlar
        self._results: dict[str, dict[int, tuple[float, float]]] = {}  # oda -> uzaklık bandı -> (bitirme, deneme)
        self._begun: int | None = None  # içeriden başlanan uzaklık bandı
        self.legs = playable(self.cfg.route)
        self._leg_odds: np.ndarray | None = None  # self.legs sırasıyla. None: bütün odalar eşit
        self._ahead: int | None = None  # önceki odadan girilecek asıl oda, bkz. _run_in
        self.won = False
        self._area, self._stay = None, 0  # çalışılan bölüm ve orada kalan deneme sayısı
        self._learned: list[bool] = []  # öğrenilen odalarda keşif ödülü verilmez
        self._visits: dict[str, dict[tuple, int]] = {}
        self._carriers: set[str] = set()  # hareketli bir bloğa binilmiş odalar
        self._deaths: dict[str, deque] = {}  # oda -> son ölümlerin karoları

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is None and self._ahead is not None and self.won and self.leg < self._ahead:
            return self._go_on(), {"room": self.cfg.route[self.leg]}
        self.leg = 0 if self.cfg.chain else self._pick_leg()
        self._ahead, self.won, self.flowed = None, False, False
        # Ödül düzeni deneme ortasında değişmesin diye baştan seçilir. None: odalar açılıp kapanmıyor
        self.learned = None if self._leg_odds is None else self._learned[self.legs.index(self.leg)]
        name = self.cfg.route[self.leg]
        pos, speed, keys = None, (0.0, 0.0), []
        inside = self._places.get(name) if not self.learned else None
        self.from_start = not (inside and self.np_random.random() < self.cfg.explore)
        self._begun = None
        if self.from_start and self.learned is not None and self.np_random.random() < self.cfg.flow:
            self._run_in()
            name = self.cfg.route[self.leg]
        # Blokta bekletilen denemeler modelin kendi başarısı değildir, from_start sayılmazlar
        self.holding = not self.from_start and name in self._carriers and self.cfg.hold > 0
        if not self.from_start and not (self.holding and self.np_random.random() < self.cfg.hold):
            pos, speed, keys = self._pick_inside(name)
        elif name in self._starts:
            starts = self._starts[name]
            pos = starts[self.np_random.integers(len(starts))]
        room, self.state = self._open(pos, speed)
        if self.from_start and name not in self._starts:
            entry = self._entry(room)
            if entry and abs(entry[0] - self.state.x) + abs(entry[1] - self.state.y) > TILE:
                room, self.state = self._open(entry)
        for _ in range(PATH_TRIES if keys else 0):
            # Başka odadan gelince ilk açılışa önceki odadan bir şeyler sızıyor, yol tutmuyor. Oda ikinci
            # kez açılınca durum hep aynı
            room, self.state = self._open(pos, speed)
            if name in self.cfg.ordered:
                self._enter(room)  # yolun neresinde olunduğu baştan izlenir
            if self._replay(keys):
                break
        else:
            if keys:
                # Tutmayan yol eğitimi durdurmasın, bir daha kullanılmaz
                print(f"{name} odasının gösterilen yolu tutmadı, kullanılmayacak", flush=True)
                del self.cfg.paths[name]
                keys, self._begun = [], None
                room, self.state = self._open(pos)
        self._enter(room)
        if name not in self._starts and self.from_start:
            self._starts[name] = self._find_starts(room)
            self._places[name] = self._inside() if self.cfg.explore else {}
        self.last = action_of(keys[-1] if keys else 0)
        self._begin()
        return self._obs(), {"room": self.cfg.route[self.leg]}

    def _begin(self) -> None:
        """Denemenin sayaçlarını sıfırlar."""
        self._seen: set[tuple] = set()
        self._novelty()  # başlangıç karosu ödül getirmez
        self.rode = False
        self.goals, self.earned = self.state.goals, 0.0
        self.frames = self.room_frames = 0
        self.dashes, self.first_dash = 0, None
        self.skipped, self.piece_at = 0.0, None

    def _lost(self, dist: float) -> float:
        """Ölünce ödülü geri alınan ilerleme, karo cinsinden.

        Yol gösterilmeyen odada hepsidir. Yolu gösterilen uzun odada ise yalnızca son kısmıdır: yoksa 500 karoluk
        yolun 200 karosunu geçip ölen deneme, hiç ilerlememiş gibi görünür. Yürümeden atlanan yer hep geri alınır.
        """
        gone = max(self.begin - dist, 0)
        return min(gone, LOST + self.skipped) if self.cfg.route[self.leg] in self.cfg.guides else gone

    def _track(self, closer: float) -> None:
        """Denemenin yolun bir parçasını geçip geçmediğine bakar."""
        self.skipped += max(closer - STRIDE, 0)
        if self.piece_at is None and self.begin - self.dist - self.skipped >= PIECE:
            self.piece_at = self.frames

    def show(self, name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        """Bulunan yolu oynar, her andaki gözlemi ve basılan tuşları döner. Yol çıkışa varmazsa None."""
        path = self.cfg.paths.get(name)
        if not path or name not in self.cfg.route:
            return None
        self.leg, self.learned = self.cfg.route.index(name), None
        self._ahead, self._begun = None, None
        self.from_start, self.holding, self.won, self.flowed = True, False, False, False
        for _ in range(2):  # başka odadan sonraki ilk açılış tam temiz olmuyor
            room, self.state = self._open(tuple(path["basla"]))
        self._enter(room)
        self.last = action_of(0)
        self._begin()
        grids, vecs, actions = [], [], []
        for bits in path["tuslar"]:
            obs, action = self._obs(), action_of(bits)
            grids.append(obs["grid"].astype(np.float16))
            vecs.append(obs["vec"])
            actions.append(action)
            _, _, done, _, info = self.step(action)
            if done:
                return (np.stack(grids), np.stack(vecs), np.stack(actions)) if info["is_success"] else None
        return None

    def _run_in(self) -> None:
        """Seçilen odaya bir ya da iki oda geriden, koşarak girilmesini sağlar.

        Gerçek oyunda oyuncu odaya durarak değil hızla, havada ya da atılma hakkı bitmiş girer. Yalnızca doğuş
        noktasından çalışan model her odayı tek tek geçiyor ama bölümü tek seferde bitiremiyor.
        """
        back = 2 if self.np_random.random() < 0.3 else 1
        first = self.leg
        while back and first - 1 in self.legs and self._learned[self.legs.index(first - 1)]:
            first, back = first - 1, back - 1
        if first < self.leg:
            self._ahead, self.leg = self.leg, first
            self.learned = True

    def _go_on(self) -> dict:
        """Yeni denemeyi oyunu sıfırlamadan, biten odanın bıraktığı yerden başlatır."""
        self.leg, self._stage = self.leg + 1, 0
        self.learned = self._learned[self.legs.index(self.leg)]
        self.from_start, self.holding, self._begun = True, False, None
        self.won, self.flowed = False, True
        self._enter(self.game.room())
        self._begin()
        return self._obs()

    def _open(self, pos=None, speed=(0.0, 0.0)) -> tuple[c.Room, c.State]:
        """Sıradaki odayı, oyuncu rotanın önceki odalarından geçmiş gibi açar."""
        route = self.cfg.route[:self.leg + 1]
        area = area_of(route[-1], self.cfg.area)
        passed = [room_of(e) for e in route if e != c.FINISH and area_of(e, self.cfg.area) == area]
        dream = any(a == b for a, b in zip(passed, passed[1:]))
        self._asked, self._stage = None, 0
        deeds = ["+" + deed for deed in self.cfg.deeds.get(route[-1], [])]
        return self.game.reset(area, self.cfg.mode, passed[-1], pos, speed, dream, passed[:-1] + deeds)

    def _reached(self, s: c.State) -> bool:
        """Oyuncu sıradaki hedefe vardı mı? Hedef aynı odaysa aranan, aynayı kırıp rüya atılmasını kazanmaktır."""
        entry, target = self.cfg.route[self.leg:self.leg + 2]
        if target == c.FINISH:
            return s.completed
        if room_of(entry) == room_of(target):
            return s.dream
        # Anahtarı almadan, konuşmadan çıkan sıradaki kapıda kalır. Oda çoktan değişti, son bilinen işlere bakılır
        return s.room == room_of(target) and not (entry in self.cfg.tasks and self._goals_left)

    def set_legs(self, weights: list[float], learned: list[bool]) -> None:
        """Rotanın oynanabilen ilk odalarının ne sıklıkla çalışılacağı. Listede olmayan odalar kapalıdır."""
        self._leg_odds = np.array(weights) / sum(weights)
        self._learned = learned

    def _frame_cost(self) -> float:
        rw = self.cfg.reward
        if self.learned is None:
            return rw.frame
        return rw.frame_learned if self.learned else rw.frame_new

    def _same_death(self) -> float:
        """Öğrenilmemiş odada hep aynı yerde ölmenin ek cezası. Üst sınırı `same_death` kadardır."""
        scale = self.cfg.reward.same_death
        if not scale or self.learned:
            return 0.0
        deaths = self._deaths.setdefault(self.cfg.route[self.leg], deque(maxlen=20))
        r, col = self._cell()
        near = sum(abs(r - a) <= 1 and abs(col - b) <= 1 for a, b in deaths)
        deaths.append((r, col))
        return scale * near / deaths.maxlen

    def _goal(self) -> float:
        """Bu denemede ilk kez tamamlanan kapı açma işlerinin ödülü."""
        gain = self.cfg.reward.goal * max(self.goals - self.state.goals, 0)
        self.goals = min(self.goals, self.state.goals)
        self.earned += gain
        return gain

    def _hold(self) -> int:
        """Yeni binilen blokta rastgele bir süre kıpırdamadan bekler, geçen kareyi döner.

        Model saniyede 15 kez tuş seçer. Bloğun onu fırlatacağı anı rastgele tuşlarla beklemesi çok
        zordur. Burada bekleyince zıplamanın işe yaradığını görür, beklemeyi sonra kendisi öğrenir.
        """
        passed = 0
        for _ in range(self.np_random.integers(HOLD_STEPS + 1)):
            s = self.state
            if s.dead or not s.riding or s.room != self.room.name:
                break
            self.last = np.array([0, 0, 0, 0, s.st == 1], dtype=np.int64)
            self.state = self.game.step(buttons(self.last), self.cfg.frames_per_action)
            passed += self.state.frames
        return passed

    def _platform(self) -> int:
        """Oyuncunun bastığı, yürüyerek gezilebilen zemin parçasının numarası. Yerde değilse 0."""
        r, k = self._cell()
        h, w = self.platforms.shape
        near = self.platforms[max(r - 1, 0):min(r + 2, h), min(max(k, 0), w - 1)] if self.state.ground else []
        return int(max(near, default=0))

    def _leap(self) -> float:
        """Atılarak bir engeli aşıp daha yakın, sağlam bir yere varmanın ödülü.

        Düz yerde atılmak puan getirmez: varılan yer kalkılan zeminden yürüyerek gidilemeyen bir yer
        olmalı. Tekrarladıkça azalmaz, çünkü engeli her denemede aşmak gerekir.
        """
        s, gain = self.state, 0.0
        if self.refilled and self.leaping:
            # Yere hiç basılmayan bölümlerde sağlam yer, atılma hakkını yenileyen kristaldir
            if not self.leapt and not self.learned and self.dist <= self.firm - LEAP_TILES:
                self.leapt, gain = True, self.cfg.reward.leap
            self.leaping, self.firm = False, min(self.firm, self.dist)
            return gain
        if not s.ground and s.st != 1:
            return gain
        here, column = self._platform(), self._cell()[1]
        if self.leaping and not self.leapt and not self.learned and self.dist <= self.firm - LEAP_TILES:
            inside = self.takeoff and 0 <= column < self.platforms.shape[1]
            walkable = inside and self.takeoff in self.platforms[:, column]
            if (here != self.takeoff) if s.ground else not walkable:
                self.leapt, gain = True, self.cfg.reward.leap
        self.leaping = False
        self.firm = min(self.firm, self.dist)
        self.takeoff = here or self.takeoff
        return gain

    def _novelty(self) -> float:
        """Bu denemede ilk kez ulaşılan yerin ödülü. Yer önceki denemelerde ne kadar az görüldüyse o kadar büyük.

        Havada geçilen yerler sayılmaz, yoksa uçuruma atlamak da keşif olurdu. Hareketli bloğun,
        balonun, rüya bloğunun taşıdığı ve fırlattığı yerler ise ayrıca sayılır, model bir mekaniği
        kullanmayı böyle keşfeder.
        """
        scale = self.cfg.reward.novelty
        if not scale or self.learned:
            return 0.0
        s = self.state
        standing = s.ground or s.st == 1  # 1: duvara tutunma
        carried = abs(s.lx) + abs(s.ly) > 60
        special = s.st if s.st in STATES else 0
        if not standing and not carried and not special and not self.refilled:
            return 0.0
        cell = (*self._cell(), standing, carried, special, s.holding, *(["dolum"] if self.refilled else []))
        if (self.room.name, *cell) in self._seen:
            return 0.0
        self._seen.add((self.room.name, *cell))
        visits = self._visits.setdefault(self.cfg.route[self.leg], {})
        visits[cell] = visits.get(cell, 0) + 1
        return scale / np.sqrt(visits[cell])

    def _pick_leg(self) -> int:
        if self._leg_odds is None:
            return int(self.np_random.choice(self.legs))
        odds = self._leg_odds
        areas = np.array([area_of(self.cfg.route[leg], self.cfg.area) for leg in self.legs[:len(odds)]])
        if self._stay <= 0 or not odds[areas == self._area].sum():
            # Bölümler, odalarının toplam payı kadar gelir
            self._area, self._stay = areas[self.np_random.choice(len(odds), p=odds)], AREA_STAY
        self._stay -= 1
        odds = np.where(areas == self._area, odds, 0)
        return self.legs[self.np_random.choice(len(odds), p=odds / odds.sum())]

    def step(self, action):
        cfg, rw = self.cfg, self.cfg.reward
        self.last = np.asarray(action)
        before, dashes, grounded = self.dist, self.state.dashes, self.state.ground
        crystals = [e for e in self.state.entities if e[0] == c.CRYSTAL]
        self.state = s = self.game.step(buttons(action), cfg.frames_per_action)
        used = max(dashes - s.dashes, 0)
        # Havada kristalle doldu mu? Kısa bir an yere değip zıplamak da hakkı doldurur, o sayılmaz
        self.refilled = s.dashes > dashes and not s.ground and any(
            abs(e[1] + e[3] / 2 - s.x) < 40 and abs(e[2] + e[4] / 2 - s.y + 6) < 40 for e in crystals)
        if used and self.first_dash is None:
            self.first_dash = self.frames
        self.dashes += used
        spent = used if grounded and not self.learned else 0
        self.leaping |= bool(used)
        passed = s.frames
        if s.riding:
            self._carriers.add(self.cfg.route[self.leg])
            if self.holding and not self.rode:
                passed += self._hold()
                s = self.state
        self.rode = s.riding
        self.frames += passed
        self.room_frames += passed
        reward = self._frame_cost() * passed + rw.dash * spent
        done, success = False, False

        timeout = self.room_frames >= self.limit
        reached = self._reached(s)
        if s.dead or not reached and (timeout or s.completed or s.room != self.room.name):
            # Yaklaşma ödülü geri alınmazsa çukura koşup ölmek kârlı oluyor. Rotadan çıkmak ve süreyi
            # doldurmak da ölmek gibidir, yoksa model odadan kaçmayı ya da bir yerde asılı kalmayı seçiyor
            reward += rw.death - rw.tile * self._lost(before) - self.earned + self._same_death()
            done = True
        elif reached:
            reward += rw.finish + rw.tile * before
            if cfg.chain and self.leg + 2 < len(cfg.route) and cfg.route[self.leg + 1] != c.FINISH:
                self.leg, self._stage = self.leg + 1, 0
                self.room_frames = 0
                self.goals, self.earned = s.goals, 0.0
                self._enter(self.game.room())
            else:
                done = success = True
        else:
            self.dist = self._distance()
            self._track(before - self.dist)
            reward += rw.tile * (before - self.dist) + self._novelty() + self._goal() + self._leap()

        self.won = success
        piece = success
        if self.cfg.route[self.leg] in self.cfg.guides and self.piece_at is not None:
            # Uzun odada çıkışa varmak aranırsa yalnızca yolun sonu çalışılır, başına sıra saatler sonra gelir
            piece |= self.frames - self.piece_at >= PIECE_FRAMES
        if self._begun is not None and done:
            self._remember(piece)
        info = {
            "is_success": success, "frames": self.frames, "room": self.cfg.route[self.leg],
            "dead": s.dead, "from_start": self.from_start, "dist": self.dist,
            "no_dash": s.dead and s.dashes == 0, "begin": None if self._begun is None else self.begin, "piece": piece,
            "flowed": self.flowed, "dashes": self.dashes, "first_dash": self.first_dash,
        }
        return self._obs(), float(reward), done, False, info

    def close(self):
        self.game.close()

    def _enter(self, room: c.Room) -> None:
        self.room = room
        self.solid = solid_grid(room)
        self.floor = self.solid.copy()
        paint(self.floor, room.entities, c.JUMPTHRU, room.x, room.y)
        key = tuple(self.cfg.route[self.leg:self.leg + 2])
        guide = self.cfg.guides.get(key[0])
        self._aim()
        if key not in self._platforms:
            self._platforms[key] = walkable_platforms(room)
        self.platforms = self._platforms[key]
        self.dist = float(np.max(self.field[np.isfinite(self.field)]))
        self.dist = self.begin = self._distance()
        self.limit = max(self.cfg.max_frames, int(GUIDE_FRAMES * self.dist)) if guide else self.cfg.max_frames
        self.leaping = self.leapt = self.refilled = False
        self.takeoff, self.firm = self._platform(), self.dist

    def _cell(self) -> tuple[int, int]:
        # Oyunun konumu ayak hizasıdır, gövdenin ortasını kullanırız
        return int((self.state.y - 6 - self.room.y) // TILE), int((self.state.x - self.room.x) // TILE)

    def _aim(self) -> None:
        """Uzaklık haritasını seçer. Gösterilen yolda düğme ya da anahtar kaldıysa harita önce oraya götürür."""
        key = tuple(self.cfg.route[self.leg:self.leg + 2])
        guide, now = self.cfg.guides.get(key[0]), (self.state.room, self.state.goals)
        if guide and now != self._asked:
            # Durum yalnızca yakındaki nesneleri gösterir, kalan işlerin hepsi odada yazar
            tasks = key[0] in self.cfg.tasks
            rest = self.game.room().entities if self.state.goals or tasks else []
            self._around = rest if tasks else []
            self._goals_left = tuple(g for g in goal_spots(rest) if self._needed(key[0], g))
            self._asked = now
        left = self._goals_left if guide else ()
        stage = self._stage if key[0] in self.cfg.ordered else None
        if (*key, left, stage) not in self._fields:
            target = room_of(key[1])
            done = tuple(g for g in goal_spots(self.room.entities) if self._needed(key[0], g)
                         and all(abs(g[0] - x) + abs(g[1] - y) > 3 * TILE for x, y in left))  # konuşulacak kişi gezinir
            self._fields[*key, left, stage] = (
                guided_map(self.room, target, guide, left, done, self._around, stage) if guide
                else (distance_field(self.room, target), None, 0.0))
        self.field, self._away, self._whole = self._fields[*key, left, stage]

    def _needed(self, name: str, spot: tuple[float, float]) -> bool:
        """Bu iş bu geçişte mi yapılacak? Aynı odaya birkaç kez girilince anahtar başka geçişte alınıyor olabilir."""
        return all(abs(spot[0] - x) + abs(spot[1] - y) > 3 * TILE for x, y in self.cfg.tasks.get(name, []))

    def _distance(self) -> float:
        """Çıkışa uzaklık. Oyuncu duvara değen bir karodaysa en yakın açık karoya bakar."""
        self._aim()
        r, col = self._cell()
        h, w = self.field.shape
        r, col = min(max(r, 0), h - 1), min(max(col, 0), w - 1)
        if not np.isfinite(self.field[r, col]):
            r, col = min(((a, b) for a in range(max(r - 1, 0), min(r + 2, h)) for b in range(max(col - 1, 0), min(col + 2, w))),
                         key=lambda cell: self.field[cell])
        d = self.field[r, col]
        if not np.isfinite(d):
            return self.dist
        if self.cfg.route[self.leg] in self.cfg.ordered:
            stage = int((self._whole - d + self._away[r, col]) // STAGE)
            if stage != self._stage:  # aralıklar üst üste biner, uzaklık burada değişmez
                self._stage = stage
                self._aim()
        return float(d)

    def _inside(self) -> dict[int, list[list]]:
        """Odada çıkışa yolu olan boş yerler, çıkışa uzaklık bandına göre: [zeminler, havadaki yerler].

        Yalnızca zeminden başlatmak yetmiyor: iki zeminin arası uzun bir atlayışsa model aradaki
        kısmı hiç göremiyor. Havadaki başlangıçlar bu boşluğu küçük adımlara böler.
        """
        danger = np.zeros_like(self.solid)
        paint(danger, self.room.entities, c.HAZARD, self.room.x, self.room.y)
        blocks = np.zeros_like(self.solid)
        paint(blocks, self.room.entities, c.SOLID, self.room.x, self.room.y)
        free = ~self.solid & ~danger & ~blocks & np.isfinite(self.field)
        # Hareketli blokların üstü de zemin sayılır: oda yeni açıldığında yerlerindedirler
        floor = self.floor | blocks
        bands: dict[int, list[list]] = {}
        for r, k in zip(*np.nonzero(free[1:-1] & free[:-2] & ~danger[2:])):
            standing = floor[r + 2, k]
            place = self.room.x + k * TILE + 4, self.room.y + (r + 2) * TILE
            bands.setdefault(int(self.field[r + 1, k] // BAND), [[], []])[0 if standing else 1].append(place)
        return bands

    def _pick_inside(self, name: str) -> tuple[tuple, tuple, list]:
        """Yer ve hız seçer. Yol gösterildiyse yer odanın başıdır, yolun bir yerine kadar basılacak tuşlar da döner. Bazen bitirilip bazen bitirilemeyen uzaklıklar sık gelir.

        İlk başarılar çıkışın yanında gelir. Oralar öğrenildikçe çalışılan yerler odanın başına doğru kayar.
        """
        bands, results = self._places[name], self._results.setdefault(name, {})
        path = self.cfg.paths.get(name)
        # Yolu sırayla izlenen odada, haritadan seçilen bir yerin yolun kaçıncı geçişine ait olduğu bilinmez
        shown = bool(path) and (name in self.cfg.ordered or self.np_random.random() < PATH_SHARE)
        # Gösterilen yolun parçaları eksi numara alır, böylece bantlarla aynı yerde sayılırlar
        names = [-1 - i for i in range(-(-len(path["tuslar"]) // PATH_PART))] if shown else sorted(bands)
        won, tried = np.array([results.get(b, (0.0, 0.0)) for b in names]).T
        rate = (won + 1) / (tried + 2)
        weights = rate * (1 - rate) + 0.01
        if shown:  # ilerisi öğrenilmiş, kendisi geçilemeyen parça: takılınan yer orası
            weights[:-1] += 0.5 * np.maximum(rate[1:] - rate[:-1], 0)
        self._begun = names[self.np_random.choice(len(names), p=weights / weights.sum())]
        if shown:
            first = (-1 - self._begun) * PATH_PART
            count = self.np_random.integers(first, min(first + PATH_PART, len(path["tuslar"])))
            return tuple(path["basla"]), (0.0, 0.0), path["tuslar"][:count]
        standing, air = bands[self._begun]
        places = standing if standing and (not air or self.np_random.random() < 0.5) else air
        speed = (0.0, 0.0)
        if places is air and self.np_random.random() < 0.5:
            # Oralara oyunda zıplayarak ya da düşerek, hızla gelinir
            speed = float(self.np_random.uniform(-90, 90)), float(self.np_random.uniform(-105, 105))
        return places[self.np_random.integers(len(places))], speed, []

    def _replay(self, keys: list[int]) -> bool:
        """Yolu, seçilen yere kadar aynı tuşlarla oynar. Böylece hız, atılma hakkı, bloklar birebir aynı olur."""
        name = self.cfg.route[self.leg]
        trail = self._trails.setdefault(name, [])
        # Aralıklar bir kez izlenir. Her tuşu tek tek yollamak uzun yolda eğitimi belirgin yavaşlatıyor
        ordered = name in self.cfg.ordered and len(trail) < len(keys)
        if ordered:
            trail.clear()
        for bits, times in ((k, 1) for k in keys) if ordered else ((k, len(list(same))) for k, same in groupby(keys)):
            self.state = self.game.step(bits, times * self.cfg.frames_per_action)
            if self.state.dead or self.state.room != room_of(name):
                trail.clear()
                return False
            if ordered:
                self.dist = self._distance()
                trail.append(self._stage)
        if name in self.cfg.ordered:
            self._stage = trail[len(keys) - 1]
        return True

    def _remember(self, success: bool) -> None:
        """Denemenin sonucunu başladığı uzaklığa yazar. Model değiştikçe eski sonuçlar silinir gider."""
        results = self._results[self.cfg.route[self.leg]]
        won, tried = results.get(self._begun, (0.0, 0.0))
        results[self._begun] = won * 0.97 + success, tried * 0.97 + 1

    def _entry(self, room: c.Room) -> tuple[float, float] | None:
        """Oyuncunun önceki odadan gelince doğacağı nokta: o odaya en yakın doğuş yeri."""
        if self.cfg.route[self.leg] in self.cfg.entries:
            return self.cfg.entries[self.cfg.route[self.leg]]
        if self.leg == 0 or self.cfg.route[self.leg - 1] == c.FINISH:
            return None
        guide = self.cfg.guides.get(self.cfg.route[self.leg])
        if room_of(self.cfg.route[self.leg - 1]) == room.name:
            return tuple(guide[0]) if guide else None  # aynanın önünden sürer
        if guide:
            def away(spot):
                return abs(spot[0] - guide[0][0]) + abs(spot[1] - guide[0][1])

            spawn = min(room.spawns, key=away, default=None)
            if spawn and away(spawn) <= SPAWN_NEAR * TILE:
                return spawn
            # Bu kapının yanında doğuş yeri yok. Yolun başındaki ilk zemin daha doğru bir başlangıçtır
            floors = [spot for spot in map(partial(self._ground, room), guide[:GROUND_LOOK]) if spot]
            return min([*floors[:1], *([spawn] if spawn else [])], key=away, default=None)
        prev = next((n for n in room.neighbors if n["name"] == room_of(self.cfg.route[self.leg - 1])), None)
        if prev is None:
            return None

        def away(spawn):
            dx = max(prev["x"] - spawn[0], 0, spawn[0] - prev["x"] - prev["w"])
            dy = max(prev["y"] - spawn[1], 0, spawn[1] - prev["y"] - prev["h"])
            return dx + dy

        return min(room.spawns, key=away, default=None)

    def _ground(self, room: c.Room, point) -> tuple[float, float] | None:
        """Noktanın en çok üç karo altındaki zeminin üstü. Zemin, boşluk ya da çıkış varsa None."""
        solid, danger = solid_grid(room), np.zeros((len(room.tiles), len(room.tiles[0])), dtype=bool)
        paint(danger, room.entities, c.HAZARD, room.x, room.y)
        floor = solid.copy()
        paint(floor, room.entities, c.JUMPTHRU, room.x, room.y)
        # Bazı kapıları, içinden geçilince kapanan bir blok örter. Onun içinde ya da üstünde başlanmaz
        paint(solid, room.entities, c.SOLID, room.x, room.y)
        r, k = int((point[1] - 6 - room.y) // TILE), int((point[0] - room.x) // TILE)
        h, w = solid.shape
        if not (1 <= r < h and 1 <= k < w - 1) or solid[r, k]:
            return None
        for row in range(r + 1, min(r + 4, h)):
            if danger[row - 1, k] or danger[row - 2, k]:
                return None
            if floor[row, k]:
                free = not solid[row - 2:row, k - 1:k + 2].any()
                return (float(room.x + k * TILE + 4), float(room.y + row * TILE)) if free else None
            if solid[row, k]:
                return None
        return None

    def _find_starts(self, room: c.Room) -> list[tuple[float, float]]:
        """Oyunun seçtiği noktanın çevresinde, zemini olan boş başlangıçlar."""
        x0, y0 = self.state.x, self.state.y
        danger = np.zeros_like(self.solid)
        paint(danger, room.entities, c.HAZARD, room.x, room.y)
        starts = [(x0, y0)]
        j = self.cfg.start_jitter
        for dx in range(-j, j + 1):
            cols = {int((x0 + dx + e - room.x) // TILE) for e in (-4, 3)}
            body = {int((y0 - e - room.y) // TILE) for e in (1, 11)}
            floor = int((y0 - room.y) // TILE)
            h, w = self.solid.shape
            if dx == 0 or min(cols) < 0 or max(cols) >= w or min(body) < 0 or floor >= h:
                continue
            free = not any(self.solid[r, k] or danger[r, k] for r in body for k in cols)
            if free and all(self.solid[floor, k] for k in cols):
                starts.append((x0 + dx, y0))
        return starts

    def _obs(self):
        s, half = self.state, GRID // 2
        r, col = self._cell()
        x0 = self.room.x + (col - half) * TILE
        y0 = self.room.y + (r - half) * TILE
        grid = np.zeros((CHANNELS, GRID, GRID), dtype=np.float32)
        grid[c.SOLID] = window(self.solid, r - half, col - half, 0)
        for e in s.entities:
            paint(grid[e[0]], (e,), e[0], x0, y0, e[7] if e[0] >= c.DREAM else 1)
            if e[0] in (c.SOLID, c.HAZARD, c.JUMPTHRU, c.HOLD) and (e[5] or e[6]):
                paint(grid[c.SPEED_X], (e,), e[0], x0, y0, np.clip(e[5] / 240, -1, 1))
                paint(grid[c.SPEED_Y], (e,), e[0], x0, y0, np.clip(e[6] / 240, -1, 1))
        away = window(self.field, r - half, col - half, np.inf) - self.dist
        grid[c.AWAY] = np.clip(np.nan_to_num(away, posinf=20, neginf=-20), -20, 20) / 20

        h, v = self.last[0], self.last[1]
        vec = np.array([
            s.vx / 240, s.vy / 240,
            (s.x - self.room.x) / TILE % 1, (s.y - self.room.y) / TILE % 1,
            s.stamina / 110, s.dashes, s.ground, s.facing,
            s.st == 0, s.st == 1, s.st == 2, s.st > 2,
            h == 1, h == 2, v == 1, v == 2, *self.last[2:],
            self.dist / 50, self.room_frames / self.limit, 1,
            s.riding, s.lx / 240, s.ly / 240,  # yeni özellikler sona eklenir, eski modeller öyle taşınır
            s.dx, s.dy, s.maxdashes, s.holding, s.wx / 400, s.wy / 400, s.core, s.goals / 4,
            *(s.st == n for n in STATES),
        ], dtype=np.float32)
        return {"grid": grid, "vec": np.clip(vec, -5, 5)}


def window(a: np.ndarray, r0: int, c0: int, fill) -> np.ndarray:
    """`a` dizisinden GRID x GRID parça alır, dışarıda kalan yerleri `fill` ile doldurur."""
    out = np.full((GRID, GRID), fill, dtype=np.float32)
    h, w = a.shape
    r1, r2 = max(r0, 0), min(r0 + GRID, h)
    c1, c2 = max(c0, 0), min(c0 + GRID, w)
    if r1 < r2 and c1 < c2:
        out[r1 - r0:r2 - r0, c1 - c0:c2 - c0] = a[r1:r2, c1:c2]
    return out


def room_of(entry: str) -> str:
    """Rotadaki yazının oda adı: "2:0#2" -> "0"."""
    return entry.split(":")[-1].split("#")[0]


def goal_spots(entities: list) -> tuple[tuple[float, float], ...]:
    """Basılacak düğmelerin, alınacak anahtarların ortası."""
    return tuple(sorted((e[1] + e[3] / 2, e[2] + e[4] / 2) for e in entities if e[0] == c.GOAL and e[7] == 1))


def area_of(entry: str, default: int) -> int:
    """Rotadaki yazının bölümü: "2:0#2" -> 2."""
    return int(entry.split(":")[0]) if ":" in entry else default


def playable(route: list[str]) -> list[int]:
    """Rotada bir odadan sonrakine geçilen yerler. Bölüm bitişinden sonrakine oynanarak geçilmez."""
    return [i for i, entry in enumerate(route[:-1]) if entry != c.FINISH]


def action_of(bits: int) -> np.ndarray:
    """`buttons` işlevinin tersi."""
    h = 1 if bits & c.LEFT else 2 if bits & c.RIGHT else 0
    v = 1 if bits & c.UP else 2 if bits & c.DOWN else 0
    return np.array([h, v, *(int(bool(bits & key)) for key in (c.JUMP, c.DASH, c.GRAB))], dtype=np.int64)


def buttons(action) -> int:
    h, v, jump, dash, grab = (int(a) for a in action)
    return (
        (0, c.LEFT, c.RIGHT)[h] | (0, c.UP, c.DOWN)[v]
        | c.JUMP * jump | c.DASH * dash | c.GRAB * grab
    )
