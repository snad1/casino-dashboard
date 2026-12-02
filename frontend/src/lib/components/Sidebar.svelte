<script lang="ts">
	import { readCollapsed, writeCollapsed, type NavLink } from '#lib/shell';
	import Brand from '#ui/Brand';
	import Icon from '#ui/Icon';

	/**
	 * The app's pages with an icon each. Collapsed, it keeps a rail of icons that widens over
	 * the content while hovered or focused; in the mobile drawer it is always open.
	 */
	let {
		links,
		current,
		drawer = false
	}: {
		links: NavLink[];
		current: (href: string) => 'page' | undefined;
		drawer?: boolean;
	} = $props();

	let collapsed = $state(readCollapsed(globalThis.localStorage));
	const rail = $derived(collapsed && !drawer);
	const groups = $derived([...new Set(links.map((l) => l.group))]);

	function toggle() {
		collapsed = !collapsed;
		writeCollapsed(globalThis.localStorage, collapsed);
	}

	const label = $derived(
		rail ? 'hidden group-hover/side:inline group-focus-within/side:inline' : ''
	);
</script>

<div
	class="group/side relative h-full {drawer
		? 'w-72'
		: rail
			? 'w-16'
			: 'w-60'} shrink-0 transition-[width] motion-reduce:transition-none"
	data-collapsed={rail || undefined}
>
	<div
		class="flex h-full flex-col border-r border-line bg-surface {rail
			? 'absolute inset-y-0 left-0 z-30 w-16 hover:w-60 hover:shadow-soft focus-within:w-60 focus-within:shadow-soft'
			: 'w-full'} transition-[width] motion-reduce:transition-none"
	>
		<div class="flex h-14 shrink-0 items-center gap-2 border-b border-line px-4">
			<span class={rail ? 'group-hover/side:hidden group-focus-within/side:hidden' : 'hidden'}
				><Brand compact /></span
			>
			<span class={rail ? 'hidden group-hover/side:inline group-focus-within/side:inline' : ''}
				><Brand /></span
			>
		</div>
		<nav aria-label="Main" class="flex-1 overflow-y-auto overflow-x-hidden p-2">
			{#each groups as group (group)}
				<ul class="flex flex-col gap-0.5 pb-2" aria-label={group}>
					{#if groups.length > 1}
						<li
							class="px-3 pb-1 pt-3 text-[0.6875rem] font-semibold tracking-wide text-muted uppercase {rail
								? 'invisible group-hover/side:visible group-focus-within/side:visible'
								: ''}"
							aria-hidden="true"
						>
							{group}
						</li>
					{/if}
					<!-- eslint-disable svelte/no-navigation-without-resolve -- the layout builds each href with resolve() -->
					{#each links.filter((l) => l.group === group) as link (link.href)}
						<li>
							<a
								href={link.href}
								aria-current={current(link.href)}
								aria-label={rail ? link.label : undefined}
								title={rail ? link.label : undefined}
								class="flex min-h-11 items-center gap-3 rounded-md px-3 text-sm whitespace-nowrap text-muted transition-colors hover:bg-raised hover:text-ink focus-visible:outline-2 focus-visible:outline-focus aria-[current=page]:bg-accent aria-[current=page]:font-semibold aria-[current=page]:text-on-accent"
							>
								<Icon name={link.icon} />
								<span class={label}>{link.label}</span>
							</a>
						</li>
					{/each}
					<!-- eslint-enable svelte/no-navigation-without-resolve -->
				</ul>
			{/each}
		</nav>
		{#if !drawer}
			<div class="border-t border-line p-2">
				<button
					type="button"
					onclick={toggle}
					aria-expanded={!collapsed}
					aria-label={collapsed ? 'Expand the sidebar' : 'Collapse the sidebar'}
					class="flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-sm whitespace-nowrap text-muted hover:bg-raised hover:text-ink focus-visible:outline-2 focus-visible:outline-focus"
				>
					<Icon name={collapsed ? 'chevronRight' : 'chevronLeft'} />
					<span class={label}>{collapsed ? 'Expand' : 'Collapse'}</span>
				</button>
			</div>
		{/if}
	</div>
</div>
