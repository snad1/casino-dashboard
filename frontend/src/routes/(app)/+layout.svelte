<script lang="ts">
	import type { Snippet } from 'svelte';
	import { afterNavigate } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import NavProgress from '#components/NavProgress';
	import ProfileMenu from '#components/ProfileMenu';
	import Sidebar from '#components/Sidebar';
	import Ticker from '#components/Ticker';
	import { liveFor } from '#lib/live/index';
	import { can, laneScope } from '#lib/permissions';
	import { services } from '#lib/services.svelte';
	import { session } from '#lib/session.svelte';
	import type { NavLink } from '#lib/shell';
	import Brand from '#ui/Brand';
	import Icon from '#ui/Icon';
	import Toasts from '#ui/Toasts';

	let { children }: { children: Snippet } = $props();

	/** The service the nav links open; null when the user has none, which hides those links. */
	const service = $derived(page.params.service ?? services.picked());
	const tgUid = $derived(session.me?.tg_uid ?? null);
	const laneOnly = $derived(service !== null && laneScope(session.me, 'view', service) !== null);
	const LANE_PAGES = new Set(['Overview', 'Live', 'Sessions']);
	const tgLinks = $derived<NavLink[]>(
		tgUid === null
			? []
			: [
					{
						href: resolve('/(app)/tg/[uid=uid]', { uid: String(tgUid) }),
						label: 'My bot',
						icon: 'bot',
						group: 'Telegram'
					},
					{
						href: resolve('/(app)/tg/[uid=uid]/sessions', { uid: String(tgUid) }),
						label: 'Sessions',
						icon: 'sessions',
						group: 'Telegram'
					},
					{
						href: resolve('/(app)/tg/[uid=uid]/settings', { uid: String(tgUid) }),
						label: 'Settings',
						icon: 'config',
						group: 'Telegram'
					}
				]
	);
	/** The pages of one service, opened for `svc`. */
	const scopedLinks = (svc: string): (NavLink & { show: boolean })[] =>
		[
			{
				href: resolve('/(app)/[service=service]', { service: svc }),
				label: 'Overview',
				icon: 'overview'
			},
			{
				href: resolve('/(app)/[service=service]/live', { service: svc }),
				label: 'Live',
				icon: 'live'
			},
			{
				href: resolve('/(app)/[service=service]/sessions', { service: svc }),
				label: 'Sessions',
				icon: 'sessions'
			},
			{
				href: resolve('/(app)/[service=service]/control', { service: svc }),
				label: 'Control',
				icon: 'control'
			},
			{
				href: resolve('/(app)/[service=service]/config', { service: svc }),
				label: 'Config',
				icon: 'config'
			},
			{
				href: resolve('/(app)/[service=service]/lanes', { service: svc }),
				label: 'Lanes',
				icon: 'lanes'
			},
			{
				href: resolve('/(app)/[service=service]/tools', { service: svc }),
				label: 'Tools',
				icon: 'tools'
			},
			{
				href: resolve('/(app)/[service=service]/keys', { service: svc }),
				label: 'Keys',
				icon: 'keys',
				show: can(session.me, 'keys.manage', svc)
			},
			{
				href: resolve('/(app)/[service=service]/terminal', { service: svc }),
				label: 'Terminal',
				icon: 'terminal'
			},
			{ href: resolve('/(app)/alerts'), label: 'Alerts', icon: 'alerts' }
		].map(
			(link) =>
				({ show: true, group: services.info(svc)?.label ?? svc, ...link }) as NavLink & {
					show: boolean;
				}
		);
	const serviceLinks = $derived<(NavLink & { show: boolean })[]>([
		...(service === null ? [] : scopedLinks(service)),
		{
			href: resolve('/(app)/admin/users'),
			label: 'Users',
			icon: 'users',
			group: 'Admin',
			show: can(session.me, 'users.manage')
		},
		{
			href: resolve('/(app)/admin/audit'),
			label: 'Audit',
			icon: 'audit',
			group: 'Admin',
			show: can(session.me, 'audit.read')
		},
		{
			href: resolve('/(app)/admin/status'),
			label: 'Status',
			icon: 'status',
			group: 'Admin',
			show: can(session.me, 'audit.read')
		},
		{
			href: resolve('/(app)/tg/users'),
			label: 'Telegram users',
			icon: 'telegram',
			group: 'Admin',
			show: can(session.me, 'users.manage')
		}
	]);
	const links = $derived<NavLink[]>(
		tgUid !== null
			? tgLinks
			: serviceLinks.filter((l) => l.show && (!laneOnly || LANE_PAGES.has(l.label)))
	);
	const TAB_PAGES = new Set(['Overview', 'Live', 'Sessions', 'Control', 'Alerts']);
	const tabs = $derived(
		tgUid !== null ? tgLinks : links.filter((l) => TAB_PAGES.has(l.label) && l.group !== 'Admin')
	);

	let drawer = $state(false);
	afterNavigate(() => (drawer = false));

	function current(href: string): 'page' | undefined {
		return page.url.pathname === href ? 'page' : undefined;
	}
</script>

<svelte:window
	onkeydown={(event) => {
		if (drawer && event.key === 'Escape') drawer = false;
	}}
/>

<NavProgress />
<a
	href="#main"
	class="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-raised focus:p-2"
	>Skip to content</a
>
<div class="flex min-h-dvh bg-canvas text-ink">
	<aside class="sticky top-0 hidden h-dvh md:block">
		<Sidebar {links} {current} />
	</aside>
	<div class="flex min-w-0 flex-1 flex-col">
		<header
			class="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-line bg-surface/95 px-3 backdrop-blur md:px-4"
		>
			<div class="flex min-w-0 flex-1 items-center gap-3">
				<button
					type="button"
					class="grid size-11 shrink-0 place-items-center rounded-md text-muted hover:bg-raised hover:text-ink focus-visible:outline-2 focus-visible:outline-focus md:hidden"
					aria-label="Open the menu"
					aria-expanded={drawer}
					onclick={() => (drawer = true)}><Icon name="menu" /></button
				>
				{#if page.params.service}
					<Ticker live={liveFor(page.params.service)} service={page.params.service} />
				{:else}
					<Brand />
				{/if}
			</div>
			<ProfileMenu />
		</header>
		<main id="main" class="min-w-0 flex-1 p-4 pb-24 md:p-6 md:pb-6">
			{@render children()}
		</main>
	</div>
	{#if drawer}
		<div class="fixed inset-0 z-40 flex md:hidden">
			<button
				type="button"
				class="absolute inset-0 bg-canvas/70"
				aria-label="Close the menu"
				onclick={() => (drawer = false)}
			></button>
			<div class="relative h-full shadow-soft">
				<Sidebar {links} {current} drawer />
			</div>
		</div>
	{/if}
	<nav
		aria-label="Tabs"
		class="fixed inset-x-0 bottom-0 z-10 border-t border-line bg-surface md:hidden"
	>
		<ul
			class="grid"
			style="grid-template-columns: repeat({Math.max(tabs.length, 1)}, minmax(0, 1fr))"
		>
			<!-- eslint-disable svelte/no-navigation-without-resolve -- tab hrefs are built with resolve() above -->
			{#each tabs as tab (tab.href)}
				<li>
					<a
						href={tab.href}
						aria-current={current(tab.href)}
						class="flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs text-muted aria-[current=page]:font-semibold aria-[current=page]:text-accent"
						><Icon name={tab.icon} size={20} />{tab.label}</a
					>
				</li>
			{/each}
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		</ul>
	</nav>
	<Toasts />
</div>
