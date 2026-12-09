"""Bot commands run through BOOT: the bot sees what `python bot.py` gives it, from cached .pyc."""

import os
import resource
import stat
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent.runner import RunResult, run
from agent.services import cryptogames, duckdice, goated, shuffle, stake, wolfbet
from agent.services.common import BOOT, BotPaths, _bot

FAKEBOT = """\
import os, sys
print(sys.argv)
print(__file__)
print(__name__)
print(os.getcwd())
print(sys.path[0])
if sys.argv[1:2] == ["boom"]:
    raise RuntimeError("boom")
sys.exit(int(sys.argv[1]) if sys.argv[1:2] and sys.argv[1].isdigit() else 0)
"""

PATHS = {
    "wolfbet": wolfbet.paths_from_env({"HOME": "/root"}),
    "goated": goated.paths_from_env({"HOME": "/root"}),
    "shuffle": shuffle.paths_from_env({"HOME": "/root"}),
    "stake": stake.paths_from_env({"HOME": "/root"}),
    "cryptogames": cryptogames.paths_from_env({"HOME": "/root"}),
    "duckdice": duckdice.paths_from_env({"HOME": "/root"}),
}


@pytest.fixture
def bot_dir(tmp_path: Path) -> Iterator[Path]:
    directory = tmp_path / "fake-bot"
    directory.mkdir()
    (directory / "fakebot.py").write_text(FAKEBOT)
    yield directory
    directory.chmod(0o755)


@pytest.fixture
def read_only_bot_dir(bot_dir: Path) -> Path:
    bot_dir.chmod(stat.S_IRUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP)
    return bot_dir


def _paths(bot: Path) -> BotPaths:
    return BotPaths(
        python=Path(sys.executable),
        bot=bot,
        ctl=Path("/bin/true"),
        repo=bot.parent,
        export_dir=bot.parent,
        journalctl=Path("/bin/true"),
    )


async def _both(bot: Path, cwd: Path, *args: str) -> tuple[RunResult, RunResult]:
    old = await run([sys.executable, str(bot), *args], 30, cwd=cwd)
    new = await run(_bot(_paths(bot), *args), 30, cwd=cwd)
    return old, new


@pytest.mark.parametrize("name", sorted(PATHS))
def test_every_bot_runs_through_the_one_boot(name: str) -> None:
    paths = PATHS[name]
    argv = _bot(paths, "--status", "--json")
    assert argv == [str(paths.python), "-c", BOOT, str(paths.bot), "--status", "--json"]
    assert argv[2] is BOOT
    assert os.path.isabs(argv[0])


@pytest.mark.parametrize("name", sorted(PATHS))
def test_the_module_name_is_the_configured_bot_file(name: str) -> None:
    custom = {"HOME": "/root", f"CASINO_AGENT_{name.upper()}_INSTALL_DIR": "/opt/x"}
    paths = sys.modules[f"agent.services.{name}"].paths_from_env(custom)
    assert paths.bot.parent == Path("/opt/x")
    assert paths.bot.name == PATHS[name].bot.name
    assert paths.bot.stem.isidentifier()


@pytest.mark.parametrize("bot_file", ["bot", "bot.sh", "my-bot.py", "1bot.py", "a.b.py"])
def test_a_bot_file_that_is_no_module_name_is_refused(bot_file: str) -> None:
    with pytest.raises(ValueError, match="Python module name"):
        BotPaths.from_env(
            "demo",
            {"HOME": "/root"},
            bot_file=bot_file,
            install_dir="demo-bot",
            repo_dir="demo",
            ctl_name="democtl",
        )


@pytest.mark.parametrize("args", [(), ("3",), ("boom",), ("--lane-ids", "all")])
async def test_the_bot_sees_what_a_script_run_gives_it(
    bot_dir: Path, tmp_path: Path, args: tuple[str, ...]
) -> None:
    old, new = await _both(bot_dir / "fakebot.py", tmp_path, *args)
    assert new.stdout == old.stdout
    assert new.exit_code == old.exit_code
    lines = new.stdout.splitlines()
    assert lines[1:] == [str(bot_dir / "fakebot.py"), "__main__", str(tmp_path), str(bot_dir)]


async def test_the_second_run_loads_cached_bytecode(bot_dir: Path, tmp_path: Path) -> None:
    argv = _bot(_paths(bot_dir / "fakebot.py"), "1")
    await run(argv, 30, cwd=tmp_path)
    cached = list((bot_dir / "__pycache__").glob("fakebot.*.pyc"))
    assert len(cached) == 1
    written = cached[0].stat().st_mtime_ns
    second = await run(argv, 30, cwd=tmp_path)
    assert second.exit_code == 1
    assert cached[0].stat().st_mtime_ns == written


async def test_a_read_only_bot_dir_still_runs(read_only_bot_dir: Path, tmp_path: Path) -> None:
    old, new = await _both(read_only_bot_dir / "fakebot.py", tmp_path, "2")
    assert (new.stdout, new.exit_code) == (old.stdout, old.exit_code) == (old.stdout, 2)
    assert not (read_only_bot_dir / "__pycache__").exists()


async def _child_cpu(argv: list[str], cwd: Path) -> float:
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = await run(argv, 60, cwd=cwd)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    assert result.exit_code == 0, result.stderr
    return (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)


async def test_a_large_bot_costs_less_cpu_from_the_second_run(
    bot_dir: Path, tmp_path: Path
) -> None:
    body = "".join(
        f"def f{i}(a, b):\n    c = [a * k + b for k in range({i % 7 + 1})]\n    return sum(c)\n\n"
        for i in range(2500)
    )
    bot = bot_dir / "bigbot.py"
    bot.write_text(body + "print(f42(1, 2))\n")
    boot = _bot(_paths(bot))
    await run(boot, 60, cwd=tmp_path)
    script = min([await _child_cpu([sys.executable, str(bot)], tmp_path) for _ in range(3)])
    cached = min([await _child_cpu(boot, tmp_path) for _ in range(3)])
    assert cached <= 0.8 * script, (script, cached)
