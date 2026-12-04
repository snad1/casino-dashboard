"""DuckDice's allowlisted commands: only the verbs duckctl and duckdice.py have.

duckctl has cgctl's commands with the same flags, so this is CryptoGames' table with DuckDice's
files and units. Faucet mode is set in the bot's wizard, not here; while it is on, the bot
refuses a second lane itself. Running and checking a command lives in `agent.services.common`.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from agent.files import FileStore
from agent.services import cryptogames
from agent.services.common import BotPaths, BotService, CommandSpec, _bot
from agent.services.goated import GoatedExportArgs
from agent.services.wolfbet import FollowArgs, LogsArgs

__all__ = ["COMMANDS", "UNIT", "UNITS", "DuckDiceService", "build", "paths_from_env"]

UNITS = {"cli": "duckdice", "tg": "duckdice-tg"}
UNIT = "duckdice"


def paths_from_env(env: Mapping[str, str] = os.environ) -> BotPaths:
    return BotPaths.from_env(
        "duckdice",
        env,
        bot_file="duckdice.py",
        install_dir="duckdice-bot",
        repo_dir="duckdice",
        ctl_name="duckctl",
    )


def _export(a: GoatedExportArgs, p: BotPaths) -> list[str]:
    target = p.export_dir / f"duckdice-session-{a.session_id}.{a.format}"
    return _bot(p, "--export", str(target), "--export-session-id", str(a.session_id))


def _journal(a: LogsArgs | FollowArgs, p: BotPaths, *tail: str) -> list[str]:
    return [str(p.journalctl), "--user", "-u", UNITS[a.service], *tail, "--no-pager"]


COMMANDS: dict[str, CommandSpec] = {
    **cryptogames.COMMANDS,
    "export": CommandSpec(GoatedExportArgs, _export, 600, long_running=True, writes_file=True),
    "logs": CommandSpec(LogsArgs, lambda a, p: _journal(a, p, "-n", str(a.lines)), 30),
    "logs_follow": CommandSpec(
        FollowArgs, lambda a, p: _journal(a, p, "-n", "50", "-f"), 86400, long_running=True
    ),
}


@dataclass
class DuckDiceService(BotService):
    """DuckDice's commands, under `duckdice.*`."""

    name: str = "duckdice"
    commands: Mapping[str, CommandSpec] = field(default_factory=lambda: COMMANDS)


def build(env: Mapping[str, str], busy: Callable[[], bool], files: FileStore | None) -> BotService:
    return DuckDiceService(paths_from_env(env), busy=busy, files=files)
