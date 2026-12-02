<script lang="ts">
	/** One figure on a card: a small label, the big value and an optional hint line under it. */
	let {
		label,
		value,
		tone = 'plain',
		hint
	}: { label: string; value: string; tone?: 'profit' | 'loss' | 'plain'; hint?: string } = $props();

	const TONE = { profit: 'text-profit', loss: 'text-loss', plain: 'text-ink' };
</script>

<div class="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4 shadow-soft">
	<div class="text-xs font-semibold tracking-wide text-muted uppercase">{label}</div>
	<div class="font-display text-xl font-bold tabular-nums {TONE[tone]}">{value}</div>
	{#if hint}<div class="text-xs text-muted">{hint}</div>{/if}
</div>
