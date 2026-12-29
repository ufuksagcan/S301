import dataclasses
import json
import socket
import sys
from pathlib import Path

import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from s301 import client as c
from s301.client import GameClient, GameError, Room
from s301.env import CelesteEnv, EnvConfig, Reward, buttons
from s301.fake_game import serve
from s301.launch import _copy_settings, games
from s301.navigation import distance_field, guided_field


@pytest.fixture(scope="module")
def port():
    return serve()


def make(port, **kw):
    return CelesteEnv(EnvConfig(port=port, **kw))


def room(tiles, neighbors, entities=()):
    return Room("a", 0, 0, len(tiles[0]) * 8, len(tiles) * 8, tiles, [], neighbors, list(entities))


RIGHT_ROOM = {"name": "b", "x": 24, "y": 0, "w": 24, "h": 24}


def test_distance_goes_around_walls():
    d = distance_field(room(["000", "110", "000"], [RIGHT_ROOM]), "b")
    assert d[0].tolist() == [2, 1, 0]
    assert d[2].tolist() == [2, 1, 0]
    assert np.isinf(d[1, 0])


def test_distance_treats_hazards_as_walls():
    spike = [c.HAZARD, 16, 4, 8, 4, 0, 0, 1]
    d = distance_field(room(["000", "000", "110"], [RIGHT_ROOM], [spike]), "b")
    assert np.isinf(d[0, 2])
    assert d[0, 1] == 2


def test_distance_needs_a_neighbor():
    with pytest.raises(ValueError, match="komşusu yok"):
        distance_field(room(["000"], []), "b")


def test_buttons():
    assert buttons([2, 1, 1, 0, 1]) == c.RIGHT | c.UP | c.JUMP | c.GRAB
    assert buttons([0, 0, 0, 0, 0]) == 0


def test_env_follows_gymnasium_rules(port):
    env = make(port)
    check_env(env, skip_render_check=True)
    env.close()


def test_same_seed_same_result(port):
    def run():
        env = make(port)
        env.reset(seed=3)
        env.reset(seed=3)
        out = [env.step([2, 0, i % 2, 0, 0])[1] for i in range(20)]
        env.close()
        return out

    assert run() == run()


def test_walking_right_earns_progress_and_spikes_kill(port):
    env = make(port, start_jitter=0)
    env.reset(seed=0)
    _, reward, *_ = env.step([0, 0, 0, 0, 0])
    assert reward == pytest.approx(4 * env.cfg.reward.frame)
    total, done = 0.0, False
    while not done:
        _, reward, done, truncated, info = env.step([2, 0, 0, 0, 0])
        total += reward
        assert not truncated
    assert info["dead"] and not info["is_success"]
    assert total < env.cfg.reward.death  # çıkışa yaklaşıp ölmek kazandırmaz
    env.close()


def finish(env):
    """2. odadaki boşluğun üstünden zıplayıp atılır."""
    done = False
    while not done:
        x = env.state.x - env.room.x
        jump = env.room.name == "2" and x > 52
        obs, reward, done, truncated, info = env.step([2, 0, int(jump), int(x > 72), 0])
        assert not truncated
    return reward, info


def test_reaching_the_next_room_is_success(port):
    env = make(port, route=["2", "3"], start_jitter=0)
    env.reset(seed=0)
    reward, info = finish(env)
    assert info["is_success"]
    assert reward > env.cfg.reward.finish * 0.9
    env.close()


def test_time_limit(port):
    env = make(port, max_frames=40)
    env.reset(seed=0)
    ends = [env.step([0, 0, 0, 0, 0])[2:4] for _ in range(10)]
    assert ends[-1] == (True, False)  # süre dolması yarım kalmış değil, başarısız sayılır
    assert not any(d for d, _ in ends[:-1])
    env.close()


def test_starts_are_varied_and_safe(port):
    env = make(port)
    env.reset(seed=0)
    seen = set()
    for _ in range(30):
        env.reset()
        assert env.state.ground and not env.state.dead
        seen.add(env.state.x)
    assert len(seen) > 5
    env.close()


def test_game_errors_reach_python(port):
    game = GameClient(port)
    with pytest.raises(GameError, match="oda yok"):
        game.reset(1, 0, "yok")
    game.close()


def test_missing_game_is_explained():
    with pytest.raises(GameError, match="Celeste açık mı"):
        GameClient(1)


def test_chain_plays_the_whole_route(port):
    env = make(port, route=["1", "2", "3"], chain=True)
    env._starts["1"] = [(300, 80)]  # 1. odanın çıkışının hemen önü
    env.reset(seed=0)
    reward, info = finish(env)
    assert info["is_success"] and info["room"] == "2"
    env.close()


GAME = "import os, time; from s301.fake_game import serve; serve(int(os.environ['S301_PORT'])); time.sleep(60)"


def free_ports():
    """Yan yana iki boş port."""
    while True:
        with socket.create_server(("127.0.0.1", 0)) as a:
            port = a.getsockname()[1]
            try:
                socket.create_server(("127.0.0.1", port + 1)).close()
                return port
            except OSError:
                continue


def test_launch_opens_and_closes_every_copy(tmp_path):
    port = free_ports()
    with games([sys.executable, "-c", GAME], 2, port, tmp_path, timeout=30, settle=0):
        for p in (port, port + 1):
            GameClient(p).close()
        with pytest.raises(GameError, match="zaten bir oyun açık"):
            with games([sys.executable, "-c", GAME], 1, port, tmp_path):
                pass
        GameClient(port).close()  # reddedilen açılış çalışan oyunu kapatmamalı
    assert sorted(d.name for d in tmp_path.iterdir()) == ["oyun0", "oyun1"]
    with pytest.raises(GameError):
        GameClient(port)


def test_launch_reports_a_crash(tmp_path):
    with pytest.raises(GameError, match="kapandı"):
        with games([sys.executable, "-c", "raise SystemExit(3)"], 1, free_ports(), tmp_path, timeout=30):
            pass


def test_copy_settings_keeps_keys_and_leaves_the_original(tmp_path):
    text = "<Settings><Fullscreen>true</Fullscreen><VSync>true</VSync><Jump>C</Jump></Settings>"
    source, target = tmp_path / "settings.celeste", tmp_path / "oyun0" / "Saves" / "settings.celeste"
    source.write_text(text, encoding="utf-8")
    _copy_settings(source, target)
    assert target.read_text(encoding="utf-8") == (
        "<Settings><Fullscreen>false</Fullscreen><VSync>false</VSync><Jump>C</Jump></Settings>")
    assert source.read_text(encoding="utf-8") == text


def test_some_tries_start_inside_the_room(port):
    env = make(port, route=["2", "3"], start_jitter=0, explore=1.0)
    env.reset(seed=0)
    assert env.from_start  # odanın haritası ilk denemede öğrenilir
    xs, ys = set(), set()
    for _ in range(40):
        env.reset()
        assert not env.from_start and not env.state.dead
        assert not env.room_frames and not env.game.step(0, 1).dead
        xs.add(env.state.x)
        ys.add(env.state.y)
    assert len(xs) > 5 and len(ys) > 5  # havadan da başlar
    env.close()


def test_starts_move_to_places_not_mastered_yet(port):
    env = make(port, route=["2", "3"], explore=1.0)
    env.reset(seed=0)
    bands = sorted(env._places["2"])
    easy, open_, *hard = bands
    env._results["2"] = {easy: (50, 50), open_: (15, 30), **{b: (0, 50) for b in hard}}
    picks = [env._pick_inside("2") and env._begun for _ in range(100)]
    assert picks.count(open_) > 3 * max(picks.count(b) for b in [easy, *hard])
    for _ in range(100):
        env._begun = open_
        env._remember(True)
    won, tried = env._results["2"][open_]
    assert won / tried > 0.95  # yeni sonuçlar eskilerin yerini alır
    env.close()


def test_without_exploring_every_try_is_from_the_start(port):
    env = make(port, route=["2", "3"], start_jitter=0)
    for _ in range(3):
        env.reset()
        env.step([2, 0, 0, 0, 0])
        assert env.from_start
    env.close()


def test_only_open_rooms_are_played(port):
    env = make(port, route=["1", "2", "3"])
    env.reset(seed=0)
    env.set_legs([1.0], [False])
    assert {env._pick_leg() for _ in range(30)} == {0}
    env.set_legs([0.1, 1.1], [True, False])
    picks = [env._pick_leg() for _ in range(200)]
    assert set(picks) == {0, 1} and sum(picks) > 150
    env.close()


def test_later_rooms_start_at_the_spawn_near_the_previous_room(port):
    env = make(port, route=["1", "2", "3"])
    env.leg = 1
    here = room(["000"], [{"name": "1", "x": -80, "y": 0, "w": 80, "h": 24}])
    here.spawns = [(500, 20), (12, 20)]
    assert env._entry(here) == (12, 20)
    env.leg = 0
    assert env._entry(here) is None
    env.close()


CRASHING_GAME = """
import os, sys, threading, time
from pathlib import Path
from s301.fake_game import serve
serve(int(os.environ['S301_PORT']))
mark = Path(sys.argv[1])
if mark.exists():
    time.sleep(120)
mark.touch()
time.sleep(12)
os._exit(1)
"""


def test_training_survives_a_game_crash(tmp_path, monkeypatch, capsys):
    from s301 import __main__ as cli, launch
    script = tmp_path / "game.py"
    script.write_text(CRASHING_GAME, encoding="utf-8")
    command = [sys.executable, str(script), str(tmp_path / "coktu")]
    real = launch.games
    monkeypatch.setattr(launch, "games", lambda _, *a: real(command, *a, settle=0))
    monkeypatch.setenv("PYTHONPATH", str(Path(cli.__file__).parents[1]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["s301", "train", "--launch", "x", "--port", str(free_ports()), "--steps", "20000",
                                      "--out", "cikti", "--threads", "2"])
    cli.main()
    text = capsys.readouterr().out
    assert "yeniden açılıyor (1/20)" in text and text.count("Kaydedildi") == 2


def test_new_places_pay_less_each_time_and_nothing_once_learned(port):
    def walk(env):
        env.reset()
        return sum(env.step([2, 0, 0, 0, 0])[1] for _ in range(4))

    env = make(port, route=["2", "3"], start_jitter=0, reward=Reward(novelty=0.1))
    env.reset(seed=0)
    first, second = walk(env), walk(env)
    env.set_legs([1.0], [True])
    learned = walk(env)
    assert first > second > learned  # öğrenilince keşif biter, süre daha pahalı olur
    env.close()


def test_moving_blocks_show_their_speed(port):
    env = make(port)
    env.reset(seed=0)
    s = env.state
    s.entities = [[c.SOLID, s.x - 12, s.y, 24, 8, 0, -120, 1]]
    s.riding, s.ly = True, -120
    obs = env._obs()
    assert obs["grid"][6].min() == pytest.approx(-0.5) and not obs["grid"][5].any()
    assert obs["vec"][22:25].tolist() == [1, 0, -0.5]
    env.close()


def test_older_models_keep_what_they_learned(tmp_path):
    import gymnasium as gym
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv
    from s301.model import Extractor, load

    class Shape(gym.Env):
        def __init__(self, channels, vec):
            self.observation_space = gym.spaces.Dict(
                grid=gym.spaces.Box(-1, 1, (channels, 21, 21), np.float32), vec=gym.spaces.Box(-5, 5, (vec,), np.float32))
            self.action_space = gym.spaces.MultiDiscrete([3, 3, 2, 2, 2])

    kwargs = {"features_extractor_class": Extractor, "net_arch": [16]}
    old = PPO("MultiInputPolicy", DummyVecEnv([lambda: Shape(5, 22)]), policy_kwargs=kwargs, device="cpu", seed=0)
    old.num_timesteps = 123
    old.save(tmp_path / "eski")
    new = load(str(tmp_path / "eski"), DummyVecEnv([lambda: Shape(7, 25)]))
    assert new.num_timesteps == 123
    rng = np.random.default_rng(0)
    grid, vec = rng.random((8, 7, 21, 21), np.float32), rng.random((8, 25), np.float32)
    a, _ = old.predict({"grid": grid[:, :5], "vec": vec[:, :22]}, deterministic=True)
    b, _ = new.predict({"grid": grid, "vec": vec}, deterministic=True)
    assert (a == b).all()


def test_being_carried_by_a_block_counts_as_new(port):
    env = make(port, route=["2", "3"], reward=Reward(novelty=0.3))
    env.reset(seed=0)
    s = env.state
    assert env._novelty() == 0  # başlangıçta durulan yer
    s.riding, s.ly = True, -200
    assert env._novelty() == pytest.approx(0.3)
    s.ground = False  # bloktan zıpladı, hızı hâlâ üzerinde
    assert env._novelty() == pytest.approx(0.3)
    s.ly = 0
    assert env._novelty() == 0
    env.close()


def test_dying_in_the_same_place_costs_a_little_more_up_to_a_limit(port):
    env = make(port, reward=Reward(same_death=-0.5))
    env.reset(seed=0)
    costs = [env._same_death() for _ in range(40)]
    assert costs[0] == 0 and costs[5] < costs[1] < 0
    assert min(costs) == costs[-1] == -0.5
    env.state.x += 80
    assert env._same_death() == 0  # başka yerde ölmek ek ceza getirmez
    env.learned = True
    assert env._same_death() == 0
    env.close()


def ride(env):
    """4. odadaki yükselen bloğun yanına atlayıp ona tutunur."""
    while not env.state.riding:
        near = env.state.x > env.room.x + 40
        *_, done, _, _ = env.step([2, 0, int(near), 0, int(near)])
        assert not done


def test_waiting_on_the_block_launches_higher(port):
    def height(wait):
        env = make(port, route=["4", "5"], start_jitter=0)
        env.reset(seed=0)
        ride(env)
        for _ in range(wait):
            env.step([0, 0, 0, 0, 1])
        top = env.state.y
        for _ in range(12):
            if env.step([0, 0, 1, 0, 0])[2]:
                break
            top = min(top, env.state.y)
        env.close()
        return top

    assert height(8) < height(0) - 60


def test_some_tries_are_held_on_a_moving_block(port):
    env = make(port, route=["4", "5"], start_jitter=0, explore=1.0, hold=1.0)
    env.reset(seed=0)
    ride(env)  # bekletme, odada hareketli blok olduğu görülünce başlar
    waits = []
    for seed in range(12):
        env.reset(seed=seed)
        assert env.holding and not env.from_start
        ride(env)
        waits.append(env.frames)
        if env.state.riding:
            assert list(env.last) == [0, 0, 0, 0, 1] or waits[-1] == min(waits)
    assert max(waits) - min(waits) > 20
    env.set_legs([1.0], [True])
    env.reset()
    assert env.from_start and not env.holding  # öğrenilen odada yardım yok
    env.close()


def test_moving_dangers_do_not_close_the_path():
    enemy = [c.HAZARD, 8, 0, 8, 24, 0, 0, 0.5]
    d = distance_field(room(["000", "000", "000"], [RIGHT_ROOM], [enemy]), "b")
    assert np.isfinite(d).all()


def test_a_room_closed_by_spikes_still_has_a_direction():
    spike = [c.HAZARD, 8, 0, 8, 24, 0, 0, 1]
    here = room(["000", "000", "000"], [RIGHT_ROOM], [spike])
    here.spawns = [(4, 24)]
    assert distance_field(here, "b")[2, 0] == 2


def test_mechanics_reach_their_own_channels(port):
    env = make(port, start_jitter=0)
    env.reset(seed=0)
    s, before = env.state, env._obs()
    s.entities = [
        [c.SOLID, s.x - 12, s.y, 24, 8, 0, 0, 1], [c.DREAM, s.x - 12, s.y, 24, 8, 0, 0, 1],
        [c.PUSH_X, s.x + 8, s.y - 8, 8, 8, 0, 0, -1],
    ]
    s.st, s.wx = 9, -400
    after = env._obs()
    assert not before["grid"][c.DREAM].any() and after["grid"][c.DREAM].max() == 1
    assert after["grid"][c.PUSH_X].min() == -1
    assert (after["vec"] != before["vec"]).sum() == 4  # normal durum bitti, özel durum, rüya bloğu durumu ve rüzgâr geldi
    env.close()


def test_opening_doors_pays_once_and_is_lost_on_death(port):
    env = make(port, start_jitter=0)
    env.reset(seed=0)
    env.goals = env.state.goals = 3
    env.state.goals = 2
    assert env._goal() == 1.0
    env.state.goals = 3
    assert env._goal() == 0
    env.state.goals = 2
    assert env._goal() == 0 and env.earned == 1.0
    env.close()


def test_no_more_rooms_open_while_many_are_unlearned():
    from types import SimpleNamespace
    from s301.progress import Progress

    def after(waiting):
        p = Progress(list("abcdefgh"), 0.7, legs=5, patience=10)
        p._init_callback()
        p.opened, p.num_timesteps = 0, 100
        p.model = SimpleNamespace(logger=SimpleNamespace(record=lambda *_: None), get_env=lambda: None)
        p._share = p._protect = lambda: None
        for i, name in enumerate("abcde"):
            p.recent[name].extend([(i < 5 - waiting, 0)] * 100)
        p._on_rollout_end()
        return p.legs

    assert after(waiting=2) == 6 and after(waiting=3) == 5


def test_dashing_costs_only_in_unlearned_rooms(port):
    def cost(learned):
        env = make(port, start_jitter=0, reward=Reward(dash=-0.3))
        env.reset(seed=0)
        env.learned = learned
        plain = env.step([0, 1, 0, 0, 0])[1]
        env.reset(seed=0)
        env.learned = learned
        _, dashed, _, _, info = env.step([0, 1, 0, 1, 0])
        assert info["dashes"] == 1 and info["first_dash"] == 0
        env.close()
        return dashed - plain

    assert cost(False) < cost(True) - 0.2


def test_leaving_the_route_costs_like_dying(port):
    env = make(port, route=["2", "3"], start_jitter=0)
    env.reset(seed=0)
    done = False
    while not done:
        _, reward, done, _, info = env.step([1, 0, 0, 0, 0])  # soldan 1. odaya geri çıkar
    assert not info["dead"] and not info["is_success"] and reward < -0.9
    env.close()


def test_the_chapter_end_is_a_target(port):
    env = make(port, route=["7", c.FINISH], start_jitter=0)
    env.reset(seed=0)
    reward, info = finish(env)
    assert info["is_success"] and reward > 10
    env.close()
    env = make(port, route=["6", c.FINISH])
    with pytest.raises(ValueError, match="bitişi yok"):
        env.reset(seed=0)
    env.close()


def test_training_returns_to_the_healthy_model_when_a_room_breaks(tmp_path):
    import torch
    from types import SimpleNamespace
    from s301.progress import BROKEN_STEPS, Progress

    net = torch.nn.Linear(2, 1)
    net.optimizer = torch.optim.Adam(net.parameters())
    saved = []
    p = Progress(["a", "b", "c"], 0.7, legs=2, out=tmp_path)
    p._init_callback()
    p.model = SimpleNamespace(policy=net, save=saved.append)
    good = net.weight.detach().clone()

    def after(steps, rate_b):
        p.num_timesteps = steps
        p.recent["a"].extend([(True, 0)] * 100)
        p.recent["b"].extend([(i < rate_b * 100, 0) for i in range(100)])
        p._protect()

    after(0, 0.95)
    assert saved == [tmp_path / "saglam"]
    with torch.no_grad():
        net.weight += 1
    after(1000, 0.0)
    after(1000 + BROKEN_STEPS - 1, 0.0)
    assert not torch.equal(net.weight, good)  # toparlanması için süre tanınır
    after(1000 + BROKEN_STEPS, 0.0)
    assert torch.equal(net.weight, good) and p._learned("b") and not p.recent["b"]


def test_log_shows_how_far_from_the_exit_a_room_is_solved():
    from s301.progress import Progress

    p = Progress(["a", "b"])
    p._init_callback()
    p.inside["a"].extend([(d, d < 12) for d in range(30)] * 10)
    assert p._solved("a") == 10


def test_log_survives_rooms_without_any_finished_try(tmp_path):
    import torch
    from types import SimpleNamespace
    from s301.progress import BROKEN_STEPS, Progress

    net = torch.nn.Linear(2, 1)
    net.optimizer = torch.optim.Adam(net.parameters())
    logged, shared = {}, []
    p = Progress(["a", "b", "c", "d"], 0.7, legs=2, out=tmp_path)
    env = SimpleNamespace(env_method=lambda _, weights, learned: shared.append((weights, learned)))
    p.model = SimpleNamespace(policy=net, save=lambda _: None, get_env=lambda: env,
                              logger=SimpleNamespace(record=lambda k, v: logged.__setitem__(k, v)))
    p._init_callback()
    p.num_timesteps = 0
    p._on_training_start()
    p._on_rollout_end()  # hiçbir oda bitmedi
    p.recent["a"].extend([(True, 0)] * 100)
    p._on_rollout_end()  # yalnızca biri bitti
    p.recent["b"].extend([(True, 0)] * 100)
    p._on_rollout_end()
    assert p.legs == 3
    p._on_rollout_end()  # c yeni açıldı, daha denenmedi
    p.recent["b"].extend([(False, 9)] * 100)
    for p.num_timesteps in (1, 1 + BROKEN_STEPS):
        p._on_rollout_end()
    assert not any(p.recent.values())
    p._on_rollout_end()  # sağlam modele yeni dönüldü
    assert p._learned("a") and p._learned("b") and len(shared[-1][0]) == p.legs


def _play(env, steps):
    """Her adımı (tuşlar, kaç kez) olan listeyi oynar, toplam ödülü ve son bilgiyi döner."""
    total = 0.0
    for action, times in steps:
        for _ in range(times):
            _, reward, done, _, info = env.step(action)
            total += reward
            if done:
                return total, info
    return total, info


def test_dash_spam_on_flat_ground_never_pays(port):
    env = make(port, route=["3", "4"], start_jitter=0, reward=Reward(tile=0, frame_new=0, dash=-0.3, leap=0.8))
    env.reset(seed=0)
    env.learned = False
    total, info = _play(env, [([2, 1, 0, 1, 0], 1), ([2, 1, 0, 0, 0], 3)] * 4)
    assert info["dashes"] >= 2 and total <= -0.3 * info["dashes"]
    env.reset(seed=0)
    env.learned = False
    total, info = _play(env, [([2, 1, 1, 0, 0], 3), ([2, 1, 0, 1, 0], 1), ([2, 1, 0, 0, 0], 8)])
    assert info["dashes"] == 1 and total == 0  # düz yerde zıplayıp atılmak da engel aşmak değildir
    env.close()


def test_dashing_from_the_ground_onto_another_platform_pays_back(port):
    """12a'da alt paletten yukarı atılıp üst paletin içinden geçmek gerekiyor."""
    env = make(port, route=["1", "2"], start_jitter=0, reward=Reward(tile=0, frame_new=0, dash=-0.3, leap=0.8))
    env.reset(seed=0)
    env.learned = False
    env.takeoff, env.firm, env.leaping = 99, env.dist + 6, True  # başka bir zeminden, 6 karo geriden atıldı
    assert env.state.ground and env._leap() == 0.8
    assert env._leap() == 0
    env.close()


def _over_the_spikes(env, wait):
    """Sağa koşup zıplar, `wait` hareket sonra havada sağ yukarı atılır ve duvara tutunur."""
    env.reset(seed=0)
    env.learned = False
    return _play(env, [([2, 0, 0, 0, 0], 2), ([2, 0, 1, 0, 0], wait), ([2, 1, 0, 1, 1], 1), ([2, 1, 0, 0, 1], 9)])


def test_dashing_over_the_spikes_pays_once_in_every_try(port):
    env = make(port, route=["6", "7"], start_jitter=0, reward=Reward(tile=0, frame_new=0, dash=-0.3, leap=0.8))
    for _ in range(3):  # tekrarladıkça azalmaz
        total, info = _over_the_spikes(env, 4)
        assert info["dashes"] == 1 and not info["dead"]
        assert abs(total - 0.8) < 1e-6
    before = total
    after, _ = _play(env, [([0, 1, 0, 0, 1], 3)])
    assert before + after < 0.8 + 1e-6  # aynı denemede ikinci ödül yok
    env.close()


def test_policy_is_drawn_to_rare_dashes_but_keeps_the_old_weights(port, tmp_path):
    import torch
    from stable_baselines3 import PPO
    from s301.model import DASH_KEY, DASH_RATE, Extractor, Policy, load

    torch.set_num_threads(1)
    env = make(port)
    old = PPO("MultiInputPolicy", env, n_steps=8, batch_size=8, device="cpu",
              policy_kwargs={"features_extractor_class": Extractor, "net_arch": [128, 128]})
    old.save(tmp_path / "eski")
    model = load(str(tmp_path / "eski"), env)
    assert isinstance(model.policy, Policy)
    obs = {k: torch.zeros(1, *box.shape) for k, box in env.observation_space.spaces.items()}
    action = torch.tensor([[2, 0, 1, 1, 0]])
    a, b = old.policy.evaluate_actions(obs, action), model.policy.evaluate_actions(obs, action)
    assert torch.allclose(a[0], b[0]) and torch.allclose(a[1], b[1])
    many = {k: v.expand(20000, *v.shape[1:]) for k, v in obs.items()}
    with torch.no_grad():
        chosen, value, log_prob = model.policy(many)
        assert torch.allclose(log_prob, old.policy.evaluate_actions(many, chosen)[1], atol=1e-5)
        assert torch.allclose(value, old.policy.predict_values(many), atol=1e-5)
        for i, d in enumerate(old.policy.get_distribution(obs).distribution):
            share = torch.bincount(chosen[:, i], minlength=d.probs.shape[1]) / len(chosen)
            assert torch.allclose(share, d.probs[0], atol=0.02)
        assert torch.equal(model.policy(obs, deterministic=True)[0], old.policy(obs, deterministic=True)[0])

    def rate():
        return float(model.policy.get_distribution(obs).distribution[DASH_KEY].probs[0, 1])

    assert rate() > 0.3
    tune = torch.optim.Adam(model.policy.parameters(), lr=3e-3)
    for _ in range(100):
        tune.zero_grad()
        (-model.policy.evaluate_actions(obs, action)[2].mean()).backward()
        tune.step()
    assert abs(rate() - DASH_RATE) < 0.02
    jump = model.policy.get_distribution(obs).distribution[2].probs[0, 1]
    assert abs(float(jump) - 0.5) < 0.1  # öteki tuşlarda rastgelelik sürer


def test_search_finds_a_path_that_training_practises_backwards(tmp_path):
    from s301.__main__ import load_paths
    from s301.env import action_of, buttons
    from s301.search import save, search

    port = serve()
    cfgs = [EnvConfig(port=port, route=["5", "6", "7"], start_jitter=0) for _ in range(2)]
    best, start = search(cfgs, 1, 12, say=lambda _: None)
    assert best
    save(tmp_path / "yollar.json", "6", best, start)
    save(tmp_path / "yollar.json", "5", best, start)
    paths = load_paths([tmp_path / "yollar.json"])
    assert set(paths) == {"5", "6"}

    env = make(port, route=["6", "7"], start_jitter=0, explore=1.0, paths={"6": paths["6"]})
    env.reset(seed=0)
    env.reset()
    parts = -(-len(best.keys) // 10)
    env._results["6"] = {-1 - i: (0.0, 30.0) if i < parts - 2 else (15.0, 30.0) for i in range(parts)}
    begun, empty = [], 0
    for _ in range(300):
        env.reset()
        assert not env.state.dead
        if env._begun < 0:
            begun.append(-1 - env._begun)
            empty += env.state.dashes == 0
    assert 170 < len(begun) < 250  # kalanı yine haritadan seçilen yerlerden başlar
    assert np.mean(np.array(begun) >= parts - 2) > 0.5  # yarı yarıya bitirilen son parçalar öne çıkar
    assert empty  # atılma hakkı bitmiş anlardan da başlar

    env.cfg.paths["6"] = {"basla": start, "tuslar": [buttons([2, 0, 0, 0, 0])] * 300}  # dikene koşar
    for _ in range(30):
        env.reset()
        assert not env.state.dead
    assert not env.cfg.paths  # tutmayan yol bırakılır, eğitim sürer
    env.cfg.paths = {"6": paths["6"]}

    # Yol, üst üste ikinci kez açılan odada oynatılır. Bir iki kez tutmaması yolu bıraktırmaz
    calls, reset, replay = [], env.game.reset, env._replay
    env.game.reset = lambda *a: calls.append("reset") or reset(*a)
    env._replay = lambda keys: calls.append("yol") or (calls.count("yol") > 2 and replay(keys))
    while "yol" not in calls:
        calls.clear()
        env.reset()
    assert calls == ["reset"] + ["reset", "yol"] * 3
    assert env.cfg.paths
    env.game.reset, env._replay = reset, replay

    # Yolun ortasından başlayınca kalan tuşlar odayı bitirir
    env.reset()
    env.cfg.paths["6"]["tuslar"] = best.keys
    _, env.state = env.game.reset(1, 0, "6", tuple(start))
    half = len(best.keys) // 2
    env._replay(best.keys[:half])
    env._enter(env.room)
    for bits in best.keys[half:]:
        assert buttons(action_of(bits)) == bits
        _, _, done, _, info = env.step(action_of(bits))
        if done:
            break
    assert info["is_success"]
    env.close()


def test_reaching_a_crystal_in_the_air_counts_as_a_leap(port):
    env = make(port, route=["6", "7"], start_jitter=0, reward=Reward(tile=0, frame_new=0, leap=0.8))
    env.reset(seed=0)
    env.learned = False
    env.state.ground, env.state.st = False, 0
    env.leaping, env.refilled = True, True
    env.dist = env.firm - 5
    assert env._leap() == 0.8
    env.leaping, env.dist = True, env.firm - 5
    assert env._leap() == 0  # denemede bir kez
    assert env._novelty() == 0  # yeni yer ödülü kapalı
    env.close()


def test_guided_distance_follows_the_shown_way():
    # Çıkış sağda, ama gösterilen yol önce sola, yukarı, sonra üstten sağa gidiyor
    tiles = ["." * 20] * 12
    tiles = ["".join("1" if r == 11 else "0" for _ in row) for r, row in enumerate(tiles)]
    room = c.Room("a", 0, 0, 160, 96, tiles, [(84, 88)], [{"name": "b", "x": 160, "y": 0, "w": 80, "h": 96}], [])
    points = [(84, 86), (12, 86), (12, 14), (156, 14)]
    field = guided_field(room, "b", points)
    way = [field[int((y - 6) // 8), int(x // 8)] for x, y in points]
    assert way == sorted(way, reverse=True)
    assert field[10, 5] < field[10, 10] < field[10, 13]  # yolun başında sağa gitmek ilerleme sayılmaz
    assert field[1, 19] < 1
    assert np.isinf(field[11]).all()


def test_guided_distance_leads_to_the_switches_before_the_closed_door(port):
    # Yol sağdaki düğmeye gidip çıkışın olduğu sola dönüyor. Kapı kapalıyken çıkışın önü yakın sayılmaz
    tiles = ["".join("1" if r == 11 else "0" for _ in range(20)) for r in range(12)]
    room = c.Room("a", 0, 0, 160, 96, tiles, [(20, 88)], [{"name": "b", "x": -80, "y": 0, "w": 80, "h": 96}], [])
    points, switch = [(36, 86), (148, 86), (148, 14), (4, 14)], (148, 80)
    shut, opened = guided_field(room, "b", points, (switch,)), guided_field(room, "b", points, (), (switch,))
    assert shut[1, 0] > shut[10, 4] > shut[10, 17]
    assert opened[1, 0] < 1 and abs(opened[9, 18] - shut[9, 18]) < 2  # düğmeye değince uzaklık sıçramaz
    plain, far = guided_field(room, "b", points), guided_field(room, "b", points, ((80, 300),))
    assert (far == plain).all()  # yoldan uzaktaki iş beklenmez
    # Yol düğmenin 3 karo altından geçiyorsa önce düğmeye çıkılır, sonra yola dönülür
    aside = guided_field(room, "b", points, ((84, 58),))
    assert aside[6, 10] < aside[8, 10] < aside[10, 10] < aside[10, 5] and aside[10, 14] > aside[10, 10]

    env = make(port, start_jitter=0)
    env.reset(seed=0)
    asked = []
    env.cfg.guides[env.cfg.route[env.leg]] = [(x + env.room.x, y + env.room.y) for x, y in points]
    here = env.game.room()
    spot = [c.GOAL, here.x + 140, here.y + 72, 16, 16, 0, 0, 1]
    env.game.room = lambda: asked.append(1) or c.Room(**{**vars(here), "entities": [spot]})
    env.state.goals = 1
    first = env._distance()
    env._distance()
    assert len(asked) == 1 and env._goals_left == ((here.x + 148, here.y + 80),)
    env.state.goals = 0
    env._distance()
    assert env._goals_left == () and np.isfinite(first)
    env.close()


def test_rooms_can_be_visited_twice_and_the_mirror_is_a_target(port):
    env = make(port, route=["5", "5#2", "6"], start_jitter=0, guides={"5": [(1290, 48), (1500, 48)], "5#2": [(1500, 48), (1590, 48)]})
    env.set_legs([1.0, 0.0], [False, False])
    env.reset(seed=0)
    assert not env.state.dream and env.state.x < 1300
    done = False
    while not done:
        *_, done, _, info = env.step([2, 0, 0, 0, 0])
    assert info["is_success"] and info["room"] == "5" and env.state.dream
    env.set_legs([0.0, 1.0], [False, False])
    env.reset()
    assert env.state.dream and env.state.x == 1500
    done = False
    while not done:
        *_, done, _, info = env.step([2, 0, 0, 0, 0])
    assert info["is_success"] and info["room"] == "5#2" and env.state.room == "6"
    env.close()


def test_shown_ways_are_read_visit_by_visit(tmp_path):
    from s301.__main__ import load_guides

    file = tmp_path / "yol.json"
    file.write_text('{"bolum": 2, "ziyaretler": [{"oda": "0", "noktalar": [[1, 2]]}, {"oda": "1", "noktalar": [[3, 4]]},'
                    '{"oda": "0", "noktalar": [[5, 6]]}]}', encoding="utf-8")
    assert load_guides([file], 2) == {"0": [[1, 2]], "1": [[3, 4]], "0#2": [[5, 6]]}
    assert set(load_guides([file], 1)) == {"2:0", "2:1", "2:0#2"}
    assert load_guides(None, 1) == {}


def test_one_route_covers_several_chapters(port, tmp_path):
    from s301.__main__ import load_paths

    env = make(port, route=["1", "7", c.FINISH, "2:5", "2:6"], start_jitter=0)
    opened, reset = [], env.game.reset
    env.game.reset = lambda *a: opened.append((a[0], a[2], a[6])) or reset(*a)
    assert env.legs == [0, 1, 3]
    env.set_legs([0.0, 0.0, 1.0], [True, True, False])
    env.reset(seed=0)
    assert opened == [(2, "5", [])] and env.learned is False  # önceki bölümün odaları geçilmiş sayılmaz
    done = False
    while not done:
        *_, done, _, info = env.step([2, 0, 0, 0, 0])
    assert info["is_success"] and info["room"] == "2:5"
    env.close()

    (tmp_path / "a.json").write_text('{"5": 1}', encoding="utf-8")
    (tmp_path / "b.json").write_text('{"5": 2}', encoding="utf-8")
    assert load_paths([str(tmp_path / "a.json"), f"2:{tmp_path / 'b.json'}"]) == {"5": 1, "2:5": 2}


def test_games_stay_in_a_chapter_for_a_while(port):
    env = make(port, route=["5", "6", c.FINISH, "2:5", "2:6"], start_jitter=0)
    env.set_legs([1.0, 1.0, 2.0], [True, True, False])
    env.reset(seed=0)
    legs = [env._pick_leg() for _ in range(6000)]
    second = np.array(legs) == 3
    assert np.abs(np.diff(second.astype(int))).sum() <= 6000 / 30
    assert 0.35 < second.mean() < 0.65
    env.close()


def test_rooms_that_got_worse_keep_their_share():
    from s301.progress import Progress

    p = Progress([*"abcdefghijklmnopqrstuvwxyz"], 0.7, legs=26)
    p._init_callback()
    for room in p.rooms:
        p.recent[room].extend([(True, 0)] * 100)
        p._learned(room)
    p.recent["b"].extend([(False, 9)] * 40)  # öğrenilmişti, geriledi
    p.recent["y"].extend([(False, 9)] * 100)
    sent = []
    p.unlock, p.model = 0.7, type("M", (), {"get_env": lambda _: type("E", (), {"env_method": lambda _, *a: sent.append(a)})()})()
    p._share()
    _, weights, learned = sent[0]
    assert weights[1] == pytest.approx(0.55) and learned[1]
    assert not learned[24]
    fine = sum(w for i, w in enumerate(weights) if i not in (1, 24))
    assert fine <= 2 * weights[24] + 1e-6


def test_no_room_opens_while_an_old_one_gets_worse():
    from s301.progress import Progress

    p = Progress(["a", "b", "c", "d"], 0.7, legs=2)
    p._init_callback()
    p.opened, p.num_timesteps, p._protect = 0, 5, lambda: None
    p._share = lambda: None
    p.model = type("M", (), {"logger": type("L", (), {"record": lambda *_: None})()})()
    p.recent["a"].extend([(True, 0)] * 100)
    p._learned("a")
    p.recent["b"].extend([(True, 0)] * 100)
    p.recent["a"].extend([(False, 9)] * 40)
    p._on_rollout_end()
    assert p.legs == 2
    p.recent["a"].extend([(True, 0)] * 100)
    p._on_rollout_end()
    assert p.legs == 3


def test_rooms_are_also_entered_running_from_the_room_before(port):
    env = make(port, route=["5", "6", "7"], start_jitter=0, flow=1.0)
    env.set_legs([0.0, 1.0], [True, False])
    resets, reset = [], env.game.reset
    env.game.reset = lambda *a: resets.append(a[2]) or reset(*a)
    env.reset(seed=0)
    assert env.cfg.route[env.leg] == "5" and env.learned
    done = False
    while not done:
        *_, done, _, info = env.step([2, 0, 0, 0, 0])
    assert info["is_success"] and info["room"] == "5" and not info["flowed"]
    opened = len(resets)
    obs, _ = env.reset()
    assert len(resets) == opened  # oyun sıfırlanmadı, hız korundu
    assert env.state.room == "6" and env.state.vx > 60 and env.learned is False
    assert env.observation_space.contains(obs) and env.dist > 0
    *_, info = env.step([2, 0, 0, 0, 0])
    assert info["flowed"] and info["from_start"] and info["room"] == "6"
    done = False
    while not done:
        *_, done, _, info = env.step([2, 0, 0, 0, 0])
    assert not info["is_success"]
    env.reset()
    assert len(resets) == opened + 1 and resets[-1] == "5"  # ölünce yeniden baştan
    env.set_legs([0.0, 1.0], [False, False])
    env.reset()
    env.reset()
    assert env.cfg.route[env.leg] == "6"  # önceki oda öğrenilmemişse oradan girilmez
    env.close()


def test_watching_goes_on_from_the_room_where_it_died(port, monkeypatch, capsys):
    from s301 import __main__ as cli, model

    class Runner:
        tries = 0

        def predict(self, obs, deterministic):
            # 6. odada ilk seferinde dikene koşar, sonra atlayıp geçer
            if env[0].cfg.route[env[0].leg] != "6":
                return np.array([2, 0, 0, 0, 0]), None
            if env[0].room_frames == 0:
                Runner.tries += 1
            if Runner.tries == 1:
                return np.array([2, 0, 0, 0, 0]), None
            n = env[0].room_frames // 4
            keys = [[2, 0, 0, 0, 0]] * 2 + [[2, 0, 1, 0, 0]] * 4 + [[2, 1, 0, 1, 1]]
            return np.array(keys[n] if n < len(keys) else [2, 1, n % 6 < 3, 0, n < 14]), None

    env = []
    monkeypatch.setattr(model, "load", lambda _: Runner())
    monkeypatch.setattr(cli, "open_env", lambda cfg, _: env.append(CelesteEnv(cfg)) or env[0])
    monkeypatch.setattr(sys, "argv", ["s301", "watch", "x.zip", "--route", "5,6,7", "--port", str(port), "--speed", "50", "--runs", "1"])
    cli.main()
    out = capsys.readouterr().out
    assert "  6: öldü" in out and "Bitti" in out and out.count("  5: ") == 1


def test_two_chapter_models_become_one(port, tmp_path, monkeypatch):
    from argparse import Namespace

    import torch
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv

    from s301 import merge
    from s301.model import Extractor, Policy, load

    torch.set_num_threads(1)
    torch.manual_seed(0)
    monkeypatch.setattr(merge, "ROLLOUT", 64)
    monkeypatch.setattr(merge, "BATCH", 64)
    route = ["7", c.FINISH, "2:5", "2:6"]
    envs = DummyVecEnv([lambda: make(serve(), route=route, max_frames=120, flow=0.5) for _ in range(2)])
    files = []
    for name, way in (("bir", 2), ("iki", 1)):  # 1. bölümün öğretmeni sağa, 2. bölümünki sola gider
        teacher = PPO(Policy, envs, n_steps=8, batch_size=8, device="cpu",
                      policy_kwargs={"features_extractor_class": Extractor, "net_arch": [128, 128]})
        with torch.no_grad():
            teacher.policy.action_net.bias[way] += 6
        teacher.save(tmp_path / name)
        files.append(str(tmp_path / f"{name}.zip"))
    args = Namespace(route=",".join(route), area=1, teachers=[f"1={files[0]}", f"2={files[1]}"], resume=files[0],
                     device="cpu", steps=3000, learning_rate=1e-3, seed=0, first_step=None)
    merge.merge(args, envs, tmp_path)
    one = load(str(tmp_path / "son.zip"))
    for leg, way in ((0, 2), (1, 1)):
        envs.env_method("set_legs", [float(i == leg) for i in range(2)], [True] * 2)
        policies = one.policy.get_distribution(one.policy.obs_to_tensor(envs.reset())[0]).distribution
        assert (policies[0].probs[:, way] > 0.8).all()
    assert args.first_step == one.num_timesteps >= 3000

    args.teachers = args.teachers[:1]
    with pytest.raises(SystemExit, match="2"):
        merge.merge(args, envs, tmp_path)
    envs.close()


def test_a_forgotten_dash_comes_back_when_the_room_drags_on(port):
    import torch
    from stable_baselines3 import PPO
    from s301.model import DASH_FLOOR, DASH_KEY, TIME, Extractor, Policy

    torch.set_num_threads(1)
    torch.manual_seed(0)
    env = make(port, start_jitter=0)
    env.reset(seed=0)
    env.room_frames = env.limit * 0.75
    assert env._obs()["vec"][TIME] == 0.75
    policy = PPO(Policy, env, n_steps=8, batch_size=8, device="cpu",
                 policy_kwargs={"features_extractor_class": Extractor, "net_arch": [128, 128]}).policy
    with torch.no_grad():
        policy.action_net.bias[9] -= 12  # atılma tuşu
    obs = {k: torch.zeros(20000, *box.shape) for k, box in env.observation_space.spaces.items()}

    def dashes():
        with torch.no_grad():
            chosen, _, log_prob = policy(obs)
            assert torch.allclose(log_prob, policy.evaluate_actions(obs, chosen)[1], atol=1e-4)
        return chosen[:, DASH_KEY].float().mean()

    assert dashes() == 0
    obs["vec"][:, TIME] = 0.75
    assert abs(dashes() - DASH_FLOOR) < 0.002
    few = {k: v[:4] for k, v in obs.items()}

    def raised_by(good: float, entropy: float = 0.0) -> float:
        """Tek bir eğitim adımının atılma tuşunun ağırlığını ne kadar yükselttiği."""
        policy.zero_grad()
        actions = torch.zeros(4, 5, dtype=torch.long)
        actions[:, DASH_KEY] = 1
        _, log_prob, chance = policy.evaluate_actions(few, actions)
        (-good * log_prob - entropy * chance).mean().backward()
        return -float(policy.action_net.bias.grad[9])

    assert raised_by(1.0) > 0.9  # işe yarayan atılma öğrenilir
    assert raised_by(-1.0) == 0  # yaramayan, olasılığı daha da gömmez
    assert raised_by(0.0, 1.0) > 0.04  # teşvik sıfıra yakınken de çeker
    env.close()


def test_keys_and_talks_are_carried_from_room_to_room(port, tmp_path):
    import json

    from s301.__main__ import load_story

    file = tmp_path / "yol.json"
    file.write_text(json.dumps({"bolum": 3, "ziyaretler": [
        {"oda": "a", "noktalar": [[1, 2]], "sonraya": []},
        {"oda": "a", "noktalar": [[3, 4]], "yapilmis": ["elde:a"], "sonraya": [[50, 60]]},
        {"oda": "b", "noktalar": [[5, 6]], "basla": [7, 8]}]}), encoding="utf-8")
    assert load_story([file], 3) == ({"a#2": ["elde:a"]}, {"a": [], "a#2": [[50, 60]]}, {"b": (7, 8)})
    assert load_story([file], 1)[0] == {"3:a#2": ["elde:a"]}
    assert load_story(None, 1) == ({}, {}, {})

    env = make(port, route=["1", "2", "3"], start_jitter=0)
    opened, reset = [], env.game.reset
    env.game.reset = lambda *a: opened.append(a[6]) or reset(*a)
    env.cfg.deeds["2"] = ["elde:1"]
    env.set_legs([0.0, 1.0], [False, False])
    env.reset(seed=0)
    assert opened[-1] == ["1", "+elde:1"]

    # Alınmamış anahtarla sıradaki odaya geçmek odayı bitirmez
    env.leg = 0
    env.state.room = "2"
    env._goals_left = ((50, 60),)
    assert env._reached(env.state)
    env.cfg.tasks["1"] = []
    assert not env._reached(env.state)
    env._goals_left = ()
    assert env._reached(env.state)
    env.cfg.tasks["1"] = [(50, 60)]
    assert not env._needed("1", (52, 60)) and env._needed("1", (90, 60)) and env._needed("2", (52, 60))
    env.close()


def test_a_door_without_a_spawn_starts_on_the_ground_of_the_shown_way(port):
    env = make(port, route=["x", "a", "b"], start_jitter=0)
    env.leg = 1
    tiles = ["".join("1" if r == 11 or (r == 5 and k > 20) else "0" for k in range(30)) for r in range(12)]
    here = c.Room("a", 0, 0, 240, 96, tiles, [(20, 88)], [], [])
    env.cfg.guides["a"] = [(150, 20), (170, 34), (190, 36), (40, 86)]
    assert env._entry(here) == (172, 40)  # sağ üstteki kapıdan girilir, sol alttaki doğuş yeri uzak
    here.entities.append([c.SOLID, 160, 0, 80, 40, 0, 0, 1])  # kapıyı örten blok: altındaki zemin aranır
    env.cfg.guides["a"] = [(150, 20), (170, 34), (150, 80), (40, 86)]
    assert env._entry(here) == (148, 88)
    env.cfg.guides["a"] = [(40, 70), (190, 36)]
    assert env._entry(here) == (20, 88)
    env.cfg.entries["a"] = (100, 88)
    assert env._entry(here) == (100, 88)
    env.close()


def test_the_other_side_of_a_solid_thing_is_not_near_the_way():
    # Yol önce alttan sağa, sonra üstten sola gelir. Aradaki yığın odanın karolarında yazmaz
    tiles = ["".join("1" if r == 23 else "0" for _ in range(20)) for r in range(24)]
    room = c.Room("a", 0, 0, 160, 192, tiles, [(4, 184)], [{"name": "b", "x": -80, "y": 0, "w": 80, "h": 16}], [])
    points, pile = [(4, 182), (156, 182), (156, 14), (4, 14)], [c.SOLID, 0, 24, 120, 104, 0, 0, 1]
    under = 17, 5
    assert guided_field(room, "b", points)[9, 5] < 30  # yığının içi üstteki yola bağlanır
    field = guided_field(room, "b", points, around=[pile])
    assert field[under] > field[22, 19] and np.isfinite(field[:23]).all()
    side = [c.SOLID, 0, 40, 160, 8, 0, 0, 1]
    assert guided_field(room, "b", points)[6, 5] < 30 < guided_field(room, "b", points, around=[side])[6, 5]


def test_a_long_way_keeps_what_was_really_walked(port):
    env = make(port, route=["1", "2"], start_jitter=0)
    env.reset(seed=0)
    env.begin, env.frames = 500.0, 0
    assert env._lost(300.0) == 200  # yol gösterilmeyen odada hepsi geri alınır
    env.cfg.guides["1"] = [(0, 0), (8, 0)]
    assert env._lost(300.0) == 40 and env._lost(480.0) == 20 and env._lost(510.0) == 0
    env.dist = 400.0
    env._track(100.0)  # yolun ilerisine düştü: ne parça geçmiş sayılır ne ödül kalır
    assert env.piece_at is None and env._lost(400.0) == 100
    env.frames = 80
    for env.dist in np.arange(398.0, 355.0, -2.0):
        env._track(2.0)
        env.frames += 4
    assert env.piece_at is not None and 80 < env.piece_at < env.frames
    assert env._lost(env.dist) == 40 + env.skipped

    # Parçayı geçtikten hemen sonra ölen sayılmaz, bir süre daha yaşayan sayılır
    remembered = []
    env._remember = remembered.append
    env._begun, stepped = -1, env.game.step
    env.game.step = lambda *a: dataclasses.replace(stepped(*a), dead=True)
    for later in (0, 100):
        env.piece_at = env.frames - later
        assert not env.step(np.zeros(5, dtype=np.int64))[4]["is_success"]
    assert remembered == [False, True]
    env.game.step = stepped
    env.close()


def test_a_way_that_crosses_itself_is_followed_in_order(port):
    from s301.navigation import guided_map

    # Yol sola gidip yukarıdan dönüyor ve kendi başladığı yerden aşağı iniyor: (100, 100) iki kez geçiliyor
    tiles = ["".join("1" if r == 29 else "0" for _ in range(40)) for r in range(30)]
    room = c.Room("a", 0, 0, 320, 240, tiles, [(100, 222)], [{"name": "b", "x": 320, "y": 0, "w": 80, "h": 240}], [])
    way = [(300, 102), (20, 102), (20, 14), (100, 14), (100, 222), (316, 222)]
    plain = guided_field(room, "b", way)
    assert plain[12, 12] < plain[2, 5]  # kesişme, yolun ilerisi sanılıyor

    env = make(port, route=["1", "2"], start_jitter=0)
    env.reset(seed=0)
    for name in ("1", "2"):
        env.cfg.guides[name] = way
    env.cfg.ordered = {"1"}
    env.room, env.cfg.route = room, ["1", "b"]
    env.state.goals, env._stage, env.dist = 0, 0, 0.0
    walked, seen = [], []
    for a, b in zip(way, way[1:]):
        for i in range(0, 100, 5):
            env.state.x, env.state.y = (a[0] + (b[0] - a[0]) * i / 100, a[1] + (b[1] - a[1]) * i / 100)
            seen.append(env._distance())
    drops = -np.diff(seen)
    assert drops.min() > -1.1 and drops.max() < 4 and seen[-1] < 5  # hiç geri gitmez, hiç atlamaz
    assert abs(seen[0] - guided_map(room, "b", way)[2]) < 2

    # Önce kesişmede durup sonra düşen deneme de ilerlemiş sayılmaz
    env._stage, (env.state.x, env.state.y) = 0, way[0]
    env._distance()
    for x in range(290, 95, -10):
        env.state.x = x
        env._distance()
    here = env._distance()
    for y in range(110, 222, 8):
        env.state.y = y
        assert env._distance() > here - 3
    env.close()


def test_found_paths_become_ordered_ways(tmp_path):
    from s301.__main__ import load_guides, load_ordered
    from s301.search import search, trace

    port = serve()
    cfgs = [EnvConfig(port=port, route=["5", "6", "7"], start_jitter=0) for _ in range(2)]
    best, start = search(cfgs, 1, 12, say=lambda _: None)
    path = {"basla": list(start), "tuslar": best.keys, "kare": best.frames}
    points = trace(cfgs[0], 1, path)
    assert points[0] == list(start) and len(points) > 5
    assert trace(cfgs[0], 1, {**path, "tuslar": best.keys[:3]}) is None

    first, second = tmp_path / "video.json", tmp_path / "sirali.json"
    first.write_text('{"bolum": 1, "ziyaretler": [{"oda": "5", "noktalar": [[1, 2]]}, {"oda": "6", "noktalar": [[3, 4]]}]}')
    second.write_text(json.dumps({"bolum": 1, "ziyaretler": [{"oda": "6", "gecis": "6", "noktalar": points, "sirali": True}]}))
    guides = load_guides([first, second], 1)
    assert guides["5"] == [[1, 2]] and guides["6"] == points and load_ordered([first, second], 1) == {"6"}

    # Yolun her yerinden başlanır, ilerleme yol boyunca kalan uzunluktur
    env = make(port, route=["6", "7"], start_jitter=0, explore=1.0, paths={"6": path}, guides=guides, ordered={"6"})
    env.reset(seed=0)
    begins, sent, step = set(), [], env.game.step
    env.game.step = lambda *a: sent.append(a) or step(*a)
    for i in range(40):
        env.reset()
        assert env._begun < 0 and not env.state.dead
        begins.add(round(env.begin))
    keys = path["tuslar"][:len(env._trails["6"])]
    sent.clear()
    results = []
    for known in (False, True):  # tek tek ve toplu oynatma aynı yere, aynı aralığa götürür
        if not known:
            env._trails.clear()
        for _ in range(2):
            room, env.state = env._open(tuple(path["basla"]))
        env._enter(room)
        assert env._replay(keys)
        env._enter(room)
        results.append((env._stage, env.begin, env.state.x, len(sent)))
        sent.clear()
    assert results[0][:3] == results[1][:3] and results[1][3] < results[0][3] == len(keys)
    assert len(begins) > 5 and max(begins) <= env._whole + 2
    env.close()


def test_found_keys_are_shown_until_the_room_is_learned(tmp_path):
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv

    from s301.imitate import Imitate
    from s301.merge import answers
    from s301.model import Extractor, Policy
    from s301.progress import Progress
    from s301.search import search

    port = serve()
    cfgs = [EnvConfig(port=port, route=["5", "6", "7"], start_jitter=0) for _ in range(2)]
    best, start = search(cfgs, 1, 12, say=lambda _: None)
    paths = {"6": {"basla": list(start), "tuslar": best.keys}}
    cfg = EnvConfig(port=serve(), route=["5", "6", "7"], paths=paths, explore=0.5)
    from stable_baselines3.common.monitor import Monitor
    envs = DummyVecEnv([lambda: Monitor(CelesteEnv(cfg), info_keywords=("is_success", "frames", "from_start"))])
    model = PPO(Policy, envs, n_steps=128, batch_size=64, seed=0, device="cpu",
                policy_kwargs={"features_extractor_class": Extractor, "net_arch": [128, 128]})
    progress = Progress(["5", "6", "7"], 0.7, legs=1)
    shown = Imitate(progress, ["5", "6"])
    shown.gather(envs)
    grid, vec, action = shown.shown["6"]
    envs.envs[0].unwrapped.cfg.paths["6"] = {**paths["6"], "tuslar": best.keys[:3]}
    assert envs.env_method("show", "6")[0] is None  # çıkışa varmayan yol örnek olmaz
    envs.envs[0].unwrapped.cfg.paths = paths
    assert len(grid) == len(vec) == len(action) == len(best.keys) and [buttons(a) for a in action] == best.keys

    def likely():
        logits = answers(model.policy, {"grid": grid.float(), "vec": vec})[0]
        parts = logits.split([3, 3, 2, 2, 2], dim=1)
        return float(np.mean([p.gather(1, action[:, i:i + 1]).exp().mean().item() for i, p in enumerate(parts)]))

    first = likely()
    model.learn(128 * 40, callback=[progress, shown])
    assert likely() > first + 0.1
    progress.legs = 2
    for room, recent in progress.recent.items():
        recent.clear()
    progress.learned.clear()
    shown.own.clear()
    shown.early = {"5", "6"}
    assert shown.wanted() == []  # kayıttan sürerken odanın durumu bilinene kadar beklenir
    progress.recent["6"].extend([(False, 9)] * 100)
    assert shown.wanted() == ["6"]
    progress.recent["6"].extend([(i < 15, 0) for i in range(100)])
    assert shown.wanted() == ["6"]  # örnekle geçmeye başladı, sürer
    progress.recent["6"].extend([(i < 60, 0) for i in range(100)])
    assert shown.wanted() == []
    progress.recent["6"].extend([(False, 9)] * 100)
    assert shown.wanted() == []  # kendi yolunu bulmuş oda sonradan düşse de örneğe dönmez
    shown.early.clear()
    shown.own.clear()
    progress.recent["6"].clear()
    assert shown.wanted() == ["6"]  # yeni açılan odada beklenmez
    shown.early = {"6"}
    progress.recent["6"].extend([(i < 15, 0) for i in range(100)])
    assert shown.wanted() == []  # baştan açık odanın kendi yolu varsa dokunulmaz
    envs.close()


def test_focus_leaves_the_known_rooms_to_a_frozen_model():
    from s301.progress import Progress

    class Env:
        def env_method(self, name, weights, learned):
            self.weights, self.known = weights, learned

    p = Progress(["a", "b", "c", "d", "e", "bitis"], 0.7, legs=2, focus=2)
    p._init_callback()
    p.model = type("Model", (), {"get_env": lambda self: env, "num_timesteps": 0})()
    env = Env()
    assert p.legs == 3 and p.learned == {"a", "b"}
    p.recent["c"].extend([(True, 0)] * 100)
    p._share()
    assert env.weights[:2] == [0, 0] and env.weights[2] > 0 and env.known == [True, True, True]


def test_focus_opens_rooms_side_by_side():
    from s301.progress import FOCUS_LIMIT, Progress

    class Env:
        def env_method(self, name, weights, learned):
            self.weights = weights

    env = Env()
    p = Progress([*"abcdefghijklmn", "bitis"], 0.7, legs=3, focus=2)
    p._init_callback()
    logger = type("Log", (), {"record": lambda *a: None})()
    p.model = type("Model", (), {"get_env": lambda self: env, "num_timesteps": 0, "logger": logger})()
    p._protect = lambda: None
    p._on_training_start()
    for _ in range(20):
        p._on_rollout_start()
        p._on_rollout_end()
    assert p.legs == 2 + FOCUS_LIMIT  # zor odalar beklenmeden, ama sınırlı sayıda açılır
    p.recent["c"].extend([(True, 0)] * 100)
    p._on_rollout_start()
    p._on_rollout_end()
    assert p.legs == 3 + FOCUS_LIMIT
    p.recent["d"].extend([(i < 72, 0) for i in range(100)])
    p._share()
    p.recent["d"].extend([(i < 48, 0) for i in range(60)])
    assert 0.55 < p._rate("d") < 0.7
    p._on_rollout_end()
    assert p.legs == 4 + FOCUS_LIMIT  # öğrenilmiş oda biraz gerileyince yeni oda yine açılır
    p.recent["d"].extend([(i < 95, 0) for i in range(100)])
    p._share()
    w = env.weights
    assert w[2] + w[3] <= sum(w[4:]) + 1e-9  # öğrenilmiş odalar yenilerden çok oynanmaz


def test_only_the_named_rooms_are_worked():
    from s301.progress import Progress

    class Env:
        def env_method(self, name, weights, learned):
            self.weights, self.known = weights, learned

    env = Env()
    p = Progress([*"abcdef", "bitis"], 0.7, legs=6, only=["c", "d"])
    p._init_callback()
    logger = type("Log", (), {"record": lambda *a: None})()
    p.model = type("Model", (), {"get_env": lambda self: env, "num_timesteps": 0, "logger": logger})()
    p._protect = lambda: None
    p._on_training_start()
    assert p.legs == 4 and p._worked() == ["c", "d"]
    assert env.weights[:2] == [0, 0] and env.known == [True, True, False, False]
    p.recent["c"].extend([(True, 0)] * 100)
    p._on_rollout_end()
    assert p.legs == 4 and 0 < env.weights[2] <= env.weights[3] / 2  # yeni oda açılmaz, süre zor odaya gider
    with pytest.raises(ValueError):
        Progress(["a", "bitis"], 0.7, only=["x"])


def test_a_finished_model_starts_with_every_room_known():
    from s301.progress import Progress

    p = Progress([*"abc", "bitis"], 0.7, legs=3, known=True)
    p._init_callback()
    assert all(p._learned(room) for room in "abc")
    p.recent["b"].extend([(i < 40, 0) for i in range(100)])
    assert not p._learned("b") and p._learned("a")


def test_a_forgotten_room_is_recovered_from_its_teacher(tmp_path):
    import torch
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv

    from s301.merge import answers
    from s301.model import Extractor, Policy
    from s301.progress import Progress
    from s301.remind import Remind

    from stable_baselines3.common.monitor import Monitor
    cfg = EnvConfig(port=serve(), route=["5", "6", "7"])
    envs = DummyVecEnv([lambda: Monitor(CelesteEnv(cfg), info_keywords=("is_success", "frames", "from_start"))])

    def new(seed):
        return PPO(Policy, envs, n_steps=256, batch_size=64, seed=seed, device="cpu", learning_rate=1e-6,
                   policy_kwargs={"features_extractor_class": Extractor, "net_arch": [128, 128]})

    teacher, model = new(1), new(0)
    with torch.no_grad():
        teacher.policy.action_net.bias += torch.tensor([0, 0, 2.0] + [0] * (len(teacher.policy.action_net.bias) - 3))
    teacher.save(tmp_path / "o.zip")
    progress = Progress(["5", "6", "7"], 0.7, legs=2, known=True)
    remind = Remind(progress, [f"5..6={tmp_path / 'o.zip'}"], 1)
    remind.weak = lambda: ["6"]
    model.learn(512, callback=[progress, remind])
    turn = remind.turn
    mine = np.isin(remind.rooms, ["6"])

    def gap(rows):
        part = {k: v[torch.as_tensor(rows)].float() for k, v in turn.items()}
        with torch.no_grad():
            goal, now = answers(teacher.policy, part)[0], answers(model.policy, part)[0]
        return float((goal.exp() * (goal - now)).sum(1).mean())

    before = gap(mine)
    for _ in range(30):
        remind._on_rollout_start()
    assert mine.any() and gap(mine) < before / 2
    remind.weak = Remind.weak.__get__(remind)
    progress.recent.clear()
    progress.recent["6"].extend([(i < 60, 0) for i in range(100)])
    progress.recent["5"].extend([(i < 90, 0) for i in range(100)])
    assert remind.weak() == ["6"]
    envs.close()


def test_focus_teachers():
    from s301.merge import assign

    rooms = ["1", "end", "2:a", "2:b", "2:c"]
    who, files = assign(rooms, ["1=x.zip", "2=y.zip", "2:b..2:c=z.zip"], 1)
    assert files == ["x.zip", "y.zip", "z.zip"] and [who[r] for r in rooms] == [0, 0, 1, 2, 2]
