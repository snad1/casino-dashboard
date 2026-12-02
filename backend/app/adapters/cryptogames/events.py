"""CryptoGames daemon events, version 1 (`contracts/schemas/cryptogames-events-v1.json`).

The envelope and the lifecycle payload are WolfBet's. A bet is WolfBet's without `bet_value`
(CryptoGames never sets one) and with the dice rule limited to `over` and `under`. The bet
payload is closed, the state payload an open mapping that mirrors the bot's state file.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adapters.base import Event
from app.adapters.wolfbet.events import LifecyclePayload

_STRICT = ConfigDict(strict=True, extra="forbid", frozen=True)


class CryptoGamesBetPayload(BaseModel):
    model_config = _STRICT

    session_id: int
    amount: float
    multiplier: float
    rule: Literal["over", "under"]
    result_value: float
    state: Literal["win", "loss"]
    profit: float
    balance_after: float
    session_profit: float
    total_bets: Annotated[int, Field(ge=0)]
    current_streak: int
    api_ms: float


class _CryptoGamesEvent(Event):
    model_config = _STRICT

    v: Literal[1]
    svc: Literal["cryptogames"]
    lane: Annotated[int, Field(ge=1)]
    pid: Annotated[int, Field(ge=1)]
    seq: Annotated[int, Field(ge=0)]
    ts_ms: Annotated[int, Field(ge=0)]


class CryptoGamesBetEvent(_CryptoGamesEvent):
    type: Literal["bet"]
    payload: CryptoGamesBetPayload


class CryptoGamesStateEvent(_CryptoGamesEvent):
    type: Literal["state"]
    payload: dict[str, Any]


class CryptoGamesLifecycleEvent(_CryptoGamesEvent):
    type: Literal["lifecycle"]
    payload: LifecyclePayload


CryptoGamesEvent = Annotated[
    CryptoGamesBetEvent | CryptoGamesStateEvent | CryptoGamesLifecycleEvent,
    Field(discriminator="type"),
]
