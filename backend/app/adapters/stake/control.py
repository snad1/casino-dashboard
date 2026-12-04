"""Stake's control buttons: goated's, as stakectl is goatedctl's twin.

stakectl has no live IPC either, so no pause, resume or reload. Its benchmark differs: it
times read-only balance calls, takes a lane count and never asks, so it keeps WolfBet's body.
"""

from dataclasses import replace

from app.adapters.base import ControlAction
from app.adapters.goated.control import ACTIONS as GOATED_ACTIONS
from app.adapters.wolfbet.control import ACTIONS as WOLFBET_ACTIONS


def _stake(name: str, action: ControlAction) -> ControlAction:
    if name == "benchmark":
        return WOLFBET_ACTIONS["benchmark"]
    if name == "version":
        return replace(action, effect="Shows the bot and stakectl versions. Changes nothing.")
    return action


ACTIONS: dict[str, ControlAction] = {
    name: _stake(name, action) for name, action in GOATED_ACTIONS.items()
}
