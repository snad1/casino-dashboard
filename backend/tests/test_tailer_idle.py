"""An idle bot's file is not reopened on every poll, and a busy one is opened once per poll.

The tailer polls each live file four times a second. Opening SQLite, the epoch probe and the
bets read used to cost two connections per poll even when nothing had changed, which on a
host with several idle bots was most of ingest's CPU.
"""

import os
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import asyncpg  # type: ignore[import-untyped]  # ships no type hints
import pytest

from app.ingest import tailer as tailer_module
from app.ingest.tailer import LIVE_DB, SETTLE_NS, Tailer, _FileState
from tests.wolfbet_db import BotDb, needs_wolfbet

T0 = datetime(2026, 1, 5, 10, 0)


def _age(path: Path, seconds: float = 30.0) -> None:
    """Set the file's and its `-wal`'s mtime into the past, as for a bot that went quiet."""
    past = time.time_ns() - int(seconds * 1e9)
    for name in (path, path.with_name(path.name + "-wal")):
        if name.exists():
            os.utime(name, ns=(past, past))


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every SQLite read the tailer makes, by the path it opened."""
    seen: list[str] = []
    real = tailer_module.read_once

    def counting(source: Any, query: Callable[..., Any]) -> Any:
        seen.append(source.path.name)
        return real(source, query)

    monkeypatch.setattr(tailer_module, "read_once", counting)
    return seen


async def _count(pg: asyncpg.Connection, service: str) -> int:
    value: int = await pg.fetchval("SELECT count(*) FROM bets WHERE service = $1", service)
    return value


async def _caught_up(tailer: Tailer) -> None:
    for _ in range(100):
        if not await tailer.step():
            return
    raise AssertionError("tailer never caught up")


@needs_wolfbet
async def test_a_quiet_file_is_not_opened_until_it_changes(
    wolfbet: ModuleType, tmp_path: Path, pg: asyncpg.Connection, service: str, reads: list[str]
) -> None:
    bot = BotDb(wolfbet, tmp_path / LIVE_DB)
    session = bot.session()
    bot.bets(session, 10, T0)
    _age(tmp_path / LIVE_DB)
    tailer = Tailer(pg, service, tmp_path, "UTC")
    await tailer.prepare()
    await _caught_up(tailer)
    reads.clear()
    for _ in range(5):
        assert await tailer.step() is False
    assert reads == []
    bot.bets(session, 3, T0)
    await tailer.step()
    assert reads, "a write must be read on the next poll"
    assert await _count(pg, service) == 13
    bot.close()


@needs_wolfbet
async def test_a_file_written_just_now_is_read_on_every_poll(
    wolfbet: ModuleType,
    tmp_path: Path,
    pg: asyncpg.Connection,
    service: str,
    reads: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its mtime may not have moved yet for a write made in the same clock tick. The settle
    time is stretched so a slow test host still counts every write as just made."""
    monkeypatch.setattr(tailer_module, "SETTLE_NS", 3600 * 10**9)
    bot = BotDb(wolfbet, tmp_path / LIVE_DB)
    bot.bets(bot.session(), 10, T0)
    tailer = Tailer(pg, service, tmp_path, "UTC")
    await tailer.prepare()
    await _caught_up(tailer)
    reads.clear()
    for _ in range(3):
        await tailer.step()
    assert len(reads) >= 3
    bot.close()


@needs_wolfbet
async def test_a_quiet_file_is_still_read_now_and_then(
    wolfbet: ModuleType,
    tmp_path: Path,
    pg: asyncpg.Connection,
    service: str,
    reads: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tailer_module, "LIVE_RECHECK_SECONDS", 0.0)
    bot = BotDb(wolfbet, tmp_path / LIVE_DB)
    bot.bets(bot.session(), 10, T0)
    _age(tmp_path / LIVE_DB)
    tailer = Tailer(pg, service, tmp_path, "UTC")
    await tailer.prepare()
    await _caught_up(tailer)
    reads.clear()
    await tailer.step()
    assert reads
    bot.close()


@needs_wolfbet
async def test_a_poll_of_the_file_being_copied_opens_it_once(
    wolfbet: ModuleType,
    tmp_path: Path,
    pg: asyncpg.Connection,
    service: str,
    reads: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The epoch check and the bets read share one read; the lane column is asked once."""
    monkeypatch.setattr(tailer_module, "SESSION_SYNC_SECONDS", 3600.0)
    lane_checks: list[int] = []
    real_has_lane = tailer_module._has_lane

    def counting_has_lane(connection: Any) -> bool:
        lane_checks.append(1)
        return real_has_lane(connection)

    monkeypatch.setattr(tailer_module, "_has_lane", counting_has_lane)
    bot = BotDb(wolfbet, tmp_path / LIVE_DB)
    session = bot.session(lane=2)
    bot.bets(session, 10, T0)
    tailer = Tailer(pg, service, tmp_path, "UTC")
    await tailer.prepare()
    await _caught_up(tailer)
    reads.clear()
    lane_checks.clear()
    for batch in range(3):
        bot.bets(session, 2, T0)
        await tailer.step()
        assert len(reads) == batch + 1
    assert lane_checks == []
    lanes = await pg.fetch("SELECT DISTINCT lane FROM bets WHERE service = $1", service)
    assert [r["lane"] for r in lanes] == [2]
    assert await _count(pg, service) == 16
    bot.close()


@needs_wolfbet
async def test_a_reset_seen_through_the_one_read_still_starts_a_new_epoch(
    wolfbet: ModuleType, tmp_path: Path, pg: asyncpg.Connection, service: str
) -> None:
    live = tmp_path / LIVE_DB
    bot = BotDb(wolfbet, live)
    bot.bets(bot.session(started="2026-01-04T09:00:00"), 4, T0)
    tailer = Tailer(pg, service, tmp_path, "UTC")
    await tailer.prepare()
    await _caught_up(tailer)
    bot.close()
    live.rename(tmp_path / ".wolfbet_autobot-20260105-120000.db")
    fresh = BotDb(wolfbet, live)
    fresh.bets(fresh.session(started="2026-01-06T09:00:00"), 6, T0)
    await _caught_up(tailer)
    epochs = await pg.fetchval("SELECT count(*) FROM db_epochs WHERE service = $1", service)
    assert epochs == 2
    assert await _count(pg, service) == 10
    fresh.close()


class TestFileState:
    def _write(self, path: Path, data: bytes, mtime_ns: int) -> None:
        path.write_bytes(data)
        os.utime(path, ns=(mtime_ns, mtime_ns))

    def test_same_settled_state_counts_as_unchanged(self, tmp_path: Path) -> None:
        db = tmp_path / "bot.db"
        self._write(db, b"x" * 10, time.time_ns() - 10 * 10**9)
        first = _FileState.of(db)
        second = _FileState.of(db)
        assert first is not None and second is not None
        assert second.settled_same(first, time.monotonic())

    def test_a_state_taken_right_after_a_write_never_counts_as_unchanged(
        self, tmp_path: Path
    ) -> None:
        db = tmp_path / "bot.db"
        self._write(db, b"x" * 10, time.time_ns() - SETTLE_NS // 2)
        first = _FileState.of(db)
        second = _FileState.of(db)
        assert first is not None and second is not None
        assert first.files == second.files
        assert not second.settled_same(first, time.monotonic())

    @pytest.mark.parametrize("change", ["size", "mtime", "wal", "inode"])
    def test_any_change_to_the_file_or_its_wal_is_seen(self, tmp_path: Path, change: str) -> None:
        db = tmp_path / "bot.db"
        old = time.time_ns() - 10 * 10**9
        self._write(db, b"x" * 10, old)
        first = _FileState.of(db)
        if change == "size":
            self._write(db, b"x" * 11, old)
        elif change == "mtime":
            self._write(db, b"x" * 10, old + 1)
        elif change == "wal":
            self._write(db.with_name("bot.db-wal"), b"", old)
        else:
            replacement = tmp_path / "new.db"
            self._write(replacement, b"x" * 10, old)
            replacement.replace(db)
        second = _FileState.of(db)
        assert second is not None
        assert not second.settled_same(first, time.monotonic())

    def test_a_missing_file_has_no_state(self, tmp_path: Path) -> None:
        assert _FileState.of(tmp_path / "missing.db") is None

    def test_the_backstop_expires_an_old_state(self, tmp_path: Path) -> None:
        db = tmp_path / "bot.db"
        self._write(db, b"x", time.time_ns() - 10 * 10**9)
        first = _FileState.of(db)
        second = _FileState.of(db)
        assert first is not None and second is not None
        later = first.taken_monotonic + tailer_module.LIVE_RECHECK_SECONDS + 1
        assert not second.settled_same(first, later)
