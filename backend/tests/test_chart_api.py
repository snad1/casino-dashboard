"""Chart data: each account's balance line, and totals per day on the bot's clock."""

from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.auth.models import Role
from app.settings import Settings
from tests.test_history_api import T0, Seed, _iso, seed, viewer  # noqa: F401

WOLFBET = "wolfbet"


def test_each_account_gets_its_own_balance_line(viewer: TestClient, seed: Seed) -> None:  # noqa: F811
    epoch = seed.epoch()
    seed.session(epoch, 1, lane=1)
    seed.session(epoch, 2, lane=2, key_ref="alt")
    seed.session(epoch, 5, lane=1, key_ref="alt")
    seed.bet(epoch, 1, T0 + timedelta(minutes=1, seconds=10), session=1, lane=1, balance=100.0)
    seed.bet(epoch, 2, T0 + timedelta(minutes=2, seconds=10), session=2, lane=2, balance=50.0)
    seed.bet(epoch, 3, T0 + timedelta(minutes=5, seconds=10), session=5, lane=1, balance=55.0)
    window = {"from": T0.isoformat(), "to": (T0 + timedelta(minutes=10)).isoformat()}

    out = viewer.get(f"/{seed.service}/series/keys", params=window).json()

    assert out["res"] == "1s"
    assert out["series"] == [
        {
            "key": "alt",
            "currency": "btc",
            "points": [
                [_iso(T0 + timedelta(minutes=2, seconds=10)), 50.0],
                [_iso(T0 + timedelta(minutes=5, seconds=10)), 55.0],
            ],
        },
        {
            "key": "default",
            "currency": "btc",
            "points": [[_iso(T0 + timedelta(minutes=1, seconds=10)), 100.0]],
        },
    ]


def test_lanes_on_one_account_share_its_highest_balance(viewer: TestClient, seed: Seed) -> None:  # noqa: F811
    epoch = seed.epoch()
    seed.session(epoch, 1, lane=1)
    seed.session(epoch, 2, lane=2)
    seed.bet(epoch, 1, T0 + timedelta(minutes=3), session=1, lane=1, balance=99.0)
    seed.bet(epoch, 2, T0 + timedelta(minutes=3), session=2, lane=2, balance=101.0)
    window = {"from": T0.isoformat(), "to": (T0 + timedelta(hours=2)).isoformat()}

    out = viewer.get(f"/{seed.service}/series/keys", params=window).json()

    assert out["res"] == "1m"
    assert [(s["key"], [p[1] for p in s["points"]]) for s in out["series"]] == [
        ("default", [101.0])
    ]


def test_key_lines_refuse_a_bad_range_and_start_empty_after_a_reset(
    viewer: TestClient,  # noqa: F811
    seed: Seed,  # noqa: F811
) -> None:
    path = f"/{seed.service}/series/keys"
    backwards = {"from": (T0 + timedelta(minutes=5)).isoformat(), "to": T0.isoformat()}
    assert viewer.get(path, params=backwards).status_code == 422
    seed.epoch(archived=True)
    window = {"from": T0.isoformat(), "to": (T0 + timedelta(minutes=5)).isoformat()}
    assert viewer.get(path, params=window).json()["series"] == []


@pytest.fixture
def wolfbet_seed(control_settings: Settings) -> Iterator[Seed]:
    data = Seed(control_settings)
    data.service = WOLFBET
    yield data
    data.clean()


def _local(day_offset: int, at: time, zone: ZoneInfo) -> datetime:
    day = datetime.now(zone).date() + timedelta(days=day_offset)
    return datetime.combine(day, at, zone).astimezone(UTC)


def test_daily_totals_split_on_the_bots_midnight_and_fill_empty_days(
    signed_in_as: Any, control_settings: Settings, wolfbet_seed: Seed
) -> None:
    zone = ZoneInfo(control_settings.host_tz)
    epoch = wolfbet_seed.epoch(started=_local(-3, time(0), zone))
    wolfbet_seed.bet(epoch, 1, _local(-1, time(23, 59), zone), profit=2.0)
    wolfbet_seed.bet(epoch, 2, _local(0, time(0, 0, 1), zone), profit=-0.5)
    wolfbet_seed.bet(epoch, 3, _local(0, time(0, 0, 2), zone), profit=1.0)
    client: TestClient = signed_in_as(Role.VIEWER, two_factor=False)

    out = client.get(f"/{WOLFBET}/daily", params={"days": 3}).json()

    today = datetime.now(zone).date()
    assert [d["day"] for d in out["days"]] == [
        (today - timedelta(days=n)).isoformat() for n in (2, 1, 0)
    ]
    assert out["days"][0] == {
        "day": (today - timedelta(days=2)).isoformat(),
        "bets": 0,
        "wins": 0,
        "wagered": 0.0,
        "profit": 0.0,
    }
    assert (out["days"][1]["bets"], out["days"][1]["profit"]) == (1, 2.0)
    assert (out["days"][2]["bets"], out["days"][2]["wins"], out["days"][2]["profit"]) == (
        2,
        2,
        0.5,
    )


def test_daily_refuses_bad_input_and_unknown_services(signed_in_as: Any) -> None:
    client: TestClient = signed_in_as(Role.VIEWER, two_factor=False)
    assert client.get(f"/{WOLFBET}/daily", params={"days": 0}).status_code == 422
    assert client.get(f"/{WOLFBET}/daily", params={"days": 61}).status_code == 422
    assert client.get("/nosuch/daily").status_code in (403, 404)
