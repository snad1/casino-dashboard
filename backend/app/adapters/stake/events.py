"""Stake daemon events, version 1 (`contracts/schemas/stake-events-v1.json`).

Stake stores the same bet columns as goated, so the bet payload is goated's (game, payout
target, the casino's result text; the balance is the bot's own running total, since Stake's
bet response carries none). Only the envelope's `svc` differs. The state payload is an open
mapping that mirrors the bot's state file.
"""

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from app.adapters.base import Event
from app.adapters.goated.events import GoatedBetPayload
from app.adapters.wolfbet.events import LifecyclePayload

_STRICT = ConfigDict(strict=True, extra="forbid", frozen=True)


class _StakeEvent(Event):
    model_config = _STRICT

    v: Literal[1]
    svc: Literal["stake"]
    lane: Annotated[int, Field(ge=1)]
    pid: Annotated[int, Field(ge=1)]
    seq: Annotated[int, Field(ge=0)]
    ts_ms: Annotated[int, Field(ge=0)]


class StakeBetEvent(_StakeEvent):
    type: Literal["bet"]
    payload: GoatedBetPayload


class StakeStateEvent(_StakeEvent):
    type: Literal["state"]
    payload: dict[str, Any]


class StakeLifecycleEvent(_StakeEvent):
    type: Literal["lifecycle"]
    payload: LifecyclePayload


StakeEvent = Annotated[
    StakeBetEvent | StakeStateEvent | StakeLifecycleEvent, Field(discriminator="type")
]
