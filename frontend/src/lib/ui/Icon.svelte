<script lang="ts">
	import { ICONS, type IconName } from '#lib/icons';

	/** A decorative stroke icon; the control around it carries the accessible name. */
	let {
		name,
		size = 20,
		class: extra = ''
	}: { name: IconName; size?: number; class?: string } = $props();
</script>

<svg
	viewBox="0 0 24 24"
	width={size}
	height={size}
	fill="none"
	stroke="currentColor"
	stroke-width="1.75"
	stroke-linecap="round"
	stroke-linejoin="round"
	aria-hidden="true"
	class="shrink-0 {extra}"><path d={ICONS[name]} /></svg
>
