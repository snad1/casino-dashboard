"""With shuffle served, each control route runs shuffle's own action: its arguments reach the
agent, a body shufflectl does not take is refused before the agent, and the live signals
shufflectl has not got are not found; WolfBet's routes keep their bodies; shuffle's
keys go to its own vault."""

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
from tests.fake_agent import JOB_ID, FakeAgent, ok
from tests.test_totp import _enrol


@pytest.fixture
def admin(control_settings: Settings, account: Account) -> Iterator[TestClient]:
    settings = control_settings.model_copy(update={"dashboard_services": ["wolfbet", "shuffle"]})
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


def test_shuffles_own_bodies_reach_the_agent(admin: TestClient, fake_agent: FakeAgent) -> None:
    benchmark = _post(admin, "shuffle", "benchmark", {"count": 5, "lanes": 2})
    assert benchmark.json()["job_id"] == JOB_ID
    assert _post(admin, "shuffle", "update", {}).status_code == 202
    assert _post(admin, "shuffle", "backtest", {"simulate": 100, "seed": 1}).status_code == 202
    assert _jobs(fake_agent) == [
        {"cmd": "shuffle.benchmark", "args": {"count": 5, "lanes": 2}},
        {"cmd": "shuffle.update", "args": {}},
        {
            "cmd": "shuffle.backtest",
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
def test_a_body_shufflectl_does_not_take_is_refused_before_the_agent(
    admin: TestClient, fake_agent: FakeAgent, action: str, body: dict[str, Any]
) -> None:
    assert _post(admin, "shuffle", action, body).status_code == 422
    assert fake_agent.calls == []


def test_wolfbet_keeps_its_own_bodies(admin: TestClient, fake_agent: FakeAgent) -> None:
    assert _post(admin, "wolfbet", "update", {"branch": "main"}).status_code == 202
    assert _jobs(fake_agent) == [{"cmd": "wolfbet.update", "args": {"branch": "main"}}]


@pytest.mark.parametrize("action", ["pause", "resume", "reload"])
def test_a_live_signal_runs_shuffles_command(
    admin: TestClient, fake_agent: FakeAgent, action: str
) -> None:
    assert _post(admin, "shuffle", action, {"target": "all"}).status_code == 200
    assert [(c["cmd"], c["args"]) for c in fake_agent.calls] == [
        (f"shuffle.{action}", {"target": "all"})
    ]


def test_start_and_stop_on_a_lane_run_shuffles_command(
    admin: TestClient, fake_agent: FakeAgent
) -> None:
    assert _post(admin, "shuffle", "lane_start", {"lane": 2}).status_code == 200
    assert _post(admin, "shuffle", "lane_stop", {"lane": 2}).status_code == 200
    assert [(c["cmd"], c["args"]) for c in fake_agent.calls] == [
        ("shuffle.lane_start", {"lane": 2}),
        ("shuffle.lane_stop", {"lane": 2}),
    ]


def test_the_menu_names_the_fields_shuffle_actions_take(admin: TestClient) -> None:
    menu = {a["name"]: a for a in admin.get("/shuffle/control").json()["actions"]}
    assert {"pause", "resume", "reload"} <= set(menu)
    assert menu["benchmark"]["confirm_first"] is False, "profile reads place no bets"
    assert "shufflectl" in menu["version"]["effect"]
    fields = {name: action["fields"] for name, action in menu.items()}
    assert fields["update"] == {}
    assert fields["export"] == {"session_id": True, "format": False}
    assert fields["benchmark"] == {"count": False, "lanes": False}
    for name, taken in fields.items():
        body = registry.KNOWN["shuffle"].controls[name].body
        assert taken == {f: i.is_required() for f, i in body.model_fields.items()}, name


def test_shuffle_is_listed_once_served(admin: TestClient) -> None:
    names = [s["name"] for s in admin.get("/services").json()]
    assert "shuffle" in names


SECRET = "shuffle-FRIEND-token-0123456789abcdef"  # noqa: S105  # a fake key for tests
ROW = {
    "id": "friend-a",
    "label": "Friend A",
    "kind": "key",
    "last4": "cdef",
    "owner_user_id": None,
    "created_at": "2026-12-05T10:00:00+00:00",
    "rotated_at": None,
    "used_by_lanes": [2],
}


def test_shuffle_keys_go_to_its_vault(
    admin: TestClient, fake_agent: FakeAgent, account: Account
) -> None:
    token = {"x-csrf-token": admin.get("/auth/me").json()["csrf_token"]}
    fake_agent.reply = lambda request: [
        ok(request, {"exit_code": 0, "stderr": "", "json": {"v": 1, "keys": [ROW]}})
    ]
    listed = admin.get("/shuffle/keys")
    assert listed.status_code == 200 and listed.json()["keys"][0]["used_by_lanes"] == [2]
    fake_agent.reply = lambda request: [
        ok(request, {"exit_code": 0, "stderr": "", "json": {"v": 1, "key": ROW, "note": None}})
    ]
    added = admin.post("/shuffle/keys", json={"label": "Friend A", "secret": SECRET}, headers=token)
    assert added.status_code == 201 and SECRET not in added.text
    assert [c["cmd"] for c in fake_agent.calls] == ["shuffle.key_list", "shuffle.key_put"]
    assert fake_agent.calls[-1]["args"]["owner_user_id"] == account.id
