"""Analytics for a date range and lane: the report plus breakdown charts.

With no dates and no archived epoch the window is today from 00:00 on the bot's clock, so
opening the page does not scan the whole reset; `range=all` asks for every session.

The report is rebuilt from the history copy, which answers in milliseconds, and marked
`source: "history"`. Only while history may be behind (no reconcile run in the last half
hour, or one that flags ingest lag) is the bot's `--analytics --json` asked through the host
agent instead, kept 60 s and marked `source: "bot"`; the bot scans its whole database for it.
A window counts only the bets placed inside it (see `SessionWindow`); with no window the
bot's report and history agree, so the bot stands in only then. Charts always come from
history: hour of day and daily ups and downs from the bet rollups cut at the window's
edges, profit and length distributions from the sessions the report counts.

The export is the sessions of that window from the history copy, as CSV or JSON, for
operators: the bot's own export can't filter by date or lane, so this one has the
dashboard's columns, not the bot's file format.
"""

import csv
import io
import json
import re
from collections.abc import Collection, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app import registry
from app.adapters.wolfbet.analytics import (
    AnalyticsReport,
    SessionStats,
    SessionWindow,
    _rows,
    history_report,
    session_stats,
)
from app.adapters.wolfbet.control import LANE_ID_MAX
from app.agent_client import AgentError
from app.api.control import NOT_CONTROLLABLE, ServiceName, agent_or_error
from app.api.history import KEY_ID, SessionDetail, _cache, _session_out, latest_reconcile
from app.auth.permissions import LaneScope, Perm, scoped
from app.db.engine import get_session
from app.history.epochs import EpochView, epoch_view
from app.history.models import HistorySession

BOT_SECONDS = 60.0
HISTORY_SECONDS = 1.0
DAILY_SECONDS = 5.0
# Reconcile runs every 15 min; two missed runs mean history may be behind the bot.
HISTORY_FRESH = timedelta(minutes=30)
MAX_DAYS = 60
BINS = 20
INVALID_WINDOW = "That date range is not valid."
_FORMULA = ("=", "+", "-", "@", "\t", "\r")
_BOUND = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}([ T][0-9]{2}:[0-9]{2}(:[0-9]{2})?)?")

log = structlog.get_logger("app.analytics")
router = APIRouter(tags=["analytics"])
Viewer = Annotated[LaneScope, Depends(scoped(Perm.VIEW))]
Exporter = Annotated[LaneScope, Depends(scoped(Perm.EXPORT))]
Db = Annotated[AsyncSession, Depends(get_session)]
Bound = Annotated[str | None, Query(max_length=19)]


class HourRow(BaseModel):
    hour: int
    bets: int
    wins: int
    wagered: float
    profit: float


class DayRow(BaseModel):
    day: str
    profit: float


class ProfitBin(BaseModel):
    lo: float
    hi: float
    sessions: int


class DurationBin(BaseModel):
    lo_sec: float
    hi_sec: float
    sessions: int


class Charts(BaseModel):
    by_hour: list[HourRow]
    by_day: list[DayRow]
    profit_bins: list[ProfitBin]
    duration_bins: list[DurationBin]


class AnalyticsOut(BaseModel):
    source: Literal["bot", "history"]
    report: AnalyticsReport
    charts: Charts
    sessions: SessionStats
    # The bot's clock, which `since` and `until` are read in.
    zone: str


def _bound(value: str | None) -> str | None:
    """A date or local time as the bot stores it, or a 422 with no detail of why."""
    if value is None:
        return None
    try:
        if not _BOUND.fullmatch(value):
            raise ValueError
        parsed = datetime.fromisoformat(value.replace(" ", "T"))
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_WINDOW) from None
    return parsed.date().isoformat() if len(value) == 10 else parsed.isoformat()


def _default_since(
    since: str | None, until: str | None, epoch: int | None, every: str | None, zone: ZoneInfo
) -> str | None:
    """Today's start on the bot's clock when the caller set no window and did not ask for all."""
    if since is not None or until is not None or epoch is not None or every == "all":
        return since
    return f"{datetime.now(zone).date().isoformat()}T00:00:00"


def _window(
    service: str,
    since: str | None,
    until: str | None,
    lane: int | None,
    zone: ZoneInfo,
    epochs: list[int],
    keys: Sequence[str] | None,
) -> SessionWindow:
    """The report's window, or a 422 when it ends before it starts."""
    window = SessionWindow(service, since, until, lane, zone, epochs, keys)
    if window.start is not None and window.end is not None and window.start >= window.end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_WINDOW)
    return window


async def _bot_report(
    request: Request, service: str, args: dict[str, Any]
) -> AnalyticsReport | None:
    """The bot's report, None when it can't be had; a window the bot refuses is a 422."""
    try:
        data = await agent_or_error(request).call(f"{service}.analytics", args)
    except AgentError as error:
        log.warning("analytics call failed at the agent", code=error.code)
        return None
    doc = data.get("json")
    if not isinstance(doc, dict):
        log.warning("analytics reply had no report", exit_code=data.get("exit_code"))
        return None
    refused = doc.get("error")
    if isinstance(refused, dict):
        if refused.get("code") == "invalid_window":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_WINDOW)
        log.warning("analytics refused by the bot", code=str(refused.get("code"))[:40])
        return None
    if data.get("exit_code") != 0:
        log.warning("analytics exited non-zero", exit_code=data.get("exit_code"))
        return None
    try:
        return AnalyticsReport.model_validate(doc)
    except ValidationError:
        log.warning("analytics reply did not match the schema")
        return None


async def _history_is_current(db: AsyncSession, service: str) -> bool:
    """Whether history can stand in for the bot: its newest reconcile run is recent and does
    not flag ingest lag. The bot's own report scans its whole database and takes seconds."""
    run = await latest_reconcile(db, service)
    return (
        run is not None
        and not run.lag_alert
        and datetime.now(UTC) - run.finished_at < HISTORY_FRESH
    )


def _rollup(window: SessionWindow) -> tuple[str, timedelta]:
    """The hourly rollup when the window's edges fall on the hour, else the minute one."""
    hour = timedelta(hours=1)
    edges = [e for e in (window.start, window.end) if e is not None]
    if all(e.minute == e.second == e.microsecond == 0 for e in edges):
        return "bets_1h", hour
    return "bets_1m", timedelta(minutes=1)


def _rollup_filter(
    window: SessionWindow, view: EpochView, lanes: Collection[int] | None = None
) -> tuple[str, str, dict[str, Any]]:
    table, step = _rollup(window)
    if not view.ids:
        return table, "false", {"tz": window.zone.key}
    conds = ["service = :service"]
    params: dict[str, Any] = {"service": window.params["service"], "tz": window.zone.key}
    first, last = view.bounds(step)
    if first is not None:
        conds.append("bucket >= :epoch_start")
        params["epoch_start"] = first
    if last is not None:
        conds.append("bucket < :epoch_end")
        params["epoch_end"] = last
    if window.start is not None:
        conds.append("bucket >= :start")
        params["start"] = window.start
    if window.end is not None:
        conds.append("bucket < :end")
        params["end"] = window.end
    if window.lane is not None:
        conds.append("lane = :lane")
        params["lane"] = window.lane
    if lanes is not None:
        conds.append("lane = ANY(:lanes)")
        params["lanes"] = sorted(lanes)
    return table, " AND ".join(conds), params


def _bins(values: Sequence[float]) -> list[tuple[float, float, int]]:
    """`BINS` equal-width bins from the lowest to the highest value; one bin when all match."""
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi == lo:
        return [(lo, hi, len(values))]
    width = (hi - lo) / BINS
    counts = [0] * BINS
    for value in values:
        counts[min(int((value - lo) / (hi - lo) * BINS), BINS - 1)] += 1
    return [
        (lo + i * width, hi if i == BINS - 1 else lo + (i + 1) * width, counts[i])
        for i in range(BINS)
    ]


async def _key_hours(db: AsyncSession, window: SessionWindow) -> list[dict[str, Any]]:
    """The hourly figures for one key, from the bets of that key's sessions: the rollups are
    kept per lane, and a lane may have bet with another key before."""
    return await _rows(
        db,
        (
            "SELECT extract(hour FROM b.ts AT TIME ZONE :tz)::int AS hour,"  # noqa: S608  # nosec B608: fixed SQL, values are bound
            " count(*)::bigint AS bets, count(*) FILTER (WHERE b.state = 'win')::bigint AS wins,"
            " coalesce(sum(b.amount), 0) AS wagered, coalesce(sum(b.profit), 0) AS profit"
            f" {_key_join(window)} GROUP BY 1 ORDER BY 1"
        ),
        {**window.params, "tz": window.zone.key},
    )


def _key_join(window: SessionWindow) -> str:
    """Bets of the window's sessions placed inside the window, so only the chunks from its
    start on are read."""
    since = " AND b.ts >= :start" if window.start is not None else ""
    if window.end is not None:
        since += " AND b.ts < :end"
    return (
        "FROM bets b JOIN sessions s ON s.service = b.service AND s.epoch_id = b.epoch_id"
        f" AND s.src_id = b.session_src_id WHERE {window.on('s.')} AND s.epoch_id = ANY(:epochs)"
        f"{since}"
    )


async def day_totals(
    db: AsyncSession,
    window: SessionWindow,
    view: EpochView,
    lanes: Collection[int] | None = None,
) -> list[dict[str, Any]]:
    """Bets, wins, wagered and profit per day on the bot's clock, oldest first: from the
    rollup, or for a key window from that key's sessions' bets."""
    if window.keys is not None:
        return await _rows(
            db,
            (
                "SELECT (b.ts AT TIME ZONE :tz)::date AS day, count(*)::bigint AS bets,"  # nosec B608: fixed SQL, values are bound
                " count(*) FILTER (WHERE b.state = 'win')::bigint AS wins,"
                " coalesce(sum(b.amount), 0) AS wagered, coalesce(sum(b.profit), 0) AS profit"
                f" {_key_join(window)} GROUP BY 1 ORDER BY 1"
            ),
            {**window.params, "tz": window.zone.key},
        )
    table, where, params = _rollup_filter(window, view, lanes)
    return await _rows(
        db,
        (
            "SELECT (bucket AT TIME ZONE :tz)::date AS day, sum(bets)::bigint AS bets,"  # noqa: S608  # nosec B608: fixed SQL, values are bound
            " sum(wins)::bigint AS wins, coalesce(sum(wagered), 0) AS wagered,"
            f" coalesce(sum(profit), 0) AS profit FROM {table} WHERE {where}"
            " GROUP BY 1 ORDER BY 1"
        ),
        params,
    )


async def chart_data(db: AsyncSession, window: SessionWindow, view: EpochView) -> Charts:
    if window.keys is not None:
        return await _charts(
            db, window, await _key_hours(db, window), await day_totals(db, window, view)
        )
    table, where, params = _rollup_filter(window, view)
    hours = await _rows(
        db,
        (
            "SELECT extract(hour FROM bucket AT TIME ZONE :tz)::int AS hour,"  # noqa: S608  # nosec B608: fixed SQL, values are bound
            " sum(bets)::bigint AS bets, sum(wins)::bigint AS wins,"
            " coalesce(sum(wagered), 0) AS wagered, coalesce(sum(profit), 0) AS profit"
            f" FROM {table} WHERE {where} GROUP BY 1 ORDER BY 1"
        ),
        params,
    )
    return await _charts(db, window, hours, await day_totals(db, window, view))


async def _charts(
    db: AsyncSession,
    window: SessionWindow,
    hours: Sequence[dict[str, Any]],
    days: Sequence[dict[str, Any]],
) -> Charts:
    rows = await window.rows(db)
    profit = _bins([row["profit"] or 0.0 for row in rows])
    length = _bins([row["bet_sec"] for row in rows if row["bet_sec"] is not None])
    return Charts(
        by_hour=[HourRow.model_validate(row) for row in hours],
        by_day=[DayRow(day=row["day"].isoformat(), profit=row["profit"]) for row in days],
        profit_bins=[ProfitBin(lo=lo, hi=hi, sessions=n) for lo, hi, n in profit],
        duration_bins=[DurationBin(lo_sec=lo, hi_sec=hi, sessions=n) for lo, hi, n in length],
    )


@router.get("/{service}/analytics", response_model=AnalyticsOut)
async def get_analytics(
    service: ServiceName,
    request: Request,
    scope: Viewer,
    db: Db,
    since: Bound = None,
    until: Bound = None,
    lane: Annotated[int | None, Query(ge=1, le=LANE_ID_MAX)] = None,
    epoch: Annotated[int | None, Query(ge=1)] = None,
    key: Annotated[str | None, Query(pattern=KEY_ID)] = None,
    every: Annotated[Literal["all"] | None, Query(alias="range")] = None,
) -> BaseModel:
    """The report for the bets placed in the window (a bare `until` date counts whole), from
    history, or with no window from the bot for the current epoch while history is behind
    (never for an archived `epoch` or one `key`: the bot cannot split by key, nor cut a
    session at a window's edge). A lane-only user gets one of
    their lanes, never a report over others; a key-only user gets their keys' sessions."""
    if not registry.is_enabled(service):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_CONTROLLABLE)
    lane = scope.one(lane)
    zone = ZoneInfo(request.app.state.host_tz)
    since, until = _bound(since), _bound(until)
    since = _default_since(since, until, epoch, every, zone)
    cache, cache_key = _cache(request, scope, "analytics_cache", BOT_SECONDS)
    if (hit := cache.get(cache_key)) is not None:
        return hit
    args = {
        k: v for k, v in {"since": since, "until": until, "lane": lane}.items() if v is not None
    }
    view = await epoch_view(db, service, epoch)
    keys = scope.report_keys(key)
    window = _window(service, since, until, lane, zone, view.ids, keys)
    asks_bot = (
        epoch is None
        and keys is None
        and since is None
        and until is None
        and not await _history_is_current(db, service)
    )
    report = await _bot_report(request, service, args) if asks_bot else None
    source: Literal["bot", "history"] = "bot" if report is not None else "history"
    if report is None:
        report = await history_report(db, window)
    out = AnalyticsOut(
        source=source,
        report=report,
        charts=await chart_data(db, window, view),
        sessions=await session_stats(db, window),
        zone=zone.key,
    )
    cache.put(cache_key, out, None if source == "bot" else HISTORY_SECONDS)
    return out


class DayTotal(BaseModel):
    day: str
    bets: int
    wins: int
    wagered: float
    profit: float


class DailyOut(BaseModel):
    days: list[DayTotal]


@router.get("/{service}/daily", response_model=DailyOut)
async def get_daily(
    service: ServiceName,
    request: Request,
    scope: Viewer,
    db: Db,
    days: Annotated[int, Query(ge=1, le=MAX_DAYS)] = 30,
) -> BaseModel:
    """Totals per day on the bot's clock for the last `days` days of the current epoch, oldest
    first and ending today, a day with no bets counted as zeros. A lane or key scope sees
    only its lanes' or keys' bets."""
    if not registry.is_enabled(service):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_CONTROLLABLE)
    cache, cache_key = _cache(request, scope, "daily_cache", DAILY_SECONDS)
    if (hit := cache.get(cache_key)) is not None:
        return hit
    zone = ZoneInfo(request.app.state.host_tz)
    today = datetime.now(zone).date()
    first = today - timedelta(days=days - 1)
    view = await epoch_view(db, service)
    keys = scope.report_keys(None)
    window = SessionWindow(
        service, f"{first.isoformat()}T00:00:00", None, None, zone, view.ids, keys
    )
    found = {
        row["day"]: row
        for row in await day_totals(db, window, view, scope.lanes if keys is None else None)
    }
    empty = {"bets": 0, "wins": 0, "wagered": 0.0, "profit": 0.0}
    out = DailyOut(
        days=[
            DayTotal.model_validate({**empty, **found.get(day, {}), "day": day.isoformat()})
            for day in (first + timedelta(days=i) for i in range(days))
        ]
    )
    cache.put(cache_key, out)
    return out


def _cell(value: Any) -> Any:
    """A CSV cell a spreadsheet will not run: text that starts like a formula gets a `'`."""
    return f"'{value}" if isinstance(value, str) and value.startswith(_FORMULA) else value


def csv_text(model: type[BaseModel], rows: Sequence[BaseModel]) -> str:
    """`rows` as CSV with `model`'s fields as columns, formula-safe."""
    out = io.StringIO()
    writer = csv.writer(out)
    columns = list(model.model_fields)
    writer.writerow(columns)
    for row in rows:
        values = row.model_dump(mode="json")
        writer.writerow([_cell(values[c]) for c in columns])
    return out.getvalue()


@router.get("/{service}/analytics/export", response_class=Response)
async def export_analytics(
    service: ServiceName,
    request: Request,
    scope: Exporter,
    db: Db,
    since: Bound = None,
    until: Bound = None,
    lane: Annotated[int | None, Query(ge=1, le=LANE_ID_MAX)] = None,
    file_format: Annotated[Literal["csv", "json"], Query(alias="format")] = "csv",
    epoch: Annotated[int | None, Query(ge=1)] = None,
    key: Annotated[str | None, Query(pattern=KEY_ID)] = None,
    every: Annotated[Literal["all"] | None, Query(alias="range")] = None,
) -> Response:
    """The sessions that bet in the window, the ones the report counts, oldest first, as a
    download, each with its whole-session figures."""
    if not registry.is_enabled(service):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_CONTROLLABLE)
    lane = scope.one(lane)
    zone = ZoneInfo(request.app.state.host_tz)
    since, until = _bound(since), _bound(until)
    since = _default_since(since, until, epoch, every, zone)
    view = await epoch_view(db, service, epoch)
    window = _window(service, since, until, lane, zone, view.ids, scope.report_keys(key))
    query = (
        select(HistorySession)
        .where(text(window.in_epochs).bindparams(**window.params))
        .where(HistorySession.total_bets > 0)
        .order_by(HistorySession.started_at, HistorySession.src_id)
    )
    rows = [_session_out(SessionDetail, row) for row in await db.scalars(query)]
    if file_format == "csv":
        body, media = csv_text(SessionDetail, rows), "text/csv; charset=utf-8"
    else:
        body, media = json.dumps([r.model_dump(mode="json") for r in rows]), "application/json"
    name = f"{service}-sessions-{since or 'all'}-{until or 'all'}.{file_format}".replace(":", "")
    return Response(
        body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )
