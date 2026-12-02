<script lang="ts">
	import type { Account } from '#lib/accounts';
	import { formatAmount, formatProfit } from '#lib/format';
	import { chipsThatFit } from '#lib/shell';

	/**
	 * One compact chip per account. With several keys each chip also picks that key for the
	 * whole page; the chips that do not fit wait behind "+N", so the header never scrolls.
	 */
	let {
		accounts,
		several,
		selected,
		label,
		onselect
	}: {
		accounts: Account[];
		several: boolean;
		selected: string | null;
		label: (key: string) => string;
		onselect: (key: string | null) => void;
	} = $props();

	let width = $state(0);
	const fit = $derived(chipsThatFit(width, accounts.length));
	const shown = $derived(accounts.slice(0, fit));
	const rest = $derived(accounts.slice(fit));

	const balance = (account: Account) =>
		account.balance === null ? '-' : `${formatAmount(account.balance)} ${account.currency}`;
	const chip =
		'flex min-h-9 shrink-0 items-center gap-2 rounded-md border border-line bg-raised/60 px-2.5 text-xs whitespace-nowrap';
</script>

{#snippet body(account: Account)}
	{#if several}<span class="font-semibold text-ink">{label(account.key)}</span>{/if}
	<span class="text-muted"
		>Balance <span class="font-mono text-ink tabular-nums">{balance(account)}</span></span
	>
	{#if several}
		<span class="font-mono tabular-nums {account.profit < 0 ? 'text-loss' : 'text-profit'}"
			>{formatProfit(account.profit)}</span
		>
	{/if}
	<span class="sr-only">, {account.running} of {account.lanes.length} lanes betting</span>
{/snippet}

{#snippet one(account: Account)}
	{#if several}
		<button
			type="button"
			class="{chip} hover:border-line-strong focus-visible:outline-2 focus-visible:outline-focus aria-pressed:border-accent"
			aria-pressed={selected === account.key}
			onclick={() => onselect(selected === account.key ? null : account.key)}
			>{@render body(account)}</button
		>
	{:else}
		<span class={chip}>{@render body(account)}</span>
	{/if}
{/snippet}

<div bind:clientWidth={width} class="flex min-w-0 flex-1 items-center justify-end gap-2">
	{#each shown as account (`${account.key}|${account.currency}`)}
		{@render one(account)}
	{/each}
	{#if rest.length}
		<details class="relative shrink-0">
			<summary
				class="flex min-h-9 cursor-pointer list-none items-center rounded-md border border-line px-2.5 text-xs text-muted hover:text-ink"
				aria-label="{rest.length} more balances"
			>
				+{rest.length}
			</summary>
			<div
				class="absolute top-full right-0 z-30 mt-2 grid max-h-96 w-max max-w-[90vw] grid-cols-1 gap-2 overflow-y-auto rounded-lg border border-line bg-surface p-2 shadow-soft sm:grid-cols-2"
			>
				{#each rest as account (`${account.key}|${account.currency}`)}
					{@render one(account)}
				{/each}
			</div>
		</details>
	{/if}
	{#if several && selected !== null}
		<button
			type="button"
			class="{chip} text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-focus"
			onclick={() => onselect(null)}>All keys</button
		>
	{/if}
</div>
