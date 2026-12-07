"""The WolfBet bot: its event streams and how to read them."""

import json

from pydantic import TypeAdapter, ValidationError

from app.adapters.base import InvalidEvent
from app.adapters.wolfbet.events import BetEvent, LifecycleEvent, StateEvent, WolfBetEvent

SCHEMA_VERSION = 1

_EVENT: TypeAdapter[BetEvent | StateEvent | LifecycleEvent] = TypeAdapter(WolfBetEvent)


def parse_v1[T](raw: bytes, events: TypeAdapter[T]) -> T:
    """Validate one `data` field against `events`; reasons are `json`, `version` and `shape`.

    A valid entry is parsed and validated in one pass by pydantic's own JSON parser. Only an
    entry that fails it is decoded again step by step, to name the reason.
    """
    try:
        return events.validate_json(raw)
    except ValidationError:
        pass
    try:
        document = json.loads(raw)
    except ValueError:
        raise InvalidEvent("json") from None
    if not isinstance(document, dict):
        raise InvalidEvent("shape")
    if document.get("v") != SCHEMA_VERSION:
        raise InvalidEvent("version")
    try:
        return events.validate_python(document)
    except ValidationError:
        raise InvalidEvent("shape") from None


class WolfBetAdapter:
    name: str = "wolfbet"
    streams: tuple[str, ...] = ("wolfbet:bets", "wolfbet:state", "wolfbet:lifecycle")

    def parse(self, raw: bytes) -> BetEvent | StateEvent | LifecycleEvent:
        """Validate one `data` field; reasons are `json`, `version` and `shape`."""
        return parse_v1(raw, _EVENT)
