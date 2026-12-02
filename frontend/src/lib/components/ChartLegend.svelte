<script lang="ts" module>
	export type LegendEntry = {
		id: string;
		label: string;
		color: string;
		dashed: boolean;
		bold: boolean;
		value: string | null;
		tone: 'profit' | 'loss' | 'plain';
		shown: boolean;
	};
</script>

<script lang="ts">
	/**
	 * The chart's legend: one chip per line with its colour, name and latest value. A chip is a
	 * toggle, so identity never rests on colour alone and every line can be hidden or shown.
	 */
	let { entries, ontoggle }: { entries: LegendEntry[]; ontoggle: (id: string) => void } = $props();

	const TONE = { profit: 'text-profit', loss: 'text-loss', plain: 'text-ink' };
</script>

<ul class="flex flex-wrap gap-2" aria-label="Lines">
	{#each entries as entry (entry.id)}
		<li>
			<button
				type="button"
				aria-pressed={entry.shown}
				onclick={() => ontoggle(entry.id)}
				title={entry.shown ? `Hide ${entry.label}` : `Show ${entry.label}`}
				class="flex min-h-9 items-center gap-2 rounded-full border border-line bg-raised px-3 text-xs text-muted transition-opacity hover:border-line-strong focus-visible:outline-2 focus-visible:outline-focus aria-pressed:text-ink aria-[pressed=false]:opacity-50"
			>
				<span
					aria-hidden="true"
					class="inline-block w-4 rounded-full {entry.bold ? 'h-1' : 'h-0.5'}"
					style="background: {entry.dashed
						? `repeating-linear-gradient(90deg, ${entry.color} 0 4px, transparent 4px 7px)`
						: entry.color}"
				></span>
				<span class={entry.bold ? 'font-semibold' : ''}>{entry.label}</span>
				{#if entry.value !== null}
					<span class="font-mono tabular-nums {TONE[entry.tone]}">{entry.value}</span>
				{/if}
			</button>
		</li>
	{/each}
</ul>
