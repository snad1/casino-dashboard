"""Presets on the config page: named lane settings that lanes, lane 1 too, run from.

A preset reaches every lane on it, with its key, so editing one or moving a lane to one
needs the owner. A bot that does not run presets loads as before.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from app.adapters.wolfbet.control import (
    MAX_CONFIG_PAIRS,
    ConfigChanges,
    config_pairs,
    owner_keys,
)
from app.auth.models import Role
from tests.fake_agent import FakeAgent, ok
from tests.test_config_api import DIFF, SCHEMA, SHOW, _healthy, _preview
from tests.test_owner_settings import _save

PRESETS = {"dice-2gale": {"base_bet": 2e-8, "max_loss": 0.01, "api_key": "leak"}}


def _body(*changes: dict[str, Any]) -> ConfigChanges:
    return ConfigChanges.model_validate({"changes": list(changes)})


def test_preset_changes_become_preset_pairs() -> None:
    body = _body(
        {"key": "base_bet", "value": "0.00000002", "preset": "dice-2gale"},
        {"key": "max_loss", "value": "default", "preset": "dice-2gale"},
        {"key": "preset", "value": "delete", "preset": "old"},
        {"key": "preset", "value": "dice-2gale", "lane": 1},
        {"key": "preset", "value": "default", "lane": 12},
        {"key": "max_wins", "value": "3", "lane": 8},
        {"key": "base_bet", "value": "0.00000258", "lane": 1},
    )
    assert config_pairs(body)["pairs"] == {
        "preset.dice-2gale.base_bet": "0.00000002",
        "preset.dice-2gale.max_loss": "default",
        "preset.old": "delete",
        "lane1.preset": "dice-2gale",
        "lane12.preset": "default",
        "lane8.max_wins": "3",
        "lane1.base_bet": "0.00000258",
    }


@pytest.mark.parametrize(
    "change",
    [
        {"key": "max_wins", "value": "3", "lane": 0},
        {"key": "max_wins", "value": "3", "lane": 2, "preset": "x"},
        {"key": "preset", "value": "x"},
        {"key": "preset", "value": "keep", "preset": "x"},
        {"key": "max_wins", "value": "3", "preset": "Bad Name"},
        {"key": "max_wins", "value": "3", "preset": "-x"},
    ],
)
def test_bad_preset_changes_are_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _body(change)


def test_one_key_may_change_once_per_preset_and_once_per_lane() -> None:
    _body(
        {"key": "max_wins", "value": "3", "preset": "a"},
        {"key": "max_wins", "value": "4", "preset": "b"},
        {"key": "max_wins", "value": "5", "lane": 2},
    )
    with pytest.raises(ValidationError):
        _body(
            {"key": "max_wins", "value": "3", "preset": "a"},
            {"key": "max_wins", "value": "4", "preset": "a"},
        )


def test_every_preset_edit_and_lane_move_needs_the_owner() -> None:
    body = _body(
        {"key": "max_wins", "value": "3", "preset": "dice-2gale"},
        {"key": "preset", "value": "dice-2gale", "lane": 12},
        {"key": "max_wins", "value": "3", "lane": 8},
        {"key": "max_profit", "value": "0.1"},
    )
    assert owner_keys(body) == ["lane 12's preset", "preset dice-2gale"]


@pytest.mark.parametrize("role", [Role.OPERATOR, Role.ADMIN])
def test_others_are_refused_presets(signed_in_as: Any, fake_agent: FakeAgent, role: Role) -> None:
    client = signed_in_as(role)
    edit = _save(client, [{"key": "base_bet", "value": "0.00000002", "preset": "dice-2gale"}])
    assert (edit.status_code, edit.json()["detail"]) == (
        403,
        "Only the owner can change preset dice-2gale.",
    )
    move = _save(client, [{"key": "preset", "value": "dice-2gale", "lane": 1}])
    assert move.json()["detail"] == "Only the owner can change lane 1's preset."
    assert fake_agent.calls == []


def test_the_owner_saves_presets(signed_in_as: Any, fake_agent: FakeAgent) -> None:
    client = signed_in_as(Role.OWNER)
    changes: list[dict[str, Any]] = [
        {"key": "key_ref", "value": "snad", "preset": "dice-2gale"},
        {"key": "preset", "value": "dice-2gale", "lane": 1},
    ]
    assert _save(client, changes).status_code == 200
    assert fake_agent.cmds() == ["wolfbet.config_set"]


def test_a_whole_preset_saves_in_one_go(signed_in_as: Any, fake_agent: FakeAgent) -> None:
    client = signed_in_as(Role.OWNER)
    changes: list[dict[str, Any]] = [
        {"key": f"key_{i}", "value": "1", "preset": "dicex5"} for i in range(44)
    ]
    assert _save(client, changes).status_code == 200
    assert fake_agent.cmds() == ["wolfbet.config_set"]


def test_a_save_past_the_cap_is_refused() -> None:
    too_many = [{"key": f"key_{i}", "value": "1"} for i in range(MAX_CONFIG_PAIRS + 1)]
    with pytest.raises(ValidationError):
        _body(*too_many)


def test_the_page_gets_presets_and_lane_presets_without_unknown_keys(
    signed_in_as: Any, fake_agent: FakeAgent
) -> None:
    show = {**SHOW, "presets": PRESETS, "lane_presets": {"1": "dice-2gale", "12": "dice-2gale"}}

    def reply(request: dict[str, Any]) -> list[dict[str, Any]]:
        if request["cmd"] == "wolfbet.config_show":
            return [ok(request, {"exit_code": 0, "stderr": "", "json": show})]
        return _healthy(request)

    fake_agent.reply = reply
    body = signed_in_as(Role.OPERATOR).get("/wolfbet/config").json()
    names = {k["key"] for k in SCHEMA["keys"]}
    assert body["presets"] == {
        "dice-2gale": {k: v for k, v in PRESETS["dice-2gale"].items() if k in names}
    }
    assert "api_key" not in body["presets"]["dice-2gale"]
    assert body["lane_presets"] == {"1": "dice-2gale", "12": "dice-2gale"}


def test_a_bot_without_presets_has_none(signed_in_as: Any, fake_agent: FakeAgent) -> None:
    fake_agent.reply = _healthy
    body = signed_in_as(Role.OPERATOR).get("/wolfbet/config").json()
    assert (body["presets"], body["lane_presets"]) == (None, {})


def test_a_preview_lists_the_preset_and_the_lanes_that_follow_it(
    signed_in_as: Any, fake_agent: FakeAgent
) -> None:
    row = {"key": "loss_mult", "old": 1.26, "new": 1.5, "apply": "restart", "removed": False}
    diff = {
        **DIFF,
        "base": [],
        "lanes": {"1": [row], "12": [row]},
        "presets": {"dice-2gale": [{**row, "old": None}]},
    }

    def reply(request: dict[str, Any]) -> list[dict[str, Any]]:
        if request["cmd"] == "wolfbet.config_dry_run":
            return [ok(request, {"exit_code": 0, "stderr": "", "json": diff})]
        return _healthy(request)

    fake_agent.reply = reply
    client = signed_in_as(Role.OWNER)
    body = {"changes": [{"key": "loss_mult", "value": "1.5", "preset": "dice-2gale"}]}
    response = _preview(client, body)
    assert response.status_code == 200
    assert response.json()["presets"] == {"dice-2gale": [{**row, "old": None}]}
    assert sorted(response.json()["lanes"]) == ["1", "12"]
    assert fake_agent.calls[-1]["args"] == {"pairs": {"preset.dice-2gale.loss_mult": "1.5"}}
