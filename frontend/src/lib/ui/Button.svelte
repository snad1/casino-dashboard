<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLButtonAttributes } from 'svelte/elements';
	import Spinner from '#ui/Spinner';

	type Props = HTMLButtonAttributes & {
		variant?: 'primary' | 'secondary' | 'danger';
		/** While the action runs: a spinner, `aria-busy` and no second click. */
		busy?: boolean;
		children: Snippet;
	};

	let {
		variant = 'secondary',
		type = 'button',
		busy = false,
		disabled,
		children,
		...rest
	}: Props = $props();

	const looks = {
		primary: 'bg-accent text-on-accent hover:bg-accent-hover',
		secondary: 'bg-raised text-ink border border-line-strong hover:border-ink',
		danger: 'bg-raised text-loss border border-loss hover:bg-loss-soft'
	};
</script>

<button
	{type}
	disabled={disabled || busy}
	aria-busy={busy || undefined}
	class="inline-flex min-h-11 items-center justify-center gap-2 rounded-md px-4 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60 {looks[
		variant
	]}"
	{...rest}
>
	{#if busy}<Spinner />{/if}
	{@render children()}
</button>
