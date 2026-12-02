<script lang="ts">
	/** A loading placeholder that still paints text: the label says what is on its way. */
	let { label, cards = 0, lines = 3 }: { label: string; cards?: number; lines?: number } = $props();
</script>

<div role="status" aria-live="polite" class="flex flex-col gap-3">
	<p class="flex items-center gap-2 text-sm text-muted">{label}</p>
	{#if cards}
		<div class="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-hidden="true">
			{#each { length: cards }, i (i)}
				<div class="h-24 animate-pulse rounded-lg border border-line bg-surface"></div>
			{/each}
		</div>
	{/if}
	{#each { length: lines }, i (i)}
		<div
			aria-hidden="true"
			class="h-4 animate-pulse rounded-sm bg-raised {i === lines - 1 ? 'w-2/3' : 'w-full'}"
		></div>
	{/each}
</div>
