<script lang="ts">
	import { onMount } from 'svelte';
	import BarChart from '#components/BarChart';
	import { formatCount } from '#lib/analytics';
	import { loadDaily, periods, strip, STRIP_DAYS, type DayTotal, type Period } from '#lib/daily';
	import { formatAmount, formatProfit } from '#lib/format';
	import StatCard from '#ui/StatCard';

	/**
	 * Profit, bets and win rate for today, yesterday, 7 and 30 days, plus the last two weeks
	 * day by day. Refreshed every few seconds so today keeps moving with the bots.
	 */
	let { service }: { service: string } = $props();

	const REFRESH_MS = 15_000;
	const FAILED = "Couldn't load daily totals.";

	let days: DayTotal[] | null = $state.raw(null);
	let failed = $state(false);
	let busy = $state(false);

	function hintOf(period: Period): string {
		const won = period.winRate === null ? '' : `, ${period.winRate.toFixed(1)}% won`;
		return `${formatCount(period.bets)} bets${won}, ${formatAmount(period.wagered)} wagered`;
	}

	async function refresh() {
		busy = true;
		try {
			days = (await loadDaily(service)).days;
			failed = false;
		} catch {
			failed = true;
		} finally {
			busy = false;
		}
	}

	onMount(() => {
		void refresh();
		const timer = setInterval(() => void refresh(), REFRESH_MS);
		return () => clearInterval(timer);
	});
</script>

<section aria-labelledby="daily-title" class="flex flex-col gap-3">
	<div class="flex items-center justify-between gap-2">
		<h2 id="daily-title" class="text-sm font-semibold text-muted">Daily totals</h2>
		{#if busy && days}<span class="text-xs text-muted" aria-live="polite">Updating</span>{/if}
	</div>
	{#if failed && !days}
		<div
			role="alert"
			class="flex items-center gap-3 rounded-lg border border-loss bg-loss-soft p-3 text-sm text-loss"
		>
			{FAILED}
			<button
				type="button"
				onclick={refresh}
				disabled={busy}
				class="min-h-9 rounded-md border border-loss px-3 text-ink disabled:opacity-50"
				>{busy ? 'Retrying' : 'Retry'}</button
			>
		</div>
	{:else if !days}
		<div class="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-busy="true">
			{#each ['Today', 'Yesterday', '7 days', '30 days'] as label (label)}
				<div class="flex h-24 flex-col gap-2 rounded-lg border border-line bg-surface p-4">
					<span class="text-xs font-semibold tracking-wide text-muted uppercase">{label}</span>
					<span class="text-sm text-muted">Loading</span>
				</div>
			{/each}
		</div>
	{:else}
		<div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
			{#each periods(days) as period (period.label)}
				<StatCard
					label={period.label}
					value={formatProfit(period.profit)}
					tone={period.profit < 0 ? 'loss' : period.profit > 0 ? 'profit' : 'plain'}
					hint={hintOf(period)}
				/>
			{/each}
		</div>
		<BarChart
			title="Profit per day, last {STRIP_DAYS} days"
			bars={strip(days)}
			signed
			valueLabel="Profit"
		/>
		{#if failed}<p class="text-xs text-warn">{FAILED} Showing the last figures.</p>{/if}
	{/if}
</section>
