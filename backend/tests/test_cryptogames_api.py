"""With CryptoGames served, each control route runs CryptoGames' own action: its arguments reach
the agent, a body field cgctl does not take is refused before the agent, and the live signals
wolfctl and cgctl share run CryptoGames' command; WolfBet's routes keep their bodies.
CryptoGames' keys go to its own vault."""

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
    settings = control_settings.model_copy(
        update={"dashboard_services": ["wolfbet", "cryptogames"]}
    )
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


def test_cryptogames_own_bodies_reach_the_agent(admin: TestClient, fake_agent: FakeAgent) -> None:
    benchmark = _post(admin, "cryptogames", "benchmark", {"count": 5, "lanes": 2})
    assert benchmark.json()["job_id"] == JOB_ID
    assert _post(admin, "cryptogames", "update", {}).status_code == 202
    assert _post(admin, "cryptogames", "backtest", {"simulate": 100, "seed": 1}).status_code == 202
    assert _jobs(fake_agent) == [
        {"cmd": "cryptogames.benchmark", "args": {"count": 5, "lanes": 2}},
        {"cmd": "cryptogames.update", "args": {}},
        {
            "cmd": "cryptogames.backtest",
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
def test_a_body_cgctl_does_not_take_is_refused_before_the_agent(
    admin: TestClient, fake_agent: FakeAgent, action: str, body: dict[str, Any]
) -> None:
    assert _post(admin, "cryptogames", action, body).status_code == 422
    assert fake_agent.calls == []


def test_wolfbet_keeps_its_own_bodies(admin: TestClient, fake_agent: FakeAgent) -> None:
    assert _post(admin, "wolfbet", "update", {"branch": "main"}).status_code == 202
    assert _jobs(fake_agent) == [{"cmd": "wolfbet.update", "args": {"branch": "main"}}]


def test_the_live_signals_run_cryptogames_command(admin: TestClient, fake_agent: FakeAgent) -> None:
    assert _post(admin, "cryptogames", "pause", {"target": "all"}).status_code == 200
    assert _post(admin, "cryptogames", "lane_stop", {"lane": 2}).status_code == 200
    assert [c["cmd"] for c in fake_agent.calls] == ["cryptogames.pause", "cryptogames.lane_stop"]


def test_cryptogames_menu_lists_its_buttons(admin: TestClient) -> None:
    menu = {a["name"]: a for a in admin.get("/cryptogames/control").json()["actions"]}
    assert {"pause", "resume", "reload", "benchmark"} <= set(menu)
    assert menu["benchmark"]["confirm_first"] is False, "balance reads place no bets"
    assert "cgctl" in menu["version"]["effect"]


SECRET = "cg_live_FRIEND_0123456789abcdef7777"  # noqa: S105  # a fake key for tests
ROW = {
    "id": "friend-a",
    "label": "Friend A",
    "kind": "key",
    "last4": "7777",
    "owner_user_id": None,
    "created_at": "2026-12-02T10:00:00+00:00",
    "rotated_at": None,
    "used_by_lanes": [2],
}


def test_cryptogames_keys_go_to_its_vault(
    admin: TestClient, fake_agent: FakeAgent, account: Account
) -> None:
    token = {"x-csrf-token": admin.get("/auth/me").json()["csrf_token"]}
    fake_agent.reply = lambda request: [
        ok(request, {"exit_code": 0, "stderr": "", "json": {"v": 1, "keys": [ROW]}})
    ]
    listed = admin.get("/cryptogames/keys")
    assert listed.status_code == 200 and listed.json()["keys"][0]["used_by_lanes"] == [2]
    fake_agent.reply = lambda request: [
        ok(request, {"exit_code": 0, "stderr": "", "json": {"v": 1, "key": ROW, "note": None}})
    ]
    added = admin.post(
        "/cryptogames/keys", json={"label": "Friend A", "secret": SECRET}, headers=token
    )
    assert added.status_code == 201 and SECRET not in added.text
    assert [c["cmd"] for c in fake_agent.calls] == ["cryptogames.key_list", "cryptogames.key_put"]
    assert fake_agent.calls[-1]["args"]["owner_user_id"] == account.id


def test_the_menu_names_the_fields_cryptogames_actions_take(admin: TestClient) -> None:
    menu = {a["name"]: a["fields"] for a in admin.get("/cryptogames/control").json()["actions"]}
    assert menu["update"] == {}
    assert menu["export"] == {"session_id": True, "format": False}
    assert menu["benchmark"] == {"count": False, "lanes": False}
    for name, fields in menu.items():
        body = registry.KNOWN["cryptogames"].controls[name].body
        assert fields == {f: i.is_required() for f, i in body.model_fields.items()}, name
