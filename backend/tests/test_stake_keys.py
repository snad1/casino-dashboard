"""A Stake login on the Keys page: one `account` entry of three secrets that reach the agent as
the registry's fields in order, a missing field named before anything runs, and no secret in a
response or the audit log. Services with a single-secret login refuse an account."""

import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.keys import NO_ACCOUNTS, ONE_KEY
from app.audit import AuditLog
from app.auth.models import Role
from app.settings import Settings
from tests.conftest import Account, make_client, run_in_session
from tests.control_rig import set_role
from tests.fake_agent import FakeAgent, ok
from tests.test_totp import _enrol

LOGIN = {
    "access_token": "stake-friend-token-fedcba9876543210",
    "lockdown_token": "lockdown-friend-77",
    "cookie": "session=friend-xyz; locale=de",
}


@pytest.fixture
def stake_settings(control_settings: Settings) -> Settings:
    return control_settings.model_copy(update={"dashboard_services": ["wolfbet", "stake"]})


@pytest.fixture
def client_as(stake_settings: Settings, account: Account) -> Iterator[Callable[[Role], TestClient]]:
    clients: list[TestClient] = []

    def make(role: Role) -> TestClient:
        set_role(stake_settings, account.id, role)
        client = make_client(stake_settings).__enter__()
        clients.append(client)
        _enrol(client, account.email)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def _row(**extra: Any) -> dict[str, Any]:
    return {
        "id": "friend-login",
        "label": "Friend login",
        "kind": "account",
        "last4": "3210",
        "owner_user_id": None,
        "created_at": "2026-12-04T10:00:00+00:00",
        "rotated_at": None,
        "used_by_lanes": [],
        **extra,
    }


def _bot(doc: dict[str, Any]) -> Any:
    return lambda request: [ok(request, {"exit_code": 0, "stderr": "", "json": doc})]


def _csrf(client: TestClient) -> dict[str, str]:
    return {"x-csrf-token": client.get("/auth/me").json()["csrf_token"]}


def _add(client: TestClient, body: dict[str, Any], service: str = "stake") -> Any:
    return client.post(f"/{service}/keys", json=body, headers=_csrf(client))


def _login_body(**account: str) -> dict[str, Any]:
    return {"label": "Friend login", "kind": "account", "account": {**LOGIN, **account}}


def _no_login_in(text: str) -> None:
    assert not any(value in text for value in LOGIN.values())


def test_an_account_login_reaches_the_agent_as_its_fields_in_order(
    client_as: Any, fake_agent: FakeAgent, account: Account
) -> None:
    client = client_as(Role.ADMIN)
    fake_agent.reply = _bot({"v": 1, "key": _row(owner_user_id=account.id), "note": None})
    reordered = {"cookie": LOGIN["cookie"], **LOGIN}
    response = _add(client, {**_login_body(), "account": reordered})
    assert response.status_code == 201
    assert response.json()["key"]["kind"] == "account"
    _no_login_in(response.text)
    call = fake_agent.calls[-1]
    assert call["cmd"] == "stake.key_put"
    assert call["args"]["kind"] == "account"
    assert list(call["args"]["secret"].items()) == list(LOGIN.items())


@pytest.mark.parametrize("field", ["access_token", "cookie"])
def test_a_missing_field_is_named_and_nothing_runs(
    client_as: Any, fake_agent: FakeAgent, field: str
) -> None:
    client = client_as(Role.ADMIN)
    empty = _add(client, _login_body(**{field: ""}))
    assert (empty.status_code, empty.json()["detail"]) == (422, f"{field} is missing")
    absent = _login_body()
    del absent["account"][field]
    assert _add(client, absent).json()["detail"] == f"{field} is missing"
    assert fake_agent.calls == []


def test_a_login_without_a_lockdown_token_reaches_the_agent_with_it_empty(
    client_as: Any, fake_agent: FakeAgent, account: Account
) -> None:
    client = client_as(Role.ADMIN)
    fake_agent.reply = _bot({"v": 1, "key": _row(owner_user_id=account.id), "note": None})
    absent = _login_body()
    del absent["account"]["lockdown_token"]
    for body in (_login_body(lockdown_token=""), absent):
        assert _add(client, body).status_code == 201
        assert fake_agent.calls[-1]["args"]["secret"] == {**LOGIN, "lockdown_token": ""}


@pytest.mark.parametrize(
    "body",
    [
        _login_body(access_token="short"),  # noqa: S106  # a fake token for tests
        _login_body(cookie="a\nb"),
        {**_login_body(), "account": {**LOGIN, "extra": "x"}},
        {**_login_body(), "secret": "stake-single-secret-0001"},
        {"label": "Friend login", "kind": "account", "secret": "stake-single-secret-0001"},
        {"label": "Friend login", "kind": "proxy", "account": LOGIN},
        {"label": "Friend login", "kind": "account"},
    ],
)
def test_bad_logins_reach_no_agent(client_as: Any, fake_agent: FakeAgent, body: Any) -> None:
    client = client_as(Role.ADMIN)
    assert _add(client, body).status_code == 422
    assert fake_agent.calls == []


def test_neither_or_both_secrets_say_so(client_as: Any, fake_agent: FakeAgent) -> None:
    client = client_as(Role.ADMIN)
    response = client.post("/stake/keys/friend-login/rotate", json={}, headers=_csrf(client))
    assert response.status_code == 422 and ONE_KEY in response.text
    assert fake_agent.calls == []


def test_a_rotate_takes_the_login_fields(client_as: Any, fake_agent: FakeAgent) -> None:
    client = client_as(Role.ADMIN)
    note = "Lanes using this key pick up the new one when they restart."
    fake_agent.reply = _bot(
        {"v": 1, "key": _row(rotated_at="2026-12-04T11:00:00+00:00"), "note": note}
    )
    response = client.post(
        "/stake/keys/friend-login/rotate", json={"account": LOGIN}, headers=_csrf(client)
    )
    assert response.status_code == 200 and response.json()["note"] == note
    _no_login_in(response.text)
    assert fake_agent.calls[-1]["cmd"] == "stake.key_rotate"
    assert fake_agent.calls[-1]["args"] == {"key_id": "friend-login", "secret": LOGIN}


def test_a_service_with_single_secret_keys_refuses_an_account(
    client_as: Any, fake_agent: FakeAgent
) -> None:
    client = client_as(Role.ADMIN)
    response = _add(client, _login_body(), service="wolfbet")
    assert (response.status_code, response.json()["detail"]) == (422, NO_ACCOUNTS)
    assert fake_agent.calls == []


def test_a_viewer_cannot_add_a_login(client_as: Any, fake_agent: FakeAgent) -> None:
    client = client_as(Role.VIEWER)
    assert _add(client, _login_body()).status_code == 403
    assert fake_agent.calls == []


def test_the_list_shows_account_entries(client_as: Any, fake_agent: FakeAgent) -> None:
    client = client_as(Role.ADMIN)
    fake_agent.reply = _bot({"v": 1, "keys": [_row(used_by_lanes=[2])]})
    response = client.get("/stake/keys")
    assert response.status_code == 200
    assert response.json()["keys"][0]["kind"] == "account"


def test_the_audit_row_never_holds_the_login(
    client_as: Any, fake_agent: FakeAgent, stake_settings: Settings, account: Account
) -> None:
    client = client_as(Role.ADMIN)
    fake_agent.reply = _bot({"v": 1, "key": _row(), "note": None})
    _add(client, _login_body())

    async def run(session: AsyncSession) -> list[str]:
        rows = await session.scalars(select(AuditLog).where(AuditLog.actor_email == account.email))
        return [
            json.dumps({c.name: str(getattr(r, c.name)) for c in AuditLog.__table__.columns})
            for r in rows
        ]

    rows = run_in_session(stake_settings, run)
    assert any("/keys" in row for row in rows)
    for row in rows:
        _no_login_in(row)


def test_services_name_stakes_login_fields(client_as: Any) -> None:
    client = client_as(Role.ADMIN)
    fields = {s["name"]: s["account_fields"] for s in client.get("/services").json()}
    assert fields["wolfbet"] == []
    assert [f["name"] for f in fields["stake"]] == list(LOGIN)
    assert fields["stake"][2]["label"] == "Cookie header"
    assert [f["optional"] for f in fields["stake"]] == [False, True, False]


def test_outside_detail_envs_a_refused_login_is_not_echoed(
    stake_settings: Settings, account: Account, fake_agent: FakeAgent
) -> None:
    settings = stake_settings.model_copy(update={"app_env": "production"})
    assert not settings.exposes_error_detail
    set_role(settings, account.id, Role.ADMIN)
    with make_client(settings) as client:
        _enrol(client, account.email)
        response = _add(client, _login_body(cookie="a\nb"))
    assert response.status_code == 422
    _no_login_in(response.text)
    assert fake_agent.calls == []
