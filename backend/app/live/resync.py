"""Bring the live model back in line after an api start, a stream gap or a Redis reconnect.

The event stream is lossy by design, so a lane is re-seeded from the durable session totals in
Postgres and then from the daemon's own state, read through the host agent. A lane that has
gone quiet is checked the same way: the agent says whether its daemon is still alive (`down`
when not), and the bot's `events_enabled` setting tells a bot that simply sends no events
apart from a dead one.

Each lane is resynced at most once per `RESYNC_EVERY_S`, and the bot config at most once per
`CONFIG_EVERY_S`, so a flapping stream never floods the agent. An unreachable agent leaves the
daemon state unknown (`stale`), never guessed as `down`.

Each check runs a fresh bot process on the host, so a lane whose daemon is known down backs off
to `IDLE_RESYNC_EVERY_S`, and a service whose lanes are all down reads its config and registry
every `IDLE_CONFIG_EVERY_S`. Any event marks the lane running again, which ends the back-off at
once; a gap or a reconnect still resyncs at the normal pace. The cost: a daemon started outside
the dashboard with events off can read `down` for up to `IDLE_RESYNC_EVERY_S`.
"""

import asyncio
from collections.abc import Callable
from typing import Any, Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent_client import AgentError
from app.api.history import current_sessions
from app.history.models import HistorySession
from app.live.aggregator import STALE_AFTER_S, Aggregator

RESYNC_EVERY_S = 10.0
CONFIG_EVERY_S = 30.0
IDLE_RESYNC_EVERY_S = 60.0
IDLE_CONFIG_EVERY_S = 120.0
CHECK_EVERY_S = 1.0
# Past the agent's own 30 s command timeout: a read the client gave up on would keep running on
# the host and hold one of the agent's connections, so retries would fill its connection cap.
READ_LIMIT_S = 35.0

log = structlog.get_logger("app.live.resync")


class Agent(Protocol):
    async def call(
        self, cmd: str, args: dict[str, Any] | None = None, *, limit_s: float | None = None
    ) -> dict[str, Any]: ...


class Resync:
    """Decides which lanes need a resync and runs it; `pass_once` is one decision round."""

    def __init__(
        self,
        aggregator: Aggregator,
        sessionmaker: async_sessionmaker[AsyncSession],
        agent: Agent | None,
        reconnects: Callable[[], int] = lambda: 0,
    ) -> None:
        self.aggregator = aggregator
        self.sessionmaker = sessionmaker
        self.agent = agent
        self.reconnects = reconnects
        self._reconnects_seen = reconnects()
        self._everything = True
        self._gaps_seen: dict[int, int] = {}
        self._last: dict[int, float] = {}
        self._config_at: float | None = None
        self._registry_at: float | None = None
        self._lanes: set[int] | None = None
        self._enabled: set[int] = set()
        self._agent_failing = False
        # Whether the host agent drives this bot: None until it answers, False when it has
        # no such bot (its ctl is not installed).
        self.installed: bool | None = None

    def _wanted(self, now: float) -> tuple[set[int], set[int]]:
        """Lanes to resync, and the gapped ones among them."""
        if self.reconnects() != self._reconnects_seen:
            self._reconnects_seen = self.reconnects()
            self._everything = True
        wanted, gapped = set(), set()
        for number, lane in self.aggregator.lanes.items():
            if lane.gaps != self._gaps_seen.get(number, 0):
                gapped.add(number)
            if lane.last_seen is None or now - lane.last_seen > STALE_AFTER_S:
                wanted.add(number)
        return wanted | gapped, gapped

    def _idle(self, number: int) -> bool:
        """The last status found the daemon down and no event came since: any event sets
        `agent_running` back to True."""
        lane = self.aggregator.lanes.get(number)
        return lane is not None and lane.agent_running is False

    def _config_every(self) -> float:
        lanes = self.aggregator.lanes
        if lanes and all(self._idle(n) for n in lanes):
            return IDLE_CONFIG_EVERY_S
        return CONFIG_EVERY_S

    async def pass_once(self) -> None:
        now = self.aggregator.clock()
        wanted, gapped = self._wanted(now)
        everything = self._everything
        registry_due = self._registry_at is None or now - self._registry_at >= self._config_every()
        if not (wanted or everything or (registry_due and self.agent is not None)):
            return
        async with self.sessionmaker() as db:
            rows = await current_sessions(db, self.aggregator.svc)
        stored = {row.lane: _session(row) for row in rows}
        registry = await self._registry(now)
        if registry is not None:
            self.aggregator.forget(set(self.aggregator.lanes) - registry)
            stored = {n: s for n, s in stored.items() if n in registry}
            wanted &= registry
            wanted |= self._enabled - set(self.aggregator.lanes)
        if everything:
            wanted |= stored.keys() | self.aggregator.lanes.keys()
            self._everything = False

        def every(n: int) -> float:
            if everything or n in gapped or not self._idle(n):
                return RESYNC_EVERY_S
            return IDLE_RESYNC_EVERY_S

        due = {n for n in wanted if now - self._last.get(n, -RESYNC_EVERY_S) >= every(n)}
        if not due:
            return
        await self._read_config(now)
        for number in sorted(due):
            self._last[number] = now
            await self._resync_lane(number, stored.get(number))

    async def _registry(self, now: float) -> set[int] | None:
        """The bot's registered lanes, read at the config cadence; None when the agent can't
        say, so no lane is ever dropped on a failed read."""
        if self.agent is None:
            return None
        fresh = self._registry_at is not None and now - self._registry_at < self._config_every()
        if fresh and self._lanes is not None and set(self.aggregator.lanes) <= self._lanes:
            return self._lanes
        if fresh and self._lanes is None:
            return None
        self._registry_at = now
        every = _ids(await self._ask(self.agent, f"{self.aggregator.svc}.lane_ids", {}))
        if every is None:
            self._lanes = None
            return None
        enabled = _ids(await self._ask(self.agent, f"{self.aggregator.svc}.lane_ids_enabled", {}))
        self._lanes = every
        self._enabled = (enabled or set()) & every
        return self._lanes

    async def _read_config(self, now: float) -> None:
        if self.agent is None:
            return
        if self._config_at is not None and now - self._config_at < self._config_every():
            return
        self._config_at = now
        doc = _json(await self._ask(self.agent, f"{self.aggregator.svc}.config_show", {}))
        config = doc.get("config")
        enabled = config.get("events_enabled") if isinstance(config, dict) else None
        if isinstance(enabled, bool):
            self.aggregator.events_enabled = enabled

    async def _resync_lane(self, number: int, session: dict[str, Any] | None) -> None:
        lane = self.aggregator.lanes.get(number)
        was_running = lane.agent_running if lane is not None else None
        state = running = None
        if self.agent is not None:
            doc = _json(
                await self._ask(self.agent, f"{self.aggregator.svc}.status", {"lane": number})
            )
            if isinstance(doc.get("running"), bool):
                running = doc["running"]
                state = doc.get("state") if isinstance(doc.get("state"), dict) else None
        self.aggregator.seed(number, session, state, running)
        lane = self.aggregator.lanes[number]
        self._gaps_seen[number] = lane.gaps
        if running is False and was_running is not False:
            log.warning("daemon down", svc=self.aggregator.svc, lane=number)

    async def _ask(self, agent: Agent, cmd: str, args: dict[str, Any]) -> dict[str, Any] | None:
        try:
            data = await agent.call(cmd, args, limit_s=READ_LIMIT_S)
        except AgentError as error:
            if error.code == "unknown_command":
                self.installed = False
            if not self._agent_failing:
                log.warning("agent unavailable", svc=self.aggregator.svc, error=error.code)
                self._agent_failing = True
            return None
        self.installed = True
        if self._agent_failing:
            log.info("agent back", svc=self.aggregator.svc)
            self._agent_failing = False
        return data

    async def run(self, stop: asyncio.Event) -> None:
        """Check once a second until stop is set; a failed round is logged and retried."""
        while not stop.is_set():
            try:
                await self.pass_once()
            except Exception:
                log.exception("resync round failed", svc=self.aggregator.svc)
            try:
                await asyncio.wait_for(stop.wait(), timeout=CHECK_EVERY_S)
            except TimeoutError:
                pass


def _session(row: HistorySession) -> dict[str, Any]:
    return {
        "id": row.src_id,
        "total_bets": row.total_bets,
        "wins": row.wins,
        "losses": row.losses,
        "wagered": row.wagered,
        "profit": row.profit,
        "max_win_streak": row.max_win_streak,
        "max_loss_streak": row.max_loss_streak,
        "end_balance": row.end_balance,
        "started_ms": int(row.started_at.timestamp() * 1000) if row.started_at else None,
        "currency": row.currency,
        "strategy": row.strategy,
        "key_ref": row.key_ref,
    }


def _ids(data: dict[str, Any] | None) -> set[int] | None:
    """Lane ids from a `--lane-ids` reply, or None when the bot didn't print a clean list."""
    words = str((data or {}).get("stdout") or "").split()
    if data is None or data.get("exit_code") != 0 or not words:
        return None
    if not all(w.isdigit() for w in words):
        return None
    return {int(w) for w in words}


def _json(data: dict[str, Any] | None) -> dict[str, Any]:
    """The bot's JSON document from an agent reply, or empty when there is none."""
    doc = (data or {}).get("json")
    return doc if isinstance(doc, dict) else {}
