import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import {
	appliedSince,
	BASE,
	costLabel,
	CONFIG_CHANGES_MAX,
	changesFrom,
	choiceLabel,
	copyValues,
	emptyPresets,
	exportText,
	missingValues,
	presetEdits,
	current,
	display,
	fieldGroups,
	fieldKind,
	fieldTitle,
	inherited,
	initialEdits,
	laneScopes,
	needsRestart,
	restartPlan,
	parsePasted,
	pendingText,
	presetScope,
	reloadMarks,
	type ConfigKey,
	type ConfigOut,
	type Preview
} from './config';

const key = (over: Partial<ConfigKey>): ConfigKey => ({
	key: 'k',
	type: 'number',
	off_allowed: false,
	live_reload: true,
	lane_overridable: true,
	owner_only: false,
	...over
});
const CONFIG: ConfigOut = {
	keys: [
		key({ key: 'max_loss', off_allowed: true }),
		key({ key: 'multiplier', live_reload: false }),
		key({ key: 'game', type: 'string', choices: ['dice', 'limbo'], lane_overridable: false }),
		key({ key: 'recurring', type: 'boolean' }),
		key({ key: 'streak_delay_win', type: 'string', format: 'N:X' })
	],
	lane_count: 3,
	lane_ids: [1, 2, 3],
	override_lanes: { min: 2, max: 10 },
	split_choices: ['none', 'budget'],
	lane_split: 'none',
	base: {
		max_loss: 0.02,
		multiplier: 2.01,
		game: 'dice',
		recurring: false,
		streak_delay_win: [3, 1.5]
	},
	lanes: { '2': { multiplier: 3 } },
	pending: {},
	rollout: {},
	presets: null,
	lane_presets: {}
};

describe('fields from the schema', () => {
	it('picks an input per key type', () => {
		expect(CONFIG.keys.map(fieldKind)).toEqual(['number', 'number', 'select', 'boolean', 'text']);
		expect(fieldKind(key({ type: 'string', format: 'rules' }))).toBe('long');
	});

	it('sends a rules textarea as one line', () => {
		const config = { ...CONFIG, keys: [key({ key: 'custom_rules_text', type: 'string' })] };
		const edits = { [BASE]: { custom_rules_text: { value: '[\n  {"n": 3}\n]', useBase: false } } };
		expect(changesFrom(config, edits)).toEqual([
			{ key: 'custom_rules_text', value: '[ {"n": 3} ]', lane: null }
		]);
	});

	it('shows saved values as form text, lanes falling back to the base', () => {
		expect(display(null)).toBe('');
		expect(display([3, 1.5])).toBe('3:1.5');
		expect(display(1e-8)).toBe('0.00000001');
		expect(display([3, 1e-8])).toBe('3:0.00000001');
		expect(current(CONFIG, BASE, 'streak_delay_win')).toBe('3:1.5');
		expect(current(CONFIG, '2', 'multiplier')).toBe('3');
		expect(current(CONFIG, '3', 'multiplier')).toBe('2.01');
		expect(current(CONFIG, BASE, 'lane_split')).toBe('none');
	});

	it('offers only overridable keys on a lane tab', () => {
		expect(Object.keys(initialEdits(CONFIG, '2'))).not.toContain('game');
		expect(initialEdits(CONFIG, '2').multiplier).toEqual({ value: '3', useBase: false });
		expect(initialEdits(CONFIG, '3').multiplier).toEqual({ value: '2.01', useBase: true });
		expect(Object.keys(initialEdits(CONFIG, BASE))).toContain('lane_split');
	});
});

describe('changesFrom', () => {
	it('sends only what differs, with off and default spelled out', () => {
		const edits = {
			[BASE]: {
				...initialEdits(CONFIG, BASE),
				max_loss: { value: '', useBase: true },
				recurring: { value: 'true', useBase: true },
				lane_split: { value: 'budget', useBase: true }
			},
			'2': { ...initialEdits(CONFIG, '2'), multiplier: { value: '3', useBase: true } },
			'3': { ...initialEdits(CONFIG, '3'), multiplier: { value: '4 ', useBase: false } }
		};
		expect(changesFrom(CONFIG, edits)).toEqual([
			{ key: 'max_loss', value: 'off', lane: null },
			{ key: 'recurring', value: 'true', lane: null },
			{ key: 'lane_split', value: 'budget', lane: null },
			{ key: 'multiplier', value: 'default', lane: 2 },
			{ key: 'multiplier', value: '4', lane: 3 }
		]);
	});

	it('is empty when nothing changed', () => {
		const edits = { [BASE]: initialEdits(CONFIG, BASE), '2': initialEdits(CONFIG, '2') };
		expect(changesFrom(CONFIG, edits)).toEqual([]);
	});
});

describe('preview and reload', () => {
	const row = (apply: 'live' | 'restart') => ({ key: 'k', old: 1, new: 2, apply, removed: false });

	it('flags a restart when any row needs one', () => {
		const preview: Preview = { base: [row('live')], lanes: {}, presets: {}, warnings: [] };
		expect(needsRestart(preview)).toBe(false);
		expect(needsRestart({ ...preview, lanes: { '2': [row('restart')] } })).toBe(true);
	});

	it('names what each change costs', () => {
		expect(costLabel('live', BASE)).toBe('Applies live');
		expect(costLabel('live', '3')).toBe('Applies live');
		expect(costLabel('restart', '3')).toBe('Restarts lane 3 at its session end');
		expect(costLabel('restart', BASE)).toBe('Restarts each lane that uses it at its session end');
	});

	it('restarts only the lanes a change affects, never the whole service', () => {
		const config = {
			lane_ids: [1, 5, 6, 7],
			lanes: { '6': { balance_goal: 9 } },
			presets: null,
			lane_presets: {}
		};
		const lanes = { '7': [row('restart')], '5': [row('live')] };
		expect(restartPlan({ base: [row('live')], lanes, presets: {}, warnings: [] }, config)).toEqual([
			7
		]);
		const base = [{ ...row('restart'), key: 'balance_goal' }];
		expect(restartPlan({ base, lanes: {}, presets: {}, warnings: [] }, config)).toEqual([1, 5, 7]);
		expect(restartPlan({ base, lanes, presets: {}, warnings: [] }, config)).toEqual([1, 5, 7]);
		expect(
			restartPlan({ base: [row('live')], lanes: {}, presets: {}, warnings: [] }, config)
		).toEqual([]);
	});

	it('builds lane tabs from the real lane ids', () => {
		expect(laneScopes([7, 1, 5, 6], { min: 2, max: 10 })).toEqual(['5', '6', '7']);
		expect(laneScopes([1], { min: 2, max: 10 })).toEqual([]);
		expect(laneScopes([2, 12], { min: 2, max: 10 })).toEqual(['2']);
	});

	it('reports only reloads that came after the save', () => {
		const before = { 1: { last_reload: { ts_ms: 5, keys: ['old'] } }, 2: {} };
		const marks = reloadMarks(before);
		expect(appliedSince(before, marks)).toEqual([]);
		const after = { ...before, 1: { last_reload: { ts_ms: 9, keys: ['max_loss'] } } };
		expect(appliedSince(after, marks)).toEqual([{ lane: 1, keys: ['max_loss'] }]);
	});
});

describe('pendingText', () => {
	it('lists each waiting key as running -> saved', () => {
		expect(
			pendingText([
				{ key: 'multiplier', running: 3, saved: 4 },
				{ key: 'streak_delay_win', running: [3, 1.5], saved: null }
			])
		).toBe('multiplier 3 -> 4, streak_delay_win 3:1.5 -> ');
	});

	it('names a coded value when the key gives its names', () => {
		const strategy = key({
			key: 'strategy_key',
			type: 'string',
			choices: ['2', '7'],
			choice_labels: { '2': 'Martingale (2)', '7': 'Delay Martingale (7)' }
		});
		expect(pendingText([{ key: 'strategy_key', running: '2', saved: '7' }], [strategy])).toBe(
			'strategy_key Martingale (2) -> Delay Martingale (7)'
		);
	});
});

describe('field names', () => {
	const strategy = key({
		key: 'strategy_key',
		type: 'string',
		title: 'Strategy',
		group: 'Strategy',
		choices: ['1', '2'],
		choice_labels: { '1': 'Flat Bet (1)', '2': 'Martingale (2)' }
	});

	it('reads a coded value by name, and any other value as it is', () => {
		expect(choiceLabel([strategy], 'strategy_key', '2')).toBe('Martingale (2)');
		expect(choiceLabel([strategy], 'strategy_key', '9')).toBe('9');
		expect(choiceLabel([strategy], 'max_loss', 0.5)).toBe('0.5');
		expect(choiceLabel([], 'strategy_key', '2')).toBe('2');
	});

	it('uses the plain title, or the key for a bot that sends none', () => {
		expect(fieldTitle(strategy)).toBe('Strategy');
		expect(fieldTitle(key({ key: 'max_loss' }))).toBe('max_loss');
	});

	it('groups consecutive keys by section and keeps unsectioned keys together', () => {
		const keys = [
			strategy,
			key({ key: 'loss_mult', group: 'Strategy' }),
			key({ key: 'max_loss', group: 'Stops' }),
			key({ key: 'other' })
		];
		expect(fieldGroups(keys).map((g) => [g.title, g.keys.map((k) => k.key)])).toEqual([
			['Strategy', ['strategy_key', 'loss_mult']],
			['Stops', ['max_loss']],
			[null, ['other']]
		]);
		expect(fieldGroups([key({ key: 'a' }), key({ key: 'b' })])).toHaveLength(1);
	});
});

describe('parsePasted', () => {
	const SHOW = [
		'┏━━━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━━━━━━┓',
		'┃ Field     ┃ Value       ┃ Description ┃',
		'│ api_key   │ eyJ0eXAi...MWu8 (SET) │ API bearer token (set via WOLFBET_API_KEY env │',
		'│           │             │ var)        │',
		'│ currency  │ usdt        │ Betting currency │',
		'│ multiplier │ 2          │ Payout multiplier │',
		'│ max_loss  │ off         │ Stop when loss ≥ this │',
		'│ recurring │ on          │ Auto-restart cycle │',
		'│ game      │ limbo       │ Game        │',
		'│ custom_rules_text │ [{"cond_type": "sequence", │ Rule-Based custom rules │',
		'│           │ "cond_mode":... │             │',
		'└───────────┴─────────────┴─────────────┘',
		'',
		'Lanes: 2  split: budget  (every lane uses the full base bet, no lane budget)'
	].join('\n');

	it('fills the editable keys from a config-show table', () => {
		const out = parsePasted(SHOW, CONFIG.keys);
		expect(out.values).toEqual({
			multiplier: '2',
			max_loss: '',
			recurring: 'true',
			game: 'limbo',
			lane_split: 'budget'
		});
		expect(out.skipped).toEqual([
			{ key: 'lanes', reason: 'set it on the Lanes page' },
			{ key: 'api_key', reason: "secret: stays in the bot's .env" },
			{ key: 'currency', reason: 'not editable here' },
			{ key: 'custom_rules_text', reason: 'value is cut off; type it in' }
		]);
	});

	it('drops the live note after a bumped base bet', () => {
		const keys = [key({ key: 'base_bet' })];
		const row = '│ base_bet │ 0.00000388  (live 0.00000505, +117 bumps) │ Base bet amount │';
		expect(parsePasted(row, keys).values).toEqual({ base_bet: '0.00000388' });
	});

	it('clears a direct proxy and skips a shown one, whose password is masked', () => {
		const keys = [key({ key: 'proxy', type: 'string', format: 'url', off_allowed: true })];
		expect(parsePasted('│ proxy │ direct │ Proxy URL │', keys).values).toEqual({ proxy: '' });
		const shown = parsePasted('proxy=socks5://host:1080', keys);
		expect(shown).toEqual({
			values: {},
			skipped: [{ key: 'proxy', reason: 'shown without its password; type it in' }]
		});
	});

	it('reads key=value and key: value lines', () => {
		const out = parsePasted(
			'multiplier=2.5\nrecurring: no\nmax_loss = 0.01\napi_key=x',
			CONFIG.keys
		);
		expect(out.values).toEqual({ multiplier: '2.5', recurring: 'false', max_loss: '0.01' });
		expect(out.skipped.map((s) => s.key)).toEqual(['api_key']);
	});

	it('says where the keys the form leaves out are set', () => {
		expect(
			parsePasted('lanes=2\nbet_value=50.49\nstrategy=Martingale', CONFIG.keys).skipped
		).toEqual([
			{ key: 'lanes', reason: 'set it on the Lanes page' },
			{ key: 'bet_value', reason: 'worked out from multiplier and rule' },
			{ key: 'strategy', reason: 'set by strategy_key' }
		]);
	});
});

describe('presets', () => {
	const PRESETS: ConfigOut = {
		...CONFIG,
		presets: { gale: { multiplier: 4, max_loss: 0.5 } },
		lane_presets: { '1': 'gale', '3': 'gale' }
	};
	const scope = presetScope('gale');

	it('reads a lane on a preset from the preset, then Base for what the preset leaves out', () => {
		expect(current(PRESETS, '3', 'multiplier')).toBe('4');
		expect(inherited(PRESETS, '3', 'recurring')).toBe('false');
		expect(current(PRESETS, '2', 'multiplier')).toBe('3');
		expect(initialEdits(PRESETS, '3')['multiplier']).toEqual({ value: '4', useBase: true });
	});

	it('edits a preset field and drops one the preset no longer sets', () => {
		const edits = { [scope]: initialEdits(PRESETS, scope) };
		const own = edits[scope] ?? {};
		own['multiplier'] = { value: '5', useBase: false };
		own['max_loss'] = { value: '', useBase: true };
		expect(changesFrom(PRESETS, edits)).toEqual([
			{ key: 'max_loss', value: 'default', preset: 'gale' },
			{ key: 'multiplier', value: '5', preset: 'gale' }
		]);
	});

	it('sets a field in a new preset even when it equals Base', () => {
		const fresh = presetScope('fresh');
		const edits = { [fresh]: initialEdits(PRESETS, fresh) };
		const own = edits[fresh] ?? {};
		own['multiplier'] = { value: '2.01', useBase: false };
		expect(changesFrom(PRESETS, edits)).toEqual([
			{ key: 'multiplier', value: '2.01', preset: 'fresh' }
		]);
	});

	it('moves lanes between Base and presets, lane 1 included, and deletes a preset', () => {
		const plan = { sources: { '1': '', '2': 'gale', '3': 'gale' }, deleted: ['gale'] };
		const edits = { [scope]: initialEdits(PRESETS, scope) };
		const own = edits[scope] ?? {};
		own['multiplier'] = { value: '9', useBase: false };
		expect(changesFrom(PRESETS, edits, plan)).toEqual([
			{ key: 'preset', value: 'default', lane: 1 },
			{ key: 'preset', value: 'gale', lane: 2 },
			{ key: 'preset', value: 'delete', preset: 'gale' }
		]);
	});

	it('restarts a lane for a base key only when neither its preset nor itself sets it', () => {
		const row = { key: 'multiplier', old: 1, new: 2, apply: 'restart' as const, removed: false };
		const preview: Preview = { base: [row], lanes: {}, presets: {}, warnings: [] };
		expect(restartPlan(preview, PRESETS)).toEqual([]);
		const free: Preview = { ...preview, base: [{ ...row, key: 'recurring' }] };
		expect(restartPlan(free, PRESETS)).toEqual([1, 2, 3]);
		expect(costLabel('restart', scope)).toBe(
			'Restarts each lane on this preset at its session end'
		);
	});
});

describe('making presets from copies', () => {
	const WITH_PROXY: ConfigOut = {
		...CONFIG,
		keys: [...CONFIG.keys, key({ key: 'proxy', type: 'string', off_allowed: true })],
		base: { ...CONFIG.base, proxy: 'http://user:secret@host:1' },
		presets: { gale: { multiplier: 4, recurring: true } },
		lane_presets: { '3': 'gale' },
		lanes: { '2': { multiplier: 3 }, '3': { max_loss: 0.5 } }
	};

	it('copies Base as every lane setting with a value, never the proxy', () => {
		expect(copyValues(WITH_PROXY, BASE)).toEqual({
			max_loss: '0.02',
			multiplier: '2.01',
			recurring: 'false',
			streak_delay_win: '3:1.5'
		});
	});

	it('copies a lane as what it changes from Base, and a preset as its own values', () => {
		expect(copyValues(WITH_PROXY, '3')).toEqual({
			multiplier: '4',
			recurring: 'true',
			max_loss: '0.5'
		});
		expect(copyValues(WITH_PROXY, '2')).toEqual({ multiplier: '3' });
		expect(copyValues(WITH_PROXY, presetScope('gale'))).toEqual({
			multiplier: '4',
			recurring: 'true'
		});
	});

	it('saves a copy of Base as a new preset holding every copied value', () => {
		const fresh = presetScope('copy');
		const edits = { [fresh]: presetEdits(WITH_PROXY, fresh, copyValues(WITH_PROXY, BASE)) };
		expect(changesFrom(WITH_PROXY, edits)).toEqual([
			{ key: 'max_loss', value: '0.02', preset: 'copy' },
			{ key: 'multiplier', value: '2.01', preset: 'copy' },
			{ key: 'recurring', value: 'false', preset: 'copy' },
			{ key: 'streak_delay_win', value: '3:1.5', preset: 'copy' }
		]);
		expect(emptyPresets(edits, { sources: {}, deleted: [] })).toEqual([]);
	});

	it('exports what a tab sets as key=value lines, without the proxy', () => {
		const edits = {
			[BASE]: initialEdits(WITH_PROXY, BASE),
			'2': initialEdits(WITH_PROXY, '2')
		};
		expect(exportText(edits, '2')).toBe('multiplier=3');
		const base = exportText(edits, BASE);
		expect(base).toContain('multiplier=2.01');
		expect(base).not.toContain('secret');
	});

	it('flags an empty preset and an empty value the bot would refuse', () => {
		const fresh = presetScope('blank');
		const edits = { [fresh]: initialEdits(WITH_PROXY, fresh) };
		expect(emptyPresets(edits, { sources: {}, deleted: [] })).toEqual(['blank']);
		expect(emptyPresets(edits, { sources: {}, deleted: ['blank'] })).toEqual([]);
		const own = edits[fresh] ?? {};
		own['multiplier'] = { value: '', useBase: false };
		own['max_loss'] = { value: '', useBase: false };
		expect(missingValues(changesFrom(WITH_PROXY, edits))).toEqual([
			{ scope: fresh, key: 'multiplier' }
		]);
	});

	it('reads a pasted JSON object and YAML-style lines', () => {
		const json = parsePasted('{"multiplier": 3.5, "recurring": true, "api_key": "x"}', CONFIG.keys);
		expect(json.values).toEqual({ multiplier: '3.5', recurring: 'true' });
		expect(json.skipped.map((s) => s.key)).toEqual(['api_key']);
		expect(parsePasted('multiplier: 2.2\nmax_loss: off', CONFIG.keys).values).toEqual({
			multiplier: '2.2',
			max_loss: ''
		});
	});
});

describe('the save size cap', () => {
	it('matches the cap the api enforces', () => {
		const spec = JSON.parse(readFileSync('../contracts/openapi.json', 'utf8'));
		expect(spec.components.schemas.ConfigChanges.properties.changes.maxItems).toBe(
			CONFIG_CHANGES_MAX
		);
	});
});
