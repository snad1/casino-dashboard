<script lang="ts">
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import BetTape from '#components/BetTape';
	import Chart from '#components/Chart';
	import Comments from '#components/Comments';
	import DailyCards from '#components/DailyCards';
	import EpochPicker from '#components/EpochPicker';
	import KillSwitch from '#components/KillSwitch';
	import LaneCard from '#components/LaneCard';
	import SessionsList from '#components/SessionsList';
	import Streaks from '#components/Streaks';
	import SystemPanel from '#components/SystemPanel';
	import type { CommentOut } from '#lib/comments';
	import { parseEpoch } from '#lib/epochs';
	import { serviceSource } from '#lib/history-source';
	import { lanesOf } from '#lib/accounts';
	import { keyFilter } from '#lib/key-filter.svelte';
	import { laneFilter, laneShown, visibleLanes } from '#lib/lane-filter.svelte';
	import { liveFor } from '#lib/live/index';
	import { laneScope } from '#lib/permissions';
	import { session } from '#lib/session.svelte';

	// The chart leads on every width; on narrower screens Sessions and the tape share the row
	// under it, as three side-by-side columns were too narrow to read. Page order is screen
	// order, so the keyboard follows what is seen.
	const allPanels = [
		{ id: 'chart', title: 'Chart', area: 'md:col-span-2 2xl:col-span-6' },
		{ id: 'sessions', title: 'Sessions', area: '2xl:col-span-3 2xl:row-span-3' },
		{ id: 'tape', title: 'Bet tape', area: '2xl:col-span-3 2xl:row-span-3' },
		{ id: 'lanes', title: 'Lanes', area: 'md:col-span-2 2xl:col-span-6' },
		{ id: 'streaks', title: 'Streaks', area: 'md:col-span-2 2xl:col-span-6' },
		{ id: 'system', title: 'System', area: 'md:col-span-2 2xl:col-span-12' }
	];

	const laneOnly = $derived(laneScope(session.me, 'view', page.params.service ?? '') !== null);
	const panels = $derived(allPanels.filter((p) => !laneOnly || p.id !== 'system'));

	let chartRange = $state<{ from: string; to: string } | null>(null);
	let noteAt = $state<string | null>(null);
	let notes: CommentOut[] = $state.raw([]);

	const epoch = $derived(parseEpoch(page.url.searchParams));
	const source = $derived(serviceSource(page.params.service ?? '', epoch));

	function pick(next: number | null) {
		const service = page.params.service ?? '';
		const suffix = next === null ? '' : `?epoch=${next}`;
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- this page plus its own epoch query
		void goto(resolve('/(app)/[service=service]/live', { service }) + suffix);
	}
</script>

<svelte:head><title>{page.params.service} · Casino dashboard</title></svelte:head>

<h1 class="sr-only">{page.params.service} live dashboard</h1>
{#if page.params.service}
	<div class="mb-4 flex flex-wrap items-end gap-4">
		<EpochPicker service={page.params.service} value={epoch} onchange={pick} />
		{#if epoch !== null}
			<p class="text-sm text-muted">
				Sessions and chart show a previous reset. Live data is not added to them.
			</p>
		{/if}
	</div>
{/if}
{#if page.params.service && epoch === null}
	<div class="mb-4"><DailyCards service={page.params.service} /></div>
{/if}
<div class="grid grid-cols-1 gap-4 md:grid-cols-2 2xl:grid-cols-12">
	{#each panels as panel (panel.id)}
		<section
			id={panel.id}
			aria-labelledby="{panel.id}-title"
			class="min-h-40 min-w-0 rounded-lg border border-line bg-surface p-4 shadow-soft {panel.area}"
		>
			<h2 id="{panel.id}-title" class="text-base font-semibold text-ink">{panel.title}</h2>
			{#if panel.id === 'chart' && page.params.service}
				<div class="mt-2 flex min-h-[28rem] flex-col">
					{#key epoch}
						<Chart
							live={liveFor(page.params.service)}
							service={page.params.service}
							{source}
							{notes}
							onrange={(range) => (chartRange = range)}
							onpick={(at) => (noteAt = at)}
						/>
					{/key}
				</div>
				{#if chartRange && !laneOnly}
					<div class="mt-4">
						<Comments
							service={page.params.service}
							target={{ kind: 'chart', ...chartRange }}
							title="Chart notes"
							at={noteAt}
							onitems={(items) => (notes = items)}
						/>
					</div>
				{/if}
			{:else if panel.id === 'sessions' && page.params.service}
				<div class="mt-2 h-[36rem]">
					{#key epoch}
						<SessionsList
							live={liveFor(page.params.service)}
							service={page.params.service}
							{source}
							empty={epoch === null ? 'No sessions since the last reset.' : 'No sessions.'}
						/>
					{/key}
				</div>
			{:else if panel.id === 'tape' && page.params.service}
				<div class="mt-2 h-[36rem]">
					<BetTape live={liveFor(page.params.service)} service={page.params.service} />
				</div>
			{:else if panel.id === 'lanes' && page.params.service}
				{@const live = liveFor(page.params.service)}
				{@const known = Object.keys(live.lanes).map(Number)}
				{@const hidden = laneFilter.hidden(page.params.service)}
				{@const showing = visibleLanes(
					hidden,
					known.filter((n) => n >= 1)
				)}
				{#if !laneOnly}
					<div class="mt-2">
						<KillSwitch />
					</div>
				{/if}
				{#if showing.length < known.filter((n) => n >= 1).length}
					<p class="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
						Showing {showing.length} of {known.filter((n) => n >= 1).length} lanes.
						<button
							type="button"
							class="min-h-9 rounded-md border border-line px-2.5 text-ink hover:border-line-strong focus-visible:outline-2 focus-visible:outline-focus"
							onclick={() => laneFilter.show(page.params.service ?? '', null, known)}
							>Show all lanes</button
						>
					</p>
				{/if}
				<div class="mt-2 grid gap-3 sm:grid-cols-2">
					{#each Object.entries(lanesOf(live.lanes, keyFilter.get(page.params.service)))
						.map(([n, lane]) => [Number(n), lane] as const)
						.filter(([n]) => n >= 1 && laneShown(hidden, known, n))
						.sort(([a], [b]) => a - b) as [n, lane] (n)}
						<LaneCard {n} {lane} service={laneOnly ? undefined : page.params.service} />
					{:else}
						<p class="text-sm text-muted">Waiting for live data.</p>
					{/each}
				</div>
			{:else if panel.id === 'system' && page.params.service}
				<div class="mt-2">
					<SystemPanel live={liveFor(page.params.service)} service={page.params.service} />
				</div>
			{:else if panel.id === 'streaks' && page.params.service}
				<div class="mt-2"><Streaks live={liveFor(page.params.service)} /></div>
			{:else}
				<p class="mt-2 text-sm text-muted">Waiting for live data.</p>
			{/if}
		</section>
	{/each}
</div>
