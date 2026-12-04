"""Stake's allowlisted commands: only the verbs stakectl and stake.py have.

stakectl is goatedctl's twin (no pause, resume or reload; `lanes`, `cleanup` and `update`
never prompt; backtest and export print text; an export writes one session), so goated's
table is the base. Its benchmark times read-only balance calls with an optional lane count and
never asks, so it is WolfBet's. Keys are left out until stake.py prints its vault as JSON.
Running and checking a command lives in `agent.services.common`.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from agent.files import FileStore
from agent.services import goated, wolfbet
from agent.services.common import BotPaths, BotService, CommandSpec, _bot
from agent.services.goated import GoatedExportArgs
from agent.services.wolfbet import FollowArgs, LogsArgs

__all__ = ["COMMANDS", "UNIT", "UNITS", "StakeService", "build", "paths_from_env"]

UNITS = {"cli": "stake", "tg": "stake-tg"}
UNIT = "stake"


def paths_from_env(env: Mapping[str, str] = os.environ) -> BotPaths:
    return BotPaths.from_env(
        "stake",
        env,
        bot_file="stake.py",
        install_dir="stake-bot",
        repo_dir="stakedotcom",
        ctl_name="stakectl",
    )


def _export(a: GoatedExportArgs, p: BotPaths) -> list[str]:
    target = p.export_dir / f"stake-session-{a.session_id}.{a.format}"
    return _bot(p, "--export", str(target), "--export-session-id", str(a.session_id))


def _journal(a: LogsArgs | FollowArgs, p: BotPaths, *tail: str) -> list[str]:
    return [str(p.journalctl), "--user", "-u", UNITS[a.service], *tail, "--no-pager"]


COMMANDS: dict[str, CommandSpec] = {
    **{name: spec for name, spec in goated.COMMANDS.items() if not name.startswith("key_")},
    "benchmark": wolfbet.COMMANDS["benchmark"],
    "export": CommandSpec(GoatedExportArgs, _export, 600, long_running=True, writes_file=True),
    "logs": CommandSpec(LogsArgs, lambda a, p: _journal(a, p, "-n", str(a.lines)), 30),
    "logs_follow": CommandSpec(
        FollowArgs, lambda a, p: _journal(a, p, "-n", "50", "-f"), 86400, long_running=True
    ),
}


@dataclass
class StakeService(BotService):
    """Stake's commands, under `stake.*`."""

    name: str = "stake"
    commands: Mapping[str, CommandSpec] = field(default_factory=lambda: COMMANDS)


def build(env: Mapping[str, str], busy: Callable[[], bool], files: FileStore | None) -> BotService:
    return StakeService(paths_from_env(env), busy=busy, files=files)
