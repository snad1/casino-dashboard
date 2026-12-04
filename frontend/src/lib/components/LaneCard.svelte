<script lang="ts">
	import { resolve } from '$app/paths';
	import { formatProfit } from '#lib/format';
	import {
		configTab,
		LANE_STATUS_WORDS as WORDS,
		laneActions,
		laneFacts,
		laneTitle
	} from '#lib/lanes';
	import type { LaneFields, LaneStatus } from '#lib/live/protocol';
	import { slotOf } from '#lib/series';
	import ActionButton from './ActionButton.svelte';
	import FaucetBadge from './FaucetBadge.svelte';

	let {
		n,
		lane,
		service
	}: {
		n: number;
		lane: LaneFields;
		/** Set on a service's own dashboard: the card then controls and configures its lane. */
		service?: string;
	} = $props();

	const GOOD = new Set<LaneStatus>(['running', 'paused']);

	const status = $derived(lane.status ?? 'stale');
	const currency = $derived(lane.currency ?? null);
	const profit = $derived(lane.profit ?? 0);
	const facts = $derived(laneFacts(lane));
</script>

<article
	class="flex flex-col gap-2 rounded-lg border border-l-4 border-line bg-raised p-3 text-sm"
	style="border-left-color: var(--color-series-{slotOf(n).slot})"
	aria-labelledby="lane-{n}-title"
>
	<header class="flex items-center justify-between">
		<h3 id="lane-{n}-title" class="font-semibold break-all">{laneTitle(n, lane.name)}</h3>
		<span class="flex items-center gap-1">
			{#if lane.faucet === true}
				<FaucetBadge />
			{/if}
			<span
				class="rounded-sm border px-2 py-0.5 text-xs {GOOD.has(status)
					? 'border-line text-muted'
					: 'border-warn text-warn'}">{WORDS[status]}</span
			>
		</span>
	</header>
	<p
		class="font-mono text-lg font-semibold tabular-nums {profit < 0 ? 'text-loss' : 'text-profit'}"
	>
		<span aria-hidden="true">{profit < 0 ? '▼' : '▲'}</span>
		{formatProfit(profit)}
		<span class="text-xs font-normal text-muted">{currency ?? ''}</span>
	</p>
	<dl class="grid grid-cols-2 gap-x-3 gap-y-1">
		{#each facts as [label, value] (label)}
			<div class="flex justify-between gap-2">
				<dt class="text-muted">{label}</dt>
				<dd class="font-mono tabular-nums">{value}</dd>
			</div>
		{/each}
	</dl>
	{#if lane.stop_reason}
		<p class="text-xs text-warn">Stopped: {lane.stop_reason}</p>
	{/if}
	{#if service}
		<footer class="flex flex-wrap items-end gap-2 border-t border-line pt-2">
			{#each laneActions(n, status) as action (action.name)}
				<ActionButton
					name={action.name}
					body={action.body}
					label={action.label}
					danger={action.danger}
					compact
				/>
			{/each}
			<a
				class="ml-auto text-xs text-muted underline"
				href="{resolve('/(app)/[service=service]/config', { service })}?tab={configTab(n)}"
				aria-label="Configure lane {n}">Configure</a
			>
		</footer>
	{/if}
</article>
