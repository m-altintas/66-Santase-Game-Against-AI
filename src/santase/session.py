"""A human-vs-bot match with a JSON-ready view: the bridge the browser UI talks to.

The view holds only what the human may know: their Observation, the match score, and the
result of the deal that just ended. The UI renders it and sends back action strings; it never
holds game rules.
"""

from __future__ import annotations

import random
from dataclasses import fields
from enum import Enum
from typing import Any

from santase.bots import make_bot
from santase.engine import (
    Action,
    Card,
    MatchState,
    Observation,
    Suit,
    match_step,
    new_match,
    observe,
    parse_action,
    step,
)
from santase.engine.state import DealOutcome, DealState, Event

HUMAN = 0
BOT = 1

_EVENT_TYPES = {
    "TrumpTurned": "trump_turned",
    "CardPlayed": "card_played",
    "TrickTaken": "trick_taken",
    "MarriageAnnounced": "marriage_announced",
    "TrumpExchanged": "trump_exchanged",
    "TalonClosed": "talon_closed",
    "TrumpCardTaken": "trump_card_taken",
    "OutDeclared": "out_declared",
}


def _plain(value: object) -> object:
    match value:
        case Card():
            return str(value)
        case Suit():
            return value.letter
        case Enum():
            return value.value
        case _:
            return value


def event_json(event: Event) -> dict[str, Any]:
    data: dict[str, Any] = {"type": _EVENT_TYPES[type(event).__name__]}
    for field in fields(event):
        data[field.name] = _plain(getattr(event, field.name))
    return data


def _outcome_json(
    outcome: DealOutcome, events: tuple[Event, ...], dealt: DealState
) -> dict[str, Any]:
    return {
        "winner": outcome.winner,
        "game_points": outcome.game_points,
        "reason": outcome.reason.value,
        "card_points": list(outcome.card_points),
        "events": [event_json(e) for e in events],
        # Revealed only once the deal is over, for the developer view.
        "dealt": {
            "hands": [[str(c) for c in hand] for hand in dealt.hands],
            "talon": [str(c) for c in dealt.talon],
        },
    }


class Session:
    def __init__(self, seed: int | str, bot: str, target: int = 11) -> None:
        self.bot = make_bot(bot)
        self.rng = random.Random(f"bot:{seed}")
        self.match: MatchState = new_match(seed, target)
        self.last_deal: dict[str, Any] | None = None
        self.dealt: DealState = self.match.deal  # the current deal as dealt

    def view(self) -> dict[str, Any]:
        obs = observe(self.match.deal, HUMAN)
        over = self.match.is_over
        return {
            "hand": [str(c) for c in obs.hand],
            "trump_suit": obs.trump_suit.letter,
            "trump_card": str(obs.trump_card) if obs.trump_card else None,
            "talon": obs.talon_size,
            "opponent_cards": obs.opponent_hand_size,
            "dealer": obs.dealer,
            "leader": obs.leader,
            "your_turn": obs.turn == HUMAN and not over,
            "trick": [str(c) for c in obs.trick],
            "closed_by": obs.closed_by,
            "events": [event_json(e) for e in obs.history],
            "legal": [] if over else [str(a) for a in obs.legal_actions],
            "match": {
                "scores": list(self.match.scores),
                "target": self.match.target,
                "deal": self.match.deal_index,
                "winner": self.match.winner,
            },
            "last_deal": self.last_deal,
        }

    def play(self, action: str) -> dict[str, Any]:
        """Apply the human's action, given in its text form (e.g. "play:AH")."""
        obs = self._observation(HUMAN)
        chosen = parse_action(action)
        if chosen not in obs.legal_actions:
            raise ValueError(f"illegal action {action!r}")
        return self._apply(chosen)

    def bot_turn(self) -> dict[str, Any]:
        """Let the bot make one move."""
        obs = self._observation(BOT)
        return self._apply(self.bot.act(obs, self.rng))

    def _observation(self, player: int) -> Observation:
        if self.match.is_over:
            raise ValueError("the match is over")
        if self.match.deal.turn != player:
            raise ValueError("not this player's turn")
        return observe(self.match.deal, player)

    def _apply(self, action: Action) -> dict[str, Any]:
        before = self.match.deal_index
        finished = step(self.match.deal, action)
        self.match = match_step(self.match, action)
        if finished.outcome is not None:
            assert self.match.deal_index != before or self.match.is_over
            self.last_deal = _outcome_json(finished.outcome, finished.history, self.dealt)
            self.dealt = self.match.deal
        return self.view()
