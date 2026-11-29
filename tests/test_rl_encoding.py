"""Observation encoding and the action index space."""

import numpy as np
from bot_utils import random_states

from santase.engine import observe
from santase.rl.encoding import ACTION_INDEX, ACTIONS, N_ACTIONS, OBS_SIZE, encode, legal_mask


def test_action_space_round_trips() -> None:
    assert N_ACTIONS == 31
    assert len(set(ACTIONS)) == N_ACTIONS
    assert all(ACTIONS[ACTION_INDEX[a]] == a for a in ACTIONS)


def test_mask_matches_legal_actions() -> None:
    for seed in range(5):
        for state in random_states(seed):
            obs = observe(state, state.turn)
            mask = legal_mask(obs)
            assert {ACTIONS[i] for i in np.flatnonzero(mask)} == set(obs.legal_actions)


def test_encoding_shape_and_range() -> None:
    for seed in range(5):
        for state in random_states(seed):
            for player in (0, 1):
                x = encode(observe(state, player))
                assert x.shape == (OBS_SIZE,) and x.dtype == np.float32
                assert np.all(np.isfinite(x)) and x.min() >= 0


def test_encoding_depends_only_on_the_observation() -> None:
    from test_bots import swap_hidden

    checked = 0
    for seed in range(5):
        for state in random_states(seed)[1:10]:
            other = swap_hidden(state, state.turn)
            if other is not None:
                assert np.array_equal(
                    encode(observe(state, state.turn)), encode(observe(other, other.turn))
                )
                checked += 1
    assert checked > 5
