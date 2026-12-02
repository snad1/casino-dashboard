"""The CryptoGames bot: its event streams and how to read them."""

from pydantic import TypeAdapter

from app.adapters.cryptogames.events import (
    CryptoGamesBetEvent,
    CryptoGamesEvent,
    CryptoGamesLifecycleEvent,
    CryptoGamesStateEvent,
)
from app.adapters.wolfbet import parse_v1

_EVENT: TypeAdapter[CryptoGamesBetEvent | CryptoGamesStateEvent | CryptoGamesLifecycleEvent] = (
    TypeAdapter(CryptoGamesEvent)
)


class CryptoGamesAdapter:
    name: str = "cryptogames"
    streams: tuple[str, ...] = ("cryptogames:bets", "cryptogames:state", "cryptogames:lifecycle")

    def parse(
        self, raw: bytes
    ) -> CryptoGamesBetEvent | CryptoGamesStateEvent | CryptoGamesLifecycleEvent:
        """Validate one `data` field; reasons are `json`, `version` and `shape`."""
        return parse_v1(raw, _EVENT)
