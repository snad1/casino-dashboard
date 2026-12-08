import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { adminMe, controlMenu, operatorMe, stubApi, viewerMe, type Handler } from './stub';

const key = (over: Record<string, unknown>) => ({
	type: 'number',
	help: null,
	choices: null,
	min: null,
	max: null,
	off_allowed: false,
	format: null,
	default: null,
	live_reload: true,
	lane_overridable: true,
	owner_only: false,
	...over
});
const RULE_OPTIONS = {
	cond_types: ['sequence', 'profit', 'bet'],
	seq_modes: [
		{ key: 'every', label: 'Every N (total count)' },
		{ key: 'every_streak', label: 'Every N in streak (N, 2N, 3N...)' }
	],
	seq_triggers: ['win', 'loss', 'bet'],
	profit_fields: ['profit', 'loss', 'balance'],
	bet_fields: ['amount', 'number', 'winchance', 'payout'],
	ops: [
		{ key: 'gte', label: '>=' },
		{ key: 'lt', label: '<' }
	],
	actions: [
		{ key: 'reset_amount', label: 'Reset bet amount', value: false },
		{ key: 'increase_amount', label: 'Increase amount by %', value: true },
		{ key: 'stop', label: 'Stop betting', value: false }
	]
};
const CONFIG = {
	keys: [
		key({ key: 'max_loss', help: 'Stop after this loss', off_allowed: true }),
		key({ key: 'multiplier', live_reload: false, min: 1.01, max: 9900 }),
		key({ key: 'game', type: 'string', choices: ['dice', 'limbo'], lane_overridable: false }),
		key({ key: 'recurring', type: 'boolean' }),
		key({
			key: 'profit_increment_scope',
			type: 'string',
			choices: ['session', 'run'],
			live_reload: false
		}),
		key({ key: 'base_bet' }),
		key({
			key: 'custom_rules_text',
			type: 'string',
			format: 'rules',
			off_allowed: true,
			rule_options: RULE_OPTIONS
		})
	],
	lane_count: 2,
	lane_ids: [1, 2],
	override_lanes: { min: 2, max: 10 },
	split_choices: ['none', 'budget', 'bet', 'both'],
	lane_split: 'none',
	base: {
		max_loss: 0.02,
		multiplier: 2.01,
		game: 'dice',
		recurring: false,
		profit_increment_scope: 'session',
		base_bet: 0.00000001,
		custom_rules_text: ''
	},
	lanes: { '2': { multiplier: 3 } }
};
const row = (key: string, old: unknown, next: unknown, apply: string) => ({
	key,
	old,
	new: next,
	apply,
	removed: false
});
const LIVE_DIFF = { base: [row('max_loss', 0.02, 0.01, 'live')], lanes: {}, warnings: [] };
const RESTART_DIFF = {
	base: [],
	lanes: { '2': [row('multiplier', 3, 4, 'restart')] },
	warnings: ['multiplier applies after a restart']
};
const saved = { status: 200, json: { status: 'succeeded', exit_code: 0, job_id: null } };

interface Rig {
	posts: Array<{ path: string; body: unknown }>;
	socket: () => WebSocketRoute;
}

async function rig(page: Page, me: object, handlers: Record<string, Handler> = {}): Promise<Rig> {
	const posts: Rig['posts'] = [];
	page.on('request', (request) => {
		const path = new URL(request.url()).pathname.replace('/api', '');
		if (request.method() === 'POST' && /^\/wolfbet\/(config|control)\//.test(path)) {
			posts.push({ path, body: request.postDataJSON() });
		}
	});
	await stubApi(page, {
		'GET /auth/me': () => ({ status: 200, json: me }),
		'POST /ws-ticket': () => ({ status: 200, json: { ticket: 'one-time', expires_in: 30 } }),
		'GET /wolfbet/control': () => ({ status: 200, json: controlMenu }),
		'GET /wolfbet/config': () => ({ status: 200, json: CONFIG }),
		'POST /wolfbet/config/preview': () => ({ status: 200, json: LIVE_DIFF }),
		'POST /wolfbet/control/config_set': () => saved,
		...handlers
	});
	let socket: WebSocketRoute | null = null;
	await page.routeWebSocket(/\/ws\?ticket=/, (ws) => {
		socket = ws;
		ws.onMessage((raw) => {
			const message = JSON.parse(String(raw));
			if (message.op === 'subscribe' && message.topic === 'svc:wolfbet') {
				const lanes = { 1: { status: 'running', last_reload: null }, 2: { status: 'running' } };
				ws.send(JSON.stringify({ op: 'snapshot', topic: 'svc:wolfbet', lanes, tape: [] }));
			}
		});
	});
	return {
		posts,
		socket: () => {
			if (!socket) throw new Error('socket was never opened');
			return socket;
		}
	};
}

const reloadTick = (keys: string[]) =>
	JSON.stringify({
		op: 'tick',
		topic: 'svc:wolfbet',
		lanes: { 1: { last_reload: { ts_ms: 1_800_000_000_000, keys } } },
		candles: [],
		tape: []
	});

test('the form is built from the schema, with lane tabs that can use the base', async ({
	page
}) => {
	await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('max_loss')).toHaveValue('0.02');
	await expect(page.getByText('Stop after this loss')).toBeVisible();
	await expect(page.getByLabel('game')).toHaveValue('dice');
	await expect(page.getByLabel('game').getByRole('option')).toHaveText(['dice', 'limbo']);
	await expect(page.getByLabel('recurring')).toHaveValue('false');
	await expect(page.getByLabel('profit_increment_scope')).toHaveValue('session');
	await expect(page.getByLabel('lane_split')).toHaveValue('none');
	await expect(page.getByText('min 1.01, max 9900')).toBeVisible();
	const multiplierRow = page.getByRole('listitem').filter({ has: page.getByLabel('multiplier') });
	await expect(
		multiplierRow.getByText('Restarts each lane that uses it at its session end')
	).toBeVisible();
	const maxLossRow = page.getByRole('listitem').filter({ has: page.getByLabel('max_loss') });
	await expect(maxLossRow.getByText('Applies live')).toBeVisible();

	await page.getByRole('tab', { name: 'Lane 2' }).click();
	await expect(page.getByLabel('game')).toHaveCount(0);
	const laneMultiplier = page.getByRole('listitem').filter({ has: page.getByLabel('multiplier') });
	await expect(laneMultiplier.getByText('Restarts lane 2 at its session end')).toBeVisible();
	await expect(laneMultiplier.getByLabel('Use base')).not.toBeChecked();
	await expect(page.getByLabel('multiplier')).toHaveValue('3');
	await expect(page.getByLabel('max_loss')).toBeDisabled();
});

test('a change is previewed before it can be saved, then saved and confirmed by the reload', async ({
	page
}) => {
	const { posts, socket } = await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	const save = page.getByRole('button', { name: 'Save', exact: true });
	await expect(save).toBeDisabled();
	await page.getByLabel('max_loss').fill('0.01');
	await expect(save).toBeDisabled();
	await expect(page.getByText('Preview your changes before saving.')).toBeVisible();

	await page.getByRole('button', { name: 'Preview' }).click();
	const diff = page.getByRole('region', { name: 'Changes' });
	await expect(diff.getByRole('row').nth(1)).toContainText('max_loss0.020.01Applies live');
	await expect(save).toBeEnabled();
	await expect(page.getByRole('button', { name: 'Save + restart' })).toHaveCount(0);

	await save.click();
	const dialog = page.getByRole('dialog', { name: 'Save config?' });
	await expect(dialog).toBeVisible();
	await dialog.getByRole('button', { name: 'Save config' }).click();
	await expect(page.getByText('Save config: done.')).toBeVisible();
	socket().send(reloadTick(['max_loss']));
	await expect(page.getByText('Applied on lane 1: max_loss')).toBeVisible();

	const changes = { changes: [{ key: 'max_loss', value: '0.01', lane: null }] };
	expect(posts).toEqual([
		{ path: '/wolfbet/config/preview', body: changes },
		{ path: '/wolfbet/control/config_set', body: changes }
	]);
});

test('fields read by name under section headings, and a named choice saves its number', async ({
	page
}) => {
	const strategy = key({
		key: 'strategy_key',
		type: 'string',
		title: 'Strategy',
		group: 'Strategy',
		help: 'How the next bet is sized after a win or a loss',
		choices: ['1', '2', '7'],
		choice_labels: { '1': 'Flat Bet (1)', '2': 'Martingale (2)', '7': 'Delay Martingale (7)' }
	});
	const stops = key({ key: 'max_loss', title: 'Stop at loss', group: 'Stops', off_allowed: true });
	const named = { ...CONFIG, keys: [strategy, stops], base: { strategy_key: '1', max_loss: 0.02 } };
	const preview = { base: [row('strategy_key', '1', '2', 'restart')], lanes: {}, warnings: [] };
	const { posts } = await rig(page, operatorMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: named }),
		'POST /wolfbet/config/preview': () => ({ status: 200, json: preview })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByRole('heading', { name: 'Strategy', exact: true })).toBeVisible();
	await expect(page.getByRole('heading', { name: 'Stops', exact: true })).toBeVisible();
	const select = page.getByLabel('Strategy');
	await expect(select.getByRole('option')).toHaveText([
		'Flat Bet (1)',
		'Martingale (2)',
		'Delay Martingale (7)'
	]);
	await expect(page.getByText('strategy_key', { exact: true })).toBeVisible();

	await select.selectOption({ label: 'Martingale (2)' });
	await page.getByRole('button', { name: 'Preview' }).click();
	const diff = page.getByRole('region', { name: 'Changes' });
	await expect(diff.getByRole('row').nth(1)).toContainText('StrategyFlat Bet (1)Martingale (2)');
	expect(posts).toEqual([
		{
			path: '/wolfbet/config/preview',
			body: { changes: [{ key: 'strategy_key', value: '2', lane: null }] }
		}
	]);
});

test('editing after a preview asks for a new preview', async ({ page }) => {
	await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await page.getByLabel('max_loss').fill('0.01');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeEnabled();
	await page.getByLabel('max_loss').fill('0.03');
	await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled();
	await expect(page.getByRole('region', { name: 'Changes' })).toHaveCount(0);
});

test('no reload within 10 s shows a warning', async ({ page }) => {
	await page.clock.install();
	await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await page.getByLabel('max_loss').fill('0.01');
	await page.getByRole('button', { name: 'Preview' }).click();
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await page
		.getByRole('dialog', { name: 'Save config?' })
		.getByRole('button', { name: 'Save config' })
		.click();
	await expect(page.getByText('Save config: done.')).toBeVisible();
	await page.clock.runFor(10_500);
	await expect(page.getByText("No reload seen after 10 s. Check the bot's logs.")).toBeVisible();
});

test('a restart-only lane change restarts only that lane at its session end', async ({ page }) => {
	const { posts } = await rig(page, adminMe, {
		'POST /wolfbet/config/preview': () => ({ status: 200, json: RESTART_DIFF }),
		'POST /wolfbet/control/lane_restart_end': () => saved
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Lane 2' }).click();
	await page.getByLabel('multiplier').fill('4');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toContainText(
		'Restarts lane 2 at its session end'
	);
	await expect(page.getByText('multiplier applies after a restart')).toBeVisible();
	await page.getByRole('button', { name: 'Save + restart at session end' }).click();
	await page
		.getByRole('dialog', { name: 'Save config?' })
		.getByRole('button', { name: 'Save config' })
		.click();
	const restart = page.getByRole('dialog', { name: 'Restart lane 2 at its session end?' });
	await expect(restart).toBeVisible();
	await restart.getByRole('button', { name: 'Restart at session end' }).click();
	await expect(page.getByText('Saved. These changes apply after a restart.')).toBeVisible();
	await expect
		.poll(() => posts.map((p) => p.path))
		.toEqual([
			'/wolfbet/config/preview',
			'/wolfbet/control/config_set',
			'/wolfbet/control/lane_restart_end'
		]);
	expect(posts[1]?.body).toEqual({ changes: [{ key: 'multiplier', value: '4', lane: 2 }] });
	expect(posts[2]?.body).toEqual({ lane: 2 });
});

test('a restart-only base change restarts only the lanes that use it, never the service', async ({
	page
}) => {
	const { posts } = await rig(page, adminMe, {
		'POST /wolfbet/config/preview': () => ({
			status: 200,
			json: { base: [row('multiplier', 3, 4, 'restart')], lanes: {}, warnings: [] }
		}),
		'POST /wolfbet/control/lane_restart_end': () => saved
	});
	await page.goto('/wolfbet/config');
	await page.getByLabel('multiplier').fill('4');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toContainText(
		'Restarts each lane that uses it at its session end'
	);
	await page.getByRole('button', { name: 'Save + restart at session end' }).click();
	await page
		.getByRole('dialog', { name: 'Save config?' })
		.getByRole('button', { name: 'Save config' })
		.click();
	await page
		.getByRole('dialog', { name: 'Restart lane 1 at its session end?' })
		.getByRole('button', { name: 'Restart at session end' })
		.click();
	await expect
		.poll(() => posts.map((p) => [p.path, p.body]))
		.toEqual([
			['/wolfbet/config/preview', expect.anything()],
			['/wolfbet/control/config_set', expect.anything()],
			['/wolfbet/control/lane_restart_end', { lane: 1 }]
		]);
	expect(posts.some((p) => p.path === '/wolfbet/control/restart')).toBe(false);
});

test('a refused value shows the bot message and nothing is saved', async ({ page }) => {
	const { posts } = await rig(page, operatorMe, {
		'POST /wolfbet/config/preview': () => ({
			status: 422,
			json: { detail: 'Max loss must be a number' }
		})
	});
	await page.goto('/wolfbet/config');
	await page.getByLabel('max_loss').fill('abc');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByText('Max loss must be a number')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled();
	expect(posts.map((p) => p.path)).toEqual(['/wolfbet/config/preview']);
});

test('a viewer cannot open the editor', async ({ page }) => {
	await rig(page, viewerMe);
	await page.goto('/wolfbet/config');
	await expect(
		page.getByRole('heading', { name: "You don't have access to this page." })
	).toBeVisible();
	await expect(page.getByLabel('max_loss')).toHaveCount(0);
});

test('a pasted config fills the form, and only the preview sends it', async ({ page }) => {
	const { posts } = await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await page.getByText('Copy or paste settings').click();
	await page
		.getByLabel('Paste into Base')
		.fill(
			[
				'│ api_key    │ eyJ0eXAi...MWu8 (SET) │ API bearer token │',
				'│ currency   │ usdt   │ Betting currency │',
				'│ multiplier │ 2.5    │ Payout multiplier │',
				'│ max_loss   │ off    │ Stop when loss is this │',
				'│ recurring  │ on     │ Auto-restart cycle │',
				'Lanes: 2  split: budget'
			].join('\n')
		);
	await page.getByRole('button', { name: 'Fill form' }).click();
	await expect(page.getByText('Filled 4 fields.')).toBeVisible();
	await expect(
		page.getByText(/Not set: lanes .*api_key \(secret.*currency \(not editable here\)/)
	).toBeVisible();
	await expect(page.getByLabel('multiplier')).toHaveValue('2.5');
	await expect(page.getByLabel('max_loss')).toHaveValue('');
	await expect(page.getByLabel('recurring')).toHaveValue('true');
	await expect(page.getByLabel('lane_split')).toHaveValue('budget');
	await expect(page.getByLabel('Paste into Base')).toHaveValue('');
	expect(posts).toEqual([]);

	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	const [sent] = posts;
	expect(sent?.path).toBe('/wolfbet/config/preview');
	const keys = (sent?.body as { changes: Array<{ key: string }> }).changes.map((c) => c.key);
	expect(keys.sort()).toEqual(['lane_split', 'max_loss', 'multiplier', 'recurring']);
	expect(JSON.stringify(sent?.body)).not.toContain('eyJ0eXAi');
});

test('rules JSON typed on the JSON tab is sent as one line', async ({ page }) => {
	const { posts } = await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'JSON' }).click();
	const rules = page.getByLabel('custom_rules_text');
	await expect(rules).toHaveJSProperty('tagName', 'TEXTAREA');
	await rules.fill('[\n  {"cond_type": "sequence"}\n]');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	expect(posts[0]?.body).toEqual({
		changes: [{ key: 'custom_rules_text', value: '[ {"cond_type": "sequence"} ]', lane: null }]
	});
});

test('a rule built from the menus is sent as the bot saves it', async ({ page }) => {
	const { posts } = await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await page.getByRole('button', { name: 'Add rule' }).click();
	const rule = page.getByRole('list', { name: 'Rules' }).getByRole('listitem').first();
	await rule.getByLabel('Mode').selectOption('every_streak');
	await rule.getByLabel('N', { exact: true }).fill('3');
	await rule.getByLabel('N', { exact: true }).blur();
	await rule.getByLabel('Event').selectOption('loss');
	await expect(rule.getByLabel('Action value')).toHaveCount(0);
	await rule.getByLabel('Action', { exact: true }).selectOption('increase_amount');
	await rule.getByLabel('Action value').fill('100');
	await rule.getByLabel('Action value').blur();
	await expect(
		rule.getByText('1. Every streak of 3 loss(s) → Increase amount by % 100')
	).toBeVisible();
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	const [sent] = (posts[0]?.body as { changes: Array<{ value: string }> }).changes;
	expect(JSON.parse(sent?.value ?? '')).toEqual([
		{
			cond_type: 'sequence',
			cond_field: '',
			cond_mode: 'every_streak',
			cond_value: 3,
			cond_trigger: 'loss',
			action: 'increase_amount',
			action_value: 100,
			description: 'Every streak of 3 loss(s) → Increase amount by % 100'
		}
	]);
});

test('broken rules JSON blocks Preview until it is fixed', async ({ page }) => {
	const { posts } = await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'JSON' }).click();
	await page.getByLabel('custom_rules_text').fill('[{"cond_type": ');
	await expect(page.getByText('Not valid rules JSON.')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Preview' })).toBeDisabled();
	await expect(page.getByText('Fix the rules JSON before Preview.')).toBeVisible();
	await page.getByLabel('custom_rules_text').fill('');
	await expect(page.getByRole('button', { name: 'Preview' })).toBeDisabled();
	expect(posts).toEqual([]);
});

test('a tiny base bet reads as a decimal and is not a change', async ({ page }) => {
	await rig(page, operatorMe);
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('base_bet')).toHaveValue('0.00000001');
	await expect(page.getByText('No changes.')).toBeVisible();
});

test('a lane card link opens that lane tab', async ({ page }) => {
	await rig(page, operatorMe);
	await page.goto('/wolfbet/config?tab=2');
	await expect(page.getByRole('tab', { name: 'Lane 2' })).toHaveAttribute('aria-selected', 'true');
	await page.goto('/wolfbet/config?tab=9');
	await expect(page.getByRole('tab', { name: 'Base' })).toHaveAttribute('aria-selected', 'true');
});

const WITH_REFS = {
	...CONFIG,
	keys: [
		...CONFIG.keys,
		key({ key: 'key_ref', type: 'string', format: 'vault_id', live_reload: false }),
		key({
			key: 'proxy_ref',
			type: 'string',
			format: 'vault_id',
			off_allowed: true,
			live_reload: false
		})
	],
	base: { ...CONFIG.base, key_ref: 'default', proxy_ref: null }
};
const vaultRow = (id: string, kind: string) => ({
	id,
	label: id,
	kind,
	last4: '0000',
	owner_user_id: null,
	created_at: '2026-11-24T10:00:00+00:00',
	rotated_at: null,
	used_by_lanes: []
});

test('a lane picks its key and proxy from the vault when the user manages keys', async ({
	page
}) => {
	await rig(page, adminMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_REFS }),
		'GET /wolfbet/keys': () => ({
			status: 200,
			json: {
				keys: [
					vaultRow('default', 'key'),
					vaultRow('friend-a', 'key'),
					vaultRow('friend-proxy', 'proxy')
				]
			}
		})
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Lane 2' }).click();
	await expect(page.getByLabel('key_ref').getByRole('option')).toHaveText(['default', 'friend-a']);
	await expect(page.getByLabel('proxy_ref').getByRole('option')).toHaveText([
		'off',
		'friend-proxy'
	]);
});

test('without key rights the refs stay text fields', async ({ page }) => {
	await rig(page, operatorMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_REFS })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByRole('textbox', { name: 'key_ref' })).toHaveValue('default');
});

const WITH_OWNER_KEYS = {
	...CONFIG,
	keys: [
		...CONFIG.keys,
		key({ key: 'purge_days', type: 'integer', lane_overridable: false, owner_only: true }),
		key({ key: 'currency', type: 'string', live_reload: false, owner_only: true })
	],
	base: { ...CONFIG.base, purge_days: 3, currency: 'btc' }
};

test('settings every lane shares are read-only on the base tab except for the owner', async ({
	page
}) => {
	await rig(page, adminMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_OWNER_KEYS })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('purge_days')).toBeDisabled();
	await expect(page.getByLabel('currency')).toBeDisabled();
	const purge = page.getByRole('listitem').filter({ has: page.getByLabel('purge_days') });
	await expect(purge.getByText('Only the owner can change this.')).toBeVisible();
	await expect(page.getByLabel('max_loss')).toBeEnabled();

	await page.getByRole('tab', { name: 'Lane 2' }).click();
	const laneCurrency = page.getByRole('listitem').filter({ has: page.getByLabel('currency') });
	await laneCurrency.getByLabel('Use base').uncheck();
	await expect(page.getByLabel('currency')).toBeEnabled();
});

test('the owner edits the settings every lane shares', async ({ page }) => {
	const ownerMe = {
		...adminMe,
		email: 'owner@example.test',
		roles: [{ service: null, role: 'owner' }]
	};
	await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_OWNER_KEYS })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('purge_days')).toBeEnabled();
	await expect(page.getByText('Only the owner can change this.')).toHaveCount(0);
});

const ownerMe = { ...adminMe, roles: [{ service: null, role: 'owner' }] };
const WITH_PRESETS = {
	...CONFIG,
	presets: { gale: { multiplier: 4 } },
	lane_presets: { '2': 'gale' }
};

test('the owner makes a preset and moves lanes 1 and 2 onto it', async ({ page }) => {
	const preview = {
		base: [],
		lanes: {
			'1': [row('preset', null, 'dice-2gale', 'restart')],
			'2': [row('preset', 'gale', 'dice-2gale', 'restart')]
		},
		presets: { 'dice-2gale': [row('multiplier', null, 5, 'restart')] },
		warnings: []
	};
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS }),
		'POST /wolfbet/config/preview': () => ({ status: 200, json: preview })
	});
	await page.goto('/wolfbet/config');
	await page.getByLabel('New preset name').fill('Bad Name');
	await expect(page.getByText('Use a-z, 0-9, _ or -')).toBeVisible();
	await page.getByLabel('New preset name').fill('dice-2gale');
	await page.getByLabel('Start from').selectOption({ label: 'Nothing (follows Base)' });
	await page.getByRole('button', { name: 'New preset' }).click();
	await expect(page.getByRole('tab', { name: 'Preset dice-2gale' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	const multiplier = page.getByRole('listitem').filter({ has: page.getByLabel('multiplier') });
	await expect(multiplier.getByLabel('Not set in preset')).toBeChecked();
	await multiplier.getByLabel('Not set in preset').uncheck();
	await page.getByLabel('multiplier').fill('5');
	await page.getByLabel('Lane 1', { exact: true }).selectOption({ label: 'Preset dice-2gale' });
	await page.getByLabel('Lane 2', { exact: true }).selectOption({ label: 'Preset dice-2gale' });

	await page.getByRole('button', { name: 'Preview' }).click();
	const diff = page.getByRole('region', { name: 'Changes' });
	await expect(diff.getByRole('row').nth(1)).toContainText('Lane 1Config sourceBasedice-2gale');
	await expect(diff.getByRole('row').nth(2)).toContainText('Lane 2Config sourcegaledice-2gale');
	await expect(diff.getByRole('row').nth(3)).toContainText(
		'Preset dice-2galemultiplier5Restarts each lane on this preset at its session end'
	);
	expect(posts).toEqual([
		{
			path: '/wolfbet/config/preview',
			body: {
				changes: [
					{ key: 'multiplier', value: '5', preset: 'dice-2gale' },
					{ key: 'preset', value: 'dice-2gale', lane: 1 },
					{ key: 'preset', value: 'dice-2gale', lane: 2 }
				]
			}
		}
	]);
});

test('a lane on a preset reads its values and falls back to the preset', async ({ page }) => {
	const onPreset = { ...WITH_PRESETS, lanes: { '2': { max_loss: 0.5 } } };
	await rig(page, ownerMe, { 'GET /wolfbet/config': () => ({ status: 200, json: onPreset }) });
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Lane 2' }).click();
	const multiplier = page.getByRole('listitem').filter({ has: page.getByLabel('multiplier') });
	await expect(multiplier.getByLabel('Use preset')).toBeChecked();
	await expect(page.getByLabel('multiplier')).toHaveValue('4');
	const maxLoss = page.getByRole('listitem').filter({ has: page.getByLabel('max_loss') });
	await maxLoss.getByLabel('Use preset').check();
	await expect(page.getByLabel('max_loss')).toHaveValue('0.02');
});

test('lane 1 has its own tab with values on top of its preset', async ({ page }) => {
	const laneOne = {
		...WITH_PRESETS,
		override_lanes: { min: 1, max: 10 },
		lane_presets: { '1': 'gale' },
		lanes: { '1': { max_loss: 0.5 } }
	};
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: laneOne })
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Lane 1', exact: true }).click();
	const multiplier = page.getByRole('listitem').filter({ has: page.getByLabel('multiplier') });
	await expect(multiplier.getByLabel('Use preset')).toBeChecked();
	await expect(page.getByLabel('multiplier')).toHaveValue('4');
	await multiplier.getByLabel('Use preset').uncheck();
	await page.getByLabel('multiplier').fill('6');
	const maxLoss = page.getByRole('listitem').filter({ has: page.getByLabel('max_loss') });
	await expect(page.getByLabel('max_loss')).toHaveValue('0.5');
	await maxLoss.getByLabel('Use preset').check();
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect
		.poll(() => posts[0]?.body)
		.toEqual({
			changes: [
				{ key: 'max_loss', value: 'default', lane: 1 },
				{ key: 'multiplier', value: '6', lane: 1 }
			]
		});
});

test('a preset a lane still uses cannot be deleted', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS })
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	const remove = page.getByRole('button', { name: 'Delete preset' });
	await expect(remove).toBeDisabled();
	await expect(page.getByRole('tabpanel').getByText('Used by Lane 2')).toBeVisible();

	await page.getByLabel('Lane 2', { exact: true }).selectOption({ label: 'Base' });
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	await remove.click();
	await expect(page.getByRole('tab', { name: 'Preset gale' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Preview' }).click();
	expect(posts[0]?.body).toEqual({
		changes: [
			{ key: 'preset', value: 'default', lane: 2 },
			{ key: 'preset', value: 'delete', preset: 'gale' }
		]
	});
});

test('saved presets are listed with their lanes and Edit opens one to change', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS }),
		'POST /wolfbet/config/preview': () => ({
			status: 200,
			json: {
				base: [],
				lanes: {},
				presets: { gale: [row('multiplier', 4, 6, 'restart')] },
				warnings: []
			}
		})
	});
	await page.goto('/wolfbet/config');
	const saved = page.getByRole('list', { name: 'Saved presets' });
	await expect(saved.getByRole('listitem')).toHaveText(/Preset gale\s*Used by Lane 2/);
	await expect(page.getByRole('tablist', { name: 'Presets' }).getByRole('tab')).toHaveText(
		'Preset gale'
	);
	await saved.getByRole('button', { name: 'Edit Preset gale' }).click();
	await expect(page.getByRole('tab', { name: 'Preset gale' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await expect(page.getByRole('tabpanel')).toBeFocused();
	await page.getByLabel('multiplier').fill('6');
	await page.getByRole('button', { name: 'Preview' }).click();
	expect(posts[0]?.body).toEqual({ changes: [{ key: 'multiplier', value: '6', preset: 'gale' }] });
});

test('only the owner changes presets and which preset a lane runs from', async ({ page }) => {
	await rig(page, operatorMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('New preset name')).toBeDisabled();
	await expect(page.getByLabel('Lane 1', { exact: true })).toBeDisabled();
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	await expect(page.getByLabel('multiplier')).toBeDisabled();
	await expect(page.getByRole('button', { name: 'Delete preset' })).toBeDisabled();
});

test('a base bet too small to grow shows the bot refusal', async ({ page }) => {
	const refusal =
		"Martingale can't grow: 0.00000001 × 1.26 rounds back to 0.00000001. Use a base bet of at least 0.00000002, or a larger loss mult.";
	await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS }),
		'POST /wolfbet/config/preview': () => ({ status: 422, json: { detail: refusal } })
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	const base = page.getByRole('listitem').filter({ has: page.getByLabel('base_bet') });
	await base.getByLabel('Not set in preset').uncheck();
	await page.getByLabel('base_bet').fill('0.00000001');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByText(refusal)).toBeVisible();
	await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled();
});

const previewBody = (posts: Rig['posts']) =>
	(posts[0]?.body as { changes: Array<Record<string, unknown>> }).changes;

test('a new preset starts as a copy of Base and saves every copied value', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('Start from')).toHaveValue('base');
	await page.getByLabel('New preset name').fill('copy');
	await page.getByRole('button', { name: 'New preset' }).click();
	const multiplier = page.getByRole('listitem').filter({ has: page.getByLabel('multiplier') });
	await expect(multiplier.getByLabel('Not set in preset')).not.toBeChecked();
	await expect(page.getByLabel('multiplier')).toHaveValue('2.01');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	expect(previewBody(posts)).toEqual([
		{ key: 'max_loss', value: '0.02', preset: 'copy' },
		{ key: 'multiplier', value: '2.01', preset: 'copy' },
		{ key: 'recurring', value: 'false', preset: 'copy' },
		{ key: 'profit_increment_scope', value: 'session', preset: 'copy' },
		{ key: 'base_bet', value: '0.00000001', preset: 'copy' }
	]);
});

test('a duplicated preset keeps its values and saves only under the new name', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS })
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	await page.getByLabel('Duplicate as').fill('gale');
	await expect(page.getByText('A preset with this name already exists.')).toBeVisible();
	await page.getByLabel('Duplicate as').fill('gale-3');
	await page.getByRole('button', { name: 'Duplicate' }).click();
	await expect(page.getByRole('tab', { name: 'Preset gale-3' })).toHaveAttribute(
		'aria-selected',
		'true'
	);
	await expect(page.getByLabel('multiplier')).toHaveValue('4');
	await page.getByLabel('multiplier').fill('5');
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	expect(previewBody(posts)).toEqual([{ key: 'multiplier', value: '5', preset: 'gale-3' }]);
});

test('a tab copies out as text and takes pasted JSON as its own values', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS })
	});
	await page.goto('/wolfbet/config');
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	await page.getByText('Copy or paste settings').click();
	await expect(page.getByLabel('Preset gale as text')).toHaveValue('multiplier=4');
	await page.getByLabel('Paste into Preset gale').fill('{"recurring": true, "max_loss": 0.4}');
	await page.getByRole('button', { name: 'Fill form' }).click();
	await expect(page.getByText('Filled 2 fields.')).toBeVisible();
	const recurring = page.getByRole('listitem').filter({ has: page.getByLabel('recurring') });
	await expect(recurring.getByLabel('Not set in preset')).not.toBeChecked();
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	expect(previewBody(posts)).toEqual([
		{ key: 'max_loss', value: '0.4', preset: 'gale' },
		{ key: 'recurring', value: 'true', preset: 'gale' }
	]);
});

test('an empty preset or an empty value says what is missing before Preview', async ({ page }) => {
	await rig(page, ownerMe, { 'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS }) });
	await page.goto('/wolfbet/config');
	await page.getByLabel('New preset name').fill('blank');
	await page.getByLabel('Start from').selectOption({ label: 'Nothing (follows Base)' });
	await page.getByRole('button', { name: 'New preset' }).click();
	const preview = page.getByRole('button', { name: 'Preview' });
	await expect(page.getByText(/A preset needs at least one setting/)).toBeVisible();
	await expect(preview).toBeDisabled();

	const base = page.getByRole('listitem').filter({ has: page.getByLabel('base_bet') });
	await base.getByLabel('Not set in preset').uncheck();
	await page.getByLabel('base_bet').fill('');
	await expect(base.getByText('Enter a value, or tick Not set in preset.')).toBeVisible();
	await expect(preview).toBeDisabled();
	await page.getByLabel('base_bet').fill('0.00000002');
	await expect(preview).toBeEnabled();
});

test('only the owner copies, duplicates or pastes into a preset', async ({ page }) => {
	await rig(page, operatorMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: WITH_PRESETS })
	});
	await page.goto('/wolfbet/config');
	await expect(page.getByLabel('Start from')).toBeDisabled();
	await page.getByRole('tab', { name: 'Preset gale' }).click();
	await expect(page.getByLabel('Duplicate as')).toBeDisabled();
	await page.getByText('Copy or paste settings').click();
	await expect(page.getByLabel('Paste into Preset gale')).toBeDisabled();
	await expect(page.getByLabel('Preset gale as text')).toHaveValue('multiplier=4');
});

const manyKeys = (count: number) => ({
	...WITH_PRESETS,
	keys: Array.from({ length: count }, (_, i) => key({ key: `field_${i}` })),
	base: Object.fromEntries(Array.from({ length: count }, (_, i) => [`field_${i}`, i + 1])),
	lanes: {},
	presets: {},
	lane_presets: {}
});

test('a preset copied with every field previews in one save', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: manyKeys(44) })
	});
	await page.goto('/wolfbet/config');
	await page.getByLabel('New preset name').fill('dicex5');
	await page.getByRole('button', { name: 'New preset' }).click();
	await page.getByRole('button', { name: 'Preview' }).click();
	await expect(page.getByRole('region', { name: 'Changes' })).toBeVisible();
	expect(previewBody(posts)).toHaveLength(44);
});

test('a save past the cap says so and is not sent', async ({ page }) => {
	const { posts } = await rig(page, ownerMe, {
		'GET /wolfbet/config': () => ({ status: 200, json: manyKeys(130) })
	});
	await page.goto('/wolfbet/config');
	await page.getByLabel('New preset name').fill('huge');
	await page.getByRole('button', { name: 'New preset' }).click();
	await expect(
		page.getByText('Too many changes for one save (130 of 128)', { exact: false })
	).toBeVisible();
	await expect(page.getByRole('button', { name: 'Preview' })).toBeDisabled();
	expect(posts).toEqual([]);
});
