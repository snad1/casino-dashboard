"""Stake's allowlist: the exact argv per command, only the verbs stakectl and stake.py have
(no live signals), a login reaching stake.py as three stdin lines only, and the config flow on
Stake's own schema.

The config schema fixture is `stake.py --config-schema` from CLI 1.25.0.
"""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from agent.cli import installed_services
from agent.jobs import JobManager
from agent.runner import RunResult
from agent.services.common import BOOT, BotPaths
from agent.services.goated import COMMANDS as GOATED_COMMANDS
from agent.services.stake import COMMANDS, StakeService, paths_from_env
from agent.services.wolfbet import COMMANDS as WOLFBET_COMMANDS
from agent.validators import InvalidArgs
from tests.test_wolfbet_commands import EXP, FILE_ID, FakeRunner, StubFiles

FIXTURES = Path(__file__).parent / "fixtures"
SCHEMA = json.loads((FIXTURES / "stake-config-schema.json").read_text())
PATHS = BotPaths(
    python=Path("/opt/st/venv/bin/python3"),
    bot=Path("/opt/st/stake.py"),
    ctl=Path("/opt/bin/stakectl"),
    repo=Path("/opt/stakedotcom"),
    export_dir=Path("/var/agent/exports"),
    journalctl=Path("/usr/bin/journalctl"),
)
PY, BOT, CTL, JCTL = (
    "/opt/st/venv/bin/python3",
    "/opt/st/stake.py",
    "/opt/bin/stakectl",
    ("/usr/bin/journalctl"),
)
BOT_CMD = [PY, "-c", BOOT, BOT]


LOGIN = {
    "access_token": "stake-friend-token-fedcba9876543210",
    "lockdown_token": "lockdown-friend-77",
    "cookie": "session=friend-xyz; locale=de",
}
PROXY = "socks5://friend:pw-secret@10.0.0.9:1080"
TG = "123456789:" + "A" * 35


class StakeRunner(FakeRunner):
    async def __call__(
        self, argv: list[str], timeout_s: float, cwd: Path | None = None, stdin: bytes | None = None
    ) -> RunResult:
        if argv[-1] == "--config-schema" and not self.results:
            self.calls.append((list(argv), timeout_s, cwd))
            self.stdins.append(stdin)
            return RunResult(0, json.dumps(SCHEMA), "")
        return await super().__call__(argv, timeout_s, cwd, stdin)


def _service(runner: FakeRunner) -> StakeService:
    return StakeService(PATHS, runner, files=StubFiles())


ARGV_CASES: list[tuple[str, dict[str, Any], list[str]]] = [
    ("start", {}, [CTL, "start"]),
    ("stop", {}, [CTL, "stop"]),
    ("restart", {}, [CTL, "restart"]),
    ("restart_rolling", {}, [CTL, "restart", "--rolling"]),
    ("pause", {"target": "all"}, [CTL, "pause", "all"]),
    ("pause", {"target": 2}, [CTL, "pause", "2"]),
    ("resume", {"target": "all"}, [CTL, "resume", "all"]),
    ("reload", {"target": 10}, [CTL, "reload", "10"]),
    ("status", {}, [*BOT_CMD, "--status", "--json"]),
    ("status", {"lane": 3}, [*BOT_CMD, "--status", "--json", "--lane", "3"]),
    ("lane_stop", {"lane": 2}, [CTL, "stop", "2"]),
    ("lane_start", {"lane": 99}, [CTL, "start", "99"]),
    ("lane_restart", {"lane": 2}, [CTL, "restart", "2"]),
    ("lane_restart_end", {"lane": 5}, [CTL, "restart", "5", "--at-boundary"]),
    (
        "lane_add",
        {"name": "night run", "copy_from": 2},
        [CTL, "lane", "add", "night run", "--from", "2"],
    ),
    ("lane_remove", {"lane": 3}, [CTL, "lane", "remove", "3"]),
    ("lane_rename", {"lane": 3, "name": "fast"}, [CTL, "lane", "rename", "3", "fast"]),
    ("lanes", {"count": 3}, [CTL, "lanes", "3"]),
    ("lanes", {"count": 3, "split": "budget"}, [CTL, "lanes", "3", "--split", "budget"]),
    ("config_show", {}, [*BOT_CMD, "--config-show", "--json"]),
    ("config_schema", {}, [*BOT_CMD, "--config-schema"]),
    ("lane_ids", {}, [*BOT_CMD, "--lane-ids", "all"]),
    ("lane_ids_enabled", {}, [*BOT_CMD, "--lane-ids", "enabled"]),
    ("run_reset", {}, [CTL, "run-reset", "--yes"]),
    ("reset", {}, [CTL, "reset", "--yes"]),
    ("archives", {}, [CTL, "archives"]),
    (
        "stats",
        {"since": "2026-11-01", "lane": 2},
        [*BOT_CMD, "--stats", "--json", "--since", "2026-11-01", "--lane", "2"],
    ),
    ("analytics", {}, [*BOT_CMD, "--analytics", "--json"]),
    ("last_bets", {"count": 5}, [*BOT_CMD, "--last-bets", "5", "--json"]),
    ("session", {"session_id": 12}, [*BOT_CMD, "--session-bets", "12", "--json"]),
    ("presets", {}, [*BOT_CMD, "--list-presets"]),
    ("preset", {"name": "safe"}, [CTL, "preset", "safe"]),
    (
        "export",
        {"session_id": 12, "format": "json"},
        [*BOT_CMD, "--export", f"{EXP}/stake-session-12.json", "--export-session-id", "12"],
    ),
    (
        "export",
        {"session_id": 3},
        [*BOT_CMD, "--export", f"{EXP}/stake-session-3.csv", "--export-session-id", "3"],
    ),
    ("cleanup", {}, [CTL, "cleanup"]),
    ("cleanup", {"days": 7}, [CTL, "cleanup", "7"]),
    (
        "backtest",
        {"simulate": 1000, "seed": 42},
        [*BOT_CMD, "--backtest", "--simulate", "1000", "--seed", "42"],
    ),
    (
        "backtest",
        {"replay_session": 12, "preset": "safe"},
        [*BOT_CMD, "--backtest", "--replay-session", "12", "--preset", "safe"],
    ),
    ("benchmark", {}, [*BOT_CMD, "--benchmark", "20"]),
    ("benchmark", {"count": 5, "lanes": 2}, [*BOT_CMD, "--benchmark", "5", "--lanes", "2"]),
    ("diagnose", {}, [*BOT_CMD, "--diagnose"]),
    ("doctor", {}, [CTL, "doctor"]),
    ("doctor", {"fix": True}, [CTL, "doctor", "--fix", "--yes"]),
    ("update", {}, [CTL, "update"]),
    ("logs", {}, [JCTL, "--user", "-u", "stake", "-n", "200", "--no-pager"]),
    (
        "logs",
        {"service": "tg", "lines": 50},
        [JCTL, "--user", "-u", "stake-tg", "-n", "50", "--no-pager"],
    ),
    (
        "logs_follow",
        {},
        [JCTL, "--user", "-u", "stake", "-n", "50", "-f", "--no-pager"],
    ),
    ("start_all", {}, [CTL, "start-all"]),
    ("stop_all", {}, [CTL, "stop-all"]),
    ("status_all", {}, [CTL, "status-all"]),
    ("version", {}, [CTL, "version"]),
    ("key_list", {}, [*BOT_CMD, "--key-list", "--json"]),
    (
        "key_put",
        {"key_id": "friend-login", "label": "Friend login", "secret": LOGIN, "owner_user_id": 4},
        [
            *BOT_CMD,
            "--key-put",
            "friend-login",
            "--key-label=Friend login",
            "--key-kind=account",
            "--key-owner",
            "4",
            "--json",
        ],
    ),
    (
        "key_put",
        {"key_id": "px", "label": "px", "secret": PROXY, "kind": "proxy"},
        [*BOT_CMD, "--key-put", "px", "--key-label=px", "--key-kind=proxy", "--json"],
    ),
    (
        "key_rotate",
        {"key_id": "friend-login", "secret": LOGIN},
        [*BOT_CMD, "--key-rotate", "friend-login", "--key-kind=account", "--json"],
    ),
    (
        "key_rotate",
        {"key_id": "px", "secret": PROXY},
        [*BOT_CMD, "--key-rotate", "px", "--key-kind=proxy", "--json"],
    ),
    (
        "key_rotate",
        {"key_id": "telegram", "secret": TG},
        [*BOT_CMD, "--key-rotate", "telegram", "--key-kind=telegram", "--json"],
    ),
    ("key_delete", {"key_id": "px"}, [*BOT_CMD, "--key-delete", "px", "--json"]),
    *[(f"tg.{v}", {}, [CTL, "tg", v]) for v in ("start", "stop", "restart", "status")],
]


def test_every_command_has_an_argv_case() -> None:
    assert {name for name, _, _ in ARGV_CASES} == set(COMMANDS)


def test_stake_has_goateds_commands() -> None:
    assert set(COMMANDS) == set(GOATED_COMMANDS)
    assert COMMANDS["benchmark"] is WOLFBET_COMMANDS["benchmark"], "read-only, never asks"


@pytest.mark.parametrize(
    "name,args,argv", ARGV_CASES, ids=[f"{c[0]}-{i}" for i, c in enumerate(ARGV_CASES)]
)
async def test_argv(name: str, args: dict[str, Any], argv: list[str]) -> None:
    runner = StakeRunner()
    await _service(runner).run_command(name, args)
    assert runner.calls[0][0] == argv
    assert runner.calls[0][2] == (PATHS.repo if name == "update" else None)


@pytest.mark.parametrize(
    "name,args",
    [
        ("status", {"lane": 0}),
        ("status", {"lane": 100}),
        ("lane_stop", {"lane": 100}),
        ("lane_remove", {"lane": 1}),
        ("lane_add", {"name": "-x"}),
        ("lanes", {"count": 2, "split": "half"}),
        ("export", {}),
        ("export", {"format": "json"}),
        ("export", {"session_id": 0}),
        ("benchmark", {"count": 2}),
        ("benchmark", {"lanes": 100}),
        ("backtest", {"sessions": 10}),
        ("backtest", {"simulate": 10, "replay_session": 1}),
        ("update", {"branch": "main"}),
        ("logs", {"service": "sshd"}),
        ("key_put", {"key_id": "a", "label": "a", "secret": PROXY}),
        ("key_put", {"key_id": "a", "label": "a", "secret": LOGIN, "kind": "proxy"}),
        ("key_put", {"key_id": "a", "label": "a", "secret": {**LOGIN, "cookie": ""}}),
        ("key_put", {"key_id": "a", "label": "a", "secret": {**LOGIN, "cookie": "a\nb"}}),
        ("key_put", {"key_id": "a", "label": "a", "secret": {**LOGIN, "extra": "x"}}),
        ("key_put", {"key_id": "a", "label": "a", "secret": {"access_token": "short"}}),
        ("key_put", {"key_id": "a", "label": "a", "secret": PROXY, "kind": "key"}),
        ("key_rotate", {"key_id": "../x", "secret": LOGIN}),
    ],
)
async def test_bad_args_run_nothing(name: str, args: dict[str, Any]) -> None:
    runner = StakeRunner()
    with pytest.raises(InvalidArgs):
        await _service(runner).run_command(name, args)
    assert runner.calls == []


def test_the_live_signal_commands_are_goateds() -> None:
    assert {"pause", "resume", "reload"} <= set(COMMANDS)


@pytest.mark.parametrize("name", ["key_put", "key_rotate"])
async def test_a_login_reaches_the_bot_as_three_stdin_lines_only(
    name: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runner = StakeRunner(RunResult(0, json.dumps({"v": 1, "key": {"id": "friend"}}), ""))
    args: dict[str, Any] = {"key_id": "friend", "secret": LOGIN}
    if name == "key_put":
        args["label"] = "Friend"
    service = _service(runner)
    data = await service.run_command(name, args)
    lines = f"{LOGIN['access_token']}\n{LOGIN['lockdown_token']}\n{LOGIN['cookie']}\n"
    assert runner.stdins == [lines.encode()]
    exposed = " ".join(runner.calls[0][0]) + json.dumps(data) + caplog.text
    assert not any(value in exposed for value in LOGIN.values())
    assert "secret" not in service.prepare(name, args).args


async def test_a_proxy_reaches_the_bot_as_one_stdin_line() -> None:
    runner = StakeRunner(RunResult(0, json.dumps({"v": 1, "key": {"id": "px"}}), ""))
    await _service(runner).run_command(
        "key_put", {"key_id": "px", "label": "px", "secret": PROXY, "kind": "proxy"}
    )
    assert runner.stdins == [f"{PROXY}\n".encode()]


async def test_reads_get_no_stdin() -> None:
    runner = StakeRunner()
    await _service(runner).run_command("status", {})
    await _service(runner).run_command("key_list", {})
    assert runner.stdins == [None, None]


def test_long_running_commands_are_jobs_only() -> None:
    handlers = _service(StakeRunner()).handlers()
    long_running = {f"stake.{n}" for n, s in COMMANDS.items() if s.long_running}
    assert long_running == {
        "stake.restart",
        "stake.lanes",
        "stake.export",
        "stake.backtest",
        "stake.benchmark",
        "stake.doctor",
        "stake.update",
        "stake.logs_follow",
    }
    assert not long_running & set(handlers)
    assert {
        "stake.status",
        "stake.config_set",
        "stake.config_dry_run",
        "stake.update_check",
    } <= set(handlers)


def test_mutating_flags_follow_wolfbets() -> None:
    for name, spec in COMMANDS.items():
        assert spec.mutating == WOLFBET_COMMANDS[name].mutating, name


def test_reads_return_json_and_the_rest_text() -> None:
    texts = {n for n, s in COMMANDS.items() if not s.json_output}
    assert {"export", "backtest", "benchmark", "presets", "archives"} <= texts
    assert {
        "status",
        "config_show",
        "config_schema",
        "stats",
        "analytics",
        "last_bets",
        "session",
    }.isdisjoint(texts)


async def test_config_set_runs_the_dry_run_first_on_stakes_schema() -> None:
    runner = StakeRunner(
        RunResult(0, json.dumps(SCHEMA), ""),
        RunResult(0, json.dumps({"v": 1, "base": []}), ""),
        RunResult(0, "Config updated", ""),
    )
    out = await _service(runner).config_set(
        {"pairs": {"maxloss": "0.01", "lane2.mult": "3", "piscope": "run"}}
    )
    pairs = ["max_loss=0.01", "lane2.multiplier_target=3", "profit_increment_scope=run"]
    assert [c[0] for c in runner.calls[1:]] == [
        [*BOT_CMD, "--dry-run", "--json", "--config-set", *pairs],
        [*BOT_CMD, "--config-set", *pairs],
    ]
    assert out["set"] == {"exit_code": 0, "stderr": "", "stdout": "Config updated"}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("rule", "over"),
        ("custom_rules_text", "x"),
        ("access_token", "x"),
        ("cookie", "x"),
        ("lane2.purge_days", "5"),
    ],
)
async def test_a_key_stake_does_not_take_is_refused_before_anything_runs(
    key: str, value: str
) -> None:
    runner = StakeRunner()
    with pytest.raises(InvalidArgs):
        await _service(runner).config_dry_run({"pairs": {key: value}})
    assert [c[0][-1] for c in runner.calls] == ["--config-schema"]


def test_an_export_writes_into_its_own_directory() -> None:
    prepared = _service(StakeRunner()).prepare("export", {"session_id": 12})
    assert prepared.file_id == FILE_ID
    assert prepared.argv[5] == f"{EXP}/stake-session-12.csv"


def test_paths_from_env(tmp_path: Path) -> None:
    paths = paths_from_env({"HOME": "/root", "STATE_DIRECTORY": "/var/lib/casino-agent"})
    assert paths.python == Path("/root/stake-bot/venv/bin/python3")
    assert paths.bot == Path("/root/stake-bot/stake.py")
    assert paths.ctl == Path("/root/.local/bin/stakectl")
    assert paths.repo == Path("/root/stakedotcom")
    custom = paths_from_env({"HOME": "/root", "CASINO_AGENT_STAKE_CTL": "/opt/bin/stakectl"})
    assert custom.ctl == Path("/opt/bin/stakectl")
    with pytest.raises(ValueError, match="absolute: CASINO_AGENT_STAKE_INSTALL_DIR"):
        paths_from_env({"HOME": "/root", "CASINO_AGENT_STAKE_INSTALL_DIR": "stake-bot"})


def _ctl(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)


def test_the_agent_drives_all_four_bots(tmp_path: Path) -> None:
    for ctl in ("wolfctl", "goatedctl", "cgctl", "stakectl"):
        _ctl(tmp_path / ".local/bin" / ctl)
    env = {
        "HOME": str(tmp_path),
        "STATE_DIRECTORY": str(tmp_path / "s"),
        "CASINO_AGENT_SERVICES": "wolfbet,goated,cryptogames,stake",
    }
    services = installed_services(env, JobManager(), None)
    assert [s.name for s in services] == ["wolfbet", "goated", "cryptogames", "stake"]
    handlers = {name for s in services for name in s.handlers()}
    assert {"stake.status", "stake.lane_stop", "stake.key_put", "cryptogames.key_put"} <= handlers
    assert "stake.pause" in handlers


def test_a_missing_stakectl_turns_only_stake_off(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _ctl(tmp_path / ".local/bin/wolfctl")
    caplog.set_level(logging.WARNING)
    env = {
        "HOME": str(tmp_path),
        "STATE_DIRECTORY": str(tmp_path / "s"),
        "CASINO_AGENT_SERVICES": "wolfbet,stake",
    }
    assert [s.name for s in installed_services(env, JobManager(), None)] == ["wolfbet"]
    assert any("stake:" in r.getMessage() and "not found" in r.getMessage() for r in caplog.records)
