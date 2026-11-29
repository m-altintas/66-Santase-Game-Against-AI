"""Bots. Each one decides from an Observation only and never sees hidden cards."""

from functools import lru_cache

from santase.bots.base import Bot
from santase.bots.mcts import ISMCTS, DeterminizedMCTS
from santase.bots.simple import GreedyBot, RandomBot


@lru_cache(maxsize=8)
def _policy_bot(path: str) -> Bot:
    from santase.rl.policy import NumpyPolicy, PolicyBot

    return PolicyBot(NumpyPolicy.load(path), name=f"policy:{path}")


def make_bot(spec: str) -> Bot:
    """Build a bot from a spec: "random", "greedy", "pimc:20:600", "ismcts:1000" or
    "policy:models/v1.npz"."""
    name, *args = spec.split(":")
    numbers = [int(a) for a in args] if name != "policy" else []
    match name, numbers:
        case "random", []:
            return RandomBot()
        case "greedy", []:
            return GreedyBot()
        case "pimc", []:
            return DeterminizedMCTS()
        case "pimc", [worlds, iterations]:
            return DeterminizedMCTS(worlds, iterations)
        case "ismcts", []:
            return ISMCTS()
        case "ismcts", [iterations]:
            return ISMCTS(iterations)
        case "policy", _:
            return _policy_bot(spec.split(":", 1)[1])
        case _:
            raise ValueError(f"unknown bot {spec!r}")


__all__ = ["ISMCTS", "Bot", "DeterminizedMCTS", "GreedyBot", "RandomBot", "make_bot"]
