"""Fixed-size observation vectors and the action index space.

The encoder uses only what the player knows (bots/knowledge.py), so a policy trained on it
cannot cheat. NumPy only: the browser runs the same code under Pyodide.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from santase.bots.knowledge import Knowledge, infer
from santase.engine import (
    FULL_DECK,
    Action,
    Announce,
    Card,
    Close,
    Declare,
    Exchange,
    Observation,
    Play,
    Suit,
)
from santase.engine.state import CardPlayed

CARD_INDEX = {card: i for i, card in enumerate(FULL_DECK)}
N_CARDS = len(FULL_DECK)

# Action space: 24 plays, 4 marriages, exchange, close, declare.
ACTIONS: tuple[Action, ...] = (
    *(Play(card) for card in FULL_DECK),
    *(Announce(suit) for suit in Suit),
    Exchange(),
    Close(),
    Declare(),
)
ACTION_INDEX = {action: i for i, action in enumerate(ACTIONS)}
N_ACTIONS = len(ACTIONS)

_CARD_PLANES = (
    7  # hand, gone, opponent known, opponent impossible, led card, bottom card, trump suit
)
_SCALARS = 17
OBS_SIZE = _CARD_PLANES * N_CARDS + _SCALARS

FloatArray = NDArray[np.float32]
BoolArray = NDArray[np.bool_]


def _plane(cards: object) -> FloatArray:
    plane = np.zeros(N_CARDS, dtype=np.float32)
    for card in cards:  # type: ignore[attr-defined]
        plane[CARD_INDEX[card]] = 1.0
    return plane


def encode(obs: Observation, knowledge: Knowledge | None = None) -> FloatArray:
    k = knowledge or infer(obs)
    me, opp = obs.player, 1 - obs.player
    gone = [e.card for e in obs.history if isinstance(e, CardPlayed)]
    impossible = [c for c in k.unseen if not k.opponent_may_hold(c)]
    bottom = [k.bottom_card] if k.bottom_card is not None else []
    trump_cards = [c for c in FULL_DECK if c.suit == obs.trump_suit]
    planes = [
        _plane(obs.hand),
        _plane(gone),
        _plane(k.opponent_known),
        _plane(impossible),
        _plane(obs.trick),
        _plane(bottom),
        _plane(trump_cards),
    ]
    announced = np.zeros(5, dtype=np.float32)
    announced[4 if obs.announced is None else int(obs.announced)] = 1.0
    scalars = np.array(
        [
            k.points(me) / 66,
            k.points(opp) / 66,
            float(k.tricks_won[me] > 0),
            float(k.tricks_won[opp] > 0),
            k.tricks_played / 12,
            obs.talon_size / 12,
            obs.opponent_hand_size / 6,
            float(obs.closed_by == me),
            float(obs.closed_by == opp),
            float(obs.leader == me),
            float(obs.dealer == me),
            float(obs.trump_card is not None),
        ],
        dtype=np.float32,
    )
    return np.concatenate([*planes, scalars, announced])


def legal_mask(obs: Observation) -> BoolArray:
    mask = np.zeros(N_ACTIONS, dtype=np.bool_)
    for action in obs.legal_actions:
        mask[ACTION_INDEX[action]] = True
    return mask


def card_of(index: int) -> Card:
    return FULL_DECK[index]
