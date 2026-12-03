<script lang="ts">
	import { laneLabel } from '#lib/lanes';
	import { onMount, untrack } from 'svelte';
	import type {
		IChartApi,
		ISeriesApi,
		ISeriesMarkersPluginApi,
		LogicalRange,
		SeriesMarker,
		Time,
		UTCTimestamp
	} from 'lightweight-charts';
	import { accountOf, MAIN_KEY } from '#lib/accounts';
	import { formatAmount, formatProfit } from '#lib/format';
	import { serviceSource, type HistorySource } from '#lib/history-source';
	import { keyFilter } from '#lib/key-filter.svelte';
	import { laneFilter, laneShown } from '#lib/lane-filter.svelte';
	import type { Candle } from '#lib/live/protocol';
	import type { LiveStore } from '#lib/live/store.svelte';
	import {
		BalanceFolder,
		PRESETS,
		ProfitFolder,
		RES_SECONDS,
		TOTAL,
		keyBalanceLines,
		keyLine,
		laneBalanceLines,
		needsReload,
		profitLines,
		pushPoint,
		rangeFor,
		slotOf,
		zoomedRange,
		type LineId,
		type Lines,
		type Metric,
		type Point,
		type Preset,
		type Range,
		type Resolution
	} from '#lib/series';
	import ChartLegend, { type LegendEntry } from './ChartLegend.svelte';

	type Props = {
		live: LiveStore;
		service: string;
		source?: HistorySource;
		notes?: Array<{ at: string | null }>;
		onrange?: (range: { from: string; to: string }) => void;
		onpick?: (at: string) => void;
	};

	let {
		live,
		service,
		source = serviceSource(service),
		notes = [],
		onrange,
		onpick
	}: Props = $props();

	const LOAD_FAILED = "Couldn't load the chart history. Retrying when you change the range.";
	const UPDATES = [
		{ value: 0, label: 'Live' },
		{ value: 1, label: '1s' },
		{ value: 2, label: '2s' },
		{ value: 5, label: '5s' }
	];
	const UPDATE_STORE = 'casino.chart.update';
	const RELOAD_DEBOUNCE_MS = 400;
	const IGNORE_RANGE_MS = 600;
	const SESSION_MARKS_MAX = 20;

	let metric = $state<Metric>('profit');
	let preset = $state<Preset>('1h');
	let every = $state(readEvery());
	let res = $state<Resolution | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let container: HTMLDivElement | undefined = $state();
	let order: LineId[] = $state([]);
	let values: Record<LineId, number> = $state({});
	let hidden: Record<LineId, boolean> = $state({});

	const knownLanes = $derived(
		Object.keys(live.lanes)
			.map(Number)
			.filter((n) => n >= 1)
			.sort((a, b) => a - b)
	);
	const hiddenLanes = $derived(laneFilter.hidden(service));
	const shownLanes = $derived(knownLanes.filter((n) => laneShown(hiddenLanes, knownLanes, n)));
	const byKey = $derived(metric === 'balance' && source.keySeries !== undefined);
	const legend: LegendEntry[] = $derived(order.map(entryOf));
	const summary = $derived(
		`${metric === 'profit' ? 'Profit' : 'Balance'} per ${byKey ? 'account' : 'lane'}, last ${preset}` +
			(values[TOTAL] === undefined ? '' : `, total ${formatProfit(values[TOTAL])}`)
	);

	let lib: typeof import('lightweight-charts') | null = null;
	let chart: IChartApi | null = null;
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- chart handles, never rendered
	const handles = new Map<LineId, ISeriesApi<'Line'>>();
	let markers: ISeriesMarkersPluginApi<Time> | null = null;
	let markedLine: LineId | null = null;
	// eslint-disable-next-line svelte/prefer-svelte-reactivity -- up to 10k points a line, kept out of reactivity on purpose
	let lines: Lines = new Map();
	let keyIds: LineId[] = [];
	let loaded: Range | null = null;
	let profitFolder: ProfitFolder | null = null;
	let balanceFolder: BalanceFolder | null = null;
	let pending: Array<[LineId, Point]> = [];
	let flushTimer: ReturnType<typeof setInterval> | undefined;
	let request = 0;
	let ignoreRangeUntil = 0;
	let debounce: ReturnType<typeof setTimeout> | undefined;
	let shownSessions: Session[] = [];
	let step = 1;

	type Session = { lane: number; started_at: string | null; ended_at: string | null };

	const nowSeconds = () => Math.floor(Date.now() / 1000);
	const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
	const token = (name: string) =>
		getComputedStyle(document.documentElement).getPropertyValue(name).trim();
	const toChart = (p: Point) => ({ time: p.time as UTCTimestamp, value: p.value });
	const shown = (lane: number) => laneShown(hiddenLanes, knownLanes, lane);

	function readEvery(): number {
		if (typeof localStorage === 'undefined') return 0;
		const value = Number(localStorage.getItem(UPDATE_STORE));
		return UPDATES.some((u) => u.value === value) ? value : 0;
	}

	function laneOf(id: LineId): number | null {
		return id.startsWith('lane:') ? Number(id.slice(5)) : null;
	}

	/** The line's colour token and dash: lanes by their id, accounts by first sight, so a
	 * line keeps its colour when others come or go. */
	function style(id: LineId): { color: string; dashed: boolean; bold: boolean } {
		if (id === TOTAL) return { color: '--color-ink', dashed: false, bold: true };
		const lane = laneOf(id);
		const { slot, dashed } = slotOf(lane ?? keyIds.indexOf(id) + 1);
		return { color: `--color-series-${slot}`, dashed, bold: false };
	}

	function labelOf(id: LineId): string {
		if (id === TOTAL) return shownLanes.length === knownLanes.length ? 'All lanes' : 'Shown lanes';
		const lane = laneOf(id);
		if (lane !== null) return laneLabel(lane, live.lanes);
		const [key = MAIN_KEY, currency = ''] = id.slice(4).split('|');
		const name = keyFilter.label(service, key);
		return currency ? `${name} ${currency.toUpperCase()}` : name;
	}

	function entryOf(id: LineId): LegendEntry {
		const { color, dashed, bold } = style(id);
		const value = values[id];
		const money = metric === 'profit' ? formatProfit : formatAmount;
		return {
			id,
			label: labelOf(id),
			color: `var(${color})`,
			dashed,
			bold,
			value: value === undefined ? null : money(value),
			tone: metric === 'profit' && value !== undefined ? (value < 0 ? 'loss' : 'profit') : 'plain',
			shown: !hidden[id]
		};
	}

	function seriesOptions(id: LineId) {
		const { color, dashed, bold } = style(id);
		return {
			color: token(color),
			lineWidth: (bold ? 3 : 2) as 2 | 3,
			lineStyle: dashed ? 2 : 0,
			priceLineVisible: bold,
			lastValueVisible: bold || id.startsWith('key:'),
			visible: !hidden[id],
			priceFormat: { type: 'price' as const, precision: 8, minMove: 0.00000001 }
		};
	}

	function ensureSeries(id: LineId): ISeriesApi<'Line'> | null {
		if (!lib || !chart) return null;
		let handle = handles.get(id);
		if (handle) return handle;
		if (id.startsWith('key:') && !keyIds.includes(id)) keyIds.push(id);
		handle = chart.addSeries(lib.LineSeries, seriesOptions(id));
		handles.set(id, handle);
		const rest = [...order, id].filter((o) => o !== TOTAL);
		order = handles.has(TOTAL) ? [...rest, TOTAL] : rest;
		return handle;
	}

	function clearSeries() {
		for (const handle of handles.values()) chart?.removeSeries(handle);
		handles.clear();
		markers = null;
		markedLine = null;
		order = [];
		values = {};
	}

	function draw(fit: boolean) {
		if (!chart) return;
		ignoreRangeUntil = performance.now() + IGNORE_RANGE_MS;
		const ids = [...lines.keys()].sort((a, b) => {
			if (a === TOTAL || b === TOTAL) return a === TOTAL ? 1 : -1;
			return (laneOf(a) ?? 0) - (laneOf(b) ?? 0) || a.localeCompare(b);
		});
		keyIds = ids.filter((id) => id.startsWith('key:'));
		for (const id of ids) {
			const points = lines.get(id) ?? [];
			ensureSeries(id)?.setData(points.map(toChart));
			const last = points.at(-1);
			if (last) values[id] = last.value;
		}
		if (fit) chart.timeScale().fitContent();
		placeMarkers();
	}

	/** The line notes and session marks sit on: the one lane shown, else the total, else the first. */
	function markerLine(): LineId | null {
		const lanes = [...lines.keys()].filter((id) => laneOf(id) !== null);
		if (lanes.length === 1) return lanes[0] ?? null;
		if (lines.has(TOTAL)) return TOTAL;
		return lines.keys().next().value ?? null;
	}

	function placeMarkers() {
		if (!lib) return;
		const target = markerLine();
		const handle = target ? handles.get(target) : undefined;
		if (!handle) return;
		if (markedLine !== target || !markers) {
			markers?.setMarkers([]);
			markers = lib.createSeriesMarkers(handle, []);
			markedLine = target;
		}
		const color = token('--color-info');
		const snap = (at: string) => (Math.floor(Date.parse(at) / 1000 / step) * step) as UTCTimestamp;
		const list: SeriesMarker<Time>[] = [];
		for (const note of notes) {
			if (note.at)
				list.push({
					time: snap(note.at),
					position: 'aboveBar',
					shape: 'square',
					color: token('--color-warn'),
					text: 'Note'
				});
		}
		// Sessions last seconds, so over many lanes their marks bury the lines: show them for
		// one lane, and only while few enough to read.
		const oneLane = target !== null && laneOf(target) !== null;
		const sessionMarks = oneLane && shownSessions.length <= SESSION_MARKS_MAX ? shownSessions : [];
		for (const s of sessionMarks) {
			if (s.started_at)
				list.push({
					time: snap(s.started_at),
					position: 'belowBar',
					shape: 'arrowUp',
					color,
					text: `${laneLabel(s.lane, live.lanes)} start`
				});
			if (s.ended_at)
				list.push({
					time: snap(s.ended_at),
					position: 'aboveBar',
					shape: 'arrowDown',
					color,
					text: `${laneLabel(s.lane, live.lanes)} stop`
				});
		}
		markers?.setMarkers(list.sort((a, b) => Number(a.time) - Number(b.time)));
	}

	async function history(range: Range): Promise<{ res: Resolution; lines: Lines }> {
		const window = { from: iso(range.from), to: iso(range.to) };
		if (byKey && source.keySeries) {
			const data = await source.keySeries(window);
			return { res: data.res, lines: keyBalanceLines(data.series) };
		}
		const data = await source.series({ metric, ...window });
		return {
			res: data.res,
			lines:
				metric === 'profit' ? profitLines(data.series, shown) : laneBalanceLines(data.series, shown)
		};
	}

	function lineOfLane(lane: number): LineId | null {
		if (!byKey) return shown(lane) ? `lane:${lane}` : null;
		const info = live.lanes[lane];
		if (!info) return null;
		return keyLine(accountOf(info), (info.currency ?? '').toLowerCase());
	}

	async function load(range: Range, fit: boolean) {
		const id = ++request;
		loading = true;
		error = null;
		const one = shownLanes.length === 1 && !byKey ? shownLanes[0] : undefined;
		try {
			const [data, sessions] = await Promise.all([
				history(range),
				one === undefined
					? Promise.resolve(null)
					: source.sessions({ since: iso(range.from), limit: 100, lane: one }).catch(() => null)
			]);
			if (id !== request) return;
			res = data.res;
			step = RES_SECONDS[data.res];
			lines = data.lines;
			loaded = range;
			startFolding(data.res);
			shownSessions = sessions?.items ?? [];
			clearSeries();
			draw(fit);
			onrange?.({ from: iso(range.from), to: iso(range.to) });
		} catch {
			if (id !== request) return;
			error = LOAD_FAILED;
			if (!profitFolder && !balanceFolder) startFolding(res ?? '1s');
		} finally {
			if (id === request) loading = false;
		}
	}

	function startFolding(at: Resolution) {
		profitFolder = metric === 'profit' ? new ProfitFolder(at, lines, shown) : null;
		balanceFolder = metric === 'balance' ? new BalanceFolder(at, lines, lineOfLane) : null;
	}

	function apply(id: LineId, point: Point) {
		const handle = ensureSeries(id);
		if (!handle) return;
		const points = lines.get(id) ?? [];
		lines.set(id, points);
		if (!pushPoint(points, point)) return;
		handle.update(toChart(point));
		values[id] = point.value;
	}

	function flush() {
		const batch = pending;
		pending = [];
		for (const [id, point] of batch) apply(id, point);
	}

	function onCandles(candles: Candle[]) {
		if (!source.live) return;
		for (const candle of candles) {
			const updates = profitFolder
				? profitFolder.add(candle, live.lanes[candle.lane]?.session_id ?? null)
				: (balanceFolder?.add(candle) ?? []);
			if (every === 0) for (const [id, point] of updates) apply(id, point);
			else pending.push(...updates);
		}
	}

	function scheduleFlush() {
		clearInterval(flushTimer);
		pending = [];
		if (every > 0) flushTimer = setInterval(flush, every * 1000);
	}

	function reload() {
		pending = [];
		profitFolder = null;
		balanceFolder = null;
		void load(rangeFor(preset, nowSeconds()), true);
	}

	function onVisibleRange(range: LogicalRange | null) {
		if (!range || !chart || performance.now() < ignoreRangeUntil) return;
		clearTimeout(debounce);
		debounce = setTimeout(() => {
			const visible = chart?.timeScale().getVisibleRange();
			const logical = chart?.timeScale().getVisibleLogicalRange();
			if (!visible || !logical) return;
			const firsts = [...lines.values()].map((p) => p[0]?.time).filter((t) => t !== undefined);
			const view = zoomedRange(
				logical.from,
				firsts.length ? Math.min(...firsts) : null,
				step,
				{ from: Number(visible.from), to: Number(visible.to) },
				nowSeconds()
			);
			if (needsReload(loaded, view)) void load(view, false);
		}, RELOAD_DEBOUNCE_MS);
	}

	function choose(update: () => void) {
		update();
		reload();
	}

	function toggle(id: LineId) {
		const lane = laneOf(id);
		if (lane !== null && metric === 'profit') {
			laneFilter.toggle(service, lane, knownLanes);
			return;
		}
		hidden[id] = !hidden[id];
		handles.get(id)?.applyOptions({ visible: !hidden[id] });
	}

	function only(lane: number | null) {
		laneFilter.show(service, lane === null ? null : [lane], knownLanes);
	}

	function setEvery(value: number) {
		every = value;
		if (typeof localStorage !== 'undefined') localStorage.setItem(UPDATE_STORE, String(value));
		scheduleFlush();
	}

	function applyTheme() {
		if (!chart) return;
		chart.applyOptions({
			layout: {
				background: { color: token('--color-surface') },
				textColor: token('--color-muted'),
				fontFamily: token('--font-sans')
			},
			grid: {
				vertLines: { color: token('--color-line') },
				horzLines: { color: token('--color-line') }
			},
			rightPriceScale: { borderColor: token('--color-line') },
			timeScale: { borderColor: token('--color-line') }
		});
		for (const [id, handle] of handles) handle.applyOptions(seriesOptions(id));
	}

	$effect(() => {
		void notes;
		untrack(placeMarkers);
	});

	$effect(() => {
		void hiddenLanes;
		untrack(() => {
			if (chart) reload();
		});
	});

	onMount(() => {
		let stopCandles = () => {};
		let disposed = false;
		const scheme = matchMedia('(prefers-color-scheme: light)');
		const themed = () => requestAnimationFrame(applyTheme);
		scheme.addEventListener('change', themed);
		void (async () => {
			lib = await import('lightweight-charts');
			if (disposed || !container) return;
			chart = lib.createChart(container, {
				autoSize: true,
				timeScale: { timeVisible: true, secondsVisible: true },
				crosshair: { mode: lib.CrosshairMode.Normal },
				localization: { priceFormatter: formatAmount }
			});
			applyTheme();
			chart.timeScale().subscribeVisibleLogicalRangeChange(onVisibleRange);
			chart.subscribeClick((param) => {
				if (param.time !== undefined) onpick?.(iso(Number(param.time)));
			});
			stopCandles = live.onCandles(onCandles);
			scheduleFlush();
			reload();
		})();
		return () => {
			disposed = true;
			stopCandles();
			scheme.removeEventListener('change', themed);
			clearTimeout(debounce);
			clearInterval(flushTimer);
			chart?.remove();
			chart = null;
		};
	});

	const segment =
		'min-h-9 px-3 text-muted transition-colors hover:text-ink aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-on-accent';
</script>

<div class="flex h-full min-h-72 flex-1 flex-col gap-3">
	<div class="flex flex-wrap items-center gap-2 text-sm">
		<div
			class="flex overflow-hidden rounded-md border border-line"
			role="group"
			aria-label="Metric"
		>
			{#each ['profit', 'balance'] as const as m (m)}
				<button
					type="button"
					aria-pressed={metric === m}
					onclick={() => choose(() => (metric = m))}
					class="{segment} capitalize">{m}</button
				>
			{/each}
		</div>
		<div class="flex overflow-hidden rounded-md border border-line" role="group" aria-label="Range">
			{#each PRESETS as p (p)}
				<button
					type="button"
					aria-pressed={preset === p}
					onclick={() => choose(() => (preset = p))}
					class={segment}>{p}</button
				>
			{/each}
		</div>
		{#if knownLanes.length > 1 && !byKey}
			<details class="relative">
				<summary
					class="flex min-h-9 cursor-pointer list-none items-center gap-1 rounded-md border border-line px-3 text-muted hover:text-ink"
				>
					Lanes
					<span class="text-ink"
						>{shownLanes.length === knownLanes.length
							? 'all'
							: `${shownLanes.length} of ${knownLanes.length}`}</span
					>
				</summary>
				<div
					class="absolute left-0 z-20 mt-1 flex w-56 flex-col gap-1 rounded-md border border-line bg-raised p-2 shadow-soft"
				>
					<button
						type="button"
						onclick={() => only(null)}
						class="min-h-9 rounded-sm px-2 text-left text-sm text-ink hover:bg-surface"
						>All lanes</button
					>
					{#each knownLanes as n (n)}
						<div class="flex items-center justify-between gap-2">
							<label class="flex min-h-9 flex-1 items-center gap-2 px-2 text-sm text-ink">
								<input
									type="checkbox"
									checked={shownLanes.includes(n)}
									onchange={() => laneFilter.toggle(service, n, knownLanes)}
									class="accent-accent"
								/>
								<span
									aria-hidden="true"
									class="inline-block h-0.5 w-3 rounded-full"
									style="background: var(--color-series-{slotOf(n).slot})"
								></span>
								{laneLabel(n, live.lanes)}
							</label>
							<button
								type="button"
								onclick={() => only(n)}
								class="min-h-9 rounded-sm px-2 text-xs text-muted hover:text-ink"
								aria-label="Only {laneLabel(n, live.lanes)}">Only</button
							>
						</div>
					{/each}
				</div>
			</details>
		{/if}
		<label class="flex items-center gap-2 text-muted">
			Update
			<select
				value={String(every)}
				onchange={(e) => setEvery(Number(e.currentTarget.value))}
				class="min-h-9 rounded-md border border-line-strong bg-surface px-2 text-ink"
			>
				{#each UPDATES as u (u.value)}<option value={String(u.value)}>{u.label}</option>{/each}
			</select>
		</label>
		<button
			type="button"
			onclick={() => chart?.timeScale().scrollToRealTime()}
			class="min-h-9 rounded-md border border-line px-3 text-muted hover:border-accent hover:text-ink"
			>Go live</button
		>
		{#if res}<span class="ml-auto font-mono text-xs text-muted" title="Resolution">{res}</span>{/if}
	</div>
	<ChartLegend entries={legend} ontoggle={toggle} />
	<div class="relative min-h-60 flex-1">
		<div bind:this={container} class="absolute inset-0" role="figure" aria-label={summary}></div>
		{#if loading && !error}
			<p class="pointer-events-none absolute inset-x-0 top-2 text-center text-sm text-muted">
				Loading chart history
			</p>
		{/if}
		{#if error}
			<p role="alert" class="absolute inset-x-0 top-2 text-center text-sm text-warn">{error}</p>
		{/if}
	</div>
</div>
