"""CPU of the api's live path at a steady bet rate: stream read, parse, model, tick, fan-out.

Runs the real `ServiceConsumer`, `Aggregator`, `run_ticker` and `Hub` for each service in this
process, on uvloop as uvicorn does, against a Redis without auth (a throwaway container). A
separate process publishes bet events at the given rates (spread over lanes) and one state
event per lane per second. Each simulated viewer subscribes to the service topic and its
frames are compressed with its own deflate stream, as permessage-deflate does. Only this
process's CPU time is counted, after a warm-up.

    uv run python -m tests.load.live_cpu --redis redis://127.0.0.1:6390/0 --seconds 60

It is not part of the test suite.
"""

import argparse
import asyncio
import json
import multiprocessing
import time
import zlib
from pathlib import Path
from typing import Any

import uvloop
from redis import Redis as SyncRedis
from redis.asyncio import Redis

from app.adapters.stake import StakeAdapter
from app.adapters.wolfbet import WolfBetAdapter
from app.live.aggregator import Aggregator, run_ticker
from app.live.consumer import ServiceConsumer
from app.ws.hub import Hub, parse_topic

FIXTURES = Path(__file__).resolve().parents[3] / "contracts" / "fixtures"


def _template(svc: str, kind: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((FIXTURES / svc / f"{kind}.json").read_text())
    return document


def publish(url: str, rates: dict[str, tuple[float, int]], seconds: float) -> None:
    """XADD bets at `rate` per second spread over `lanes`, plus a state per lane per second."""
    redis = SyncRedis.from_url(url)
    seq: dict[tuple[str, int], int] = {}
    started = time.monotonic()
    sent = dict.fromkeys(rates, 0)
    next_state = started

    def add(pipe: Any, svc: str, kind: str, lane: int, stream: str) -> None:
        # Each lane is its own bot process, numbering its events across its streams.
        number = seq.get((svc, lane), 0)
        seq[(svc, lane)] = number + 1
        document = _template(svc, kind)
        document.update(lane=lane, pid=1000 + lane, seq=number, ts_ms=int(time.time() * 1000))
        if kind == "bet":
            document["payload"].update(api_ms=float(20 + number % 97))
        else:
            # A state that agrees with the bets, as the bot's does: same session, no totals.
            session = _template(svc, "bet")["payload"]["session_id"]
            totals = ("total_bets", "wins", "losses", "profit", "wagered", "current_balance")
            payload = {k: v for k, v in document["payload"].items() if k not in totals}
            document["payload"] = {**payload, "session_id": session}
        pipe.xadd(f"{svc}:{stream}", {"data": json.dumps(document)})

    while (now := time.monotonic()) - started < seconds:
        pipe = redis.pipeline(transaction=False)
        for svc, (rate, lanes) in rates.items():
            due = int((now - started) * rate)
            for _ in range(due - sent[svc]):
                add(pipe, svc, "bet", sent[svc] % lanes + 1, "bets")
                sent[svc] += 1
            if now >= next_state:
                for lane in range(1, lanes + 1):
                    add(pipe, svc, "state", lane, "state")
        if now >= next_state:
            next_state += 1.0
        pipe.execute()
        time.sleep(0.005)


class Viewer:
    """One socket: frames are deflated with a stream of its own, like permessage-deflate."""

    def __init__(self) -> None:
        self.deflate = zlib.compressobj(wbits=-15)
        self.frames = 0
        self.raw_bytes = 0
        self.sent_bytes = 0

    async def send(self, message: str) -> None:
        data = message.encode()
        out = self.deflate.compress(data) + self.deflate.flush(zlib.Z_SYNC_FLUSH)
        self.frames += 1
        self.raw_bytes += len(data)
        self.sent_bytes += len(out)

    async def close(self, code: int) -> None:
        return None


async def measure(url: str, seconds: float, warmup: float, viewers: int) -> dict[str, Any]:
    redis = Redis.from_url(url)
    calls = {"xread": 0}
    real_xread = redis.xread

    async def counted_xread(*args: Any, **kwargs: Any) -> Any:
        calls["xread"] += 1
        return await real_xread(*args, **kwargs)

    redis.xread = counted_xread  # type: ignore[method-assign]
    stop = asyncio.Event()
    tasks = []
    consumers = []
    clients: list[Viewer] = []
    for svc, adapter in (("wolfbet", WolfBetAdapter()), ("stake", StakeAdapter())):
        aggregator = Aggregator(svc)
        hub = Hub(svc, aggregator)
        consumer = ServiceConsumer(redis, adapter, aggregator.accept)
        consumers.append(consumer)
        topic = parse_topic(svc, f"svc:{svc}")
        assert topic is not None
        for _ in range(viewers):
            viewer = Viewer()
            clients.append(viewer)
            hub.subscribe(hub.register(viewer.send, viewer.close), topic)
        tasks += [
            asyncio.create_task(consumer.run(stop)),
            asyncio.create_task(run_ticker(aggregator, hub.publish, stop, 5)),
        ]
    await asyncio.sleep(warmup)
    events0 = sum(c.stats["events"] for c in consumers)
    reads0 = calls["xread"]
    cpu0, wall0 = time.process_time(), time.monotonic()
    await asyncio.sleep(seconds)
    cpu, wall = time.process_time() - cpu0, time.monotonic() - wall0
    events = sum(c.stats["events"] for c in consumers) - events0
    reads = calls["xread"] - reads0
    stop.set()
    await asyncio.gather(*tasks)
    await redis.aclose()
    return {
        "cpu_pct_of_core": round(cpu / wall * 100, 2),
        "events_per_s": round(events / wall, 1),
        "xread_per_s": round(reads / wall, 1),
        "cpu_us_per_event": round(cpu / max(events, 1) * 1e6, 1),
        "frames": sum(v.frames for v in clients),
        "lag_ms": [c.lag_ms for c in consumers],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redis", required=True)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--warmup", type=float, default=5.0)
    parser.add_argument("--wolfbet-rate", type=float, default=59.0)
    parser.add_argument("--wolfbet-lanes", type=int, default=4)
    parser.add_argument("--stake-rate", type=float, default=5.0)
    parser.add_argument("--viewers", type=int, default=3)
    args = parser.parse_args()
    rates = {"wolfbet": (args.wolfbet_rate, args.wolfbet_lanes), "stake": (args.stake_rate, 1)}
    publisher = multiprocessing.Process(
        target=publish, args=(args.redis, rates, args.seconds + args.warmup + 3)
    )
    publisher.start()
    try:
        result = uvloop.run(measure(args.redis, args.seconds, args.warmup, args.viewers))
    finally:
        publisher.join()
    print(json.dumps(result))


if __name__ == "__main__":
    main()
