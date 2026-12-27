"""Oyuncunun çevresini ve durumunu tek bir özellik vektörüne çeviren ağ."""

import torch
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
