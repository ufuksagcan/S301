"""Oyuncunun çevresini ve durumunu tek bir özellik vektörüne çeviren ağ."""

import math

import torch
from stable_baselines3 import PPO
from stable_baselines3.common.policies import MultiInputActorCriticPolicy
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor
from torch import nn


DASH_KEY = 3  # hareketteki atılma tuşunun yeri
DASH_RATE = 0.05  # kararsızken atılma tuşuna basma olasılığı. Saniyede 15 karar var
DASH_FLOOR = 0.005  # oda uzadıysa eğitimde atılma tuşuna en az bu olasılıkla basılır
LATE = 0.5  # odanın süresinin bu kadarı geçtiyse oda uzamıştır
TIME = 20  # odada geçen sürenin `vec` içindeki yeri


class Policy(MultiInputActorCriticPolicy):
    """Rastgeleliği teşvik ederken atılma tuşunu ayrı tutar.

    Rastgelelik ödülü iki seçenekli bir tuşu kararsızken yarı yarıya basmaya iter. Atılma tek
    kullanımlık olduğu için hak daha odanın başında harcanıyor ve havada zamanında atılmak hiç
    denenemiyordu. Bu tuşta teşvik en çok, basma olasılığı `DASH_RATE` iken verilir. Atılmanın
    işe yaradığı yerde model bitirme ödülü sayesinde yine basar.

    Olasılık bir kez sıfıra inerse model atılmayı hiç denemez, işe yaradığını da göremez. İki önlem var:
    teşvik sıfıra yakınken de çeker, odada uzun süre takılan model de ara sıra atılır. İkincisi yalnızca
    eğitimdedir, ölçümde ve izlemede yoktur.
    """

    def _lift(self, logits, obs):
        """Oda uzadıysa atılma tuşunun olasılığını tabana çeker. Taban etkinken eğitim onu ancak yükseltebilir."""
        no = int(sum(self.action_space.nvec[:DASH_KEY]))
        floor = math.log(DASH_FLOOR / (1 - DASH_FLOOR))
        gap = (logits[:, no + 1] - logits[:, no]).detach()
        low = (gap < floor) & (obs["vec"][:, TIME] > LATE)
        if not low.any():
            return logits
        lifted = logits.clone()
        lifted[:, no + 1] = logits[:, no + 1] + torch.where(low, floor - gap, torch.zeros_like(gap))
        if lifted.requires_grad:
            def only_up(grad):
                grad = grad.clone()
                grad[:, no + 1] = torch.where(low, grad[:, no + 1].clamp(max=0), grad[:, no + 1])
                grad[:, no] = torch.where(low, grad[:, no].clamp(min=0), grad[:, no])
                return grad
            lifted.register_hook(only_up)
        return lifted

    def forward(self, obs, deterministic: bool = False):
        """Eğitim sırasında hareket seçer.

        Üst sınıf her tuş için ayrı bir dağılım nesnesi kurar, sekiz oyunda bu ağın kendisinden uzun
        sürüyor. Burada bütün tuşlar tek dizide seçilir, olasılıklar aynıdır.
        """
        latent_pi, latent_vf = self.mlp_extractor(self.features_extractor(obs))
        logits = self._lift(self.action_net(latent_pi), obs)
        if not hasattr(self, "_slots"):
            sizes = self.action_space.nvec
            self._slots = (len(sizes), int(max(sizes))), torch.cat(
                [torch.arange(n) + i * int(max(sizes)) for i, n in enumerate(sizes)])
        (keys, widest), slots = self._slots
        table = logits.new_full((len(logits), keys * widest), -1e9)
        table[:, slots] = logits
        table = table.view(-1, keys, widest).log_softmax(-1)
        noise = 0 if deterministic else -torch.empty_like(table).exponential_().log()  # Gumbel: en büyüğü örnektir
        actions = (table + noise).argmax(-1)
        log_prob = table.gather(-1, actions.unsqueeze(-1)).squeeze(-1).sum(-1)
        return actions, self.value_net(latent_vf), log_prob

    def evaluate_actions(self, obs, actions):
        latent_pi, latent_vf = self.mlp_extractor(self.extract_features(obs))
        logits = self.action_net(latent_pi)
        choices = self.action_dist.proba_distribution(action_logits=self._lift(logits, obs))
        no = int(sum(self.action_space.nvec[:DASH_KEY]))
        dash = logits[:, no:no + 2].log_softmax(-1)  # logaritması alınmış olasılıklar
        usual = dash.new_tensor([math.log(1 - DASH_RATE), math.log(DASH_RATE)])
        # Tuşa az basılıyorsa ters yönden ölçülür: bu ölçünün çekişi olasılık sıfıra inince kaybolmaz
        surprise = torch.where(dash[:, 1] < usual[1], (usual.exp() * (usual - dash)).sum(-1), (dash.exp() * (dash - usual)).sum(-1))
        entropy = choices.entropy() - choices.distribution[DASH_KEY].entropy() - surprise
        return self.value_net(latent_vf), choices.log_prob(actions), entropy


class Extractor(BaseFeaturesExtractor):
    def __init__(self, observation_space, features_dim: int = 192):
        super().__init__(observation_space, features_dim)
        channels, size, _ = observation_space["grid"].shape
        self.grid = nn.Sequential(
            nn.Conv2d(channels, 16, 3, stride=2, padding=1), nn.ReLU(),
            nn.Conv2d(16, 32, 3, stride=2, padding=1), nn.ReLU(),
            nn.Flatten(),
        )
        with torch.no_grad():
            flat = self.grid(torch.zeros(1, channels, size, size)).shape[1]
        self.join = nn.Sequential(nn.Linear(flat + observation_space["vec"].shape[0], features_dim), nn.ReLU())

    def forward(self, obs):
        return self.join(torch.cat([self.grid(obs["grid"]), obs["vec"]], dim=1))


def load(path: str, env=None, device: str = "cpu") -> PPO:
    """Modeli yükler. Gözlem sonradan büyüdüyse öğrendiklerini koruyarak yeni ağa taşır.

    Yeni kanallar ve özellikler gözlemin sonuna eklenir. Onlara bağlı ağırlıklar sıfırdan başlar,
    bu yüzden taşınan model ilk anda eskisiyle aynı hareketleri yapar.
    """
    kinds = {"policy_class": Policy}  # eski kayıtların ağı aynıdır, yalnızca eğitimi değişir
    old = PPO.load(path, device=device, custom_objects=kinds)
    if env is None or old.observation_space == env.observation_space:
        if env is not None:
            old = PPO.load(path, env=env, device=device, custom_objects=kinds)
        return old
    model = PPO(
        Policy, env, n_steps=old.n_steps, batch_size=old.batch_size, n_epochs=old.n_epochs,
        learning_rate=old.learning_rate, gamma=old.gamma, ent_coef=old.ent_coef, seed=old.seed,
        device=device, verbose=old.verbose, policy_kwargs=old.policy_kwargs,
    )
    weights = model.policy.state_dict()
    for name, value in old.policy.state_dict().items():
        if weights[name].shape != value.shape:
            grown = torch.zeros_like(weights[name])
            grown[tuple(slice(n) for n in value.shape)] = value
            value = grown
        weights[name] = value
    model.policy.load_state_dict(weights)
    model.num_timesteps = old.num_timesteps
    return model
