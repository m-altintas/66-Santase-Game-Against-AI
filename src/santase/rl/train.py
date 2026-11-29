"""PPO self-play training with action masking and a league of past checkpoints.

    python -m santase.rl.train --iterations 300 --init runs/v2/model.pt --out runs/v3

One episode is one deal; the reward is the signed game points of the deal divided by 3, given
at the end. Once the talon is exhausted the exact solver plays for the policy seats and those moves
are not trained on, so the network only learns the hidden-information part of the deal.
The learner plays both seats against itself, or one seat against a past
checkpoint, the greedy bot, the random bot or a search anchor (cheap ISMCTS). Anchor moves run
in a process pool because they cost tens of milliseconds each.
"""

from __future__ import annotations

import argparse
import csv
import json
import multiprocessing
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import torch
from torch import nn

from santase.bots import GreedyBot, RandomBot, make_bot
from santase.bots.base import Bot
from santase.bots.endgame import EndgameSolver, outcome_value
from santase.bots.knowledge import infer
from santase.engine import (
    Action,
    DealState,
    Observation,
    legal_actions,
    new_deal,
    observe,
    step,
)
from santase.rl.encoding import ACTIONS, N_ACTIONS, OBS_SIZE, encode
from santase.rl.policy import NumpyPolicy, PolicyBot, sensible_mask

HIDDEN = (256, 256)


class Net(nn.Module):
    def __init__(self, hidden: tuple[int, ...] = HIDDEN) -> None:
        super().__init__()
        layers: list[nn.Module] = []
        size = OBS_SIZE
        for width in hidden:
            layers += [nn.Linear(size, width), nn.ReLU()]
            size = width
        self.trunk = nn.Sequential(*layers)
        self.policy = nn.Linear(size, N_ACTIONS)
        self.value = nn.Linear(size, 1)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = self.trunk(x)
        return self.policy(h), self.value(h).squeeze(-1)


def to_numpy(net: Net) -> dict[str, np.ndarray]:
    weights: dict[str, np.ndarray] = {}
    linears = [m for m in net.trunk if isinstance(m, nn.Linear)]
    for i, layer in enumerate(linears):
        weights[f"w{i}"] = layer.weight.detach().numpy().T.copy()
        weights[f"b{i}"] = layer.bias.detach().numpy().copy()
    weights["policy_w"] = net.policy.weight.detach().numpy().T.copy()
    weights["policy_b"] = net.policy.bias.detach().numpy().copy()
    weights["value_w"] = net.value.weight.detach().numpy().T.copy()
    weights["value_b"] = net.value.bias.detach().numpy().copy()
    return weights


def export(net: Net, path: Path) -> None:
    np.savez(path, **to_numpy(net))  # pyright: ignore[reportArgumentType]


@dataclass
class Config:
    iterations: int = 300
    envs: int = 256
    steps_per_iteration: int = 16384
    epochs: int = 4
    minibatch: int = 2048
    lr: float = 3e-4
    clip: float = 0.2
    entropy: float = 0.01
    value_coef: float = 0.5
    gae_lambda: float = 0.95
    snapshot_every: int = 10
    eval_every: int = 10
    eval_deals: int = 200
    mix: tuple[float, ...] = (0.45, 0.3, 0.08, 0.07, 0.1)  # self, past, greedy, random, anchor
    anchor: str = "ismcts:100"
    anchor_every: int = 50  # evaluate against the anchor this often
    anchor_deals: int = 100
    workers: int = 8
    init: str | None = None  # warm-start weights, recorded for the model's lineage
    seed: int = 0


KINDS = ("self", "past", "greedy", "random", "anchor")


def _anchor_move(spec: str, obs: Observation, seed: int) -> Action:
    """Run in a worker process; make_bot is cheap next to one search."""
    return make_bot(spec).act(obs, random.Random(seed))


def _finish(state: DealState, seats: tuple[str, str], anchor: str, seed: int) -> DealState:
    """Play an exhausted-talon deal to the end in a worker: the solver plays the policy seats."""
    rng, solver = random.Random(seed), EndgameSolver()
    bots = {"greedy": GreedyBot(), "random": RandomBot()}
    while not state.is_over:
        seat = seats[state.turn]
        if seat in ("learner", "past"):
            actions = legal_actions(state)
            action = actions[0] if len(actions) == 1 else solver.solve(state)[1]
        else:
            bot = make_bot(anchor) if seat == "anchor" else bots[seat]
            action = bot.act(observe(state, state.turn), rng)
        state = step(state, action)
    return state


@dataclass
class _Env:
    state: DealState
    seats: tuple[str, str]  # "learner" or one of KINDS other than "self"
    past: NumpyPolicy | None
    steps: dict[int, list[int]] = field(default_factory=dict)


class Trainer:
    def __init__(self, config: Config, out: Path) -> None:
        self.cfg = config
        self.out = out
        self.rng = random.Random(config.seed)
        torch.manual_seed(config.seed)
        self.net = Net()
        self.opt = torch.optim.Adam(self.net.parameters(), lr=config.lr)
        self.league: list[NumpyPolicy] = []
        self.bots: dict[str, Bot] = {"greedy": GreedyBot(), "random": RandomBot()}
        if len(config.mix) != len(KINDS):
            raise ValueError(f"mix needs {len(KINDS)} weights: {KINDS}")
        # forkserver: forking after torch has started its threads can deadlock the workers
        self.pool = ProcessPoolExecutor(
            config.workers, mp_context=multiprocessing.get_context("forkserver")
        )
        self.deal_counter = 0

    # -- collection ---------------------------------------------------------------------

    def _new_env(self) -> _Env:
        self.deal_counter += 1
        state = new_deal(f"train:{self.cfg.seed}:{self.deal_counter}", self.rng.randrange(2))
        kind = self.rng.choices(KINDS, weights=self.cfg.mix)[0]
        if kind == "past" and not self.league:
            kind = "self"
        if kind == "self":
            return _Env(state, ("learner", "learner"), None)
        seats = ("learner", kind) if self.rng.random() < 0.5 else (kind, "learner")
        past = self.rng.choice(self.league) if kind == "past" else None
        return _Env(state, seats, past)

    def collect(self) -> dict[str, np.ndarray]:
        obs_buf: list[np.ndarray] = []
        mask_buf: list[np.ndarray] = []
        act_buf: list[int] = []
        logp_buf: list[float] = []
        val_buf: list[float] = []
        adv = np.zeros(0, dtype=np.float32)
        rewards: dict[int, float] = {}
        episodes: list[list[int]] = []
        envs = [self._new_env() for _ in range(self.cfg.envs)]
        while len(act_buf) < self.cfg.steps_per_iteration or not episodes:
            learner_jobs: list[tuple[_Env, np.ndarray, np.ndarray]] = []
            anchor_jobs: list[tuple[_Env, Observation]] = []
            self._finish_exhausted(envs)
            for env in envs:
                if env.state.is_over:
                    continue
                player = env.state.turn
                seat = env.seats[player]
                obs = observe(env.state, player)
                if seat == "learner":
                    k = infer(obs)
                    learner_jobs.append((env, encode(obs, k), sensible_mask(obs, k)))
                elif seat == "past":
                    assert env.past is not None
                    env.state = step(env.state, PolicyBot(env.past, sample=True).act(obs, self.rng))
                elif seat == "anchor":
                    anchor_jobs.append((env, obs))
                else:
                    env.state = step(env.state, self.bots[seat].act(obs, self.rng))
            if anchor_jobs:
                seeds = [self.rng.getrandbits(32) for _ in anchor_jobs]
                moves = self.pool.map(
                    _anchor_move, [self.cfg.anchor] * len(seeds), [o for _, o in anchor_jobs], seeds
                )
                for (env, _), move in zip(anchor_jobs, moves, strict=True):
                    env.state = step(env.state, move)
            if learner_jobs:
                x = torch.from_numpy(np.stack([j[1] for j in learner_jobs]))
                m = torch.from_numpy(np.stack([j[2] for j in learner_jobs]))
                with torch.no_grad():
                    logits, values = self.net(x)
                    dist = torch.distributions.Categorical(logits=logits.masked_fill(~m, -1e9))
                    actions = dist.sample()
                    logps = dist.log_prob(actions)
                for i, (env, x_i, m_i) in enumerate(learner_jobs):
                    index = len(act_buf)
                    obs_buf.append(x_i)
                    mask_buf.append(m_i)
                    act_buf.append(int(actions[i]))
                    logp_buf.append(float(logps[i]))
                    val_buf.append(float(values[i]))
                    env.steps.setdefault(env.state.turn, []).append(index)
                    env.state = step(env.state, ACTIONS[int(actions[i])])
            for j, env in enumerate(envs):
                if env.state.is_over:
                    for player, indices in env.steps.items():
                        rewards[indices[-1]] = outcome_value(env.state, player) / 3
                        episodes.append(indices)
                    envs[j] = self._new_env()
        # Unfinished episodes are dropped: their steps get no return.
        values = np.array(val_buf, dtype=np.float32)
        adv = np.zeros_like(values)
        returns = np.zeros_like(values)
        keep: list[int] = []
        for indices in episodes:
            gae, next_value = 0.0, 0.0
            for idx in reversed(indices):
                reward = rewards.get(idx, 0.0)
                delta = reward + next_value - values[idx]
                gae = delta + self.cfg.gae_lambda * gae
                adv[idx], returns[idx] = gae, gae + values[idx]
                next_value = values[idx]
            keep.extend(indices)
        sel = np.array(sorted(keep), dtype=np.int64)
        return {
            "obs": np.stack(obs_buf)[sel],
            "mask": np.stack(mask_buf)[sel],
            "action": np.array(act_buf, dtype=np.int64)[sel],
            "logp": np.array(logp_buf, dtype=np.float32)[sel],
            "adv": adv[sel],
            "ret": returns[sel],
        }

    def _finish_exhausted(self, envs: list[_Env]) -> None:
        """Hand every deal whose talon ran out to the workers (exact play, nothing to learn)."""
        done = [
            e
            for e in envs
            if not e.state.is_over and not e.state.talon and e.state.closed_by is None
        ]
        if not done:
            return
        seeds = [self.rng.getrandbits(32) for _ in done]
        states = self.pool.map(
            _finish,
            [e.state for e in done],
            [e.seats for e in done],
            [self.cfg.anchor] * len(done),
            seeds,
        )
        for env, state in zip(done, states, strict=True):
            env.state = state

    # -- optimisation -------------------------------------------------------------------

    def update(self, batch: dict[str, np.ndarray]) -> dict[str, float]:
        t = {k: torch.from_numpy(v) for k, v in batch.items()}
        adv = (t["adv"] - t["adv"].mean()) / (t["adv"].std() + 1e-8)
        n = len(adv)
        stats = {"policy_loss": 0.0, "value_loss": 0.0, "entropy": 0.0, "clip_frac": 0.0}
        updates = 0
        for _ in range(self.cfg.epochs):
            perm = torch.randperm(n)
            for start in range(0, n, self.cfg.minibatch):
                idx = perm[start : start + self.cfg.minibatch]
                logits, value = self.net(t["obs"][idx])
                dist = torch.distributions.Categorical(
                    logits=logits.masked_fill(~t["mask"][idx], -1e9)
                )
                logp = dist.log_prob(t["action"][idx])
                ratio = torch.exp(logp - t["logp"][idx])
                a = adv[idx]
                clipped = torch.clamp(ratio, 1 - self.cfg.clip, 1 + self.cfg.clip)
                policy_loss = -torch.min(ratio * a, clipped * a).mean()
                value_loss = ((value - t["ret"][idx]) ** 2).mean()
                entropy = dist.entropy().mean()
                loss = policy_loss + self.cfg.value_coef * value_loss - self.cfg.entropy * entropy
                self.opt.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(self.net.parameters(), 0.5)
                self.opt.step()
                stats["policy_loss"] += policy_loss.item()
                stats["value_loss"] += value_loss.item()
                stats["entropy"] += entropy.item()
                stats["clip_frac"] += ((ratio - 1).abs() > self.cfg.clip).float().mean().item()
                updates += 1
        return {k: v / updates for k, v in stats.items()}

    # -- evaluation ---------------------------------------------------------------------

    def evaluate(self, opponent: Bot, deals: int) -> tuple[float, float]:
        """Win rate and game points per deal of the greedy (argmax) policy, mirrored seats."""
        me = PolicyBot(NumpyPolicy(to_numpy(self.net)), name="learner")
        score, points = 0.0, 0
        for i in range(deals):
            for my_seat in (0, 1):
                state = new_deal(f"eval:{i}", i % 2)
                rng = random.Random(f"eval:{i}:{my_seat}")
                bots = (me, opponent) if my_seat == 0 else (opponent, me)
                while not state.is_over:
                    state = step(state, bots[state.turn].act(observe(state, state.turn), rng))
                value = outcome_value(state, my_seat)
                points += value
                score += 1.0 if value > 0 else (0.5 if value == 0 else 0.0)
        return score / (2 * deals), points / (2 * deals)

    def run(self) -> None:
        try:
            self._run()
        finally:
            self.pool.shutdown(cancel_futures=True)

    def _run(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "config.json").write_text(json.dumps(self.cfg.__dict__, indent=2))
        log = (self.out / "metrics.csv").open("w", newline="")
        writer = csv.writer(log)
        writer.writerow(
            ["iteration", "decisions", "seconds", "policy_loss", "value_loss", "entropy",
             "clip_frac", "win_vs_greedy", "gp_vs_greedy", "win_vs_random", "gp_vs_random",
             "win_vs_anchor", "gp_vs_anchor"]
        )  # fmt: skip
        start, decisions = time.perf_counter(), 0
        for iteration in range(1, self.cfg.iterations + 1):
            batch = self.collect()
            decisions += len(batch["action"])
            stats = self.update(batch)
            evals = ["", "", "", ""]
            if iteration % self.cfg.eval_every == 0 or iteration == self.cfg.iterations:
                wg, pg = self.evaluate(self.bots["greedy"], self.cfg.eval_deals)
                wr, pr = self.evaluate(self.bots["random"], self.cfg.eval_deals // 2)
                evals = [f"{wg:.3f}", f"{pg:.3f}", f"{wr:.3f}", f"{pr:.3f}"]
                export(self.net, self.out / f"checkpoint-{iteration:04d}.npz")
            anchor = ["", ""]
            if iteration % self.cfg.anchor_every == 0 or iteration == self.cfg.iterations:
                wa, pa = self.evaluate(make_bot(self.cfg.anchor), self.cfg.anchor_deals)
                anchor = [f"{wa:.3f}", f"{pa:.3f}"]
            if iteration % self.cfg.snapshot_every == 0:
                self.league.append(NumpyPolicy(to_numpy(self.net)))
            elapsed = time.perf_counter() - start
            writer.writerow(
                [
                    iteration,
                    decisions,
                    f"{elapsed:.0f}",
                    *(f"{stats[k]:.4f}" for k in stats),
                    *evals,
                    *anchor,
                ]
            )
            log.flush()
            print(
                f"it {iteration} | {decisions} decisions | {elapsed:.0f}s | "
                f"entropy {stats['entropy']:.3f} | vs greedy {evals[0] or '-'} ({evals[1] or '-'})"
                + (f" | vs {self.cfg.anchor} {anchor[0]} ({anchor[1]})" if anchor[0] else ""),
                flush=True,
            )
        export(self.net, self.out / "model.npz")
        torch.save(self.net.state_dict(), self.out / "model.pt")
        log.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="PPO self-play for Santase")
    parser.add_argument("--iterations", type=int, default=Config.iterations)
    parser.add_argument("--steps", type=int, default=Config.steps_per_iteration)
    parser.add_argument("--envs", type=int, default=Config.envs)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--eval-every", type=int, default=Config.eval_every)
    parser.add_argument("--anchor", default=Config.anchor, help="bot spec for the anchor seat")
    parser.add_argument("--workers", type=int, default=Config.workers)
    parser.add_argument("--out", type=Path, default=Path("runs/v1"))
    parser.add_argument("--init", type=Path, help="start from these weights (model.pt)")
    parser.add_argument("--force", action="store_true", help="overwrite a non-empty --out")
    parser.add_argument("--lr", type=float, default=Config.lr)
    parser.add_argument(
        "--mix",
        type=lambda text: tuple(float(x) for x in text.split(",")),
        default=Config.mix,
        help="opponent weights for " + ",".join(KINDS),
    )
    args = parser.parse_args()
    if args.out.exists() and any(args.out.iterdir()) and not args.force:
        sys.exit(f"{args.out} already holds a run; pick a new --out or pass --force")
    torch.set_num_threads(4)
    config = Config(
        iterations=args.iterations,
        steps_per_iteration=args.steps,
        envs=args.envs,
        seed=args.seed,
        eval_every=args.eval_every,
        anchor=args.anchor,
        workers=args.workers,
        lr=args.lr,
        mix=args.mix,
        init=str(args.init) if args.init else None,
    )
    trainer = Trainer(config, args.out)
    if args.init:
        trainer.net.load_state_dict(torch.load(args.init, weights_only=True))
    trainer.run()


if __name__ == "__main__":
    main()
