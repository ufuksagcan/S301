"""Bölümleri ayrı ayrı öğrenmiş modelleri (öğretmenleri) tek modelde birleştirir.

Öğrenci oyunu oynar, her anda o bölümün öğretmeninin ne yapacağı da hesaplanır ve öğrenci ona
benzetilir. Öğrencinin kendisi oynadığı için öğretmenin hiç düşmediği durumlar da öğretilir
(DAgger, https://arxiv.org/abs/1011.0686). Baştaki denemelerde sık sık öğretmen oynar, çünkü
öğrenci henüz odaların sonuna varamaz.
"""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import torch

from .env import area_of, playable
from .model import load

ROLLOUT = 512  # bir turda oyun başına hareket
MEMORY = 8  # son bu kadar turun gözlemleri çalışılır
BATCH = 1024
VALUE = 0.02  # odanın puanını tahmin etmenin payı. Sonraki eğitim bu tahmini kullanır
TEACHER_LEFT = 0.1  # öğretmenin sonuna kadar oynadığı denemelerin oranı


def answers(policy, obs: dict) -> tuple[torch.Tensor, torch.Tensor]:
    """Her tuşun logaritması alınmış olasılıkları yan yana, bir de puan tahmini."""
    latent_pi, latent_vf = policy.mlp_extractor(policy.extract_features(obs))
    keys = policy._get_action_dist_from_latent(latent_pi).distribution
    return torch.cat([key.logits for key in keys], dim=1), policy.value_net(latent_vf).squeeze(-1)


def assign(rooms: list[str], texts: list[str], area: int) -> tuple[dict[str, int], list[str]]:
    """Her odanın öğretmeninin numarası ve öğretmenlerin dosyaları. "2=dosya" bölümün hepsi, "2:7..2:end_6=dosya" aralık."""
    who, files = {}, []
    for text in texts:
        part, file = text.split("=", 1)
        if ".." in part:
            first, last = (rooms.index(name) for name in part.split(".."))
            mine = rooms[first:last + 1]
        else:
            mine = [room for room in rooms if area_of(room, area) == int(part)]
        if file not in files:
            files.append(file)
        who |= {room: files.index(file) for room in mine}
    return who, files


@torch.no_grad()
def judge(teachers: list, turn: dict, device: str) -> dict:
    """Turun her anında o odanın öğretmeninin vereceği cevabı ekler. Topluca hesaplamak tek tek sormaktan çok hızlı."""
    guide = turn.pop("guide")
    for teacher in guide.unique().tolist():
        for rows in torch.nonzero(guide == teacher)[:, 0].split(BATCH):
            goal, worth = answers(teachers[teacher], {k: turn[k][rows].float().to(device) for k in ("grid", "vec")})
            turn.setdefault("goal", torch.empty(len(guide), goal.shape[1]))[rows] = goal.cpu()
            turn.setdefault("worth", torch.empty(len(guide)))[rows] = worth.cpu()
    return turn


def merge(args, envs, out: Path) -> None:
    """`args.teachers` ("1=dosya", "2=dosya", "2:7..2:end_6=dosya") modellerini `args.resume` modelinden başlayan tek modelde birleştirir."""
    route = args.route.split(",")
    rooms = [route[leg] for leg in playable(route)]
    who, files = assign(rooms, args.teachers, args.area)
    missing = [room for room in rooms if room not in who]
    if missing:
        raise SystemExit(f"Öğretmeni verilmeyen oda: {', '.join(missing)}")
    teachers = [load(file, device=args.device).policy for file in files]
    student = load(args.resume, envs, args.device)
    student.num_timesteps = args.first_step or 0  # oyun çökünce son kayıttan sürer
    policy, count = student.policy, envs.num_envs
    optimizer = torch.optim.Adam(policy.parameters(), lr=args.learning_rate)
    rng = np.random.default_rng(args.seed)
    sizes = [int(n) for n in envs.action_space.nvec]
    results = {room: deque(maxlen=100) for room in rooms}
    memory: deque = deque(maxlen=MEMORY)

    envs.env_method("set_legs", [1.0] * len(rooms), [True] * len(rooms))
    obs = envs.reset()
    guide = np.array([who[info["room"]] for info in envs.reset_infos])  # her oyunun o andaki öğretmeni
    helped = np.ones(count, dtype=bool)
    saved = student.num_timesteps
    while student.num_timesteps < args.steps:
        share = max(1 - student.num_timesteps / (0.3 * args.steps), TEACHER_LEFT)
        seen = defaultdict(list)
        policy.set_training_mode(False)
        for _ in range(ROLLOUT):
            with torch.no_grad():
                now = {k: torch.as_tensor(v, device=args.device) for k, v in obs.items()}
                chosen, _ = answers(policy, now)
                for teacher in np.unique(guide[helped]):  # öğretmenin cevabı burada yalnızca o oynuyorsa gerekir
                    rows = torch.as_tensor(np.flatnonzero(helped & (guide == teacher)), device=args.device)
                    chosen[rows] = answers(teachers[teacher], {k: v[rows] for k, v in now.items()})[0]
                keys = [torch.multinomial(part.exp(), 1) for part in chosen.split(sizes, dim=1)]
            for name, value in now.items():
                seen[name].append(value.half().cpu())
            seen["guide"].append(torch.as_tensor(guide.copy()))
            obs, _, dones, infos = envs.step(torch.cat(keys, dim=1).cpu().numpy())
            for i in np.flatnonzero(dones):
                if not helped[i]:
                    results[infos[i]["room"]].append(infos[i]["is_success"])
                guide[i] = who[envs.reset_infos[i]["room"]]
                helped[i] = rng.random() < share
        student.num_timesteps += ROLLOUT * count
        memory.append(judge(teachers, {name: torch.cat(parts) for name, parts in seen.items()}, args.device))

        policy.set_training_mode(True)
        data = {name: torch.cat([turn[name] for turn in memory]) for name in memory[0]}
        order, gaps = torch.randperm(len(data["worth"])), []
        for rows in order.split(BATCH):
            part = {name: value[rows].float().to(args.device) for name, value in data.items()}
            own, worth = answers(policy, {"grid": part["grid"], "vec": part["vec"]})
            gap = (part["goal"].exp() * (part["goal"] - own)).sum(1).mean()
            loss = gap + VALUE * torch.nn.functional.mse_loss(worth, part["worth"])
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), 0.5)
            optimizer.step()
            gaps.append(gap.item())

        rate = {room: float(np.mean(won)) if won else 0.0 for room, won in results.items()}
        envs.env_method("set_legs", [1.15 - rate[room] for room in rooms], [True] * len(rooms))
        print(f"{student.num_timesteps} adım, öğretmenden fark {np.mean(gaps):.4f}, öğretmen payı {share:.2f}", flush=True)
        for chapter in sorted({area_of(room, args.area) for room in rooms}):
            text = ", ".join(f"{room} {rate[room]:.2f}" for room in rooms if area_of(room, args.area) == chapter)
            print(f"  bölüm {chapter}: {text}", flush=True)
        if student.num_timesteps - saved >= 100_000 or student.num_timesteps >= args.steps:
            saved = student.num_timesteps
            student.save(out / f"model_{saved}_steps")
            student.save(out / "son")
            args.resume, args.first_step = str(out / "son.zip"), saved
    print(f"Kaydedildi: {out / 'son.zip'}", flush=True)
