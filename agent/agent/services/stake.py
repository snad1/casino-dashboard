"""Stake's allowlisted commands: only the verbs stakectl and stake.py have.

stakectl is goatedctl's twin (pause, resume and reload signal the lanes; `lanes`, `cleanup` and
`update` never prompt; backtest and export print text; an export writes one session), so
goated's table is the base. Its benchmark times read-only balance calls with an optional lane
count and never asks, so it is WolfBet's. A Stake login is one vault `account` (access token,
lockdown token, cookie) that reaches stake.py as three stdin lines; a proxy or the Telegram
token is one. Running and checking a command lives in `agent.services.common`.
"""

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from agent.files import FileStore
from agent.services import goated, wolfbet
from agent.services.common import BotPaths, BotService, CommandSpec, _bot, _opt
from agent.services.goated import GoatedExportArgs
from agent.services.wolfbet import FollowArgs, LogsArgs
from agent.validators import Args, KeyId, KeyLabel, KeySecret

__all__ = [
    "COMMANDS",
    "UNIT",
    "UNITS",
    "StakeAccount",
    "StakeService",
    "build",
    "paths_from_env",
]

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


_LOGIN_LINE = re.compile(r"[\x20-\x7e]+")
TG_KEY_ID = "telegram"


def _login_line(value: str) -> str:
    if not _LOGIN_LINE.fullmatch(value):
        raise ValueError("must be printable text on one line")
    return value


LoginLine = Annotated[str, Field(max_length=8192), AfterValidator(_login_line)]


class StakeAccount(Args):
    """One Stake login, written to stake.py's stdin one field per line in this order."""

    access_token: KeySecret
    lockdown_token: LoginLine
    cookie: LoginLine


class StakeKeyPutArgs(Args):
    key_id: KeyId
    label: KeyLabel
    secret: StakeAccount | KeySecret
    owner_user_id: int | None = Field(default=None, ge=1)
    kind: Literal["account", "proxy", "telegram"] = "account"

    @model_validator(mode="after")
    def _login_is_an_account(self) -> "StakeKeyPutArgs":
        if (self.kind == "account") != isinstance(self.secret, StakeAccount):
            raise ValueError("an account takes the three login fields, any other kind one secret")
        return self


class StakeKeyRotateArgs(Args):
    key_id: KeyId
    secret: StakeAccount | KeySecret

    @property
    def kind(self) -> str:
        """stake.py refuses a rotate whose kind differs from the stored entry's."""
        if isinstance(self.secret, StakeAccount):
            return "account"
        return "telegram" if self.key_id == TG_KEY_ID else "proxy"


def _export(a: GoatedExportArgs, p: BotPaths) -> list[str]:
    target = p.export_dir / f"stake-session-{a.session_id}.{a.format}"
    return _bot(p, "--export", str(target), "--export-session-id", str(a.session_id))


def _journal(a: LogsArgs | FollowArgs, p: BotPaths, *tail: str) -> list[str]:
    return [str(p.journalctl), "--user", "-u", UNITS[a.service], *tail, "--no-pager"]


COMMANDS: dict[str, CommandSpec] = {
    **goated.COMMANDS,
    "benchmark": wolfbet.COMMANDS["benchmark"],
    "key_put": CommandSpec(
        StakeKeyPutArgs,
        lambda a, p: _bot(
            p,
            "--key-put",
            a.key_id,
            f"--key-label={a.label}",
            f"--key-kind={a.kind}",
            *_opt("--key-owner", a.owner_user_id),
            "--json",
        ),
        30,
        mutating=True,
        json_output=True,
        stdin_field="secret",
    ),
    "key_rotate": CommandSpec(
        StakeKeyRotateArgs,
        lambda a, p: _bot(p, "--key-rotate", a.key_id, f"--key-kind={a.kind}", "--json"),
        30,
        mutating=True,
        json_output=True,
        stdin_field="secret",
    ),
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
