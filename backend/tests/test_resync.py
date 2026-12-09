"""Resync seeds lanes from stored totals plus the daemon's state, and tells down from events off."""

import asyncio
from collections.abc import Callable, Iterator
from typing import Any, cast

import pytest
import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent_client import AgentError
from app.history.models import HistorySession
from app.live import resync as resync_module
from app.live.aggregator import STALE_AFTER_S, Aggregator
from app.live.consumer import Gap
from app.live.resync import (
    CONFIG_EVERY_S,
    IDLE_CONFIG_EVERY_S,
    IDLE_RESYNC_EVERY_S,
    RESYNC_EVERY_S,
    Resync,
)
from app.settings import Settings
from tests.test_aggregator import Clock, bet
from tests.test_history_api import Seed


class FakeAgent:
    """Answers like the agent: `status` per lane and `config_show`, or fails on demand."""

    def __init__(self) -> None:
        self.running: dict[int, bool] = {}
        self.state: dict[int, dict[str, Any]] = {}
        self.events_enabled = True
        self.registry: str | None = None
        self.enabled: str | None = None
        self.failing = False
        self.error = "unreachable"
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.limits: list[float | None] = []

    async def call(
        self, cmd: str, args: dict[str, Any] | None = None, *, limit_s: float | None = None
    ) -> dict[str, Any]:
        self.calls.append((cmd, args or {}))
        self.limits.append(limit_s)
        if self.failing:
            raise AgentError(self.error)
        if cmd.endswith(".config_show"):
            return {"json": {"v": 1, "config": {"events_enabled": self.events_enabled}}}
        if cmd.endswith((".lane_ids", ".lane_ids_enabled")):
            ids = self.registry if cmd.endswith(".lane_ids") else (self.enabled or self.registry)
            if ids is None:
                return {"exit_code": 1, "stdout": "", "stderr": "boom"}
            return {"exit_code": 0, "stdout": ids + "\n", "stderr": ""}
        lane = (args or {})["lane"]
        return {
            "json": {
                "v": 1,
                "running": self.running.get(lane, True),
                "state": self.state.get(lane, {"pid": 1, "session_id": None}),
            }
        }

    def status_calls(self) -> int:
        return self.calls_to(".status")

    def calls_to(self, suffix: str) -> int:
        return sum(1 for cmd, _ in self.calls if cmd.endswith(suffix))


@pytest.fixture
def seed(app_settings: Settings) -> Iterator[Seed]:
    data = Seed(app_settings)
    yield data
    data.clean()


@pytest.fixture
def sessionmaker(app_settings: Settings) -> Iterator[async_sessionmaker[AsyncSession]]:
    """No pool, so each resync round can run in its own event loop."""
    engine = create_async_engine(app_settings.database_url, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False)
    asyncio.run(engine.dispose())


class Rig:
    def __init__(self, seed: Seed, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self.clock = Clock()
        self.aggregator = Aggregator(seed.service, clock=self.clock)
        self.agent = FakeAgent()
        self.reconnects = 0
        self.resync = Resync(
            self.aggregator, sessionmaker, self.agent, reconnects=lambda: self.reconnects
        )

    def sync(self) -> None:
        asyncio.run(self.resync.pass_once())

    def run_for(self, seconds: float, each: Callable[[], None] = lambda: None) -> None:
        """One pass a second, the way `Resync.run` paces them; `each` runs before every pass."""
        for _ in range(int(seconds)):
            self.clock.now += 1
            each()
            self.sync()

    def lane(self, number: int) -> dict[str, Any]:
        snapshot = self.aggregator._snapshot(self.aggregator.lanes[number], self.clock.now, None)
        return snapshot


@pytest.fixture
def rig(seed: Seed, sessionmaker: async_sessionmaker[AsyncSession]) -> Rig:
    return Rig(seed, sessionmaker)


def test_restart_mid_session_shows_the_running_totals(rig: Rig, seed: Seed) -> None:
    epoch = seed.epoch()
    seed.session(epoch, 4, lane=1, ended=False, profit=3.5)
    rig.agent.state[1] = {"pid": 9, "session_id": 4, "total_bets": 125, "running": True}
    rig.sync()
    tick = rig.aggregator.tick().snapshot_diff[1]
    assert (tick["session_id"], tick["total_bets"], tick["profit"]) == (4, 125, 3.5)
    rig.aggregator.apply(bet(lane=1, session_id=4, session_profit=4.0))
    lane = rig.lane(1)
    assert (lane["total_bets"], lane["status"]) == (126, "running")


def test_a_quiet_lane_with_events_off_reads_events_off_not_down(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.aggregator.apply(bet(lane=1))
    rig.agent.events_enabled = False
    rig.clock.now += STALE_AFTER_S + 0.1
    assert rig.lane(1)["status"] == "stale"
    rig.sync()
    assert rig.lane(1)["status"] == "events_off"


def test_a_stopped_unit_reads_down_until_events_return(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.agent.running[1] = False
    with structlog.testing.capture_logs() as logs:
        rig.sync()
        rig.clock.now += RESYNC_EVERY_S
        rig.sync()
    assert rig.lane(1)["status"] == "down"
    assert [e["event"] for e in logs].count("daemon down") == 1
    rig.aggregator.apply(bet(lane=1))
    assert rig.lane(1)["status"] == "running"


def test_resyncs_are_rate_limited_per_lane(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.sync()
    assert rig.agent.status_calls() == 1
    rig.clock.now += 1
    rig.aggregator.apply(Gap(seed.service, 7, 1, 3, 5))
    rig.sync()
    assert rig.agent.status_calls() == 1
    rig.clock.now += RESYNC_EVERY_S
    rig.sync()
    assert rig.agent.status_calls() == 2


def test_an_unreachable_agent_still_seeds_and_never_guesses_down(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 2, lane=1, ended=False, profit=7.0)
    rig.agent.failing = True
    with structlog.testing.capture_logs() as logs:
        rig.sync()
        rig.clock.now += RESYNC_EVERY_S
        rig.sync()
    lane = rig.lane(1)
    assert (lane["session_id"], lane["profit"], lane["status"]) == (2, 7.0, "stale")
    assert [e["event"] for e in logs].count("agent unavailable") == 1


def test_a_reconnect_resyncs_every_lane(rig: Rig, seed: Seed) -> None:
    epoch = seed.epoch()
    seed.session(epoch, 1, lane=1, ended=False)
    seed.session(epoch, 2, lane=2, ended=False)
    rig.sync()
    assert rig.agent.status_calls() == 2
    rig.clock.now += RESYNC_EVERY_S
    rig.aggregator.apply(bet(lane=1, session_id=1))
    rig.aggregator.apply(bet(lane=2, session_id=2))
    rig.sync()
    assert rig.agent.status_calls() == 2
    rig.reconnects += 1
    rig.sync()
    assert rig.agent.status_calls() == 4


def test_lanes_the_bot_no_longer_has_leave_the_live_view(rig: Rig, seed: Seed) -> None:
    epoch = seed.epoch()
    seed.session(epoch, 7, lane=2, ended=False)
    for lane in (1, 2, 4):
        rig.aggregator.apply(bet(lane=lane, session_id=lane))
    rig.aggregator.tick()
    rig.agent.registry = "1"
    rig.clock.now += STALE_AFTER_S + 1
    rig.sync()
    assert set(rig.aggregator.lanes) == {1}
    tick = rig.aggregator.tick()
    assert tick.gone == [2, 4]
    assert set(rig.aggregator.snapshot()[0]) == {1}
    assert all(args.get("lane") in (None, 1) for _, args in rig.agent.calls)


@pytest.mark.parametrize("trouble", ["failing", "exit", "garbage"])
def test_no_lane_is_dropped_when_the_registry_cannot_be_read(
    rig: Rig, seed: Seed, trouble: str
) -> None:
    for lane in (1, 2):
        rig.aggregator.apply(bet(lane=lane, session_id=lane))
    if trouble == "failing":
        rig.agent.failing = True
    elif trouble == "garbage":
        rig.agent.registry = "lanes: 1"
    rig.clock.now += STALE_AFTER_S + 1
    rig.sync()
    assert set(rig.aggregator.lanes) == {1, 2}
    assert rig.aggregator.tick().gone == []


def test_a_lane_added_after_the_last_registry_read_is_kept(rig: Rig, seed: Seed) -> None:
    rig.agent.registry = "1"
    rig.aggregator.apply(bet(lane=1, session_id=1))
    rig.clock.now += STALE_AFTER_S + 1
    rig.sync()
    rig.agent.registry = "1 5"
    rig.aggregator.apply(bet(lane=5, session_id=1))
    rig.clock.now += 1
    rig.aggregator.apply(bet(lane=1, session_id=1))
    rig.clock.now += STALE_AFTER_S + 1
    rig.sync()
    assert set(rig.aggregator.lanes) == {1, 5}


def test_a_stopped_lane_without_a_current_session_forgets_its_old_session(
    rig: Rig, seed: Seed
) -> None:
    rig.aggregator.apply(bet(lane=1, session_id=10553))
    rig.agent.running[1] = False
    rig.agent.state[1] = None  # type: ignore[assignment]  # the reset removed the state file
    rig.clock.now += STALE_AFTER_S + 1
    rig.sync()
    assert rig.lane(1)["session_id"] is None


def test_an_enabled_lane_that_never_reported_shows_as_down(rig: Rig, seed: Seed) -> None:
    rig.agent.registry = "1 5 6"
    rig.agent.enabled = "1 5"
    rig.agent.running[5] = False
    rig.agent.state[5] = None  # type: ignore[assignment]  # the lane never wrote a state file
    rig.aggregator.apply(bet(lane=1, session_id=1))
    rig.sync()
    assert set(rig.aggregator.lanes) == {1, 5}
    assert rig.lane(5)["status"] == "down"


def test_the_registry_is_read_while_every_lane_bets(rig: Rig, seed: Seed) -> None:
    rig.agent.registry = "1 5"
    rig.agent.running[5] = False
    rig.aggregator.apply(bet(lane=1, session_id=1))
    rig.sync()
    assert 5 in rig.aggregator.lanes


def test_installed_follows_whether_the_agent_drives_the_bot(rig: Rig) -> None:
    assert rig.resync.installed is None
    rig.agent.registry = "1"
    rig.sync()
    assert rig.resync.installed is True
    rig.agent.failing = True
    rig.clock.now += RESYNC_EVERY_S * 100
    rig.sync()
    assert rig.resync.installed is True, "an unreachable agent says nothing about the bot"
    rig.agent.error = "unknown_command"
    rig.clock.now += RESYNC_EVERY_S * 100
    rig.sync()
    assert rig.resync.installed is False


def test_a_down_lane_is_checked_once_a_minute(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.agent.running[1] = False
    rig.sync()
    rig.run_for(IDLE_RESYNC_EVERY_S - 1)
    assert rig.agent.status_calls() == 1
    assert rig.lane(1)["status"] == "down"
    rig.run_for(1)
    assert rig.agent.status_calls() == 2


def test_an_event_ends_the_back_off_at_once(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.agent.running[1] = False
    rig.sync()
    rig.run_for(20)
    rig.agent.running[1] = True
    rig.aggregator.apply(bet(lane=1, session_id=1))
    assert rig.lane(1)["status"] == "running"
    rig.run_for(STALE_AFTER_S)
    assert rig.agent.status_calls() == 1
    rig.run_for(1)
    assert rig.agent.status_calls() == 2, "quiet again: checked on the normal pace"
    rig.run_for(RESYNC_EVERY_S)
    assert rig.agent.status_calls() == 3


def test_a_running_quiet_lane_keeps_the_normal_pace(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.agent.events_enabled = False
    rig.sync()
    rig.run_for(3 * RESYNC_EVERY_S)
    assert rig.agent.status_calls() == 4
    assert rig.lane(1)["status"] == "events_off"


def test_a_gap_on_a_down_lane_resyncs_at_the_normal_pace(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.agent.running[1] = False
    rig.sync()
    rig.run_for(RESYNC_EVERY_S)
    assert rig.agent.status_calls() == 1
    rig.aggregator.apply(Gap(seed.service, 7, 1, 3, 5))
    rig.sync()
    assert rig.agent.status_calls() == 2


def test_a_reconnect_resyncs_down_lanes_at_once(rig: Rig, seed: Seed) -> None:
    epoch = seed.epoch()
    for lane in (1, 2):
        seed.session(epoch, lane, lane=lane, ended=False)
        rig.agent.running[lane] = False
    rig.sync()
    rig.run_for(RESYNC_EVERY_S)
    assert rig.agent.status_calls() == 2
    rig.reconnects += 1
    rig.sync()
    assert rig.agent.status_calls() == 4


def test_a_failed_read_keeps_a_down_lane_in_view_and_down(rig: Rig, seed: Seed) -> None:
    rig.agent.registry = "1"
    rig.agent.running[1] = False
    rig.sync()
    rig.agent.failing = True
    rig.run_for(IDLE_CONFIG_EVERY_S * 2)
    assert set(rig.aggregator.lanes) == {1}
    assert rig.aggregator.lanes[1].agent_running is False
    assert rig.lane(1)["status"] == "down"


def test_registry_and_config_slow_down_when_every_lane_is_down(rig: Rig) -> None:
    rig.agent.registry = "1 2"
    rig.agent.running.update({1: False, 2: False})
    rig.sync()
    rig.run_for(IDLE_CONFIG_EVERY_S)
    reads = [rig.agent.calls_to(c) for c in (".lane_ids", ".lane_ids_enabled", ".config_show")]
    assert reads == [2, 2, 2]


def test_one_betting_lane_keeps_the_normal_registry_pace(rig: Rig) -> None:
    rig.agent.registry = "1 2"
    rig.agent.running[1] = False
    rig.aggregator.apply(bet(lane=2, session_id=1))
    rig.sync()
    rig.run_for(IDLE_CONFIG_EVERY_S, lambda: rig.aggregator.apply(bet(lane=2, session_id=1)))
    assert rig.agent.calls_to(".lane_ids") == IDLE_CONFIG_EVERY_S / CONFIG_EVERY_S + 1


class _NoDb:
    """Stands in for the sessionmaker when stored totals do not matter."""

    def __call__(self) -> "_NoDb":
        return self

    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *_exc: object) -> None:
        return None


def _agent_calls_over_ten_minutes() -> int:
    """Agent calls from 4 services whose 2 lanes are down and 2 whose 2 lanes bet every second."""
    clock = Clock()
    services = []
    for i in range(6):
        agent = FakeAgent()
        agent.registry = "1 2"
        busy = i >= 4
        agent.running.update({1: busy, 2: busy})
        aggregator = Aggregator(f"svc{i}", clock=clock)
        no_db = cast(async_sessionmaker[AsyncSession], _NoDb())
        services.append((busy, aggregator, agent, Resync(aggregator, no_db, agent)))

    async def run() -> None:
        for _ in range(600):
            clock.now += 1
            for busy, aggregator, _agent, resync in services:
                if busy:
                    for lane in (1, 2):
                        aggregator.apply(bet(lane=lane, session_id=lane))
                await resync.pass_once()

    asyncio.run(run())
    return sum(len(agent.calls) for _, _, agent, _ in services)


def test_idle_services_cost_far_fewer_agent_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sessions(_db: AsyncSession, _svc: str) -> list[HistorySession]:
        return []

    monkeypatch.setattr(resync_module, "current_sessions", no_sessions)
    after = _agent_calls_over_ten_minutes()
    monkeypatch.setattr(resync_module, "IDLE_RESYNC_EVERY_S", RESYNC_EVERY_S)
    monkeypatch.setattr(resync_module, "IDLE_CONFIG_EVERY_S", CONFIG_EVERY_S)
    before = _agent_calls_over_ten_minutes()
    print(f"agent calls in 10 min: before {before}, after {after}, {1 - after / before:.0%} fewer")
    assert after <= 0.4 * before


def test_reads_outlast_the_agents_own_command_timeout(rig: Rig, seed: Seed) -> None:
    seed.session(seed.epoch(), 1, lane=1, ended=False)
    rig.agent.registry = "1"
    rig.sync()
    assert {"status", "lane_ids", "lane_ids_enabled", "config_show"} <= {
        cmd.split(".", 1)[1] for cmd, _ in rig.agent.calls
    }
    assert all(limit is not None and limit > 30 for limit in rig.agent.limits)
