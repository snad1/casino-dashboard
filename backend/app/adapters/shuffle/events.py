"""shuffle daemon events, version 1 (`contracts/schemas/shuffle-events-v1.json`).

shuffle stores the same bet columns as goated, so the bet payload is goated's (game, payout
target, the casino's result text). Only the envelope's `svc` differs. The state payload is an
open mapping that mirrors the bot's state file.
"""

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, Field

from app.adapters.base import Event
from app.adapters.goated.events import GoatedBetPayload
from app.adapters.wolfbet.events import LifecyclePayload

_STRICT = ConfigDict(strict=True, extra="forbid", frozen=True)


class _ShuffleEvent(Event):
    model_config = _STRICT

    v: Literal[1]
    svc: Literal["shuffle"]
    lane: Annotated[int, Field(ge=1)]
    pid: Annotated[int, Field(ge=1)]
    seq: Annotated[int, Field(ge=0)]
    ts_ms: Annotated[int, Field(ge=0)]


class ShuffleBetEvent(_ShuffleEvent):
    type: Literal["bet"]
    payload: GoatedBetPayload


class ShuffleStateEvent(_ShuffleEvent):
    type: Literal["state"]
    payload: dict[str, Any]


class ShuffleLifecycleEvent(_ShuffleEvent):
    type: Literal["lifecycle"]
    payload: LifecyclePayload


ShuffleEvent = Annotated[
    ShuffleBetEvent | ShuffleStateEvent | ShuffleLifecycleEvent, Field(discriminator="type")
]
