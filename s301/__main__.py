"""Komut satırı: python -m s301 {check,train,evaluate}"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import sys
import time
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

import numpy as np

from .client import BASE_PORT, FPS, GameClient, GameError
from .env import CelesteEnv, EnvConfig, Reward, playable
from .navigation import TILE, distance_field


TARGET_KL = 0.02  # bir güncelleme davranışı bundan çok değiştirirse erken biter, öğrenilen odalar bir anda bozulmaz


def open_env(cfg: EnvConfig, fake: bool) -> CelesteEnv:
    if fake:
        from .fake_game import serve
        cfg.port = serve()
    return CelesteEnv(cfg)


def make_env(cfg: EnvConfig, fake: bool):
    """Eğitim süreçlerinin açacağı ortamı kuran fonksiyonu döner."""
    def build():
        import torch
        from stable_baselines3.common.monitor import Monitor

        from .launch import full_speed

        full_speed()
        torch.set_num_threads(1)
        return Monitor(open_env(cfg, fake), info_keywords=("is_success", "frames", "from_start"))

    return build


def load_paths(files: list[str] | None) -> dict[str, dict]:
    """`search` komutunun yazdığı yolları okur. "2:dosya", o dosyadaki odaların 2. bölümden olduğunu söyler."""
    paths = {}
    for file in files or []:
        area, name = re.fullmatch(r"(\d+:)?(.+)", str(file)).groups()
        found = json.loads(Path(name).read_text(encoding="utf-8"))
        paths |= {room if ":" in room else f"{area or ''}{room}": path for room, path in found.items()}
    return paths


def load_guides(files: list[Path] | None, area: int) -> dict[str, list]:
    """Videodan çıkarılan yolları okur, odaları rotadaki gibi adlandırır: ikinci geçiş "0#2", başka bölüm "2:0"."""
    guides = {}
    for file in files or []:
        data = json.loads(file.read_text(encoding="utf-8"))
        prefix, seen = "" if data["bolum"] == area else f"{data['bolum']}:", Counter()
        for visit in data["ziyaretler"]:
            room = visit["oda"]
            seen[room] += 1
            # "gecis": `trace` dosyasında rotanın yalnızca bazı geçişleri vardır, adı sayarak bulunmaz
            name = visit.get("gecis") or (room if seen[room] == 1 else f"{room}#{seen[room]}")
            guides[prefix + name] = visit["noktalar"]
    return guides


def load_ordered(files: list[Path] | None, area: int) -> set[str]:
    """Yolu sırayla izlenecek geçişler. Aynı geçiş iki dosyada varsa sonraki dosyanınki sayılır."""
    ordered = {}
    for file in files or []:
        visits = json.loads(file.read_text(encoding="utf-8"))["ziyaretler"]
        ordered |= {room: visit.get("sirali", False) for room, visit in zip(load_guides([file], area), visits)}
    return {room for room, yes in ordered.items() if yes}


def load_story(files: list[Path] | None, area: int) -> tuple[dict[str, list], dict[str, list], dict[str, tuple]]:
    """Yol dosyasındaki işleri okur. "yapilmis": odaya gelene kadar olanlar. "sonraya": odanın kapı işlerinden bu
    geçişte yapılmayacakların yeri, ötekiler bitmeden oda bitmiş sayılmaz. "basla": başlangıç yeri."""
    deeds, tasks, entries = {}, {}, {}
    for file in files or []:
        data = json.loads(file.read_text(encoding="utf-8"))
        for room, visit in zip(load_guides([file], area), data["ziyaretler"]):
            if visit.get("yapilmis"):
                deeds[room] = visit["yapilmis"]
            if "sonraya" in visit:
                tasks[room] = visit["sonraya"]
            if "basla" in visit:
                entries[room] = tuple(visit["basla"])
    return deeds, tasks, entries


def config(args, index: int = 0) -> EnvConfig:
    deeds, tasks, entries = load_story(args.guide, args.area)
    return EnvConfig(
        deeds=deeds, tasks=tasks, entries=entries, ordered=load_ordered(args.guide, args.area),
        route=args.route.split(","), area=args.area, mode=args.mode, port=args.port + index,
        frames_per_action=args.frames_per_action, max_frames=args.max_frames,
        chain=getattr(args, "chain", False), explore=getattr(args, "explore", 0.0),
        guides=load_guides(args.guide, args.area), hold=getattr(args, "hold", 0.0),
        flow=getattr(args, "flow", 0.0), paths=load_paths(getattr(args, "paths", None)),
        reward=Reward(novelty=getattr(args, "novelty", 0.0), same_death=-getattr(args, "same_death", 0.0),
                      dash=-getattr(args, "dash_cost", 0.0), leap=getattr(args, "leap", 0.0)),
    )


def play(env, choose, episodes: int) -> list[dict]:
    results = []
    for i in range(episodes):
        obs, _ = env.reset(seed=i)
        done = False
        while not done:
            obs, _, terminated, truncated, info = env.step(choose(obs))
            done = terminated or truncated
        results.append(info)
    return results


def report(results: list[dict]) -> str:
    wins = [r["frames"] for r in results if r["is_success"]]
    text = f"{len(results)} denemenin {len(wins)} tanesi bitti (%{100 * len(wins) / len(results):.0f})"
    if wins:
        text += f", ortanca süre {np.median(wins) / FPS:.2f} sn, en iyi {min(wins) / FPS:.2f} sn"
    return text


def opened(args, count: int = 1):
    """--launch verildiyse oyunu açar, verilmediyse açık oyunu kullanır."""
    if not args.launch:
        return nullcontext()
    from .launch import games
    # İzleme penceresi eğitimle aynı kayıt klasörünü kullanmasın
    return games([args.launch], count, args.port, Path("runs/kayitlar") / ("izle" if args.func is watch else ""))


def check(args) -> None:
    """Bağlantıyı rastgele tuşlarla dener ve oyunun hızını ölçer."""
    env = open_env(config(args), args.fake)
    env.action_space.seed(0)
    start = time.perf_counter()
    results = play(env, lambda _: env.action_space.sample(), args.episodes)
    took = time.perf_counter() - start
    frames = sum(r["frames"] for r in results)
    print(report(results))
    print(f"{frames} kare, {took:.1f} sn. Hız: normalin {frames / FPS / took:.1f} katı")
    env.close()


def rooms(args) -> None:
    """Rotanın ilk odasından başlayıp geçişleri izler. Hangi geçişin oynanabildiğini oyun bilir, bu liste bilmez."""
    if args.fake:
        from .fake_game import serve
        args.port = serve()
    game = GameClient(args.port)
    queue, seen = [args.route.split(",")[0]], set()
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        try:
            room, _ = game.reset(args.area, args.mode, name)
        except GameError as e:
            print(f"{name}: açılamadı ({e})")
            continue
        exits = []
        for other in (n["name"] for n in room.neighbors):
            try:
                field = distance_field(room, other)
            except ValueError:
                continue
            far = np.inf
            for x, y in room.spawns:
                col, row = int((x - room.x) // TILE), int((y - room.y) // TILE)
                near = field[max(row - 2, 0):row + 1, max(col - 1, 0):col + 2]
                far = min(far, near.min(initial=np.inf))
            if np.isfinite(far):
                exits.append(f"{other} ({far:.0f} karo)")
                queue.append(other)
        print(f"{name}: {', '.join(exits) or 'çıkış yok'}")
    game.close()


def stay_awake() -> None:
    """Bu program çalıştığı sürece Windows'un uykuya geçmesini engeller, ayarları değiştirmez."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


def train(args) -> None:
    """Modeli eğitir. Oyunlardan biri çökerse hepsini yeniden açıp kaldığı yerden sürdürür."""
    import torch

    from .launch import full_speed

    stay_awake()
    full_speed()
    torch.set_num_threads(args.threads)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    args.first_step = None
    crashes = 0
    while True:
        try:
            with opened(args, args.envs):
                args.learner(args, out)
            return
        except (GameError, EOFError, OSError) as e:
            if not args.launch or crashes == args.restarts:
                raise
            crashes += 1
            print(f"Oyunlardan biri kapandı ({e!r}), yeniden açılıyor ({crashes}/{args.restarts})", flush=True)


def learn(args, out: Path) -> None:
    from stable_baselines3 import PPO
    from stable_baselines3.common.callbacks import CheckpointCallback
    from stable_baselines3.common.vec_env import SubprocVecEnv

    from .imitate import Imitate
    from .model import Extractor, Policy, load
    from .progress import Progress
    from .remind import Remind

    envs = SubprocVecEnv([make_env(config(args, i), args.fake) for i in range(args.envs)], start_method="spawn")
    model = None
    try:
        if args.resume:
            model = load(args.resume, envs, args.device)
            model.ent_coef = args.entropy
            model.target_kl = TARGET_KL
            model.learning_rate = args.learning_rate
            model._setup_lr_schedule()
        else:
            model = PPO(
                Policy, envs, n_steps=512, batch_size=512, n_epochs=5, learning_rate=args.learning_rate,
                gamma=0.995, ent_coef=args.entropy, target_kl=TARGET_KL, seed=args.seed, device=args.device, verbose=1,
                policy_kwargs={"features_extractor_class": Extractor, "net_arch": [128, 128]},
            )
        if args.first_step is None:
            args.first_step = model.num_timesteps
        left = args.first_step + args.steps - model.num_timesteps
        saver = CheckpointCallback(max(100_000 // args.envs, 1), str(out), name_prefix="model")
        progress = Progress(args.route.split(","), args.unlock, args.legs, args.patience, out, args.focus,
                            args.only.split(",") if args.only else None, args.known)
        callbacks = [saver, progress]
        if args.paths and args.imitate:
            callbacks.append(Imitate(progress, [room for room in progress.rooms if room in load_paths(args.paths)]))
            callbacks[-1].gather(envs)
        if args.remind:
            callbacks.append(Remind(progress, args.remind, args.area))
        try:
            model.learn(left, callback=callbacks, reset_num_timesteps=not args.resume)
        except KeyboardInterrupt:
            print("Durduruldu, model kaydediliyor")
        finally:
            args.legs = progress.legs
    finally:
        if model:
            model.save(out / "son")
            args.resume = str(out / "son.zip")
            print(f"Kaydedildi: {args.resume}", flush=True)
        # Çökmüş bir ortam close() cevabı veremez
        for process in envs.processes:
            process.terminate()


def join(args, out: Path) -> None:
    """Öğretmen modelleri tek modelde birleştirir."""
    from stable_baselines3.common.vec_env import SubprocVecEnv

    from .merge import merge

    envs = SubprocVecEnv([make_env(config(args, i), args.fake) for i in range(args.envs)], start_method="spawn")
    try:
        merge(args, envs, out)
    finally:
        for process in envs.processes:
            process.terminate()


def find_path(args) -> None:
    """Modelin takıldığı odalara yol arar, bulduklarını `train --paths` için yazar."""
    from .search import save, search

    stay_awake()
    route = args.route.split(",")
    for leg in playable(route):
        room = route[leg]
        if args.rooms and room not in args.rooms.split(","):
            continue
        # Rotanın önceki odası, oyuncunun hangi kapıdan girdiğini belirler
        cfgs = [config(args, i) for i in range(args.envs)]
        for cfg in cfgs:
            cfg.start_jitter, cfg.port = 0, cfg.port if not args.fake else fake_port()
        print(f"{room} odası aranıyor", flush=True)
        best, start = search(cfgs, leg, args.minutes * 60, args.seed, lambda text: print(text, flush=True))
        if best:
            save(args.out, room, best, start)
        print(f"{room}: " + (f"{best.frames / FPS:.2f} sn -> {args.out}" if best else "yol bulunamadı"), flush=True)


def trace_paths(args) -> None:
    """Bulunan yolların geçtiği noktaları yazar. Eğitim o odalarda ilerlemeyi bu noktaların sırasıyla ölçer."""
    from .search import trace

    route, visits = args.route.split(","), []
    paths = {room.split(":")[-1]: path for room, path in load_paths(args.paths).items()}
    for leg in playable(route):
        name = route[leg].split(":")[-1]
        if name not in paths or args.rooms and name not in args.rooms.split(","):
            continue
        cfg = config(args)
        cfg.start_jitter, cfg.port, cfg.ordered = 0, cfg.port if not args.fake else fake_port(), set()
        points = trace(cfg, leg, paths[name])
        print(f"{name}: " + (f"{len(points)} nokta" if points else "yol tutmadı"), flush=True)
        if points:
            visits.append({"oda": name.split("#")[0], "gecis": name, "noktalar": points, "sirali": True})
    data = {"bolum": args.area, "kaynak": "arama programının bulduğu yollar", "birim": "piksel", "ziyaretler": visits}
    args.out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def fake_port() -> int:
    from .fake_game import serve
    return serve()


def evaluate(args) -> None:
    from .model import load

    env = open_env(config(args), args.fake)
    model = load(args.model)
    print(report(play(env, lambda o: model.predict(o, deterministic=True)[0], args.episodes)))
    env.close()


def watch(args) -> None:
    """Modeli izlenebilir hızda, rotanın başından sonuna oynatır. Ölünce o odanın başından sürer, bitince başa döner."""
    from .model import load

    cfg = config(args)
    cfg.start_jitter = cfg.flow = cfg.explore = 0
    env = open_env(cfg, args.fake)
    step, clock = env.game.step, [time.perf_counter()]

    def paced(keys: int, frames: int):
        """Tuşları kare kare, gerçek zamana uyarak gönderir."""
        passed, state = 0, None
        for _ in range(frames):
            clock[0] = max(clock[0] + 1 / (FPS * args.speed), time.perf_counter() - 0.1)
            time.sleep(max(clock[0] - time.perf_counter(), 0))
            before, state = state.room if state else env.state.room, step(keys, 1)
            passed += state.frames
            if state.dead or state.completed or state.room != before:
                break
        state.frames = passed
        return state

    env.game.step = paced
    rooms, runs = env.legs, 0
    while not args.runs or runs < args.runs:
        file = Path(args.model)
        if file.is_dir():  # eğitim sürerken her koşuda en yeni kayıt
            file = max(file.glob("model_*_steps.zip"), key=lambda f: int(f.stem.split("_")[1]))
        model = load(str(file))
        print(f"Model: {file.name}", flush=True)
        at, deaths, frames, reset = 0, 0, 0, True
        while at < len(rooms):
            if reset:
                env._ahead = None
                env.set_legs([float(i == at) for i in range(len(rooms))], [True] * len(rooms))
            obs, _ = env.reset()
            env._ahead = rooms[-1]  # oda bitince oyun sıfırlanmadan sıradakine geçilir
            done = False
            while not done:
                obs, _, done, _, info = env.step(model.predict(obs, deterministic=args.deterministic)[0])
            frames += info["frames"]
            won = info["is_success"]
            print(f"  {info['room']}: " + (f"{info['frames'] / FPS:.2f} sn" if won else "öldü, odanın başından"), flush=True)
            reset, deaths = not won, deaths + (not won)
            at += won
        runs += 1
        print(f"Bitti: {frames / FPS:.1f} sn, {deaths} ölüm", flush=True)
        time.sleep(3 / args.speed)
    env.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m s301")
    sub = parser.add_subparsers(required=True)

    def command(name, func, help):
        p = sub.add_parser(name, help=help)
        p.set_defaults(func=func)
        p.add_argument("--fake", action="store_true", help="Celeste yerine deneme oyununu kullan")
        p.add_argument("--route", default="1,2", help="virgülle ayrılmış oda adları")
        p.add_argument("--area", type=int, default=1, help="bölüm numarası (1 = Forsaken City)")
        p.add_argument("--mode", type=int, default=0, help="0 = A, 1 = B, 2 = C yüzü")
        p.add_argument("--guide", type=Path, nargs="+", metavar="DOSYA",
                       help="odalarda izlenecek noktaların JSON dosyaları, tuş içermez")
        p.add_argument("--launch", metavar="CELESTE_EXE", help="oyunu bu dosyadan aç, bitince kapat")
        p.add_argument("--port", type=int, default=BASE_PORT, help="ilk oyun kopyasının portu")
        p.add_argument("--frames-per-action", type=int, default=4)
        p.add_argument("--max-frames", type=int, default=900)
        return p

    p = command("check", check, "bağlantıyı dene, hızı ölç")
    p.add_argument("--episodes", type=int, default=1000)

    p = command("train", train, "modeli eğit")
    p.add_argument("--envs", type=int, default=1, help="aynı anda çalışan oyun kopyası")
    p.add_argument("--steps", type=int, default=1_000_000)
    p.add_argument("--out", default="runs/ilk")
    p.add_argument("--restarts", type=int, default=20, help="--launch ile: oyun çökerse en çok kaç kez yeniden açılsın")
    p.add_argument("--resume", help="devam edilecek model dosyası")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--device", default="cpu")
    p.add_argument("--threads", type=int, default=4, help="ağın hesabında kullanılacak işlemci sayısı")
    p.add_argument("--unlock", type=float, metavar="ORAN",
                   help="rotayı oda oda aç: en yeni odanın başarısı bu orana ulaşınca sıradakini ekle")
    p.add_argument("--patience", type=int, default=1_500_000,
                   help="--unlock ile: bir odada bu kadar adım takılırsa sıradakini yine de aç")
    p.add_argument("--legs", type=int, default=1, help="--unlock ile başlarken açık olan oda sayısı")
    p.add_argument("--known", action="store_true", help="--unlock ile: açık odalar baştan öğrenilmiş sayılır, bitmiş modeli hızlandırırken")
    p.add_argument("--remind", nargs="+", metavar="ODALAR=DOSYA",
                   help="başarısı düşen odalar bu dondurulmuş modellere bakarak geri kazanılsın, yazımı merge --teachers gibi")
    p.add_argument("--only", metavar="ODALAR", help="--unlock ile: yalnızca bu odaları çalış, ötekileri dondurulmuş modeller bilir")
    p.add_argument("--focus", type=int, default=0, metavar="N",
                   help="--unlock ile: rotanın ilk N odası çalışılmaz, onları dondurulmuş başka bir model bilir")
    p.add_argument("--learning-rate", type=float, default=3e-4)
    p.add_argument("--entropy", type=float, default=0.01, help="hareketlerde rastgeleliği teşvik")
    p.add_argument("--novelty", type=float, default=0.3,
                   help="henüz öğrenilmemiş odada yeni yerlere girme ödülü, 0 kapatır")
    p.add_argument("--same-death", type=float, default=0.5,
                   help="öğrenilmemiş odada hep aynı yerde ölmenin en büyük ek cezası, 0 kapatır")
    p.add_argument("--explore", type=float, default=0.5,
                   help="öğrenilmemiş odada, odanın içindeki bir yerden başlayan denemelerin oranı")

    p.add_argument("--flow", type=float, default=0.5,
                   help="odanın başından başlayan denemelerin bu kadarına önceki odadan koşarak girilir")
    p.add_argument("--hold", type=float, default=0.5,
                   help="hareketli bloklu odada o denemelerin bu kadarı odanın başından başlar, "
                        "model bindiği blokta rastgele bir süre bekletilir. 0 kapatır")
    p.add_argument("--paths", nargs="+", metavar="DOSYA",
                   help="gösterilen yolların JSON dosyaları, içeriden başlayan denemeler bunları da kullanır. "
                        "Başka bölümünki 2:dosya diye yazılır")
    p.add_argument("--imitate", action=argparse.BooleanOptionalAction, default=True,
                   help="öğrenilmemiş odalarda --paths yollarındaki tuşlar modele örnek gösterilsin")
    p.add_argument("--dash-cost", type=float, default=0.3,
                   help="öğrenilmemiş odada yerden atılmanın bedeli, 0 kapatır")
    p.add_argument("--leap", type=float, default=0.8,
                   help="öğrenilmemiş odada havada atılıp bir engeli aşmanın ödülü, 0 kapatır")

    p.set_defaults(learner=learn)

    p = command("merge", train, "bölümlerin modellerini tek modelde birleştir")
    p.add_argument("--teachers", nargs="+", required=True, metavar="ODALAR=DOSYA",
                   help="bitmiş modeller. ODALAR bir bölüm (1) ya da rotada bir aralık (2:7..2:end_6), sonra yazılan öncekini geçer")
    p.add_argument("--resume", required=True, help="tek modelin başlayacağı kayıt, öğretmenlerden biri olabilir")
    p.add_argument("--envs", type=int, default=1, help="aynı anda çalışan oyun kopyası")
    p.add_argument("--steps", type=int, default=3_000_000)
    p.add_argument("--out", default="runs/birlesik")
    p.add_argument("--restarts", type=int, default=20)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--device", default="cpu")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--learning-rate", type=float, default=3e-4)
    p.add_argument("--flow", type=float, default=0.5, help="önceki odadan koşarak girilen denemelerin oranı")
    p.set_defaults(learner=join)

    p = command("rooms", rooms, "bölümün odalarını ve aralarındaki geçişleri listele")

    p = command("search", find_path, "modelin takıldığı odalara yol ara")
    p.add_argument("--rooms", help="virgülle ayrılmış oda adları, verilmezse rotanın hepsi")
    p.add_argument("--minutes", type=float, default=3, help="oda başına süre")
    p.add_argument("--envs", type=int, default=1, help="aynı anda arayan oyun kopyası")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, default=Path("runs/yollar.json"))

    p = command("trace", trace_paths, "bulunan yolların geçtiği noktaları --guide için yaz")
    p.add_argument("--rooms", help="virgülle ayrılmış oda adları, verilmezse yolu bulunanların hepsi")
    p.add_argument("--paths", nargs="+", required=True, metavar="DOSYA", help="`search` komutunun yazdığı dosyalar")
    p.add_argument("--out", type=Path, default=Path("runs/sirali.json"))

    p = command("watch", watch, "modelin oynayışını izle")
    p.add_argument("model", help="model dosyası ya da klasörü, klasörse hep en yeni kayıt oynar")
    p.add_argument("--speed", type=float, default=1.0, help="1: normal oyun hızı, 0.5: yarısı")
    p.add_argument("--runs", type=int, default=0, help="kaç kez oynasın, 0: pencere kapanana kadar")
    p.add_argument("--deterministic", action="store_true", help="rastgelelik olmadan, hep en iyi bildiği hareketle")

    p = command("evaluate", evaluate, "modeli ölç")
    p.add_argument("model")
    p.add_argument("--episodes", type=int, default=100)
    p.add_argument("--chain", action="store_true", help="rotayı tek seferde oyna")

    args = parser.parse_args()
    try:
        if args.func is train:  # merge de aynı döngüyle çalışır
            train(args)
        else:
            if args.func is watch:
                os.environ["S301_DRAW_MS"] = "15"
            with opened(args, getattr(args, "envs", 1)):
                args.func(args)
    except GameError as e:
        raise SystemExit(f"Hata: {e}")


if __name__ == "__main__":
    main()
