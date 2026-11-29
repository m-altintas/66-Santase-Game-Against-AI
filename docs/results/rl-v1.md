# RL agent v1: PPO self-play

Runs from 2026-11-27 to 2026-11-28, rules version 1, on the CPU of a 12-thread x86_64 desktop.
The accepted model is `models/v4a.npz`. Its entry in `models/registry.json` also holds the
training config and the gate result.

## The agent

- **Input.** The agent sees only its observation. `santase.bots.knowledge` turns the public
  history into perfect-memory facts: points, cards known to be in the opponent's hand, and the
  voids and rank ceilings implied by strict follows. `santase.rl.encoding` packs this into 185
  numbers.
- **Network.** An MLP (185 → 256 → 256) with a policy head over 31 actions and a value head.
  Illegal actions are masked, and so is a wrong "out".
- **Endgame.** Once the talon is exhausted, nothing is hidden and the exact endgame solver plays
  instead of the network. The search bots do the same, so the comparison is fair.
- **Speed.** Inference is plain NumPy. Policy plus solver costs about 1.7 ms per move, against
  about 685 ms for ISMCTS-1000 (same arena conditions).

## Training

- **Algorithm.** PPO with GAE (λ = 0.95, γ = 1). One episode is one deal, and the reward is the
  signed game points of the deal divided by 3.
- **Batches and optimiser.** 256 parallel deals and 16,384 decisions per iteration, 4 epochs,
  minibatch 2,048, Adam with a learning rate of 3e-4, clip 0.2 and an entropy bonus of 0.01.
- **League.** The learner plays itself, past snapshots (one every 10 iterations), greedy, random,
  and a cheap ISMCTS "anchor" run in a process pool.

## Promotion gate

`python -m santase.rl.gate` plays the candidate against the incumbent (ISMCTS-1000 while the
registry is empty), with each seed played from both seats. The runs below were gated on the
win rate: accept only if the lower bound of the Wilson 95% interval is above 0.5. The size of
every larger gate was fixed before it ran, and no test was repeated after a rejection.

After phase 3 the rule changed to game points, since a match is won on game points and a deal
is worth 1 to 3 of them. A candidate is now accepted only if:

- the lower bound of the 95% interval on its game points per deal is above 0, with the seed as
  the sampling unit (its two mirrored deals are correlated), and
- the Wilson lower bound on its win rate is above 0.48, so a model cannot pass by chasing big
  deals while losing most of them, and
- no deal crashed.

The Wilson interval still treats the deals as independent; with the 0.48 floor as a guard only,
this is acceptable. v4a passes the new rule on both of its gates (see the gp/deal CI column).

A null check tested the rule. Two copies of v4a, both sampling from the policy instead of taking
the argmax (two greedy copies mirror each other exactly, so every seed nets zero), played 100
gates of 2,000 games on the seeds `null:0`–`null:99`. Every acceptance there is a false positive.

| | accepted (of 100) | expected |
|---|---:|---:|
| new rule (game points + win-rate floor) | 3 | about 2.5 |
| old rule (win-rate Wilson bound > 0.5) | 0 | about 2.5 if calibrated |

The game-point interval is calibrated: across the 100 runs the mean game points had a standard
deviation of 0.024, and the intervals implied a standard error of 0.025. The deal-level Wilson
interval is not. The win rate varied by 0.0084 between runs, against the 0.011 that Wilson
assumes, because the two mirrored deals of a seed are negatively correlated. The old rule was
therefore stricter than its nominal 2.5%, which fits v3's narrow rejection. This check measures
false acceptances only, not power, and it uses sampled play rather than the greedy policy
against ISMCTS.

One flaw affected these runs. The `--prefix` option was meant to give each large gate fresh
seeds, but it was not passed through to the arena until review. As a result, both large gates
(v3 and v4a) played the seeds `gate:0`–`gate:999`, which overlap the 200 seeds of the earlier
400-game gates. v4a was selected on `arena:*` seeds (head-to-head against v3), so `gate:*` was
still unseen for v4a. A confirmation run on fresh seeds (`confirm-v4a`) gave the same result.

## Results

| Version | Change | Iterations | Train time | vs ISMCTS-1000: games | win rate | 95% CI | gp/deal | gp/deal 95% CI |
|---|---|---:|---:|---:|---:|---|---:|---|
| v1 | league: self 0.5, past 0.3, greedy 0.1, random 0.1 | 300 | 15 min | 400 | 0.416 | 0.369–0.465 | −0.14 | |
| v2 | + ISMCTS-100 anchor at 10% | 600 | 2.1 h | 400 | 0.448 | 0.400–0.496 | −0.03 | |
| v2 + solver | exact solver once the talon is exhausted (no retraining) | — | — | 400 | 0.515 | 0.466–0.564 | +0.12 | |
| v3 | solver in training too, warm start from v2 | 300 | 1.9 h | 400 | 0.528 | 0.479–0.576 | +0.17 | |
| v3 | same model, large gate (seeds `gate:0`–`999`) | | | 2000 | 0.520 | 0.498–0.542 | +0.15 | |
| **v4a** | warm start from v3, ISMCTS-300 anchor at 15% | 200 | 3.2 h | 2000 | **0.537** | **0.515–0.558** | **+0.17** | **+0.12 to +0.23** |
| v4a | confirmation on fresh seeds `confirm-v4a` | | | 2000 | 0.544 | 0.522–0.566 | +0.18 | +0.12 to +0.23 |

The game-point intervals come from replaying the two v4a gates, which reproduced the original
results exactly (deals are seeded); the earlier per-deal results were not kept, so the other
rows have none. The gate now records the interval with every result.

The v2 + solver row came from a one-off diagnostic script outside the repository, which used the
same arena logic with the seed prefix `diag`. That diagnostic led to the policy-bot change in v3.

Head-to-head among the policy agents (2,000 seeds × 2 seats per pair):

| A | B | A win rate | 95% CI | A gp/deal |
|---|---|---:|---|---:|
| v4a | v3 | 0.530 | 0.515–0.546 | +0.07 |
| v4b (v3 at lr 1e-4) | v3 | 0.516 | 0.500–0.531 | +0.03 |
| v4a | v4b | 0.516 | 0.500–0.531 | +0.05 |

## Reading

1. **The largest single gain came from the endgame.** Letting the exact solver play after the
   talon is exhausted moved v2 from 0.448 to 0.515 without any retraining. Once the solver also
   played during training, the network only had to learn the hidden-information part of the deal
   (v3).
2. **A search anchor in the league helps.** Training against ISMCTS made each step stronger
   against ISMCTS-1000: v1 → v2 with ISMCTS-100, and v3 → v4a with ISMCTS-300. It roughly triples
   the cost per iteration.
3. **The final margin is small but significant.** v4a beats ISMCTS-1000 at about 400 times its
   speed per move, and with a positive game-point margin. It is not a large margin. A stronger
   agent will likely need search on top of the policy (noted in #40) or match-score awareness
   (#41).
4. **Known limitation of the training loop.** Each iteration starts 256 new deals and discards
   the ones that are unfinished when the step budget is reached. Short deals are therefore
   slightly over-represented in each batch. Keeping deals across iterations, with a value
   bootstrap at the cut, would remove this bias. It is left for a later version.
5. **The gate is strict on purpose.** v3 was probably already stronger than ISMCTS (+0.15 game
   points per deal), but its win-rate lower bound fell 0.002 short at 2,000 games, so it was
   rejected.

## Reproduce

```
python -m santase.rl.train --iterations 300 --out runs/v1 \
  --mix 0.5,0.3,0.1,0.1,0 --anchor random                       # v1 (no anchor)
python -m santase.rl.train --iterations 600 --out runs/v2       # v2
python -m santase.rl.train --iterations 300 --init runs/v2/model.pt --out runs/v3
python -m santase.rl.train --iterations 200 --init runs/v3/model.pt --out runs/v4a \
  --anchor ismcts:300 --mix 0.4,0.3,0.08,0.07,0.15
python -m santase.rl.gate runs/v4a/model.npz --version v4a --deals 1000   # seeds gate:*
```

v1 and v2 were trained before the exact solver was added to training, so rerunning their commands
on the current code does not reproduce them exactly. The commit history has the code each run
used.
