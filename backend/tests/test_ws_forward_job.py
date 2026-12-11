"""A job's output relay asks a busy agent again and resumes after the last line it sent."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any, cast

import pytest

from app.agent_client import AgentClient, AgentError, StreamEnd
from app.ws import routes
from app.ws.hub import Client, Hub

JOB_ID = "ab" * 16
TOPIC = f"svc:stake:job:{JOB_ID}"


class Agent:
    """Each stream call plays the next script: a list of frames, or an error code to raise."""

    def __init__(self, *scripts: list[Any] | str) -> None:
        self.scripts = list(scripts)
        self.from_seqs: list[int] = []

    async def stream(self, cmd: str, args: dict[str, Any]) -> AsyncIterator[Any]:
        assert cmd == "job.stream"
        self.from_seqs.append(args["from_seq"])
        script = self.scripts.pop(0)
        if isinstance(script, str):
            raise AgentError(script)
        for item in script:
            if isinstance(item, str):
                raise AgentError(item)
            yield item


class Sink:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def put(self, _client: Client, message: dict[str, Any]) -> None:
        self.sent.append(message)


@pytest.fixture
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    seen: list[float] = []

    async def no_wait(seconds: float) -> None:
        seen.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", no_wait)
    return seen


def _line(seq: int) -> dict[str, Any]:
    return {"seq": seq, "stream": "stdout", "line": f"line {seq}"}


async def _relay(agent: Agent) -> list[dict[str, Any]]:
    sink = Sink()
    await routes._forward_job(
        cast(Hub, sink), cast(Client, None), cast(AgentClient, agent), TOPIC, JOB_ID
    )
    return sink.sent


async def test_a_busy_agent_is_asked_again_from_the_next_line(pauses: list[float]) -> None:
    agent = Agent(
        "busy",
        [_line(0), _line(1), "unreachable"],
        [_line(2), StreamEnd({"status": "succeeded", "exit_code": 0})],
    )
    sent = await _relay(agent)
    assert agent.from_seqs == [0, 0, 2]
    assert pauses == [1.0, 2.0]
    assert [m["op"] for m in sent] == ["job", "job", "job", "job_end"]
    assert sent[-1] == {"op": "job_end", "topic": TOPIC, "status": "succeeded", "exit_code": 0}


async def test_an_unknown_job_is_reported_at_once(pauses: list[float]) -> None:
    sent = await _relay(Agent("not_found"))
    assert pauses == []
    assert sent == [{"op": "error", "topic": TOPIC, "detail": routes.JOB_UNAVAILABLE}]


async def test_it_gives_up_after_about_two_minutes(pauses: list[float]) -> None:
    sent = await _relay(Agent(*["busy"] * 50))
    assert sum(pauses) >= routes._JOB_RETRY_BUDGET_S
    assert max(pauses) == routes._JOB_RETRY_MAX_S
    assert sent == [{"op": "error", "topic": TOPIC, "detail": routes.JOB_UNAVAILABLE}]
