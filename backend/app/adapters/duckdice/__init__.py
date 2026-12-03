"""The DuckDice bot: its event streams and how to read them."""

from pydantic import TypeAdapter

from app.adapters.duckdice.events import (
    DuckDiceBetEvent,
    DuckDiceEvent,
    DuckDiceLifecycleEvent,
    DuckDiceStateEvent,
)
from app.adapters.wolfbet import parse_v1

_EVENT: TypeAdapter[DuckDiceBetEvent | DuckDiceStateEvent | DuckDiceLifecycleEvent] = TypeAdapter(
    DuckDiceEvent
)


class DuckDiceAdapter:
    name: str = "duckdice"
    streams: tuple[str, ...] = ("duckdice:bets", "duckdice:state", "duckdice:lifecycle")

    def parse(self, raw: bytes) -> DuckDiceBetEvent | DuckDiceStateEvent | DuckDiceLifecycleEvent:
        """Validate one `data` field; reasons are `json`, `version` and `shape`."""
        return parse_v1(raw, _EVENT)
