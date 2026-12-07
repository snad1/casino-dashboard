import { plainText } from '#lib/format';
import type { components } from '#lib/api/schema';
import type { Lanes } from '#lib/live/protocol';

export type ConfigKey = components['schemas']['ConfigKey'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigChange = components['schemas']['ConfigChange'];
export type Preview = components['schemas']['PreviewOut'];
export type DiffRow = components['schemas']['DiffRow'];
export type FieldKind = 'select' | 'boolean' | 'number' | 'text' | 'long';
/** `base`, a lane number as text ("2") the way the api keys lane overrides, or
 * `preset:NAME` for a preset. */
export type Scope = string;
export const BASE: Scope = 'base';
export const PRESET_KEY = 'preset';
const PRESET_SCOPE = 'preset:';
/** The bot's preset names: a-z, 0-9, _ or -, up to 32, starting with a letter or digit. */
export const PRESET_NAME = /^[a-z0-9][a-z0-9_-]{0,31}$/;

export const presetScope = (name: string): Scope => `${PRESET_SCOPE}${name}`;
/** The preset a scope edits, or null for Base and lanes. */
export const presetOf = (scope: Scope): string | null =>
	scope.startsWith(PRESET_SCOPE) ? scope.slice(PRESET_SCOPE.length) : null;

/** The preset each lane runs from as the user left it ('' = Base), and the presets to delete. */
export interface PresetPlan {
	sources: Record<string, string>;
	deleted: string[];
}
/** The most changes one save may carry: the api's `ConfigChanges.changes` maxItems. */
export const CONFIG_CHANGES_MAX = 128;
export const LANE_SPLIT = 'lane_split';
export const RELOAD_WAIT_MS = 10_000;

/** One field as the user left it; `useBase` only applies on a lane tab. */
export interface Edit {
	value: string;
	useBase: boolean;
}
export type Edits = Record<Scope, Record<string, Edit>>;

export function fieldKind(key: ConfigKey): FieldKind {
	if (key.choices?.length) return 'select';
	if (key.type === 'boolean') return 'boolean';
	if (key.type === 'number' || key.type === 'integer') return 'number';
	if (key.format === 'rules') return 'long';
	return 'text';
}

/** A saved value as form text: lists read `N:X`, nothing reads empty. */
export function display(value: unknown): string {
	if (value === null || value === undefined) return '';
	if (Array.isArray(value)) return value.map(plainText).join(':');
	return plainText(value);
}

/** A saved value as the user reads it: a coded choice by its name ("Martingale (2)"). */
export function choiceLabel(keys: ConfigKey[], key: string, value: unknown): string {
	const text = display(value);
	return keys.find((k) => k.key === key)?.choice_labels?.[text] ?? text;
}

/** The field's plain name, or its key when the bot gives none. */
export function fieldTitle(key: ConfigKey): string {
	return key.title ?? key.key;
}

export interface FieldGroup {
	/** Null for keys the bot puts in no section; they show without a heading. */
	title: string | null;
	keys: ConfigKey[];
}

/** Consecutive keys of one section together, in the order the bot sends them. */
export function fieldGroups(keys: ConfigKey[]): FieldGroup[] {
	const groups: FieldGroup[] = [];
	for (const key of keys) {
		const title = key.group ?? null;
		const last = groups.at(-1);
		if (last && last.title === title) last.keys.push(key);
		else groups.push({ title, keys: [key] });
	}
	return groups;
}

/** A lane's settings waiting for a restart, as `key running -> saved, ...`. */
export function pendingText(rows: ConfigOut['pending'][string], keys: ConfigKey[] = []): string {
	return rows
		.map(
			(p) =>
				`${p.key} ${choiceLabel(keys, p.key, p.running)} -> ${choiceLabel(keys, p.key, p.saved)}`
		)
		.join(', ');
}

/** The values a scope sets itself: a lane's overrides or a preset's fields. */
function own(config: ConfigOut, scope: Scope): Record<string, unknown> {
	if (scope === BASE) return {};
	const preset = presetOf(scope);
	return (preset !== null ? config.presets?.[preset] : config.lanes[scope]) ?? {};
}

export function overridden(config: ConfigOut, scope: Scope, key: string): boolean {
	return scope !== BASE && key in own(config, scope);
}

/** The preset lane `lane` runs from, or null for Base. */
export function lanePreset(config: ConfigOut, lane: string): string | null {
	return config.lane_presets?.[lane] ?? null;
}

/** What `key` reads in `scope` without a value of its own: Base, or for a lane on a preset
 * the preset's value when it sets one. */
export function inherited(config: ConfigOut, scope: Scope, key: string): string {
	const preset = presetOf(scope) === null && scope !== BASE ? lanePreset(config, scope) : null;
	const values = preset !== null ? config.presets?.[preset] : undefined;
	return display(values && key in values ? values[key] : config.base[key]);
}

/** What `key` currently is in `scope`: its own value, else what it inherits. */
export function current(config: ConfigOut, scope: Scope, key: string): string {
	if (key === LANE_SPLIT) return config.lane_split;
	if (overridden(config, scope, key)) return display(own(config, scope)[key]);
	return inherited(config, scope, key);
}

/** The form's starting state for `scope`, one entry per key shown there. */
export function initialEdits(config: ConfigOut, scope: Scope): Record<string, Edit> {
	const keys = config.keys.filter((k) => scope === BASE || k.lane_overridable).map((k) => k.key);
	if (scope === BASE) keys.push(LANE_SPLIT);
	return Object.fromEntries(
		keys.map((key) => [
			key,
			{ value: current(config, scope, key), useBase: !overridden(config, scope, key) }
		])
	);
}

/**
 * The edits that differ from what is saved, as `{key, value, lane}` for the api, which builds
 * the bot's `key=value` text itself. An emptied field is "off" when the key allows it, and
 * ticking "Use base" on an overridden lane key sends "default" to drop the override.
 */
export function changesFrom(
	config: ConfigOut,
	edits: Edits,
	plan: PresetPlan = { sources: {}, deleted: [] }
): ConfigChange[] {
	const offAllowed = new Set(config.keys.filter((k) => k.off_allowed).map((k) => k.key));
	const changes: ConfigChange[] = [];
	const rank = (s: Scope) => (s === BASE ? -1 : presetOf(s) !== null ? 1e9 : Number(s));
	const scopes = Object.keys(edits).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
	for (const scope of scopes) {
		const preset = presetOf(scope);
		if (preset !== null && plan.deleted.includes(preset)) continue;
		const target =
			scope === BASE ? { lane: null } : preset !== null ? { preset } : { lane: Number(scope) };
		for (const [key, edit] of Object.entries(edits[scope] ?? {})) {
			if (scope !== BASE && edit.useBase) {
				if (overridden(config, scope, key)) changes.push({ key, value: 'default', ...target });
				continue;
			}
			// The bot takes each value as one line; a rules textarea may hold several.
			const value = edit.value.replace(/\s*[\r\n]+\s*/g, ' ').trim();
			if (
				value === current(config, scope, key) &&
				(preset === null || overridden(config, scope, key))
			)
				continue;
			changes.push({
				key,
				value: value === '' && offAllowed.has(key) ? 'off' : value,
				...target
			});
		}
	}
	for (const [lane, source] of Object.entries(plan.sources)) {
		if (source === (lanePreset(config, lane) ?? '')) continue;
		changes.push({ key: PRESET_KEY, value: source || 'default', lane: Number(lane) });
	}
	for (const preset of plan.deleted) {
		if (preset in (config.presets ?? {}))
			changes.push({ key: PRESET_KEY, value: 'delete', preset });
	}
	return changes;
}

/** A raw proxy can carry a password and presets refuse it, so it is never copied or exported;
 * `proxy_ref` names the vault entry instead. */
const NOT_COPIED = new Set(['proxy']);

/**
 * The settings a new preset starts with, as form text: every lane setting Base has a value
 * for, what a lane changes from Base (its preset's values, then its own), or a preset's own.
 */
export function copyValues(config: ConfigOut, source: Scope): Record<string, string> {
	const keys = config.keys.filter((k) => k.lane_overridable && !NOT_COPIED.has(k.key));
	const followed = presetOf(source) === null && source !== BASE ? lanePreset(config, source) : null;
	const values: Record<string, unknown> =
		source === BASE
			? config.base
			: { ...(followed !== null ? config.presets?.[followed] : {}), ...own(config, source) };
	const out: Record<string, string> = {};
	for (const { key } of keys) {
		const text = key in values ? display(values[key]) : '';
		if (text !== '') out[key] = text;
	}
	return out;
}

/** The form for a preset tab with `values` set as the preset's own. */
export function presetEdits(
	config: ConfigOut,
	scope: Scope,
	values: Record<string, string>
): Record<string, Edit> {
	const edits = initialEdits(config, scope);
	for (const [key, value] of Object.entries(values)) {
		if (edits[key]) edits[key] = { value, useBase: false };
	}
	return edits;
}

/** What a tab sets, as `key=value` lines the Paste box and the bot's config-set both read:
 * every field on Base, only the fields a lane or preset sets itself elsewhere. */
export function exportText(edits: Edits, scope: Scope): string {
	return Object.entries(edits[scope] ?? {})
		.filter(([key, edit]) => !NOT_COPIED.has(key) && (scope === BASE || !edit.useBase))
		.map(([key, edit]) => `${key}=${edit.value.replace(/\s*[\r\n]+\s*/g, ' ').trim()}`)
		.join('\n');
}

/** The changes that would send an empty value: the bot refuses those unless the key can be
 * off, which `changesFrom` already sends as "off". */
export function missingValues(changes: ConfigChange[]): Array<{ scope: Scope; key: string }> {
	return changes
		.filter((change) => change.value === '')
		.map((change) => ({
			scope: change.preset
				? presetScope(change.preset)
				: change.lane === null || change.lane === undefined
					? BASE
					: String(change.lane),
			key: change.key
		}));
}

/** Presets on the form that set nothing: the bot has nothing to save for them. */
export function emptyPresets(edits: Edits, plan: PresetPlan): string[] {
	return Object.entries(edits)
		.map(([scope, fields]) => ({ name: presetOf(scope), fields }))
		.filter(
			(p): p is { name: string; fields: Record<string, Edit> } =>
				p.name !== null &&
				!plan.deleted.includes(p.name) &&
				Object.values(p.fields).every((edit) => edit.useBase)
		)
		.map((p) => p.name);
}

export function needsRestart(preview: Preview): boolean {
	return [...preview.base, ...Object.values(preview.lanes).flat()].some(
		(row) => row.apply === 'restart'
	);
}

/** What a change costs once saved: applied by a reload, or a restart of only the lanes it
 * affects, each at its own session end, so no other lane is cut short. */
export function costLabel(apply: string, scope: Scope): string {
	if (apply === 'live') return 'Applies live';
	if (presetOf(scope) !== null) return 'Restarts each lane on this preset at its session end';
	return scope === BASE
		? 'Restarts each lane that uses it at its session end'
		: `Restarts lane ${scope} at its session end`;
}

/**
 * The lanes a saved change has to restart: each lane changed directly with a restart-only
 * key, and for a restart-only base key every lane that has no value of its own for it.
 * Lanes with their own value keep betting untouched.
 */
export function restartPlan(
	preview: Preview,
	config: Pick<ConfigOut, 'lane_ids' | 'lanes' | 'presets' | 'lane_presets'>
): number[] {
	const restartKeys = (rows: DiffRow[]) =>
		rows.filter((row) => row.apply === 'restart').map((row) => row.key);
	const lanes = new Set<number>();
	for (const [lane, rows] of Object.entries(preview.lanes)) {
		if (restartKeys(rows).length) lanes.add(Number(lane));
	}
	const baseKeys = restartKeys(preview.base);
	for (const lane of config.lane_ids) {
		const preset = config.lane_presets?.[String(lane)];
		const own = {
			...(preset ? config.presets?.[preset] : {}),
			...(config.lanes[String(lane)] ?? {})
		};
		if (baseKeys.some((key) => !(key in own))) lanes.add(lane);
	}
	return [...lanes].sort((a, b) => a - b);
}

/** The lane tabs: each real lane id that may hold its own values, in order. */
export function laneScopes(ids: number[], range: { min: number; max: number }): Scope[] {
	return ids
		.filter((id) => id >= range.min && id <= range.max)
		.sort((a, b) => a - b)
		.map(String);
}

export function hasLiveChange(preview: Preview): boolean {
	return [...preview.base, ...Object.values(preview.lanes).flat()].some(
		(row) => row.apply === 'live'
	);
}

/** Each lane's last reload time, to tell a reload that comes after a save from older ones. */
export function reloadMarks(lanes: Lanes): Record<number, number | null> {
	return Object.fromEntries(
		Object.entries(lanes).map(([lane, f]) => [Number(lane), f.last_reload?.ts_ms ?? null])
	);
}

/** Lanes that reloaded since `marks` was taken, with the keys they applied. */
export function appliedSince(
	lanes: Lanes,
	marks: Record<number, number | null>
): Array<{ lane: number; keys: string[] }> {
	return Object.entries(lanes)
		.map(([lane, f]) => ({ lane: Number(lane), reload: f.last_reload }))
		.filter(({ lane, reload }) => reload && reload.ts_ms !== (marks[lane] ?? null))
		.map(({ lane, reload }) => ({ lane, keys: reload?.keys ?? [] }));
}

/** The badge look for a key that applies `live` or after a `restart`. */
export function badgeClass(apply: string): string {
	return apply === 'live'
		? 'rounded border border-profit px-1.5 text-xs text-profit'
		: 'rounded border border-warn px-1.5 text-xs text-warn';
}

export interface Pasted {
	values: Record<string, string>;
	skipped: Array<{ key: string; reason: string }>;
}

const NOT_EDITABLE = 'not editable here';
const LANES_PAGE = 'set it on the Lanes page';
const FIXED_REASONS: Record<string, string> = {
	api_key: "secret: stays in the bot's .env",
	lanes: LANES_PAGE,
	bet_value: 'worked out from multiplier and rule',
	strategy: 'set by strategy_key'
};
const CUT_OFF = 'value is cut off; type it in';
const MASKED = 'shown without its password; type it in';
const NO_PROXY = new Set(['direct', 'none', 'off']);
const TRUE_WORDS = new Set(['on', 'yes', 'true']);
const FALSE_WORDS = new Set(['off', 'no', 'false']);

/**
 * Form values from pasted `key=value` or `key: value` lines, a JSON object, or a
 * `wolfctl config-show` table. A value the table wrapped onto more rows is cut off, so it is skipped rather than
 * half-filled; `api_key` never enters the form.
 */
export function parsePasted(text: string, keys: ConfigKey[]): Pasted {
	const byName = new Map(keys.map((k) => [k.key, k]));
	const raw = jsonPairs(text) ?? new Map<string, string>();
	const wrapped = new Set<string>();
	const skipped: Pasted['skipped'] = [];
	let last: string | null = null;
	for (const line of raw.size ? [] : text.split(/\r?\n/)) {
		const lanes = line.match(/^\s*Lanes:\s*\d+.*?\bsplit:\s*([a-z]+)/i);
		if (lanes) {
			raw.set(LANE_SPLIT, lanes[1] ?? '');
			skipped.push({ key: 'lanes', reason: LANES_PAGE });
			continue;
		}
		const cells = line.includes('│') || line.trim().startsWith('|') ? line.split(/[│|]/) : null;
		if (cells) {
			const [key = '', value = ''] = cells.slice(1).map((c) => c.trim());
			if (!key) {
				if (value && last) wrapped.add(last);
				continue;
			}
			if (!/^[a-z][a-z0-9_]*$/.test(key)) continue;
			raw.set(key, value);
			last = key;
			continue;
		}
		const pair = line.match(/^\s*([a-z][a-z0-9_]*)\s*[=:]\s*(.*)$/);
		if (pair) raw.set(pair[1] ?? '', (pair[2] ?? '').trim());
	}
	const values: Record<string, string> = {};
	for (const [name, rawValue] of raw) {
		const value = rawValue.replace(/\s+\(live\b.*\)$/, '').trim();
		const fixed = FIXED_REASONS[name];
		if (fixed) skipped.push({ key: name, reason: fixed });
		else if (wrapped.has(name) || value.endsWith('...'))
			skipped.push({ key: name, reason: CUT_OFF });
		else if (name === LANE_SPLIT) values[name] = value;
		else {
			const key = byName.get(name);
			if (!key) skipped.push({ key: name, reason: NOT_EDITABLE });
			else if (name === 'proxy' && !NO_PROXY.has(value.toLowerCase()))
				skipped.push({ key: name, reason: MASKED });
			else values[name] = formValue(key, value);
		}
	}
	return { values, skipped };
}

/** A pasted JSON object as key and text pairs, or null when the text is not one. */
function jsonPairs(text: string): Map<string, string> | null {
	const trimmed = text.trim();
	if (!trimmed.startsWith('{')) return null;
	try {
		const parsed: unknown = JSON.parse(trimmed);
		if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
		return new Map(Object.entries(parsed).map(([key, value]) => [key, display(value)]));
	} catch {
		return null;
	}
}

function formValue(key: ConfigKey, value: string): string {
	const word = value.toLowerCase();
	if (fieldKind(key) === 'boolean') {
		if (TRUE_WORDS.has(word)) return 'true';
		if (FALSE_WORDS.has(word)) return 'false';
	}
	if (key.off_allowed && (word === 'off' || (key.key === 'proxy' && NO_PROXY.has(word)))) return '';
	return value;
}
