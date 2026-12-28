"""Oyuncunun çevresini ve durumunu tek bir özellik vektörüne çeviren ağ."""

import torch
from stable_baselines3 import PPO
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor
from torch import nn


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
    old = PPO.load(path, device=device)
    if env is None or old.observation_space == env.observation_space:
        if env is not None:
            old = PPO.load(path, env=env, device=device)
        return old
    model = PPO(
        "MultiInputPolicy", env, n_steps=old.n_steps, batch_size=old.batch_size, n_epochs=old.n_epochs,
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
