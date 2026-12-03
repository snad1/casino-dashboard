"""A window counts only the bets placed inside it.

A session wholly inside counts with its stored totals; one that crosses an edge counts the
bets it placed inside; one with no bets in the window does not count at all.
"""

from datetime import datetime
from pathlib import Path
from types import ModuleType

import asyncpg  # type: ignore[import-untyped]  # ships no type hints
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.wolfbet.analytics import history_report, session_stats
from app.api.analytics import chart_data
from app.history.epochs import epoch_view
from app.ingest.tailer import LIVE_DB
from tests.test_analytics_parity import window
from tests.test_reconcile import copy_all
from tests.wolfbet_db import BotDb, needs_wolfbet

pytestmark = needs_wolfbet

DAY = "2026-01-05"
FROM, TO = f"{DAY}T17:00:00", f"{DAY}T18:00:00"


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"{DAY}T{clock}")


def build(wolfbet: ModuleType, path: Path) -> None:
    """Five lanes around the 17:00 to 18:00 window, one bet a second in each run.

    - lane 12 bets all hour in a session started at 16:23: 4 wins, 3 losses inside.
    - lane 1 starts at 17:55 and bets on past 18:00: 1 loss inside.
    - lane 8 has a whole session inside: its stored totals count.
    - lane 3 bets only before and after the window.
    - lane 2 has an open session from days ago that never bet.
    """
    bot = BotDb(wolfbet, path)

    def session(lane: int, started: str, ended: str | None, bets: int, profit: float) -> int:
        sid = bot.session(lane=lane, started=started)
        bot.conn.execute(
            "UPDATE sessions SET ended_at = ?, total_bets = ?, wins = ?, losses = ?,"
            " profit = ?, wagered = ? WHERE id = ?",
            (ended, bets, bets // 2, bets - bets // 2, profit, float(bets), sid),
        )
        bot.conn.commit()
        return sid

    all_hour = session(12, f"{DAY}T16:23:00", f"{DAY}T18:30:00", 1000, 9.0)
    bot.bets(all_hour, 4, _at("16:59:58"), profit=0.5)
    bot.bets(all_hour, 3, _at("17:30:00"), profit=-0.25)
    bot.bets(all_hour, 4, _at("17:59:58"), profit=0.5)

    late = session(1, f"{DAY}T17:55:00", f"{DAY}T19:04:00", 500, 3.0)
    bot.bets(late, 3, _at("17:59:59"), profit=-0.25)

    inside = session(8, f"{DAY}T17:10:00", f"{DAY}T17:20:00", 10, 0.1)
    bot.conn.execute("UPDATE sessions SET wins = 6, losses = 4 WHERE id = ?", (inside,))
    bot.conn.commit()
    bot.bets(inside, 4, _at("17:10:00"), profit=0.5)

    before = session(3, f"{DAY}T16:00:00", f"{DAY}T16:30:00", 4, 0.2)
    bot.bets(before, 4, _at("16:00:00"))
    after = session(3, f"{DAY}T18:10:00", f"{DAY}T18:20:00", 4, 0.2)
    bot.bets(after, 4, _at("18:10:00"))

    session(2, "2026-01-01T09:00:00", None, 0, 0.0)
    bot.close()


@pytest.fixture
async def history(wolfbet: ModuleType, tmp_path: Path, pg: asyncpg.Connection, service: str) -> str:
    build(wolfbet, tmp_path / LIVE_DB)
    await copy_all(pg, service, tmp_path)
    return service


async def test_a_session_started_before_the_window_counts_its_bets_inside(
    history: str, db_session: AsyncSession
) -> None:
    report = await history_report(db_session, await window(db_session, history, FROM, TO, 12))
    assert report.lifetime.sessions_total == 1
    assert report.lifetime.bets_total == 7
    assert (report.lifetime.wins_total, report.lifetime.losses_total) == (4, 3)
    assert report.lifetime.profit_total == pytest.approx(1.25)
    assert (report.span.first, report.span.last) == (FROM, TO)
    assert report.span.bet_sec == 3600

    stats = await session_stats(db_session, await window(db_session, history, FROM, TO, 12))
    assert (stats.best_win_streak, stats.best_loss_streak) == (2, 3)
    assert stats.max_bets == 7
    assert stats.peak_bps == 1


async def test_a_session_still_betting_after_the_window_stops_at_its_end(
    history: str, db_session: AsyncSession
) -> None:
    report = await history_report(db_session, await window(db_session, history, FROM, TO, 1))
    assert report.lifetime.bets_total == 1
    assert report.lifetime.profit_total == pytest.approx(-0.25)
    assert report.span.last == TO
    assert report.span.span_sec == report.span.bet_sec == 300
    assert report.top_best[0].started_at == f"{DAY}T17:55:00"


async def test_all_lanes_are_the_sum_of_each_lane(history: str, db_session: AsyncSession) -> None:
    every = await history_report(db_session, await window(db_session, history, FROM, TO))
    assert every.lifetime.sessions_total == 3
    assert [(row.lane, row.bets) for row in every.by_lane] == [
        ("Lane 1", 1),
        ("Lane 8", 10),
        ("Lane 12", 7),
    ]
    lanes = [
        await history_report(db_session, await window(db_session, history, FROM, TO, lane))
        for lane in (1, 8, 12)
    ]
    assert every.lifetime.bets_total == sum(r.lifetime.bets_total or 0 for r in lanes) == 18
    assert every.lifetime.profit_total == pytest.approx(
        sum(r.lifetime.profit_total or 0 for r in lanes)
    )
    assert every.span.span_sec == 3600
    assert every.span.bet_sec == 3600 + 300 + 600


async def test_the_charts_end_where_the_window_ends(history: str, db_session: AsyncSession) -> None:
    view = await epoch_view(db_session, history)
    hour = await chart_data(db_session, await window(db_session, history, FROM, TO), view)
    assert [row.hour for row in hour.by_hour] == [17]
    assert sum(row.bets for row in hour.by_hour) == 7 + 1 + 4
    assert sum(b.sessions for b in hour.duration_bins) == 3

    minutes = await chart_data(
        db_session, await window(db_session, history, FROM, f"{DAY}T17:31:00"), view
    )
    assert sum(row.bets for row in minutes.by_hour) == 2 + 3 + 4


async def test_a_session_with_no_bets_in_the_window_does_not_count(
    history: str, db_session: AsyncSession
) -> None:
    quiet = await history_report(
        db_session, await window(db_session, history, "2026-01-04", "2026-01-04")
    )
    assert quiet.lifetime.sessions_total == 0
    assert quiet.span.bet_sec == 0

    everything = await history_report(db_session, await window(db_session, history))
    assert everything.lifetime.sessions_total == 5
