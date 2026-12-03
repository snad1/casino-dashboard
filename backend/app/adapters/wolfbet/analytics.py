"""The `wolfbet.py --analytics --json` report, and the same report rebuilt from history.

The models mirror `contracts/schemas/wolfbet-cli-analytics-v1.json` field for field and
refuse anything else, so a drifted or tampered reply never reaches the browser.

`history_report` answers from the dashboard's copy of the sessions with the bot's own
aggregates (`wolfbet.py` `_analytics_data`): one epoch only, as the bot reads only its live
database (the current epoch unless an archived one is asked for); missing values counted
as 0 and a missing lane as lane 1. Times come back as the naive local ISO strings the bot
prints.

A window counts only what happened inside it, on the host's clock, a bare `until` date
counting the whole day. A session wholly inside counts with its stored totals; a session
that crosses either edge counts the bets it placed inside, so a lane that bet all hour in
a session started earlier shows that hour, and one still betting after `until` stops
there. With no window every session counts whole, as the bot's own report does. Sessions
with no bets in the window are left out.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.key_lanes import MAIN_KEY
from app.ingest.tailer import aware

TOP_SESSIONS = 5


class _Doc(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Window(_Doc):
    since: str | None
    until: str | None
    lane: int | None


class Lifetime(_Doc):
    sessions_total: float | None
    bets_total: float | None
    wins_total: float | None
    losses_total: float | None
    wagered_total: float | None
    profit_total: float | None
    best_profit: float | None
    worst_profit: float | None
    sessions_in_profit: float | None
    sessions_in_loss: float | None
    win_rate_pct: float | None


class Span(_Doc):
    first: str | None
    last: str | None
    span_sec: float
    bet_sec: float


class _Group(_Doc):
    sessions: int
    bets: float
    wins: float
    losses: float
    profit: float
    wagered: float


class GameRow(_Group):
    game: str


class StrategyRow(_Group):
    strategy: str


class LaneRow(_Group):
    lane: str


class TopSession(_Doc):
    id: int
    game: str
    strategy: str
    bets: float | None
    wins: float | None
    losses: float | None
    profit: float | None
    wagered: float | None
    started_at: str | None


class AnalyticsReport(_Doc):
    v: Literal[1]
    window: Window
    lifetime: Lifetime
    span: Span
    by_game: list[GameRow]
    by_strategy: list[StrategyRow]
    by_lane: list[LaneRow]
    top_best: list[TopSession]
    top_worst: list[TopSession]


class SessionWindow:
    """The sessions that ran in a window, and what each did inside it, as SQL over history."""

    def __init__(
        self,
        service: str,
        since: str | None,
        until: str | None,
        lane: int | None,
        zone: ZoneInfo,
        epochs: list[int],
        keys: Sequence[str] | None = None,
    ) -> None:
        self.since, self.until, self.lane, self.keys = since, until, lane, keys
        self.zone = zone
        self.epochs = epochs
        self.start = aware(since, zone) if since else None
        self.end = _end(until, zone) if until else None
        self._conds = ["{t}service = :service"]
        self.params: dict[str, Any] = {"service": service, "epochs": epochs}
        if self.start is not None:
            self._conds.append("coalesce({t}ended_at, now()) > :start")
            self.params["start"] = self.start
        if self.end is not None:
            self._conds.append("{t}started_at < :end")
            self.params["end"] = self.end
        if lane is not None:
            self._conds.append("{t}lane = :lane")
            self.params["lane"] = lane
        if keys is not None:
            self._conds.append("coalesce({t}key_ref, :main_key) = ANY(:keys)")
            self.params["keys"] = list(keys)
            self.params["main_key"] = MAIN_KEY
        self.conditions = self.on("")
        self._rows: list[dict[str, Any]] | None = None

    def on(self, alias: str) -> str:
        """The window's conditions on the sessions table, its columns prefixed with `alias`."""
        return " AND ".join(c.format(t=alias) for c in self._conds)

    @property
    def in_epochs(self) -> str:
        """The sessions that ran in the window, limited to its epochs: what that bot
        database holds."""
        return f"{self.conditions} AND epoch_id = ANY(:epochs)"

    def _inside(self, alias: str) -> str:
        conds = ["true"]
        if self.start is not None:
            conds.append(f"{alias}started_at >= :start")
        if self.end is not None:
            conds.append(f"coalesce({alias}ended_at, now()) <= :end")
        return " AND ".join(conds)

    async def rows(self, db: AsyncSession) -> list[dict[str, Any]]:
        """One row per session that bet in the window, read once and kept: every figure of a
        report comes from them, and a session cut at an edge costs a scan of its bets."""
        if self._rows is None:
            sql = f"{self._sql()}SELECT * FROM w ORDER BY started_at, src_id"  # noqa: S608  # nosec B608: fixed SQL, values are bound
            self._rows = await _rows(db, sql, self.params)
        return self._rows

    def _sql(self) -> str:
        """`WITH` the window's per-session rows as `w`: the sessions columns the reports read,
        each counted inside the window, plus `first_at`, `last_at` and `bet_sec`, the part of
        the session in the window."""
        first = "greatest(s.started_at, :start)" if self.start is not None else "s.started_at"
        last = "coalesce(s.ended_at, now())"
        if self.end is not None:
            last = f"least({last}, :end)"
        ctes = [
            f"w_s AS (SELECT * FROM sessions WHERE {self.in_epochs})",  # noqa: S608  # nosec B608: fixed SQL, values are bound
            "w_in AS (SELECT src_id, lane, game, strategy, started_at, total_bets, wins, losses,"  # noqa: S608  # nosec B608: fixed SQL, values are bound
            " profit, wagered, max_win_streak, max_loss_streak, highest_balance,"
            " bets_per_second, bets_per_minute, peak_bps, peak_bpm,"
            " started_at AS first_at, coalesce(ended_at, now()) AS last_at"
            f" FROM w_s WHERE {self._inside('')} AND coalesce(total_bets, 0) > 0)",
        ]
        parts = "SELECT * FROM w_in"
        if self.start is not None or self.end is not None:
            bounds = "".join(
                f" AND b.ts {op} :{name}"
                for op, name, value in ((">=", "start", self.start), ("<", "end", self.end))
                if value is not None
            )
            ctes += [
                "w_eb AS (SELECT b.session_src_id AS src_id, b.src_id AS bet_id, b.ts,"  # noqa: S608  # nosec B608: fixed SQL, values are bound
                " b.state = 'win' AS won, b.profit, b.amount, b.balance_after"
                " FROM bets b JOIN w_s s ON b.service = s.service AND b.epoch_id = s.epoch_id"
                f" AND b.session_src_id = s.src_id WHERE NOT ({self._inside('s.')}){bounds})",
                "w_sum AS (SELECT src_id, count(*) AS bets, count(*) FILTER (WHERE won) AS wins,"
                " coalesce(sum(profit), 0) AS profit, coalesce(sum(amount), 0) AS wagered,"
                " max(balance_after) AS highest FROM w_eb GROUP BY src_id)",
                "w_run AS (SELECT src_id, won, count(*) AS n FROM (SELECT src_id, won,"
                " row_number() OVER (PARTITION BY src_id ORDER BY ts, bet_id)"
                " - row_number() OVER (PARTITION BY src_id, won ORDER BY ts, bet_id) AS grp"
                " FROM w_eb) r GROUP BY src_id, won, grp)",
                "w_streak AS (SELECT src_id, coalesce(max(n) FILTER (WHERE won), 0) AS win,"
                " coalesce(max(n) FILTER (WHERE NOT won), 0) AS loss FROM w_run GROUP BY src_id)",
                "w_rate AS (SELECT src_id, max(n) FILTER (WHERE unit = 's') AS bps,"
                " max(n) FILTER (WHERE unit = 'm') AS bpm FROM ("
                "SELECT src_id, 's' AS unit, count(*) AS n FROM w_eb"
                " GROUP BY src_id, date_trunc('second', ts)"
                " UNION ALL SELECT src_id, 'm', count(*) FROM w_eb"
                " GROUP BY src_id, date_trunc('minute', ts)) x GROUP BY src_id)",
                "w_edge AS (SELECT s.src_id, s.lane, s.game, s.strategy, s.started_at,"  # noqa: S608  # nosec B608: fixed SQL, values are bound
                " a.bets, a.wins, a.bets - a.wins, a.profit, a.wagered, k.win, k.loss,"
                f" a.highest, a.bets / nullif(extract(epoch FROM {last} - {first}), 0),"
                f" a.bets * 60.0 / nullif(extract(epoch FROM {last} - {first}), 0),"
                f" r.bps, r.bpm, {first}, {last}"
                " FROM w_s s JOIN w_sum a ON a.src_id = s.src_id"
                " JOIN w_streak k ON k.src_id = s.src_id JOIN w_rate r ON r.src_id = s.src_id)",
            ]
            parts += " UNION ALL SELECT * FROM w_edge"
        ctes.append(
            "w AS (SELECT u.*, greatest(0, extract(epoch FROM u.last_at - u.first_at))::float8"  # noqa: S608  # nosec B608: fixed SQL, values are bound
            f" AS bet_sec FROM ({parts}) u)"
        )
        return "WITH " + ", ".join(ctes) + " "

    def local(self, value: datetime | None) -> str | None:
        return value.astimezone(self.zone).replace(tzinfo=None).isoformat() if value else None


def _end(until: str, zone: ZoneInfo) -> datetime:
    """Where a window ends, not included: a bare date ends at the next midnight."""
    if len(until) > 10:
        return aware(until, zone)
    return aware(until, zone) + timedelta(days=1)


async def _rows(db: AsyncSession, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(row._mapping) for row in (await db.execute(text(sql), params)).all()]


class SessionStats(BaseModel):
    """The bot's `--stats` totals over the window's sessions: streaks, per-session sizes, speed."""

    best_win_streak: int
    best_loss_streak: int
    max_bets: int
    avg_bets: float
    max_wins: int
    avg_wins: float
    max_losses: int
    avg_losses: float
    peak_balance: float | None
    avg_bps: float
    avg_bpm: float
    peak_bps: float
    peak_bpm: float


def _values(rows: list[dict[str, Any]], column: str) -> list[Any]:
    return [row[column] for row in rows if row[column] is not None]


def _sum(rows: list[dict[str, Any]], column: str) -> Any:
    return sum(_values(rows, column), 0)


def _max(rows: list[dict[str, Any]], column: str, empty: Any = 0) -> Any:
    return max(_values(rows, column), default=empty)


def _avg(rows: list[dict[str, Any]], column: str) -> float:
    values = _values(rows, column)
    return sum(values) / len(values) if values else 0.0


async def session_stats(db: AsyncSession, window: SessionWindow) -> SessionStats:
    """The same aggregates as the bot's `_stats_data`, over the window's sessions."""
    rows = await window.rows(db)
    return SessionStats(
        best_win_streak=_max(rows, "max_win_streak"),
        best_loss_streak=_max(rows, "max_loss_streak"),
        max_bets=_max(rows, "total_bets"),
        avg_bets=_avg(rows, "total_bets"),
        max_wins=_max(rows, "wins"),
        avg_wins=_avg(rows, "wins"),
        max_losses=_max(rows, "losses"),
        avg_losses=_avg(rows, "losses"),
        peak_balance=_max(rows, "highest_balance", None),
        avg_bps=_avg(rows, "bets_per_second"),
        avg_bpm=_avg(rows, "bets_per_minute"),
        peak_bps=_max(rows, "peak_bps"),
        peak_bpm=_max(rows, "peak_bpm"),
    )


def _groups(rows: list[dict[str, Any]], name: str, label: Any) -> list[dict[str, Any]]:
    """Sessions grouped by `label(row)`, with their summed figures."""
    groups: dict[Any, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(label(row), []).append(row)
    return [
        {
            name: key,
            "sessions": len(members),
            "bets": int(_sum(members, "total_bets")),
            "wins": int(_sum(members, "wins")),
            "losses": int(_sum(members, "losses")),
            "profit": _sum(members, "profit"),
            "wagered": _sum(members, "wagered"),
        }
        for key, members in groups.items()
    ]


def _by_profit(group: dict[str, Any]) -> float:
    return float(-group["profit"])


def _top(rows: list[dict[str, Any]], window: SessionWindow, best: bool) -> list[TopSession]:
    def order(row: dict[str, Any]) -> tuple[bool, float]:
        profit = row["profit"]
        if profit is None:
            return (best, 0.0)
        return (not best, -profit if best else profit)

    return [
        TopSession(
            id=row["src_id"],
            game=row["game"] or "?",
            strategy=row["strategy"] or "?",
            bets=row["total_bets"] or 0,
            wins=row["wins"] or 0,
            losses=row["losses"] or 0,
            profit=row["profit"] or 0,
            wagered=row["wagered"] or 0,
            started_at=window.local(row["started_at"]),
        )
        for row in sorted(rows, key=order)[:TOP_SESSIONS]
    ]


async def history_report(db: AsyncSession, window: SessionWindow) -> AnalyticsReport:
    """The bot's analytics report computed from the history copy of its sessions."""
    rows = await window.rows(db)
    bets = int(_sum(rows, "total_bets"))
    wins = int(_sum(rows, "wins"))
    profits = _values(rows, "profit")
    lifetime = Lifetime(
        sessions_total=len(rows),
        bets_total=bets,
        wins_total=wins,
        losses_total=int(_sum(rows, "losses")),
        wagered_total=_sum(rows, "wagered"),
        profit_total=_sum(rows, "profit"),
        best_profit=max(profits, default=0),
        worst_profit=min(profits, default=0),
        sessions_in_profit=sum(1 for p in profits if p >= 0),
        sessions_in_loss=sum(1 for p in profits if p < 0),
        win_rate_pct=wins / bets * 100 if bets > 0 else 0.0,
    )
    return AnalyticsReport(
        v=1,
        window=Window(since=window.since, until=window.until, lane=window.lane),
        lifetime=lifetime,
        span=_span(rows, window),
        by_game=[
            GameRow.model_validate(g)
            for g in sorted(_groups(rows, "game", lambda r: r["game"] or "?"), key=_by_profit)
        ],
        by_strategy=[
            StrategyRow.model_validate(g)
            for g in sorted(
                _groups(rows, "strategy", lambda r: r["strategy"] or "?"), key=_by_profit
            )
        ],
        by_lane=[
            LaneRow.model_validate({**g, "lane": f"Lane {g['lane']}"})
            for g in sorted(_groups(rows, "lane", lambda r: r["lane"]), key=lambda g: g["lane"])
        ],
        top_best=_top(rows, window, best=True),
        top_worst=_top(rows, window, best=False),
    )


def _span(rows: list[dict[str, Any]], window: SessionWindow) -> Span:
    """First to last moment of betting in the window, and the summed time each session bet."""
    first, last = (
        min(_values(rows, "first_at"), default=None),
        max(_values(rows, "last_at"), default=None),
    )
    if first is None or last is None:
        return Span(first=None, last=None, span_sec=0, bet_sec=0)
    return Span(
        first=window.local(first),
        last=window.local(last),
        span_sec=max(0.0, (last - first).total_seconds()),
        bet_sec=float(_sum(rows, "bet_sec")),
    )
