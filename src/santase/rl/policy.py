"""NumPy inference for the learned policy, and the bot that plays with it.

Weights are an .npz with arrays w0, b0, w1, b1, ... for the shared trunk (ReLU), then
policy_w, policy_b and value_w, value_b for the two heads.
"""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np

from santase.bots.knowledge import Knowledge, infer
from santase.bots.mcts import solve_exhausted
from santase.engine import Action, Declare, Observation
from santase.engine.state import WIN_THRESHOLD
from santase.rl.encoding import ACTION_INDEX, ACTIONS, BoolArray, FloatArray, encode, legal_mask


class NumpyPolicy:
    def __init__(self, weights: dict[str, FloatArray]) -> None:
        trunk = sorted((k for k in weights if k.startswith("w")), key=lambda k: int(k[1:]))
        self.layers = [(weights[w], weights["b" + w[1:]]) for w in trunk]
        self.policy = (weights["policy_w"], weights["policy_b"])
        self.value = (weights["value_w"], weights["value_b"])

    @staticmethod
    def load(path: str | Path) -> NumpyPolicy:
        with np.load(path) as data:
            return NumpyPolicy({k: data[k].astype(np.float32) for k in data.files})

    def forward(self, x: FloatArray) -> tuple[FloatArray, FloatArray]:
        """Logits and values for a batch (or a single vector) of encoded observations."""
        h = x
        for w, b in self.layers:
            h = np.maximum(h @ w + b, 0.0)
        return h @ self.policy[0] + self.policy[1], (h @ self.value[0] + self.value[1])[..., 0]


def sensible_mask(obs: Observation, knowledge: Knowledge) -> BoolArray:
    """Legal actions minus a wrong "out", which is never better than playing on."""
    mask = legal_mask(obs)
    if knowledge.points(obs.player) < WIN_THRESHOLD:
        mask[ACTION_INDEX[Declare()]] = False
    return mask


def masked_logits(logits: FloatArray, mask: BoolArray) -> FloatArray:
    return np.where(mask, logits, -1e9).astype(np.float32)


class PolicyBot:
    """Plays the policy greedily (argmax), or samples from it when `sample` is set.

    Once the talon is exhausted nothing is hidden, so with `solve_endgame` the exact solver
    plays instead of the network, as the search bots do.
    """

    def __init__(
        self,
        policy: NumpyPolicy,
        name: str = "policy",
        sample: bool = False,
        solve_endgame: bool = True,
    ) -> None:
        self.policy = policy
        self.name = name
        self.sample = sample
        self.solve_endgame = solve_endgame

    def act(self, obs: Observation, rng: random.Random) -> Action:
        if self.solve_endgame and len(obs.legal_actions) > 1:
            solved = solve_exhausted(obs, rng)
            if solved is not None:
                return solved
        knowledge = infer(obs)
        mask = sensible_mask(obs, knowledge)
        logits, _ = self.policy.forward(encode(obs, knowledge))
        logits = masked_logits(logits, mask)
        if not self.sample:
            return ACTIONS[int(np.argmax(logits))]
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        return ACTIONS[rng.choices(range(len(ACTIONS)), weights=probs.tolist())[0]]
