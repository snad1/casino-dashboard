"""With Stake served, each control route runs Stake's own action: its arguments reach the
agent, a body stakectl does not take is refused before the agent, and the live signals
stakectl has not got are not found; WolfBet's routes keep their bodies."""

import secrets
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import registry
from app.auth.models import Role
from app.settings import Settings
from tests.conftest import Account, make_client
from tests.control_rig import set_role
from tests.fake_agent import JOB_ID, FakeAgent
from tests.test_totp import _enrol


@pytest.fixture
def admin(control_settings: Settings, account: Account) -> Iterator[TestClient]:
    settings = control_settings.model_copy(update={"dashboard_services": ["wolfbet", "stake"]})
    set_role(settings, account.id, Role.ADMIN)
    with make_client(settings) as client:
        _enrol(client, account.email)
        yield client


def _post(client: TestClient, service: str, action: str, body: dict[str, Any]) -> Any:
    token = client.get("/auth/me").json()["csrf_token"]
    headers = {"x-csrf-token": token, "idempotency-key": secrets.token_urlsafe(24)}
    return client.post(f"/{service}/control/{action}", json=body, headers=headers)


def _jobs(fake_agent: FakeAgent) -> list[dict[str, Any]]:
    return [call["args"] for call in fake_agent.calls if call["cmd"] == "job.start"]


def test_stakes_own_bodies_reach_the_agent(admin: TestClient, fake_agent: FakeAgent) -> None:
    benchmark = _post(admin, "stake", "benchmark", {"count": 5, "lanes": 2})
    assert benchmark.json()["job_id"] == JOB_ID
    assert _post(admin, "stake", "update", {}).status_code == 202
    assert _post(admin, "stake", "backtest", {"simulate": 100, "seed": 1}).status_code == 202
    assert _jobs(fake_agent) == [
        {"cmd": "stake.benchmark", "args": {"count": 5, "lanes": 2}},
        {"cmd": "stake.update", "args": {}},
        {
            "cmd": "stake.backtest",
            "args": {"simulate": 100, "seed": 1, "replay_session": None, "preset": None},
        },
    ]


@pytest.mark.parametrize(
    ("action", "body"),
    [
        ("update", {"branch": "main"}),
        ("backtest", {"sessions": 10}),
        ("export", {"format": "csv"}),
    ],
)
def test_a_body_stakectl_does_not_take_is_refused_before_the_agent(
    admin: TestClient, fake_agent: FakeAgent, action: str, body: dict[str, Any]
) -> None:
    assert _post(admin, "stake", action, body).status_code == 422
    assert fake_agent.calls == []


def test_wolfbet_keeps_its_own_bodies(admin: TestClient, fake_agent: FakeAgent) -> None:
    assert _post(admin, "wolfbet", "update", {"branch": "main"}).status_code == 202
    assert _jobs(fake_agent) == [{"cmd": "wolfbet.update", "args": {"branch": "main"}}]


@pytest.mark.parametrize("action", ["pause", "resume", "reload"])
def test_a_live_signal_runs_stakes_command(
    admin: TestClient, fake_agent: FakeAgent, action: str
) -> None:
    assert _post(admin, "stake", action, {"target": "all"}).status_code == 200
    assert [(c["cmd"], c["args"]) for c in fake_agent.calls] == [
        (f"stake.{action}", {"target": "all"})
    ]


def test_start_and_stop_on_a_lane_run_stakes_command(
    admin: TestClient, fake_agent: FakeAgent
) -> None:
    assert _post(admin, "stake", "lane_start", {"lane": 2}).status_code == 200
    assert _post(admin, "stake", "lane_stop", {"lane": 2}).status_code == 200
    assert [(c["cmd"], c["args"]) for c in fake_agent.calls] == [
        ("stake.lane_start", {"lane": 2}),
        ("stake.lane_stop", {"lane": 2}),
    ]


def test_the_menu_names_the_fields_stake_actions_take(admin: TestClient) -> None:
    menu = {a["name"]: a for a in admin.get("/stake/control").json()["actions"]}
    assert {"pause", "resume", "reload"} <= set(menu)
    assert menu["benchmark"]["confirm_first"] is False, "balance reads place no bets"
    assert "stakectl" in menu["version"]["effect"]
    fields = {name: action["fields"] for name, action in menu.items()}
    assert fields["update"] == {}
    assert fields["export"] == {"session_id": True, "format": False}
    assert fields["benchmark"] == {"count": False, "lanes": False}
    for name, taken in fields.items():
        body = registry.KNOWN["stake"].controls[name].body
        assert taken == {f: i.is_required() for f, i in body.model_fields.items()}, name


def test_stake_is_listed_once_served(admin: TestClient) -> None:
    names = [s["name"] for s in admin.get("/services").json()]
    assert "stake" in names
