# Performance, accessibility and end-to-end checks

| Check | Command | Where it runs | Fails when |
|---|---|---|---|
| Bundle budget | `make budget` | CI, every push | any page's first load is over 250 KB gzip |
| Stubbed browser suite, axe, keyboard | `make e2e` | CI, every push | a flow breaks, axe finds a serious or critical WCAG 2.2 AA issue, or focus order or visibility regresses |
| Stack suite and Lighthouse | `make e2e-stack` | CI on pull requests to main and nightly; needs Docker locally | a real-stack flow breaks, or Lighthouse accessibility < 0.95 or best practices < 0.9 |
| Frame rate | `make perf` | by hand | never; prints numbers to record below |
| Memory soak | `make soak` (`SOAK_MINUTES=60`) | by hand | the JS heap grows more than 20% between the first and last sixth of the run |

## Installable app

Lighthouse 13 has no PWA category; Lighthouse removed it in version 12. `e2e/pwa.spec.ts` asks Chromium itself through `Page.getInstallabilityErrors`, the same check the browser runs before it offers "Install". The same spec checks the manifest, the icons, the offline page, and that no `/api` response ever comes from the service worker or its cache.

## Bundle budget

A page's first load is the client entry, every layout above the page and the page itself, with their static imports and CSS. Chunks loaded with `import()` (the chart library, and the terminal later) are not counted, so heavy libraries must stay behind a dynamic import. `BUNDLE_BUDGET_KB` overrides the 250 KB limit for a trial run.

Measured 2026-11-19: the largest page is the dashboard at 67 KB gzip. The chart library is a separate 60 KB chunk loaded after the page.

## Stack suite

`make e2e-stack` runs `tools/e2e_stack.sh up`, which does four things:

1. Generates throwaway secrets in `deploy/e2e-secrets/`.
2. Builds the frontend and the api image.
3. Starts compose project `wolfbet-e2e` with `deploy/compose.e2e.yml` on `https://localhost:8443`.
4. Migrates, then seeds one viewer and six past sessions (`tools/e2e_seed.py`).

A `replay` service sends `tools/fixtures/wolfbet-events.jsonl` at 10x speed on a loop as the bot's `publisher` Redis user. Playwright then signs in on desktop and phone viewports and checks these flows:

- live ticker and lane cards;
- chart zoom loading older history;
- opening a past session;
- a comment seen live by a second viewer;
- reconnecting after `docker compose restart api`.

Lighthouse runs in the same signed-in browser. The stack and its volumes are removed afterwards. `KEEP_STACK=1 make e2e-stack` leaves the stack up for debugging, and `tools/e2e_stack.sh down` removes it.

To record a new fixture from a live bot, run `uv run --project backend python tools/replay_publisher.py --redis <dashboard-user-url> record --out file.jsonl --seconds 120`.

## Frame rate and memory

Both run against a production build with a simulated socket. Each tick carries every lane, one bet per lane and a candle per lane. `make perf` samples `requestAnimationFrame` intervals and long tasks for 30 s at 1x and at 4x CPU throttle. The 4x run stands in for a mid-range phone.

| Date | Machine | CPU | fps | p50 frame | p95 frame | Long tasks |
|---|---|---|---|---|---|---|
| 2026-11-19 | Apple silicon laptop, headless Chromium | 1x | 60.1 | 16.7 ms | 16.7 ms | 0 |
| 2026-11-19 | same, 4x throttle | 4x | 59.9 | 16.7 ms | 16.7 ms | 0 |

`make soak` feeds 100 ticks a second, ten times the live rate. It forces a garbage collection and reads the JS heap every minute. A 3-minute trial on 2026-11-19 went from 6.6 MB to 7.5 MB (+12%). That run is too short for the full check, so run the full hour before release and record it here.

## Server CPU: live path and ingest

Two load scripts measure the backend's own CPU at the production rate. Neither is part of the suite.

- `tests/load/live_cpu.py` runs the real consumer, live model, ticker and hub for wolfbet and stake on uvloop against a throwaway Redis, with a second process publishing 59 bets/s over 4 lanes and 5 bets/s on 1 lane, one state per lane per second, and 3 viewers per service whose frames are deflated per socket. Only the measuring process's CPU counts.
- `tests/load/ingest_cpu.py` runs one tailer per bot file over 2 busy files (59 and 5 bets/s, one commit per bet, WAL) and 4 idle ones, against a stand-in for Timescale that only accepts rows.

```
docker run -d --name cdtest-redis-bench -p 127.0.0.1:6390:6379 redis:7.4.12-alpine
cd backend
uv run python -m tests.load.live_cpu --redis redis://127.0.0.1:6390/0 --seconds 60
uv run python -m tests.load.ingest_cpu --seconds 60
```

Measured 2026-12-07 on the 4-core production host (load average about 16), three 60 s rounds each, `main` (1ee02eb) and the `perf/live-cpu` branch alternating:

| Path | main | perf/live-cpu | Change |
|---|---|---|---|
| live path, % of a core | 6.7, 6.8, 7.3 | 3.1, 2.9, 3.0 | -57% |
| live path, CPU per event | 1008 us | 433 us | |
| XREAD round trips per second | 65 | 16 | |
| ingest tailer, % of a core | 8.1, 8.0, 7.9 | 2.2, 2.4, 2.1 | -72% |
| api healthcheck, CPU per check | 542 ms | 25 ms | every 15 s: 3.6% to 0.2% of a core |

On the live host before the change: api 11.5% of a core plus 3.7% for healthcheck processes, ingest 10.2%.

## Agent subprocesses from the resync loop

Measured 2026-12-07 on the live host: `casino-agent` used about 73% of a core, almost all of it in child processes. The api's resync loop (`backend/app/live/resync.py`) sent it about 60 bot commands a minute, and each command starts a fresh `<bot>.py` that costs about 0.73 s of CPU. The cost split two ways:

- `<svc>.status` per lane, about 39% of a core. The four idle bots had not bet for days, so each of their lanes was stale for good and was checked every 10 s.
- `<svc>.lane_ids`, `<svc>.lane_ids_enabled` and `<svc>.config_show` every 30 s per service, about 34% of a core.

The loop now backs off on what it already knows is down:

| Read | Normal pace | Pace when down |
|---|---|---|
| `status` for one lane | 10 s | 60 s, while the last status found the daemon down and no event has come since |
| registry and config for one service | 30 s | 120 s, while every lane of the service is down that way |

Any event marks the lane running again, which puts it back on the normal pace at once. A stream gap, a Redis reconnect and a running but quiet lane keep the 10 s pace.

`tests/test_resync.py::test_idle_services_cost_far_fewer_agent_calls` counts agent calls with a fake clock and a fake agent. It runs 4 services with 2 down lanes each and 2 services whose 2 lanes bet every second, for 10 simulated minutes. The "before" run sets the back-off paces to the normal ones, which is the old behaviour. Run it with `APP_ENV=testing uv run pytest tests/test_resync.py -s -k idle_services`.

| Run | Agent calls in 10 min | Change |
|---|---|---|
| before | 806 | |
| after | 226 | -72% |

At 0.73 s of CPU per call, the same cut on the live host's load takes `casino-agent` from about 73% to about 20% of a core. Check it on the host after the deploy.

Trade-offs:

- A bot started outside the dashboard (by `wolfctl` or by hand) with events off can read `down` for up to 60 s. With events on, its first bet flips it to running at once.
- On a service whose lanes are all down, a lane added but not started, or a change to `events_enabled`, can take up to 120 s to show. A lane that sends an event shows at once.

The agent itself does not cache. `--config-show` also returns the daemon's live base bet, its run bumps, pending restarts and the rollout state, which live outside the config file, so a cache keyed on that file could answer differently from a fresh read.

## Agent overload, 2026-12-09

At 05:02 CET every bot read the agent ran started to take more than 30 s. The host was already about 70% busy, with the bot reads alone about 16% of its CPU at nice 10, so a short burst was enough. The api then hung up after 5 s and asked again a second later, but the agent kept each abandoned bot process running for its full 30 s. That made about 1,100 timed-out reads and about 4,000 refused connections ("16 connections open") an hour, and pushed the load from 6 to between 30 and 50. It did not recover until the agent was stopped at 12:38 CET. Each hung-up client also logged a full traceback: 199,000 journal lines in 6 hours.

Three guards now stop the loop:

- The api waits 35 s for a read, longer than the agent's own 30 s, so it never abandons one, and idle lanes are read less often (see the section above).
- The agent runs at most `MAX_PARALLEL_READS` (3) bot reads at once across all bots, in `agent/agent/services/common.py`. More requests wait for a slot instead of starting more processes. Start, stop, pause and other control commands never wait for a slot.
- A client that hangs up is logged as one line, not a traceback.

## Bot command start-up

After the changes above, `casino-agent` still used 60% to 96% of a core on the host on 2026-12-09. The agent process itself used about 6%. The rest went to the bot commands it starts, about 20 a minute (`--lane-ids`, `--config-show --json`, `--status`), at about 2.1 s of CPU each:

- 0.6 s to 1.0 s recompiling the bot script. Python never caches bytecode for a file run as a script, and the scripts are 7,700 to 10,600 lines long.
- About 1 s importing requests, urllib3 and rich, which the read-only commands never use.

The agent now starts every bot command as `python -c BOOT <bot.py> <args>`. `BOOT` (in `agent/agent/services/common.py`) runs the file as `__main__` through `runpy.run_module`, so its bytecode is cached in `__pycache__`. The bot sees the same `sys.argv`, `__file__`, `sys.path[0]`, working directory, environment and exit code as `python bot.py` gives it, and `tests/test_bot_boot.py` checks this. If the bot directory is not writable, Python compiles in memory as before.

| Command | Script | BOOT, from the second run |
|---|---|---|
| wolfbet `--lane-ids all`, live host under load (2026-12-09) | 2.14 s CPU | 1.59 s CPU |
| wolfbet `--lane-ids all`, Apple silicon laptop, median of 5 | 0.14 s CPU | 0.09 s CPU |

The first run after a bot update writes the cache and costs the same as before.

Lazy imports in the bot repos would save about 1 s more per command. They are not done yet: the cost is to be measured on the host after this change first.
