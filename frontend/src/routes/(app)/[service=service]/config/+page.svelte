<script lang="ts">
	import Skeleton from '#ui/Skeleton';
	import { onDestroy, tick } from 'svelte';
	import { page } from '$app/state';
	import { ApiError, unwrap } from '#lib/api/client';
	import {
		appliedSince,
		badgeClass,
		BASE,
		CONFIG_CHANGES_MAX,
		changesFrom,
		copyValues,
		emptyPresets,
		exportText,
		fieldKind,
		hasLiveChange,
		initialEdits,
		fieldGroups,
		fieldTitle,
		inherited,
		LANE_SPLIT,
		laneScopes,
		missingValues,
		costLabel,
		needsRestart,
		restartPlan,
		parsePasted,
		PRESET_NAME,
		presetEdits,
		presetOf,
		presetScope,
		RELOAD_WAIT_MS,
		reloadMarks,
		type ConfigChange,
		type ConfigKey,
		type ConfigOut,
		type Edits,
		type Pasted,
		type PresetPlan,
		type Preview,
		type Scope
	} from '#lib/config';
	import ConfigDiff from '#components/ConfigDiff';
	import { laneLabel } from '#lib/lanes';
	import RulesBuilder from '#components/RulesBuilder';
	import { withVaultChoices, type VaultKey } from '#lib/keys';
	import { BAD_JSON, parseRules } from '#lib/rules';
	import { control } from '#lib/control.svelte';
	import { liveFor } from '#lib/live/index';
	import { can } from '#lib/permissions';
	import { services } from '#lib/services.svelte';
	import { api, session } from '#lib/session.svelte';

	const OWNER_ONLY = 'Only the owner can change this.';
	import Button from '#ui/Button';
	import Guard from '#ui/Guard';
	import Notice from '#ui/Notice';

	const service = $derived(page.params.service ?? '');
	const ctl = $derived(services.info(service)?.ctl ?? 'ctl');
	const isOwner = $derived(session.me?.roles.some((r) => r.role === 'owner') ?? false);
	const live = $derived(liveFor(service));

	let config = $state<ConfigOut | null>(null);
	let loadError = $state<string | null>(null);
	let edits = $state<Edits>({});
	let scope = $state<Scope>(BASE);
	let preview = $state<Preview | null>(null);
	let previewFor = $state('');
	let previewError = $state<string | null>(null);
	let previewing = $state(false);
	let saving = $state(false);
	let marks = $state<Record<number, number | null> | null>(null);
	let waitedOut = $state(false);
	let restartOnly = $state(false);
	let waitTimer: ReturnType<typeof setTimeout> | null = null;
	let pasteText = $state('');
	let pasted = $state<{ filled: number; skipped: Pasted['skipped'] } | null>(null);
	let vault = $state<VaultKey[] | null>(null);
	let plan = $state<PresetPlan>({ sources: {}, deleted: [] });
	let newPreset = $state('');
	/** What a new preset copies: a scope, or '' for nothing. */
	let startFrom = $state<Scope>(BASE);
	let duplicateName = $state('');
	let copied = $state(false);

	const presetNames = $derived(
		Object.keys(edits)
			.map(presetOf)
			.filter((name): name is string => name !== null && !plan.deleted.includes(name))
			.sort()
	);
	const nameError = (name: string) =>
		!name
			? null
			: !PRESET_NAME.test(name)
				? 'Use a-z, 0-9, _ or -, up to 32, starting with a letter or digit.'
				: presetNames.includes(name)
					? 'A preset with this name already exists.'
					: null;
	const newPresetError = $derived(nameError(newPreset));
	const duplicateError = $derived(nameError(duplicateName));
	const laneTabs = $derived(config ? [BASE, ...tabsOf(config)] : [BASE]);
	const scopePreset = $derived(presetOf(scope));
	/** The lanes that run from a preset, as the form has them now. */
	const usersOf = (name: string) =>
		Object.entries(plan.sources)
			.filter(([, source]) => source === name)
			.map(([lane]) => Number(lane));
	const presetUsers = $derived(scopePreset === null ? [] : usersOf(scopePreset));
	let panel = $state<HTMLElement>();

	async function editPreset(name: string) {
		scope = presetScope(name);
		await tick();
		panel?.scrollIntoView({ behavior: 'smooth', block: 'start' });
		panel?.focus({ preventScroll: true });
	}
	const keys = $derived.by(() => {
		if (!config) return [];
		const fields = config.keys.filter((k) => scope === BASE || k.lane_overridable);
		return vault ? withVaultChoices(fields, vault) : fields;
	});
	const changes: ConfigChange[] = $derived(config ? changesFrom(config, edits, plan) : []);
	const changesKey = $derived(JSON.stringify(changes));
	const brokenRules = $derived(
		config
			? config.keys.some(
					(k) =>
						k.format === 'rules' &&
						Object.entries(edits).some(([name, scope]) => {
							const edit = scope[k.key];
							return (
								edit !== undefined &&
								(name === BASE || !edit.useBase) &&
								parseRules(edit.value).error === BAD_JSON
							);
						})
				)
			: false
	);
	const missing = $derived(missingValues(changes));
	const isMissing = (key: string) => missing.some((m) => m.scope === scope && m.key === key);
	const unsetPresets = $derived(emptyPresets(edits, plan));
	const blocked = $derived(
		brokenRules
			? 'Fix the rules JSON before Preview.'
			: changes.length > CONFIG_CHANGES_MAX
				? `Too many changes for one save (${changes.length} of ${CONFIG_CHANGES_MAX}): save part, then the rest.`
				: missing.length
					? `Enter a value for ${missing.map((m) => `${m.key} on ${scopeLabel(m.scope)}`).join(', ')}, or tick its box to leave it unset.`
					: unsetPresets.length
						? `A preset needs at least one setting: untick "Not set in preset" on a field of ${unsetPresets.map((n) => `Preset ${n}`).join(', ')}, or start it from a copy.`
						: null
	);
	const exported = $derived(exportText(edits, scope));
	const pasteLocked = $derived(scopePreset !== null && !isOwner);
	const previewFresh = $derived(preview !== null && previewFor === changesKey);
	const applied = $derived(marks ? appliedSince(live.lanes, marks) : []);

	async function load() {
		try {
			const loaded = await unwrap(api.GET('/{service}/config', { params: { path: { service } } }));
			const all = [BASE, ...tabsOf(loaded), ...Object.keys(loaded.presets ?? {}).map(presetScope)];
			edits = Object.fromEntries(all.map((s) => [s, initialEdits(loaded, s)]));
			plan = {
				sources: Object.fromEntries(
					loaded.lane_ids.map((id) => [String(id), loaded.lane_presets?.[String(id)] ?? ''])
				),
				deleted: []
			};
			config = loaded;
			loadError = null;
			const tab = page.url.searchParams.get('tab');
			if (!all.includes(scope)) scope = BASE;
			if (tab && all.includes(tab)) scope = tab;
		} catch (e) {
			loadError = e instanceof ApiError ? e.detail : String(e);
		}
	}

	function tabsOf(loaded: ConfigOut): Scope[] {
		return laneScopes(loaded.lane_ids, loaded.override_lanes);
	}

	$effect(() => {
		if (service && can(session.me, 'config.write', service)) void load();
	});

	async function loadVault() {
		try {
			const out = await unwrap(api.GET('/{service}/keys', { params: { path: { service } } }));
			vault = out.keys;
		} catch {
			vault = null;
		}
	}

	$effect(() => {
		if (service && can(session.me, 'keys.manage', service)) void loadVault();
	});

	async function runPreview() {
		previewing = true;
		previewError = null;
		const sent = changesKey;
		try {
			preview = await unwrap(
				api.POST('/{service}/config/preview', {
					params: { path: { service } },
					body: { changes }
				})
			);
			previewFor = sent;
		} catch (e) {
			preview = null;
			previewError = e instanceof ApiError ? e.detail : String(e);
		} finally {
			previewing = false;
		}
	}

	/** Save, then restart only the running lanes the change affects: at each lane's session end
	 * by default, or now when asked; a stopped lane picks the change up when it starts. */
	async function save(restart: 'none' | 'end' | 'now') {
		if (!preview || !previewFresh) return;
		const shown = preview;
		saving = true;
		const before = reloadMarks(live.lanes);
		const out = await control.ask('config_set', { changes });
		saving = false;
		if (!out || out.status !== 'succeeded') return;
		waitForReload(before, !hasLiveChange(shown));
		preview = null;
		await load();
		if (restart === 'none' || !config) return;
		const action = restart === 'end' ? 'lane_restart_end' : 'lane_restart';
		for (const lane of restartPlan(shown, config).filter((n) => !isIdle(n))) {
			const done = await control.ask(action, { lane });
			if (!done || done.status === 'failed') return;
		}
	}

	/** A lane known not to run picks the change up when it starts, so it needs no restart. */
	function isIdle(lane: number): boolean {
		const status = live.lanes[lane]?.status;
		return status === 'stopped' || status === 'down';
	}

	function waitForReload(before: Record<number, number | null>, onlyRestart: boolean) {
		if (waitTimer) clearTimeout(waitTimer);
		waitedOut = false;
		restartOnly = onlyRestart;
		marks = onlyRestart ? null : before;
		if (!onlyRestart) waitTimer = setTimeout(() => (waitedOut = true), RELOAD_WAIT_MS);
	}

	/** Put a pasted config into the open tab, as values of its own on a lane or preset;
	 * nothing is sent until Preview. */
	function fillFromPaste() {
		if (!config) return;
		const out = parsePasted(pasteText, config.keys);
		const fields = edits[scope] ?? {};
		const skipped = [...out.skipped];
		let filled = 0;
		for (const [key, value] of Object.entries(out.values)) {
			const edit = fields[key];
			if (!edit) {
				skipped.push({ key, reason: 'same for every lane: set it on Base' });
				continue;
			}
			edit.value = value;
			edit.useBase = false;
			filled++;
		}
		pasteText = '';
		pasted = { filled, skipped };
	}

	async function copyExport() {
		try {
			await navigator.clipboard.writeText(exported);
			copied = true;
		} catch {
			copied = false;
		}
	}

	/** Open a new preset tab, starting from a copy of `source` ('' = nothing set). */
	function addPreset(name: string, source: Scope) {
		if (!config || !name || nameError(name)) return;
		const created = presetScope(name);
		plan.deleted = plan.deleted.filter((n) => n !== name);
		const values = source ? copyValues(config, source) : {};
		const fromForm = presetOf(source) !== null ? sourceForm(source) : null;
		edits[created] = presetEdits(config, created, fromForm ?? values);
		scope = created;
	}

	/** A preset's values as the form has them now, so a copy keeps unsaved edits. */
	function sourceForm(source: Scope): Record<string, string> | null {
		const fields = edits[source];
		if (!fields) return null;
		return Object.fromEntries(
			Object.entries(fields)
				.filter(([key, edit]) => !edit.useBase && key !== 'proxy')
				.map(([key, edit]) => [key, edit.value])
		);
	}

	/** A saved preset is deleted on Save; one made on this page only leaves the form. */
	function deletePreset(name: string) {
		if (name in (config?.presets ?? {})) plan.deleted = [...plan.deleted, name];
		else {
			const dropped = presetScope(name);
			edits = Object.fromEntries(Object.entries(edits).filter(([s]) => s !== dropped));
		}
		scope = BASE;
	}

	/** What a field falls back to on this tab, following the preset the lane picks now. */
	function fallback(key: string): string {
		if (!config) return '';
		const source = plan.sources[scope];
		const lanePresets = source === undefined ? config.lane_presets : { [scope]: source };
		return inherited({ ...config, lane_presets: lanePresets }, scope, key);
	}

	function useLabel(): string {
		if (scopePreset !== null) return 'Not set in preset';
		return plan.sources[scope] ? 'Use preset' : 'Use base';
	}

	onDestroy(() => {
		if (waitTimer) clearTimeout(waitTimer);
	});

	function hint(key: ConfigKey): string {
		const parts = [];
		if (key.min !== null && key.min !== undefined) parts.push(`min ${key.min}`);
		if (key.max !== null && key.max !== undefined) parts.push(`max ${key.max}`);
		if (key.format) parts.push(`format ${key.format}`);
		if (key.off_allowed) parts.push('empty turns it off');
		return parts.join(', ');
	}

	const scopeLabel = (s: Scope) =>
		s === BASE
			? 'Base'
			: presetOf(s) !== null
				? `Preset ${presetOf(s)}`
				: laneLabel(Number(s), live.lanes);
	const input =
		'min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 text-base text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:opacity-60';
</script>

<svelte:head><title>Config · Casino dashboard</title></svelte:head>

<Guard perm="config.write" {service}>
	<div class="mx-auto flex max-w-4xl flex-col gap-4">
		<h1 class="text-xl font-semibold">Config</h1>

		{#if loadError}
			<Notice tone="error">{loadError}</Notice>
		{:else if !config}
			<Skeleton label="Loading config..." />
		{:else}
			{#if marks && applied.length}
				<Notice tone="success">
					{#each applied as entry (entry.lane)}
						<span class="block"
							>Applied on lane {entry.lane}: {entry.keys.join(', ') || 'no keys'}</span
						>
					{/each}
				</Notice>
			{:else if marks && waitedOut}
				<Notice tone="error">No reload seen after 10 s. Check the bot's logs.</Notice>
			{:else if restartOnly}
				<Notice>Saved. These changes apply after a restart.</Notice>
			{/if}

			{#if config.presets !== null && config.presets !== undefined}
				<section
					class="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4"
					aria-labelledby="presets-title"
				>
					<h2 id="presets-title" class="font-semibold">Presets</h2>
					<p class="text-xs text-muted">
						A lane runs from Base or from one preset, then its own values on top. Changing a preset
						changes every lane on it.{#if !isOwner}
							<span class="block">{OWNER_ONLY}</span>{/if}
					</p>
					<div class="flex flex-wrap items-start gap-2">
						<div class="flex flex-col gap-1">
							<label for="new-preset" class="sr-only">New preset name</label>
							<input
								id="new-preset"
								type="text"
								autocomplete="off"
								placeholder="new preset name"
								class="{input} w-56"
								disabled={!isOwner}
								aria-invalid={newPresetError !== null}
								aria-describedby="new-preset-error"
								bind:value={newPreset}
							/>
							<span id="new-preset-error" class="text-xs text-loss">{newPresetError ?? ''}</span>
						</div>
						<div class="flex flex-col gap-1">
							<label for="start-from" class="sr-only">Start from</label>
							<select
								id="start-from"
								class="{input} w-56"
								disabled={!isOwner}
								bind:value={startFrom}
							>
								<option value="">Nothing (follows Base)</option>
								<option value={BASE}>Copy of Base</option>
								{#each config.lane_ids as id (id)}
									<option value={String(id)}>Copy of {laneLabel(id, live.lanes)}</option>
								{/each}
								{#each presetNames as name (name)}
									<option value={presetScope(name)}>Copy of Preset {name}</option>
								{/each}
							</select>
						</div>
						<Button
							disabled={!isOwner || !newPreset || newPresetError !== null}
							onclick={() => {
								addPreset(newPreset, startFrom);
								newPreset = '';
							}}>New preset</Button
						>
					</div>
					{#if presetNames.length}
						<ul
							class="flex flex-col divide-y divide-line rounded-md border border-line"
							aria-label="Saved presets"
						>
							{#each presetNames as name (name)}
								{@const users = usersOf(name)}
								<li class="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
									<span class="flex flex-col">
										<span class="text-sm font-medium">Preset {name}</span>
										<span class="text-xs text-muted"
											>{users.length
												? `Used by ${users.map((n) => laneLabel(n, live.lanes)).join(', ')}`
												: 'No lane uses it'}</span
										>
									</span>
									<Button onclick={() => editPreset(name)}
										>Edit<span class="sr-only"> Preset {name}</span></Button
									>
								</li>
							{/each}
						</ul>
					{/if}
					<p class="text-xs text-muted">
						On a preset tab, ticked fields follow Base and unticked fields are the preset's own.
					</p>
					<ul class="grid gap-2 sm:grid-cols-2">
						{#each config.lane_ids as id (id)}
							{@const lane = String(id)}
							<li class="grid grid-cols-[8rem_1fr] items-center gap-2">
								<label for="source-{lane}" class="text-sm font-medium"
									>{laneLabel(id, live.lanes)}</label
								>
								<select
									id="source-{lane}"
									class={input}
									disabled={!isOwner}
									bind:value={plan.sources[lane]}
								>
									<option value="">Base</option>
									{#each presetNames as name (name)}
										<option value={name}>Preset {name}</option>
									{/each}
								</select>
							</li>
						{/each}
					</ul>
				</section>
			{/if}

			{#snippet tab(s: Scope)}
				<button
					type="button"
					role="tab"
					aria-selected={scope === s}
					onclick={() => (scope = s)}
					class="min-h-11 rounded-md border border-line-strong px-4 text-sm aria-selected:bg-raised aria-selected:font-semibold"
					>{scopeLabel(s)}</button
				>
			{/snippet}
			{#snippet tabGroup(id: string, label: string, list: Scope[])}
				<div class="flex flex-wrap items-center gap-2">
					<span {id} class="w-20 text-xs font-medium text-muted">{label}</span>
					<div role="tablist" aria-labelledby={id} class="flex flex-wrap gap-2">
						{#each list as s (s)}{@render tab(s)}{/each}
					</div>
				</div>
			{/snippet}
			<div class="flex flex-col gap-2">
				{@render tabGroup('lane-tabs', 'Base and lanes', laneTabs)}
				{#if presetNames.length}
					{@render tabGroup('preset-tabs', 'Presets', presetNames.map(presetScope))}
				{/if}
			</div>

			<div
				bind:this={panel}
				tabindex="-1"
				role="tabpanel"
				aria-label="{scopeLabel(scope)} settings"
				class="rounded-lg border border-line bg-surface p-4"
			>
				{#if scopePreset !== null}
					<div class="mb-4 flex flex-wrap items-start gap-3">
						<div class="flex flex-col gap-1">
							<label for="duplicate-name" class="sr-only">Duplicate as</label>
							<input
								id="duplicate-name"
								type="text"
								autocomplete="off"
								placeholder="copy name"
								class="{input} w-48"
								disabled={!isOwner}
								aria-invalid={duplicateError !== null}
								aria-describedby="duplicate-error"
								bind:value={duplicateName}
							/>
							<span id="duplicate-error" class="text-xs text-loss">{duplicateError ?? ''}</span>
						</div>
						<Button
							disabled={!isOwner || !duplicateName || duplicateError !== null}
							onclick={() => {
								if (scopePreset !== null) addPreset(duplicateName, scope);
								duplicateName = '';
							}}>Duplicate</Button
						>
						<Button
							variant="danger"
							disabled={!isOwner || presetUsers.length > 0}
							onclick={() => scopePreset !== null && deletePreset(scopePreset)}
							>Delete preset</Button
						>
						{#if presetUsers.length}
							<span class="text-sm text-muted"
								>Used by {presetUsers.map((n) => laneLabel(n, live.lanes)).join(', ')}: move them to
								Base or another preset first.</span
							>
						{/if}
					</div>
				{/if}
				<details class="mb-4 rounded-md border border-line p-3">
					<summary class="min-h-11 cursor-pointer content-center text-sm font-medium"
						>Copy or paste settings</summary
					>
					<div class="mt-3 grid gap-4 md:grid-cols-2">
						<div class="flex flex-col gap-2">
							<label for="export-config" class="text-sm font-medium"
								>{scopeLabel(scope)} as text</label
							>
							<textarea
								id="export-config"
								rows="8"
								readonly
								spellcheck="false"
								class="{input} py-2 font-mono text-sm">{exported}</textarea
							>
							<div class="flex items-center gap-2">
								<Button disabled={!exported} onclick={() => void copyExport()}>Copy</Button>
								<span class="text-xs text-muted" aria-live="polite">{copied ? 'Copied.' : ''}</span>
							</div>
							<p class="text-xs text-muted">
								{scope === BASE ? 'Every Base setting.' : 'Only what this tab sets itself.'} A proxy is
								left out: use proxy_ref.
							</p>
						</div>
						<div class="flex flex-col gap-2">
							<label for="paste-config" class="text-sm font-medium"
								>Paste into {scopeLabel(scope)}</label
							>
							<textarea
								id="paste-config"
								rows="8"
								spellcheck="false"
								autocomplete="off"
								class="{input} py-2 font-mono text-sm"
								placeholder="key=value lines, key: value, JSON, or the output of {ctl} config-show"
								disabled={pasteLocked}
								bind:value={pasteText}></textarea>
							<p class="text-xs text-muted">
								Fills this tab. Nothing is saved until you Preview and Save. The API key is never
								taken from the paste.
							</p>
							<div>
								<Button disabled={pasteLocked || !pasteText.trim()} onclick={fillFromPaste}
									>Fill form</Button
								>
							</div>
						</div>
					</div>
				</details>
				{#if pasted}
					<div class="mb-4">
						<Notice>
							<span class="block">Filled {pasted.filled} fields.</span>
							{#if pasted.skipped.length}
								<span class="block"
									>Not set: {pasted.skipped.map((s) => `${s.key} (${s.reason})`).join(', ')}</span
								>
							{/if}
						</Notice>
					</div>
				{/if}
				<ul class="flex flex-col gap-4">
					{#if scope === BASE && edits[BASE]?.[LANE_SPLIT]}
						<li class="grid gap-1 sm:grid-cols-[14rem_1fr] sm:items-start sm:gap-4">
							<label for="field-lane_split" class="pt-3 text-sm font-medium">lane_split</label>
							<div class="flex flex-col gap-1">
								<select
									id="field-lane_split"
									class={input}
									bind:value={edits[BASE][LANE_SPLIT].value}
								>
									{#each config.split_choices as choice (choice)}
										<option value={choice}>{choice}</option>
									{/each}
								</select>
								<p class="text-xs text-muted">How the budget or bet is shared between lanes.</p>
							</div>
						</li>
					{/if}
					{#each fieldGroups(keys) as group, g (g)}
						{#if group.title}
							<li class="border-t border-line pt-4 first:border-t-0 first:pt-0">
								<h3 class="text-sm font-semibold tracking-wide text-muted uppercase">
									{group.title}
								</h3>
							</li>
						{/if}
						{#each group.keys as key (key.key)}
							{@const edit = edits[scope]?.[key.key]}
							{#if edit}
								{@const id = `field-${scope}-${key.key}`}
								{@const ownerLocked =
									((scope === BASE && key.owner_only) || scopePreset !== null) && !isOwner}
								{@const locked = (scope !== BASE && edit.useBase) || ownerLocked}
								<li class="grid gap-1 sm:grid-cols-[14rem_1fr] sm:items-start sm:gap-4">
									<div class="pt-3">
										<label for={id} class="text-sm font-medium">{fieldTitle(key)}</label>
										<span class="ml-2 {badgeClass(key.live_reload ? 'live' : 'restart')}"
											>{costLabel(key.live_reload ? 'live' : 'restart', scope)}</span
										>
										{#if key.title}
											<span class="block font-mono text-xs text-muted">{key.key}</span>
										{/if}
									</div>
									<div class="flex flex-col gap-1">
										{#if scope !== BASE}
											<label class="flex min-h-11 items-center gap-2 text-sm">
												<input
													type="checkbox"
													class="size-5"
													disabled={scopePreset !== null && !isOwner}
													bind:checked={edit.useBase}
													onchange={() => {
														if (edit.useBase) edit.value = fallback(key.key);
													}}
												/>
												{useLabel()}
											</label>
										{/if}
										{#if fieldKind(key) === 'select'}
											<select {id} class={input} disabled={locked} bind:value={edit.value}>
												{#if key.off_allowed}<option value="">off</option>{/if}
												{#each key.choices ?? [] as choice (choice)}
													<option value={choice}>{key.choice_labels?.[choice] ?? choice}</option>
												{/each}
											</select>
										{:else if fieldKind(key) === 'boolean'}
											<select {id} class={input} disabled={locked} bind:value={edit.value}>
												<option value="true">yes</option>
												<option value="false">no</option>
											</select>
										{:else if fieldKind(key) === 'long' && key.rule_options}
											<RulesBuilder
												{id}
												{input}
												options={key.rule_options}
												disabled={locked}
												bind:value={edit.value}
											/>
										{:else if fieldKind(key) === 'long'}
											<textarea
												{id}
												rows="4"
												spellcheck="false"
												class="{input} font-mono"
												disabled={locked}
												bind:value={edit.value}></textarea>
										{:else}
											<input
												{id}
												type="text"
												inputmode={fieldKind(key) === 'number' ? 'decimal' : 'text'}
												autocomplete="off"
												class={input}
												disabled={locked}
												bind:value={edit.value}
											/>
										{/if}
										<p class="text-xs text-muted">
											{key.help ?? ''}{#if hint(key)}
												<span class="block">{hint(key)}</span>{/if}{#if isMissing(key.key)}
												<span class="block text-loss"
													>{scope === BASE
														? 'Enter a value.'
														: `Enter a value, or tick ${useLabel()}.`}</span
												>{/if}{#if ownerLocked}
												<span class="block">{OWNER_ONLY}</span>{/if}
										</p>
									</div>
								</li>
							{/if}
						{/each}
					{/each}
				</ul>
			</div>

			<div class="flex flex-wrap items-center gap-3">
				<Button
					variant="primary"
					disabled={changes.length === 0 || previewing || blocked !== null}
					onclick={() => void runPreview()}
				>
					{previewing ? 'Checking...' : 'Preview'}
				</Button>
				<Button disabled={!previewFresh || saving} onclick={() => void save('none')}>Save</Button>
				{#if previewFresh && preview && needsRestart(preview)}
					<Button disabled={saving} onclick={() => void save('end')}>
						Save + restart at session end
					</Button>
					<Button variant="danger" disabled={saving} onclick={() => void save('now')}>
						Save + restart now
					</Button>
				{/if}
				<span class="text-sm text-muted" aria-live="polite">
					{blocked
						? blocked
						: changes.length === 0
							? 'No changes.'
							: previewFresh
								? `${changes.length} change(s) checked.`
								: 'Preview your changes before saving.'}
				</span>
			</div>

			{#if previewError}
				<Notice tone="error">{previewError}</Notice>
			{/if}

			{#if preview && previewFresh}
				<ConfigDiff {preview} costs lanes={live.lanes} keys={config.keys} />
			{/if}
		{/if}
	</div>
</Guard>
