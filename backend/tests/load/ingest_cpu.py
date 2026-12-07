"""CPU of the ingest tailer polling live SQLite files, as on the production host.

Builds one bot database per service in a temp dir (the bets and sessions columns the tailer
reads, WAL mode as the bots run), then a separate process inserts bets into some of them at
the given rates while the others stay idle. One `Tailer` per file runs its normal poll loop
against a stand-in for Timescale that only accepts rows, so what is measured is the tailer's
own work: stat, open, probe, read, records. Only this process's CPU time is counted.

    uv run python -m tests.load.ingest_cpu --seconds 60

It is not part of the test suite.
"""

import argparse
import asyncio
import json
import multiprocessing
import os
import sqlite3
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.ingest.tailer import LIVE_DB, SESSION_COLUMNS, Tailer

SCHEMA = (
    "CREATE TABLE sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    + ", ".join(f"{c} {'INTEGER' if c == 'lane' else 'TEXT'}" for c in SESSION_COLUMNS)
    + ")",
    "CREATE TABLE bets (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, session_id INTEGER,"
    " amount REAL, multiplier REAL, rule TEXT, bet_value REAL, result_value REAL, state TEXT,"
    " profit REAL, balance_after REAL)",
)


class FakeTimescale:
    """Accepts what the tailer writes and answers its few reads like an empty database."""

    def __init__(self) -> None:
        self.rows = 0
        self._epochs = 0

    async def execute(self, *args: Any) -> str:
        return "OK"

    async def executemany(self, statement: str, records: list[Any]) -> None:
        return None

    async def fetch(self, *args: Any) -> list[Any]:
        return []

    async def fetchval(self, statement: str, *args: Any) -> int:
        if statement.startswith("INSERT INTO db_epochs"):
            self._epochs += 1
            return self._epochs
        return 0

    async def copy_records_to_table(self, table: str, *, records: list[Any], columns: Any) -> None:
        self.rows += len(records)

    @asynccontextmanager
    async def _transaction(self) -> Any:
        yield

    def transaction(self) -> Any:
        return self._transaction()


def build(path: Path, lanes: int, bets: int) -> None:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    for statement in SCHEMA:
        connection.execute(statement)
    for lane in range(1, lanes + 1):
        connection.execute(
            "INSERT INTO sessions (lane, started_at, currency, total_bets) VALUES (?, ?, 'btc', 0)",
            (lane, "2026-01-05T10:00:00"),
        )
    write_bets(connection, lanes, bets, 0)
    connection.commit()
    connection.close()


def write_bets(connection: sqlite3.Connection, lanes: int, count: int, start: int) -> None:
    at = datetime(2026, 1, 5, 10, 0)
    connection.executemany(
        "INSERT INTO bets (session_id, timestamp, amount, multiplier, rule, bet_value,"
        " result_value, state, profit, balance_after) VALUES (?,?,1.0,2.0,'over',50,60,'win',1,?)",
        [
            ((i % lanes) + 1, (at + timedelta(milliseconds=i)).isoformat(), 100.0 + i)
            for i in range(start, start + count)
        ],
    )


def writer(path: Path, lanes: int, rate: float, seconds: float) -> None:
    """One commit per bet, as the bots write."""
    connection = sqlite3.connect(path)
    started, written = time.monotonic(), 0
    while (now := time.monotonic()) - started < seconds:
        due = int((now - started) * rate)
        for _ in range(due - written):
            write_bets(connection, lanes, 1, 1_000_000 + written)
            connection.commit()
            written += 1
        time.sleep(0.002)
    connection.close()


async def measure(dirs: list[Path], seconds: float, warmup: float) -> dict[str, Any]:
    db = FakeTimescale()
    stop = asyncio.Event()
    tailers = []
    for number, directory in enumerate(dirs):
        tailer = Tailer(db, f"svc{number}", directory, "UTC", archive_glob=None)
        await tailer.prepare()
        tailers.append(asyncio.create_task(tailer.run(stop)))
    await asyncio.sleep(warmup)
    rows0 = db.rows
    cpu0, wall0 = time.process_time(), time.monotonic()
    await asyncio.sleep(seconds)
    cpu, wall = time.process_time() - cpu0, time.monotonic() - wall0
    rows = db.rows - rows0
    stop.set()
    await asyncio.gather(*tailers)
    return {
        "cpu_pct_of_core": round(cpu / wall * 100, 2),
        "rows_per_s": round(rows / wall, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--warmup", type=float, default=5.0)
    parser.add_argument("--rates", default="59:4,5:1", help="rate:lanes per busy bot")
    parser.add_argument("--idle", type=int, default=4, help="bots whose file never changes")
    args = parser.parse_args()
    busy = [(float(r), int(lanes)) for r, lanes in (p.split(":") for p in args.rates.split(","))]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as root:
        dirs = []
        for number in range(len(busy) + args.idle):
            directory = Path(root) / f"bot{number}"
            directory.mkdir()
            lanes = busy[number][1] if number < len(busy) else 1
            build(directory / LIVE_DB, lanes, 2000)
            dirs.append(directory)
        writers = [
            multiprocessing.Process(
                target=writer,
                args=(dirs[n] / LIVE_DB, lanes, rate, args.seconds + args.warmup + 2),
            )
            for n, (rate, lanes) in enumerate(busy)
        ]
        for process in writers:
            process.start()
        try:
            result = asyncio.run(measure(dirs, args.seconds, args.warmup))
        finally:
            for process in writers:
                process.join()
    print(json.dumps(result))


if __name__ == "__main__":
    main()
