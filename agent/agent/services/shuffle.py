"""shuffle's allowlisted commands: only the verbs shufflectl and shuffle.py have.

shufflectl is goatedctl's twin (pause, resume and reload signal the lanes; `lanes`, `cleanup`
and `update` never prompt; backtest and export print text; an export writes one session; the
vault keys print as JSON), so goated's table is the base. Its benchmark times read-only profile
queries with an optional lane count and never asks, so it is WolfBet's. Running and checking a
command lives in `agent.services.common`.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from agent.files import FileStore
from agent.services import goated, wolfbet
from agent.services.common import BotPaths, BotService, CommandSpec, _bot
from agent.services.goated import GoatedExportArgs
from agent.services.wolfbet import FollowArgs, LogsArgs

__all__ = ["COMMANDS", "UNIT", "UNITS", "ShuffleService", "build", "paths_from_env"]

UNITS = {"cli": "shuffle", "tg": "shuffle-tg"}
UNIT = "shuffle"


def paths_from_env(env: Mapping[str, str] = os.environ) -> BotPaths:
    return BotPaths.from_env(
        "shuffle",
        env,
        bot_file="shuffle.py",
        install_dir="shuffle-bot",
        repo_dir="shuffle",
        ctl_name="shufflectl",
    )


def _export(a: GoatedExportArgs, p: BotPaths) -> list[str]:
    target = p.export_dir / f"shuffle-session-{a.session_id}.{a.format}"
    return _bot(p, "--export", str(target), "--export-session-id", str(a.session_id))


def _journal(a: LogsArgs | FollowArgs, p: BotPaths, *tail: str) -> list[str]:
    return [str(p.journalctl), "--user", "-u", UNITS[a.service], *tail, "--no-pager"]


COMMANDS: dict[str, CommandSpec] = {
    **goated.COMMANDS,
    "benchmark": wolfbet.COMMANDS["benchmark"],
    "export": CommandSpec(GoatedExportArgs, _export, 600, long_running=True, writes_file=True),
    "logs": CommandSpec(LogsArgs, lambda a, p: _journal(a, p, "-n", str(a.lines)), 30),
    "logs_follow": CommandSpec(
        FollowArgs, lambda a, p: _journal(a, p, "-n", "50", "-f"), 86400, long_running=True
    ),
}


@dataclass
class ShuffleService(BotService):
    """shuffle's commands, under `shuffle.*`."""

    name: str = "shuffle"
    commands: Mapping[str, CommandSpec] = field(default_factory=lambda: COMMANDS)


def build(env: Mapping[str, str], busy: Callable[[], bool], files: FileStore | None) -> BotService:
    return ShuffleService(paths_from_env(env), busy=busy, files=files)
