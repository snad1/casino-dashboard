<script lang="ts">
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { services, type ServiceInfo } from '#lib/services.svelte';
	import { session, signOut } from '#lib/session.svelte';
	import { initials } from '#lib/shell';
	import Icon from '#ui/Icon';
	import Spinner from '#ui/Spinner';

	const id = $props.id();
	let open = $state(false);
	let leaving = $state(false);
	let trigger: HTMLButtonElement | undefined = $state();
	let panel: HTMLDivElement | undefined = $state();

	const me = $derived(session.me);
	const current = $derived(page.params.service ?? services.picked());

	function health(service: ServiceInfo): string | null {
		if (service.installed === false) return 'not installed';
		return service.live ? null : 'no events';
	}

	function close(refocus = true) {
		open = false;
		if (refocus) trigger?.focus();
	}

	/** Under a service's page, open the same page for the picked one; elsewhere its Overview. */
	async function choose(name: string) {
		services.pick(name);
		close(false);
		const route = page.route.id;
		if (page.params.service && route?.startsWith('/(app)/[service=service]')) {
			await goto(resolve(route as '/(app)/[service=service]', { ...page.params, service: name }));
		} else {
			await goto(resolve('/(app)/[service=service]', { service: name }));
		}
	}

	async function leave() {
		leaving = true;
		try {
			await signOut();
		} finally {
			leaving = false;
		}
	}

	function outside(event: PointerEvent) {
		const target = event.target as Node;
		if (open && !panel?.contains(target) && !trigger?.contains(target)) close(false);
	}
</script>

<svelte:window
	onpointerdown={outside}
	onkeydown={(event) => {
		if (open && event.key === 'Escape') close();
	}}
/>

<div class="relative">
	<button
		bind:this={trigger}
		type="button"
		aria-expanded={open}
		aria-controls="{id}-menu"
		onclick={() => {
			open = !open;
			if (open) void services.load();
		}}
		class="flex min-h-11 items-center gap-2 rounded-full py-1 pr-2 pl-1 text-sm text-muted hover:bg-raised hover:text-ink focus-visible:outline-2 focus-visible:outline-focus"
	>
		<span
			class="grid size-9 place-items-center rounded-full bg-accent-soft font-display text-sm font-bold text-accent"
			>{initials(me?.email)}</span
		>
		<span class="sr-only">Profile and services</span>
		<Icon name="chevronDown" size={16} />
	</button>
	{#if open}
		<div
			bind:this={panel}
			id="{id}-menu"
			class="absolute top-full right-0 z-40 mt-2 w-72 rounded-lg border border-line bg-surface p-2 shadow-soft"
		>
			<div class="border-b border-line px-3 pt-1 pb-3">
				<p class="truncate text-sm font-semibold text-ink">{me?.email ?? 'Telegram user'}</p>
				<p class="text-xs text-muted">
					{me?.roles.map((r) => r.role).join(', ') || 'No role yet'}
				</p>
			</div>
			{#if services.list.length > 1}
				<p class="px-3 pt-3 pb-1 text-[0.6875rem] font-semibold tracking-wide text-muted uppercase">
					Service
				</p>
				<ul aria-label="Switch service">
					{#each services.list as service (service.name)}
						{@const note = health(service)}
						<li>
							<button
								type="button"
								aria-current={service.name === current ? 'true' : undefined}
								onclick={() => void choose(service.name)}
								class="flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-left text-sm text-ink hover:bg-raised focus-visible:outline-2 focus-visible:outline-focus"
							>
								<span
									aria-hidden="true"
									class="size-2 shrink-0 rounded-full {note === null
										? 'bg-profit'
										: note === 'no events'
											? 'bg-warn'
											: 'bg-loss'}"
								></span>
								<span class="flex-1">
									{service.label}{#if note}<span class="text-muted">{` (${note})`}</span>{/if}
								</span>
								{#if service.name === current}<Icon
										name="check"
										size={16}
										class="text-accent"
									/>{/if}
							</button>
						</li>
					{/each}
				</ul>
			{/if}
			<div class="mt-2 flex flex-col border-t border-line pt-2">
				<a
					href={resolve('/(app)/totp')}
					onclick={() => close(false)}
					class="flex min-h-11 items-center gap-3 rounded-md px-3 text-sm text-ink hover:bg-raised focus-visible:outline-2 focus-visible:outline-focus"
				>
					<Icon name="shield" size={18} />Two-factor</a
				>
				<button
					type="button"
					onclick={leave}
					disabled={leaving}
					aria-busy={leaving || undefined}
					class="flex min-h-11 items-center gap-3 rounded-md px-3 text-left text-sm text-ink hover:bg-raised focus-visible:outline-2 focus-visible:outline-focus disabled:opacity-60"
				>
					{#if leaving}<Spinner size={18} />{:else}<Icon name="logout" size={18} />{/if}Sign out
				</button>
			</div>
		</div>
	{/if}
</div>
