"""The shuffle bot: its event streams and how to read them."""

from pydantic import TypeAdapter

from app.adapters.shuffle.events import (
    ShuffleBetEvent,
    ShuffleEvent,
    ShuffleLifecycleEvent,
    ShuffleStateEvent,
)
from app.adapters.wolfbet import parse_v1

_EVENT: TypeAdapter[ShuffleBetEvent | ShuffleStateEvent | ShuffleLifecycleEvent] = TypeAdapter(
    ShuffleEvent
)


class ShuffleAdapter:
    name: str = "shuffle"
    streams: tuple[str, ...] = ("shuffle:bets", "shuffle:state", "shuffle:lifecycle")

    def parse(self, raw: bytes) -> ShuffleBetEvent | ShuffleStateEvent | ShuffleLifecycleEvent:
        """Validate one `data` field; reasons are `json`, `version` and `shape`."""
        return parse_v1(raw, _EVENT)
