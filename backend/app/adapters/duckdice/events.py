"""DuckDice daemon events, version 1 (`contracts/schemas/duckdice-events-v1.json`).

The envelope and the lifecycle payload are WolfBet's. A bet is WolfBet's with the dice rule
limited to `over` and `under` and one more field, `faucet`: true when the bet was a free faucet
bet. The bet payload is closed, the state payload an open mapping that mirrors the bot's state
file.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adapters.base import Event
from app.adapters.wolfbet.events import LifecyclePayload

_STRICT = ConfigDict(strict=True, extra="forbid", frozen=True)


class DuckDiceBetPayload(BaseModel):
    model_config = _STRICT

    session_id: int
    amount: float
    multiplier: float
    rule: Literal["over", "under"]
    bet_value: float
    result_value: float
    state: Literal["win", "loss"]
    profit: float
    balance_after: float
    session_profit: float
    total_bets: Annotated[int, Field(ge=0)]
    current_streak: int
    api_ms: float
    faucet: bool


class _DuckDiceEvent(Event):
    model_config = _STRICT

    v: Literal[1]
    svc: Literal["duckdice"]
    lane: Annotated[int, Field(ge=1)]
    pid: Annotated[int, Field(ge=1)]
    seq: Annotated[int, Field(ge=0)]
    ts_ms: Annotated[int, Field(ge=0)]


class DuckDiceBetEvent(_DuckDiceEvent):
    type: Literal["bet"]
    payload: DuckDiceBetPayload


class DuckDiceStateEvent(_DuckDiceEvent):
    type: Literal["state"]
    payload: dict[str, Any]


class DuckDiceLifecycleEvent(_DuckDiceEvent):
    type: Literal["lifecycle"]
    payload: LifecyclePayload


DuckDiceEvent = Annotated[
    DuckDiceBetEvent | DuckDiceStateEvent | DuckDiceLifecycleEvent,
    Field(discriminator="type"),
]
