"""CryptoGames' bot database tails into history through its registry entry's bet columns: the
multiplier and dice rule land as WolfBet's do, and the fixed 0 the bot stores as `bet_value`
is not taken for a value."""

import sqlite3
from pathlib import Path

import asyncpg  # type: ignore[import-untyped]  # ships no type hints

from app import registry
from app.ingest.tailer import Tailer

# cryptogames.py's own tables, as `init_db` creates them (the columns the tailer reads).
_CRYPTOGAMES_SCHEMA = """
CREATE TABLE sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, ended_at TEXT, currency TEXT,
    game TEXT, strategy TEXT, base_bet REAL, multiplier REAL, total_bets INTEGER DEFAULT 0,
    wins INTEGER DEFAULT 0, losses INTEGER DEFAULT 0, profit REAL DEFAULT 0,
    wagered REAL DEFAULT 0, start_balance REAL, end_balance REAL, lane INTEGER DEFAULT 1
);
CREATE TABLE bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, timestamp TEXT, amount REAL,
    multiplier REAL, rule TEXT, bet_value REAL, result_value REAL, state TEXT, profit REAL,
    balance_after REAL
);
"""


def _cryptogames_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(_CRYPTOGAMES_SCHEMA)
    conn.execute(
        "INSERT INTO sessions (started_at, currency, game, strategy, total_bets, lane)"
        " VALUES ('2026-01-05T10:00:00', 'doge', 'dice', 'Martingale', 2, 2)"
    )
    conn.executemany(
        "INSERT INTO bets (session_id, timestamp, amount, multiplier, rule, bet_value,"
        " result_value, state, profit, balance_after) VALUES (1, ?, 0.01, 2.0, ?, 0, ?, ?, ?, ?)",
        [
            ("2026-01-05T10:00:01", "under", 42.31, "win", 0.01, 10.01),
            ("2026-01-05T10:00:02", "over", 12.5, "loss", -0.01, 10.0),
        ],
    )
    conn.commit()
    conn.close()


async def test_cryptogames_bets_land_with_their_rule_and_no_bet_value(
    tmp_path: Path, pg: asyncpg.Connection, service: str
) -> None:
    entry = registry.KNOWN["cryptogames"]
    _cryptogames_db(tmp_path / entry.files.live_db)
    tailer = Tailer(
        pg,
        service,
        tmp_path,
        "UTC",
        live_name=entry.files.live_db,
        archive_glob=entry.files.archive_glob,
        bet_columns=entry.bets,
    )
    await tailer.prepare()
    for _ in range(100):
        if not await tailer.step():
            break
    bets = await pg.fetch(
        "SELECT lane, multiplier, rule, bet_value, result_value, state FROM bets"
        " WHERE service = $1 ORDER BY src_id",
        service,
    )
    assert [tuple(row) for row in bets] == [
        (2, 2.0, "under", None, 42.31, "win"),
        (2, 2.0, "over", None, 12.5, "loss"),
    ]
    game = await pg.fetchval("SELECT game FROM sessions WHERE service = $1", service)
    assert game == "dice"
