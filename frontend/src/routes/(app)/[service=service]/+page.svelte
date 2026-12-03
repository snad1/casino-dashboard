<script lang="ts">
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import BarChart from '#components/BarChart';
	import EpochPicker from '#components/EpochPicker';
	import {
		inputValue,
		PRESETS,
		presetRange,
		type Preset,
		exportUrl,
		filterQuery,
		formatCount,
		formatDuration,
		formatTime,
		hourLabel,
		parseFilter,
		sessionStatRows,
		winRate,
		type AnalyticsOut,
		type Filter
	} from '#lib/analytics';
	import { ApiError, unwrap } from '#lib/api/client';
	import { formatAmount, formatProfit } from '#lib/format';
	import { denialReason, keyScope, laneScope } from '#lib/permissions';
	import { api, session } from '#lib/session.svelte';
	import { lanesOf } from '#lib/accounts';
	import { keyFilter } from '#lib/key-filter.svelte';
	import { laneLabel } from '#lib/lanes';
	import { liveFor } from '#lib/live/index';
	import Button from '#ui/Button';
	import Notice from '#ui/Notice';
	import Skeleton from '#ui/Skeleton';
	import StatCard from '#ui/StatCard';

	const service = $derived(page.params.service ?? '');
	const ownLanes = $derived(laneScope(session.me, 'view', service));
	const ownKeys = $derived(keyScope(session.me, 'view', service));
	/** A lane-only user reads one lane at a time; a key-only user's history is cut by key. */
	const oneLane = $derived(ownKeys === null ? ownLanes : null);
	const live = $derived(liveFor(service));
	const key = $derived.by(() => {
		const picked = keyFilter.get(service);
		return ownKeys && picked && !ownKeys.includes(picked) ? null : picked;
	});
	const asked = $derived(parseFilter(page.url.searchParams));
	const filter = $derived<Filter>(
		oneLane === null || oneLane.includes(asked.lane ?? 0)
			? asked
			: { ...asked, lane: oneLane[0] ?? null }
	);
	const exportReason = $derived(denialReason(session.me, 'export', service));

	let data = $state<AnalyticsOut | null>(null);
	let error = $state<string | null>(null);
	let loading = $state(true);
	let until = $state('');
	let lane = $state('all');
	let epoch = $state<number | null>(null);
	const reportLanes = $derived(
		(data?.report.by_lane ?? [])
			.map((r) => Number(String(r.lane).match(/\d+/)?.[0]))
			.filter((n) => Number.isInteger(n))
	);
	const laneChoices = $derived(
		ownLanes ??
			[
				...new Set([
					...Object.keys(lanesOf(live.lanes, key)).map(Number),
					...reportLanes,
					...(filter.lane ? [filter.lane] : [])
				])
			]
				.filter((n) => Number.isInteger(n))
				.sort((a, b) => a - b)
	);
	let request = 0;

	/** With no window in the URL the api picks today; show the start it used. */
	const shownSince = $derived(
		filter.since ??
			(filter.all || filter.until || filter.epoch !== null
				? null
				: (data?.report.window.since ?? null))
	);

	let since = $derived(inputValue(shownSince, false));

	$effect(() => {
		until = inputValue(filter.until, true);
		lane = filter.lane === null ? 'all' : String(filter.lane);
		epoch = filter.epoch;
		if (service) void load(service, filter, key);
	});

	async function load(name: string, wanted: Filter, account: string | null) {
		const mine = ++request;
		loading = true;
		try {
			const out = await unwrap(
				api.GET('/{service}/analytics', {
					params: {
						path: { service: name },
						query: { ...filterQuery(wanted), ...(account ? { key: account } : {}) }
					}
				})
			);
			if (mine !== request) return;
			data = out;
			error = null;
		} catch (e) {
			if (mine !== request) return;
			data = null;
			error = e instanceof ApiError ? e.detail : String(e);
		} finally {
			if (mine === request) loading = false;
		}
	}

	/** The bot's clock: the window is read in it, whatever this browser's zone is. */
	const zone = $derived(data?.zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone);

	function apply(event: SubmitEvent) {
		event.preventDefault();
		show(since || null, until || null, !since && !until);
	}

	function quick(preset: Preset) {
		const range = presetRange(preset, zone);
		show(range.since, range.until);
	}

	function show(from: string | null, to: string | null, all = false) {
		const query = new URLSearchParams(
			filterQuery({
				since: from,
				until: to,
				lane: lane === 'all' ? null : Number(lane),
				epoch,
				all
			})
		).toString();
		const suffix = query ? `?${query}` : '';
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- this page plus its own filter query
		void goto(resolve('/(app)/[service=service]', { service }) + suffix);
	}

	const amount = (value: number | null | undefined) => formatAmount(value ?? 0);
	const signed = (value: number | null | undefined) => formatProfit(value ?? 0);
	const tone = (value: number | null | undefined) =>
		(value ?? 0) < 0 ? 'text-loss' : 'text-profit';

	const report = $derived(data?.report ?? null);
	const life = $derived(report?.lifetime ?? null);
	const stats = $derived(data?.sessions ?? null);
	const groups = $derived(
		report
			? ([
					...(report.by_lane.length > 1
						? [
								{
									title: 'By lane',
									key: 'Lane',
									rows: report.by_lane.map((r) => ({
										...r,
										name: laneName(r.lane)
									}))
								}
							]
						: []),
					{
						title: 'By game',
						key: 'Game',
						rows: report.by_game.map((r) => ({ ...r, name: r.game }))
					},
					{
						title: 'By strategy',
						key: 'Strategy',
						rows: report.by_strategy.map((r) => ({ ...r, name: r.strategy }))
					}
				] as const)
			: []
	);
	const tops = $derived(
		report
			? [
					{ title: 'Top 5 best sessions', rows: report.top_best },
					{ title: 'Top 5 worst sessions', rows: report.top_worst }
				]
			: []
	);
	const charts = $derived(data?.charts ?? null);

	function bin(lo: number, hi: number, show: (v: number) => string) {
		return `${show(lo)} to ${show(hi)}`;
	}

	/** The bot names a lane `Lane 3`; show the lane's own name when it has one. */
	function laneName(value: string | number): string {
		const n = Number(String(value).match(/\d+/)?.[0]);
		return Number.isInteger(n) ? laneLabel(n, live.lanes) : String(value);
	}

	/** The quick range the URL shows, so its button reads as pressed. */
	const activePreset = $derived.by(() => {
		if (filter.all) return 'all';
		if (filter.epoch !== null) return null;
		if (!filter.since && !filter.until) return 'today';
		return (
			PRESETS.find((p) => {
				const range = presetRange(p.id, zone);
				return range.since === filter.since && range.until === filter.until;
			})?.id ?? null
		);
	});

	const cell = 'p-2 text-right font-mono tabular-nums';
	const input = 'min-h-11 rounded-md border border-line-strong bg-surface px-3';
	const segment =
		'min-h-9 rounded-md border border-line-strong px-3 text-sm transition-colors hover:border-ink focus-visible:outline-2 focus-visible:outline-focus aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-on-accent';
</script>

<svelte:head><title>Overview · Casino dashboard</title></svelte:head>

<div class="mx-auto flex max-w-7xl flex-col gap-4">
	<div class="flex flex-wrap items-end justify-between gap-2">
		<div>
			<h1 class="font-display text-xl font-bold">Overview</h1>
			<p class="text-sm text-muted">What the bot did in the picked window, on its own clock.</p>
		</div>
		{#if loading && data}
			<span class="text-xs text-muted" aria-live="polite">Updating...</span>
		{/if}
	</div>

	<form
		onsubmit={apply}
		class="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-surface p-4 shadow-soft"
	>
		<label class="flex flex-col gap-1 text-sm font-medium">
			From
			<input
				type="datetime-local"
				step="1"
				class={input}
				aria-describedby="analytics-zone"
				bind:value={since}
				max={until || undefined}
			/>
		</label>
		<label class="flex flex-col gap-1 text-sm font-medium">
			To
			<input
				type="datetime-local"
				step="1"
				class={input}
				aria-describedby="analytics-zone"
				bind:value={until}
				min={since || undefined}
			/>
		</label>
		<label class="flex flex-col gap-1 text-sm font-medium">
			Lane
			<select class={input} bind:value={lane}>
				{#if oneLane === null}<option value="all">All</option>{/if}
				{#each laneChoices as n (n)}
					<option value={String(n)}>{laneLabel(n, live.lanes)}</option>
				{/each}
			</select>
		</label>
		<EpochPicker {service} value={epoch} onchange={(next) => (epoch = next)} />
		<Button type="submit" variant="primary" busy={loading}>Apply</Button>
		<div class="flex w-full flex-wrap items-center gap-2" role="group" aria-label="Quick ranges">
			{#each PRESETS as preset (preset.id)}
				<button
					type="button"
					aria-pressed={activePreset === preset.id}
					class={segment}
					onclick={() => quick(preset.id)}>{preset.label}</button
				>
			{/each}
			<button
				type="button"
				aria-pressed={activePreset === 'all'}
				class={segment}
				onclick={() => show(null, null, true)}>All time</button
			>
			<span id="analytics-zone" class="text-xs text-muted"
				>Times in {zone} (bot time). Opens on today; pick a range or All time for more.</span
			>
		</div>
	</form>

	{#if error}
		<Notice tone="error">{error}</Notice>
	{:else if loading && !data}
		<Skeleton label="Loading the numbers..." cards={8} />
	{/if}

	{#if data?.source === 'bot'}
		<Notice>History is catching up: these figures come from the bot.</Notice>
	{/if}

	{#if report && life}
		<section
			class="rounded-lg border border-line bg-surface p-4 shadow-soft transition-opacity {loading
				? 'opacity-70'
				: ''}"
			aria-labelledby="overall-title"
			aria-busy={loading}
		>
			<h2 id="overall-title" class="text-base font-semibold text-ink">Overall</h2>
			<p class="mt-1 text-xs text-muted">
				Counts only bets placed between From and To; a session that crosses either edge counts its
				part inside.
			</p>
			{#if life.sessions_total === 0}
				<p class="mt-2 text-sm text-muted">No sessions in this range.</p>
			{:else}
				{@const pl = life.profit_total ?? 0}
				<div class="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
					<StatCard
						label="Total P/L"
						value={signed(life.profit_total)}
						tone={pl < 0 ? 'loss' : pl > 0 ? 'profit' : 'plain'}
					/>
					<StatCard label="Win rate" value="{(life.win_rate_pct ?? 0).toFixed(1)}%" />
					<StatCard
						label="Total bets"
						value={formatCount(life.bets_total)}
						hint="W: {formatCount(life.wins_total)} L: {formatCount(life.losses_total)}"
					/>
					<StatCard label="Total wagered" value={amount(life.wagered_total)} />
					<StatCard
						label="Sessions"
						value={formatCount(life.sessions_total)}
						hint="{formatCount(life.sessions_in_profit)} in profit, {formatCount(
							life.sessions_in_loss
						)} in loss"
					/>
					{#if stats}
						<StatCard
							label="Longest losing streak"
							value={formatCount(stats.best_loss_streak)}
							hint="The deepest martingale run"
						/>
						<StatCard label="Longest win streak" value={formatCount(stats.best_win_streak)} />
						<StatCard
							label="Peak speed"
							value="{Math.round(stats.peak_bps)}/s"
							hint="Average {stats.avg_bps.toFixed(1)}/s"
						/>
						<StatCard
							label="Bets per session"
							value={Math.round(stats.avg_bets).toString()}
							hint="Most {formatCount(stats.max_bets)}"
						/>
					{/if}
					<StatCard
						label="Best session"
						value={signed(life.best_profit)}
						tone={(life.best_profit ?? 0) < 0 ? 'loss' : 'profit'}
						hint="Worst {signed(life.worst_profit)}"
					/>
				</div>
				<dl class="mt-4 grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1 text-sm">
					{#if report.span.first}
						<dt class="text-muted">Time range</dt>
						<dd class="font-mono">
							{formatTime(report.span.first)} to {formatTime(report.span.last)}
						</dd>
					{/if}
					<dt class="text-muted">Time span</dt>
					<dd class="font-mono">{formatDuration(report.span.span_sec)}</dd>
					<dt class="text-muted">Bet time, summed over lanes</dt>
					<dd class="font-mono">
						{formatDuration(report.span.bet_sec)}
						<span class="text-muted"
							>({formatCount(life.sessions_total)} sessions added together)</span
						>
					</dd>
					<dt class="text-muted">Total sessions</dt>
					<dd class="font-mono tabular-nums">{formatCount(life.sessions_total)}</dd>
					<dt class="text-muted">Sessions in profit</dt>
					<dd class="font-mono tabular-nums">{formatCount(life.sessions_in_profit)}</dd>
					<dt class="text-muted">Sessions in loss</dt>
					<dd class="font-mono tabular-nums">{formatCount(life.sessions_in_loss)}</dd>
					{#if stats}
						{#each sessionStatRows(stats) as [label, value] (label)}
							<dt class="text-muted">{label}</dt>
							<dd class="font-mono tabular-nums">{value}</dd>
						{/each}
					{/if}
				</dl>
			{/if}
		</section>

		{#each groups as group (group.title)}
			{#if group.rows.length}
				<!-- A table that scrolls sideways must take focus so a keyboard can scroll it. -->
				<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
				<section
					class="overflow-x-auto rounded-lg border border-line bg-surface p-4 shadow-soft"
					aria-label={group.title}
					tabindex="0"
				>
					<table class="w-full text-left text-sm">
						<caption class="mb-2 text-left font-semibold">{group.title}</caption>
						<thead class="text-muted">
							<tr>
								<th scope="col" class="p-2">{group.key}</th>
								<th scope="col" class="p-2 text-right">Sessions</th>
								<th scope="col" class="p-2 text-right">Bets</th>
								<th scope="col" class="p-2 text-right">Win rate</th>
								<th scope="col" class="p-2 text-right">P/L</th>
								<th scope="col" class="p-2 text-right">Wagered</th>
							</tr>
						</thead>
						<tbody>
							{#each group.rows as row (row.name)}
								<tr class="border-t border-line">
									<th scope="row" class="p-2 font-medium">{row.name}</th>
									<td class={cell}>{formatCount(row.sessions)}</td>
									<td class={cell}>{formatCount(row.bets)}</td>
									<td class={cell}>{winRate(row.wins, row.bets)}</td>
									<td class="{cell} {tone(row.profit)}">{signed(row.profit)}</td>
									<td class={cell}>{amount(row.wagered)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</section>
			{/if}
		{/each}

		{#each tops as top (top.title)}
			{#if top.rows.length}
				<!-- A table that scrolls sideways must take focus so a keyboard can scroll it. -->
				<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
				<section
					class="overflow-x-auto rounded-lg border border-line bg-surface p-4 shadow-soft"
					aria-label={top.title}
					tabindex="0"
				>
					<table class="w-full text-left text-sm">
						<caption class="mb-2 text-left font-semibold">{top.title}</caption>
						<thead class="text-muted">
							<tr>
								<th scope="col" class="p-2 text-right">ID</th>
								<th scope="col" class="p-2">Game</th>
								<th scope="col" class="p-2">Strategy</th>
								<th scope="col" class="p-2 text-right">Bets</th>
								<th scope="col" class="p-2 text-right">Win rate</th>
								<th scope="col" class="p-2 text-right">P/L</th>
								<th scope="col" class="p-2 text-right">Wagered</th>
								<th scope="col" class="p-2">Started</th>
							</tr>
						</thead>
						<tbody>
							{#each top.rows as row (row.id)}
								<tr class="border-t border-line">
									<td class={cell}>{row.id}</td>
									<td class="p-2">{row.game}</td>
									<td class="p-2">{row.strategy}</td>
									<td class={cell}>{formatCount(row.bets)}</td>
									<td class={cell}>{winRate(row.wins, row.bets)}</td>
									<td class="{cell} {tone(row.profit)}">{signed(row.profit)}</td>
									<td class={cell}>{amount(row.wagered)}</td>
									<td class="p-2 font-mono text-muted">{formatTime(row.started_at)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</section>
			{/if}
		{/each}
	{/if}

	{#if charts && report}
		<div class="grid gap-4 lg:grid-cols-2">
			<BarChart
				title="Profit by hour of day"
				valueLabel="P/L"
				signed
				bars={charts.by_hour.map((r) => ({
					label: hourLabel(r.hour),
					value: r.profit,
					text: signed(r.profit)
				}))}
			/>
			<BarChart
				title="Profit by day"
				valueLabel="P/L"
				signed
				bars={charts.by_day.map((r) => ({ label: r.day, value: r.profit, text: signed(r.profit) }))}
			/>
			<BarChart
				title="Profit per session"
				valueLabel="Sessions"
				bars={charts.profit_bins.map((r) => ({
					label: bin(r.lo, r.hi, signed),
					value: r.sessions,
					text: formatCount(r.sessions)
				}))}
			/>
			<BarChart
				title="Session length"
				valueLabel="Sessions"
				bars={charts.duration_bins.map((r) => ({
					label: bin(r.lo_sec, r.hi_sec, formatDuration),
					value: r.sessions,
					text: formatCount(r.sessions)
				}))}
			/>
			<BarChart
				title="Profit by lane"
				valueLabel="P/L"
				signed
				bars={report.by_lane.map((r) => ({
					label: laneName(r.lane),
					value: r.profit,
					text: signed(r.profit)
				}))}
			/>
		</div>
	{/if}

	<section
		class="rounded-lg border border-line bg-surface p-4 shadow-soft"
		aria-labelledby="export-title"
	>
		<h2 id="export-title" class="text-base font-semibold text-ink">Export this range</h2>
		<p class="mt-1 text-sm text-muted">
			The sessions in this range from the dashboard's history copy. For the bot's own export format,
			use
			<a
				class="text-accent underline"
				href={resolve('/(app)/[service=service]/tools/export', { service })}>Tools &gt; Export</a
			>.
		</p>
		<div class="mt-3 flex flex-wrap items-center gap-3">
			{#each ['csv', 'json'] as const as format (format)}
				{#if exportReason === null}
					<!-- eslint-disable svelte/no-navigation-without-resolve -- an api download, not an app route -->
					<a
						class="inline-flex min-h-11 items-center rounded-md bg-accent px-4 text-sm font-medium text-on-accent"
						href={exportUrl(service, filter, format)}
						download>Download {format.toUpperCase()}</a
					>
					<!-- eslint-enable svelte/no-navigation-without-resolve -->
				{:else}
					<button
						type="button"
						disabled
						class="min-h-11 rounded-md border border-line-strong px-4 text-sm text-muted"
						>Download {format.toUpperCase()}</button
					>
				{/if}
			{/each}
			{#if exportReason}
				<p class="text-sm text-muted">{exportReason}</p>
			{/if}
		</div>
	</section>
</div>
