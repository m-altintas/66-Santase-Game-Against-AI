import json

import pytest

from santase.session import Session


def play_out(session: Session) -> dict:
    """Play a whole match: the human always takes the first legal action."""
    view = session.view()
    for _ in range(2000):
        if view["match"]["winner"] is not None:
            return view
        view = session.play(view["legal"][0]) if view["your_turn"] else session.bot_turn()
    raise AssertionError("match did not finish")


def test_view_is_json_and_hides_the_opponent():
    view = Session(seed=1, bot="random").view()
    json.dumps(view)
    assert len(view["hand"]) == 6
    assert view["opponent_cards"] == 6
    assert "card_points" not in json.dumps(view)  # no running score during a deal (R8.1)
    assert view["match"] == {"scores": [0, 0], "target": 11, "deal": 0, "winner": None}


def test_legal_actions_only_on_your_turn():
    view = Session(seed=1, bot="random").view()
    assert bool(view["legal"]) == view["your_turn"]


def test_illegal_action_is_rejected():
    session = Session(seed=1, bot="random")
    with pytest.raises(ValueError):
        session.play("close" if not session.view()["your_turn"] else "play:9X")


def test_bot_turn_refuses_on_your_turn():
    session = Session(seed=1, bot="random")
    view = session.view()
    if not view["your_turn"]:
        view = session.bot_turn()
    with pytest.raises(ValueError):
        session.bot_turn()


def test_full_match_reports_finished_deals():
    view = play_out(Session(seed=3, bot="greedy", target=3))
    assert max(view["match"]["scores"]) >= 3
    last = view["last_deal"]
    assert last["reason"] and last["card_points"][0] >= 0
    assert last["events"][-1]["type"] in {"trick_taken", "out_declared"}
    json.dumps(view)


def test_same_seed_same_game():
    a = play_out(Session(seed=5, bot="random", target=3))
    b = play_out(Session(seed=5, bot="random", target=3))
    assert a == b


def test_events_are_typed():
    session = Session(seed=2, bot="random")
    view = session.view()
    view = session.play(view["legal"][0]) if view["your_turn"] else session.bot_turn()
    types = {e["type"] for e in view["events"]}
    assert "trump_turned" in types and "card_played" in types


def test_finished_deal_reveals_the_deal_only_afterwards():
    session = Session(seed=4, bot="random", target=11)
    first = session.view()
    assert first["last_deal"] is None
    view = first
    while view["match"]["deal"] == 0:
        view = session.play(view["legal"][0]) if view["your_turn"] else session.bot_turn()
    dealt = view["last_deal"]["dealt"]
    assert dealt["hands"][0] == first["hand"]
    assert len(dealt["hands"][1]) == 6
    assert len(dealt["talon"]) == 12
    assert dealt["talon"][-1] == first["trump_card"]
    everything = dealt["hands"][0] + dealt["hands"][1] + dealt["talon"]
    assert len(set(everything)) == 24
