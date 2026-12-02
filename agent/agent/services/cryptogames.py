"""CryptoGames' allowlisted commands: only the verbs cgctl and cryptogames.py have.

cgctl is goatedctl's twin (`lanes`, `cleanup` and `update` never prompt and take no `--yes`;
backtest and export print text, an export writes one session), so goated's table is the base.
Unlike goated, cgctl pauses, resumes and reloads lanes over the same signals as wolfctl, and its
benchmark times read-only balance calls with an optional lane count and never asks, so those
four are WolfBet's. Running and checking a command lives in `agent.services.common`.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from agent.files import FileStore
from agent.services import goated, wolfbet
from agent.services.common import BotPaths, BotService, CommandSpec, _bot
from agent.services.goated import GoatedExportArgs
from agent.services.wolfbet import FollowArgs, LogsArgs

__all__ = ["COMMANDS", "UNIT", "UNITS", "CryptoGamesService", "build", "paths_from_env"]

UNITS = {"cli": "cryptogames", "tg": "cryptogames-tg"}
UNIT = "cryptogames"


def paths_from_env(env: Mapping[str, str] = os.environ) -> BotPaths:
    return BotPaths.from_env(
        "cryptogames",
        env,
        bot_file="cryptogames.py",
        install_dir="cryptogames-bot",
        repo_dir="cryptogames",
        ctl_name="cgctl",
    )


def _export(a: GoatedExportArgs, p: BotPaths) -> list[str]:
    target = p.export_dir / f"cryptogames-session-{a.session_id}.{a.format}"
    return _bot(p, "--export", str(target), "--export-session-id", str(a.session_id))


def _journal(a: LogsArgs | FollowArgs, p: BotPaths, *tail: str) -> list[str]:
    return [str(p.journalctl), "--user", "-u", UNITS[a.service], *tail, "--no-pager"]


COMMANDS: dict[str, CommandSpec] = {
    **goated.COMMANDS,
    **{name: wolfbet.COMMANDS[name] for name in ("pause", "resume", "reload", "benchmark")},
    "export": CommandSpec(GoatedExportArgs, _export, 600, long_running=True, writes_file=True),
    "logs": CommandSpec(LogsArgs, lambda a, p: _journal(a, p, "-n", str(a.lines)), 30),
    "logs_follow": CommandSpec(
        FollowArgs, lambda a, p: _journal(a, p, "-n", "50", "-f"), 86400, long_running=True
    ),
}


@dataclass
class CryptoGamesService(BotService):
    """CryptoGames' commands, under `cryptogames.*`."""

    name: str = "cryptogames"
    commands: Mapping[str, CommandSpec] = field(default_factory=lambda: COMMANDS)


def build(env: Mapping[str, str], busy: Callable[[], bool], files: FileStore | None) -> BotService:
    return CryptoGamesService(paths_from_env(env), busy=busy, files=files)
