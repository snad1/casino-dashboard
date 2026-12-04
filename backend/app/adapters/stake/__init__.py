"""The Stake bot: its event streams and how to read them."""

from pydantic import TypeAdapter

from app.adapters.stake.events import (
    StakeBetEvent,
    StakeEvent,
    StakeLifecycleEvent,
    StakeStateEvent,
)
from app.adapters.wolfbet import parse_v1

_EVENT: TypeAdapter[StakeBetEvent | StakeStateEvent | StakeLifecycleEvent] = TypeAdapter(StakeEvent)


class StakeAdapter:
    name: str = "stake"
    streams: tuple[str, ...] = ("stake:bets", "stake:state", "stake:lifecycle")

    def parse(self, raw: bytes) -> StakeBetEvent | StakeStateEvent | StakeLifecycleEvent:
        """Validate one `data` field; reasons are `json`, `version` and `shape`."""
        return parse_v1(raw, _EVENT)
