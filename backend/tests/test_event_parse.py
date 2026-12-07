"""The one-pass JSON parse gives every adapter the same result as decoding and then validating.

`parse_v1` first lets pydantic parse and validate the raw bytes in one go and only falls back
to `json.loads` plus `validate_python` when that fails. The reference below is the earlier
two-step code; for valid fixtures and for random damage to them, both must agree on the event
(type and every field) or on the reason an entry is dropped.
"""

import json
import math
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import TypeAdapter, ValidationError

from app.adapters import cryptogames, duckdice, goated, shuffle, stake, wolfbet, wolfbet_tg
from app.adapters.base import InvalidEvent

FIXTURES = Path(__file__).resolve().parents[2] / "contracts" / "fixtures"
MODULES: dict[str, ModuleType] = {
    "wolfbet": wolfbet,
    "stake": stake,
    "goated": goated,
    "cryptogames": cryptogames,
    "duckdice": duckdice,
    "shuffle": shuffle,
}
KINDS = ("bet", "state", "lifecycle")


def _reference(raw: bytes, events: TypeAdapter[Any]) -> Any:
    """`parse_v1` as it was before the one-pass parse."""
    try:
        document = json.loads(raw)
    except ValueError:
        raise InvalidEvent("json") from None
    if not isinstance(document, dict):
        raise InvalidEvent("shape")
    if document.get("v") != wolfbet.SCHEMA_VERSION:
        raise InvalidEvent("version")
    try:
        return events.validate_python(document)
    except ValidationError:
        raise InvalidEvent("shape") from None


def _outcome(parse: Any, raw: bytes, events: TypeAdapter[Any]) -> tuple[str, Any]:
    try:
        event = parse(raw, events)
    except InvalidEvent as invalid:
        return "dropped", invalid.reason
    dumped = json.dumps(event.model_dump(), sort_keys=True, default=repr)
    return type(event).__name__, dumped


def _documents() -> list[tuple[str, dict[str, Any]]]:
    found = []
    for svc in MODULES:
        for kind in KINDS:
            found.append((svc, json.loads((FIXTURES / svc / f"{kind}.json").read_text())))
    for kind in KINDS:
        document = json.loads((FIXTURES / "wolfbet" / f"{kind}.json").read_text())
        document.update(svc="wolfbet-tg", lane=1)
        document["payload"]["uid"] = 42
        found.append(("wolfbet-tg", document))
    return found


DOCUMENTS = _documents()


def _events(svc: str) -> TypeAdapter[Any]:
    module = wolfbet_tg if svc == "wolfbet-tg" else MODULES[svc]
    events: TypeAdapter[Any] = module._EVENT
    return events


def _assert_same(raw: bytes, svc: str) -> None:
    events = _events(svc)
    assert _outcome(wolfbet.parse_v1, raw, events) == _outcome(_reference, raw, events)


@pytest.mark.parametrize(("svc", "document"), DOCUMENTS, ids=[f"{s}" for s, _ in DOCUMENTS])
def test_every_fixture_parses_the_same(svc: str, document: dict[str, Any]) -> None:
    raw = json.dumps(document).encode()
    _assert_same(raw, svc)
    assert _outcome(wolfbet.parse_v1, raw, _events(svc))[0] != "dropped"


_JSON_LEAF = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(2**70), max_value=2**70),
    st.floats(allow_nan=True, allow_infinity=True),
    st.sampled_from([0, 1, 2, -1, 1.0, 0.5, "", "win", "loss", "bet", "state", "wolfbet"]),
    st.text(max_size=6),
)
_JSON = st.recursive(
    _JSON_LEAF,
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner, max_size=3)
    ),
    max_leaves=6,
)


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    which=st.integers(0, len(DOCUMENTS) - 1),
    edits=st.lists(st.tuples(st.booleans(), st.integers(0, 40), st.booleans(), _JSON), max_size=4),
    cut=st.one_of(st.none(), st.integers(0, 400)),
)
def test_damaged_entries_are_judged_the_same(
    which: int, edits: list[tuple[bool, int, bool, Any]], cut: int | None
) -> None:
    """Fields replaced, removed or added at the top level or in the payload, NaN and huge
    numbers included, and bytes cut short: same event or same drop reason either way."""
    svc, original = DOCUMENTS[which]
    document = json.loads(json.dumps(original))
    for in_payload, index, remove, value in edits:
        payload = document.get("payload")
        target = payload if in_payload and isinstance(payload, dict) else document
        keys = sorted(target)
        key = keys[index % len(keys)] if keys and index < 30 else f"extra_{index}"
        if remove:
            target.pop(key, None)
        else:
            target[key] = value
    raw = json.dumps(document, allow_nan=True).encode()
    if cut is not None:
        raw = raw[:cut]
    _assert_same(raw, svc)


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff\xfe",
        b'{"v": 1.0}',
        b"[]",
        b"null",
        b'{"v": NaN}',
        b'{"v": 1, "v": 2}',
        b'{"v": 1, "svc": "wolfbet", "x": "\\ud800"}',
    ],
)
def test_odd_bytes_are_judged_the_same(raw: bytes) -> None:
    for svc in (*MODULES, "wolfbet-tg"):
        _assert_same(raw, svc)


def test_nan_and_infinity_in_a_payload_survive_the_fast_path() -> None:
    document = json.loads((FIXTURES / "wolfbet" / "bet.json").read_text())
    document["payload"]["api_ms"] = math.nan
    _assert_same(json.dumps(document).encode(), "wolfbet")
    document["payload"]["api_ms"] = math.inf
    _assert_same(json.dumps(document).encode(), "wolfbet")
