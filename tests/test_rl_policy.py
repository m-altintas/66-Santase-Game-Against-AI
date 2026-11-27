"""NumPy policy: parity with PyTorch, export round trip, and the bot."""

import random
from pathlib import Path

import numpy as np
import pytest
from bot_utils import random_states

from santase.engine import Declare, observe
from santase.rl.encoding import OBS_SIZE, encode
from santase.rl.policy import NumpyPolicy, PolicyBot

torch = pytest.importorskip("torch")
from santase.rl.train import Net, export, to_numpy  # noqa: E402


def test_numpy_forward_matches_torch(tmp_path: Path) -> None:
    torch.manual_seed(0)
    net = Net()
    x = torch.rand(64, OBS_SIZE)
    with torch.no_grad():
        logits, value = net(x)
    export(net, tmp_path / "m.npz")
    np_logits, np_value = NumpyPolicy.load(tmp_path / "m.npz").forward(x.numpy())
    assert np.allclose(np_logits, logits.numpy(), atol=1e-5)
    assert np.allclose(np_value, value.numpy(), atol=1e-5)


def test_policy_bot_plays_legal_and_never_concedes() -> None:
    torch.manual_seed(1)
    bot = PolicyBot(NumpyPolicy(to_numpy(Net())), sample=True)
    for seed in range(5):
        for state in random_states(seed):
            if state.is_over:
                continue
            obs = observe(state, state.turn)
            action = bot.act(obs, random.Random(seed))
            assert action in obs.legal_actions
            if action == Declare():
                assert state.card_points(state.turn) >= 66
    assert encode(observe(random_states(0)[0], 0)).shape == (OBS_SIZE,)
