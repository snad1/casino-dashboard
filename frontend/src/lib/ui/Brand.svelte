<script lang="ts">
	let { compact = false }: { compact?: boolean } = $props();
</script>

<span class="flex items-center gap-2.5 font-display text-base font-bold text-ink">
	<svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true" class="shrink-0">
		<rect x="2" y="2" width="20" height="20" rx="5" class="fill-accent" />
		<g class="fill-on-accent">
			<circle cx="7.5" cy="7.5" r="1.8" />
			<circle cx="16.5" cy="7.5" r="1.8" />
			<circle cx="12" cy="12" r="1.8" />
			<circle cx="7.5" cy="16.5" r="1.8" />
			<circle cx="16.5" cy="16.5" r="1.8" />
		</g>
	</svg>
	<span class={compact ? 'sr-only' : ''}>Casino Bots</span>
</span>
