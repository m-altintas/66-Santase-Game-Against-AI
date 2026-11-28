"""PPO trainer: batch invariants, the exhausted-endgame hand-off and a tiny end-to-end run."""

import math
import random
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
from santase.engine import new_deal, step  # noqa: E402
from santase.rl.encoding import N_ACTIONS  # noqa: E402
from santase.rl.policy import NumpyPolicy  # noqa: E402
from santase.rl.train import Config, Net, Trainer, _finish, to_numpy  # noqa: E402

TINY = Config(
    iterations=2,
    envs=4,
    steps_per_iteration=64,
    minibatch=32,
    eval_every=1,
    eval_deals=2,
    anchor="greedy",
    anchor_every=2,
    anchor_deals=1,
    workers=1,
    snapshot_every=1,
)


def test_collect_returns_consistent_batches(tmp_path: Path) -> None:
    trainer = Trainer(TINY, tmp_path)
    try:
        batch = trainer.collect()
    finally:
        trainer.pool.shutdown()
    n = len(batch["action"])
    assert n > 0
    assert batch["obs"].shape[0] == batch["mask"].shape[0] == n
    assert batch["mask"].shape[1] == N_ACTIONS
    assert batch["mask"][np.arange(n), batch["action"]].all()  # every action was legal
    assert np.isfinite(batch["ret"]).all() and np.isfinite(batch["adv"]).all()
    assert (batch["logp"] <= 0).all()


def test_finish_plays_an_exhausted_deal_to_the_end() -> None:
    rng = random.Random(3)
    state = new_deal("finish", 0)
    from santase.engine import Close, Declare, legal_actions

    while state.talon:
        state = step(
            state, rng.choice([a for a in legal_actions(state) if a not in (Declare(), Close())])
        )
        if state.is_over:
            pytest.skip("deal ended before the talon ran out")
    for seats in (("learner", "learner"), ("learner", "greedy"), ("random", "past")):
        final = _finish(state, seats, "greedy", 7)
        assert final.is_over


def test_run_writes_a_loadable_model(tmp_path: Path) -> None:
    Trainer(TINY, tmp_path / "run").run()
    out = tmp_path / "run"
    for name in ("config.json", "metrics.csv", "model.npz", "model.pt", "checkpoint-0001.npz"):
        assert (out / name).exists(), name
    rows = (out / "metrics.csv").read_text().strip().splitlines()
    assert len(rows) == 3 and "win_vs_anchor" in rows[0]
    assert rows[-1].split(",")[-2] != ""  # the anchor evaluation ran on the last iteration
    NumpyPolicy.load(out / "model.npz")


def test_numpy_policy_orders_many_trunk_layers() -> None:
    net = Net(hidden=tuple([8] * 11))
    weights = to_numpy(net)
    x = torch.rand(3, 185)
    with torch.no_grad():
        logits, _ = net(x)
    np_logits, _ = NumpyPolicy(weights).forward(x.numpy())
    assert np.allclose(np_logits, logits.numpy(), atol=1e-5)
    assert not math.isnan(float(np_logits.sum()))
