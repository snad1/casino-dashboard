"""The casino services this dashboard knows, and the ones this deployment serves.

Every service-specific lookup (its live adapter, its control buttons, its display and ctl
names) goes through here, so enabling a service is a `DASHBOARD_SERVICES` entry instead of
code spread over the routes. `create_app` enables the configured services once at startup, the way
settings are loaded once.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.adapters.base import ControlAction, ServiceAdapter
from app.adapters.cryptogames import CryptoGamesAdapter
from app.adapters.cryptogames.control import ACTIONS as CRYPTOGAMES_ACTIONS
from app.adapters.duckdice import DuckDiceAdapter
from app.adapters.duckdice.control import ACTIONS as DUCKDICE_ACTIONS
from app.adapters.goated import GoatedAdapter
from app.adapters.goated.control import ACTIONS as GOATED_ACTIONS
from app.adapters.shuffle import ShuffleAdapter
from app.adapters.shuffle.control import ACTIONS as SHUFFLE_ACTIONS
from app.adapters.stake import StakeAdapter
from app.adapters.stake.control import ACTIONS as STAKE_ACTIONS
from app.adapters.wolfbet import WolfBetAdapter
from app.adapters.wolfbet.control import ACTIONS as WOLFBET_ACTIONS


@dataclass(frozen=True)
class BotFiles:
    """The bot's files that ingest reads, by name inside the bot's data dir."""

    live_db: str
    archive_glob: str
    config: str


@dataclass(frozen=True)
class BetColumns:
    """How the bot's `bets b` table gives the history columns that differ between bots.

    Each is a fixed SQL expression over `b`, never request data; `NULL` where the bot keeps
    no such value. The game is a session's, so no bet carries it.
    """

    multiplier: str
    rule: str
    bet_value: str


WOLFBET_BETS = BetColumns("b.multiplier", "b.rule", "b.bet_value")


@dataclass(frozen=True)
class AccountField:
    """One secret of an account login; an optional one may be left empty."""

    name: str
    label: str
    optional: bool = False


@dataclass(frozen=True)
class ServiceEntry:
    name: str
    label: str
    ctl: str
    adapter: type[ServiceAdapter]
    controls: Mapping[str, ControlAction]
    files: BotFiles
    bets: BetColumns = WOLFBET_BETS
    account_fields: tuple[AccountField, ...] = ()


KNOWN: dict[str, ServiceEntry] = {
    "wolfbet": ServiceEntry(
        "wolfbet",
        "WolfBet",
        "wolfctl",
        WolfBetAdapter,
        WOLFBET_ACTIONS,
        BotFiles(".wolfbet_autobot.db", ".wolfbet_autobot-*.db", ".wolfbet_autobot.json"),
    ),
    "goated": ServiceEntry(
        "goated",
        "Goated",
        "goatedctl",
        GoatedAdapter,
        GOATED_ACTIONS,
        BotFiles(".goated_autobot.db", ".goated_autobot-*.db", ".goated_autobot.json"),
        BetColumns("b.multiplier_target", "NULL", "NULL"),
    ),
    # CryptoGames stores a fixed 0 as bet_value, which is not a value it bet on.
    "cryptogames": ServiceEntry(
        "cryptogames",
        "CryptoGames",
        "cgctl",
        CryptoGamesAdapter,
        CRYPTOGAMES_ACTIONS,
        BotFiles(
            ".cryptogames_autobot.db", ".cryptogames_autobot-*.db", ".cryptogames_autobot.json"
        ),
        BetColumns("b.multiplier", "b.rule", "NULL"),
    ),
    "stake": ServiceEntry(
        "stake",
        "Stake",
        "stakectl",
        StakeAdapter,
        STAKE_ACTIONS,
        BotFiles(".stake_autobot.db", ".stake_autobot-*.db", ".stake_autobot.json"),
        BetColumns("b.multiplier_target", "NULL", "NULL"),
        (
            AccountField("access_token", "Access token (x-access-token)"),
            # Stake's site no longer sends this header, so a new login may not have one.
            AccountField("lockdown_token", "Lockdown token (x-lockdown-token)", optional=True),
            AccountField("cookie", "Cookie header"),
        ),
    ),
    # DuckDice stores the win chance it bet on as bet_value, so WolfBet's columns fit.
    "duckdice": ServiceEntry(
        "duckdice",
        "DuckDice",
        "duckctl",
        DuckDiceAdapter,
        DUCKDICE_ACTIONS,
        BotFiles(".duckdice_autobot.db", ".duckdice_autobot-*.db", ".duckdice_autobot.json"),
    ),
    "shuffle": ServiceEntry(
        "shuffle",
        "Shuffle",
        "shufflectl",
        ShuffleAdapter,
        SHUFFLE_ACTIONS,
        BotFiles(".shuffle_autobot.db", ".shuffle_autobot-*.db", ".shuffle_autobot.json"),
        BetColumns("b.multiplier_target", "NULL", "NULL"),
    ),
}

_enabled: tuple[str, ...] = ("wolfbet",)


def unknown(names: Iterable[str]) -> list[str]:
    """The names the registry does not know, in the order given."""
    return [name for name in names if name not in KNOWN]


def enable(names: Iterable[str]) -> None:
    """Serve exactly these services from now on; an unknown name is refused."""
    global _enabled
    names = tuple(names)
    bad = unknown(names)
    if bad:
        raise ValueError(f"Unknown service in DASHBOARD_SERVICES: {', '.join(bad)}")
    _enabled = names


def enabled() -> tuple[str, ...]:
    return _enabled


def is_enabled(name: str) -> bool:
    return name in _enabled


def controls(name: str) -> Mapping[str, ControlAction] | None:
    """The service's control buttons, or None when this deployment doesn't serve it."""
    return KNOWN[name].controls if name in _enabled else None


def label(name: str) -> str:
    """The display name: the registry's, or the capitalised name for a service it lacks."""
    entry = KNOWN.get(name)
    return entry.label if entry else name.capitalize()
