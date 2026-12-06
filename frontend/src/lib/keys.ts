import type { components } from '#lib/api/schema';
import type { ConfigKey } from '#lib/config';

export type VaultKey = components['schemas']['KeyOut'];
export type KeyKind = VaultKey['kind'];
export type AccountField = components['schemas']['AccountFieldOut'];

const KEY_ID = /^[a-z0-9][a-z0-9_-]{0,31}$/;
const SECRET = /^[\x21-\x7e]{8,4096}$/;
// eslint-disable-next-line no-control-regex -- a label must not carry control characters
const CONTROL = /[\x00-\x1f\x7f]/;
const LOGIN_LINE = /^[\x20-\x7e]{0,8192}$/;
const PROXY_SCHEMES = ['http://', 'https://', 'socks5://'];
const TG_TOKEN = /^\d{5,12}:[A-Za-z0-9_-]{30,64}$/;
export const TG_KEY_ID = 'telegram';
export const TG_LABEL = 'Telegram bot';

/** `Friend A` -> `friend-a`: the vault id the api stores a label under, or null if none fits. */
export function keyIdFor(label: string): string | null {
	const slug = label
		.toLowerCase()
		.replace(/[^a-z0-9]+/g, '-')
		.replace(/^-+|-+$/g, '')
		.slice(0, 32)
		.replace(/-+$/, '');
	return KEY_ID.test(slug) ? slug : null;
}

/** Why `label` can't name a key, or null when it can. */
export function labelError(label: string): string | null {
	if (label.length === 0 || label.length > 64) return 'Use 1-64 characters.';
	if (CONTROL.test(label) || label !== label.trim())
		return 'Use printable characters without spaces at either end.';
	if (keyIdFor(label) === null) return 'Use at least one letter or digit.';
	return null;
}

/** Why `value` can't be stored as a `kind` secret, or null when it can. Never repeats it. */
export function secretError(kind: KeyKind, value: string): string | null {
	if (!SECRET.test(value)) return 'Use 8-4096 printable characters with no spaces.';
	if (kind === 'proxy' && !PROXY_SCHEMES.some((scheme) => value.startsWith(scheme)))
		return 'A proxy starts with http://, https:// or socks5://.';
	if (kind === 'telegram' && !TG_TOKEN.test(value))
		return "That doesn't look like a Telegram bot token.";
	return null;
}

/** Why a login can't be saved: its first empty required field, a bad first secret or a value
 * that is not printable on one line. Null when it can. Never repeats a value. */
export function accountError(
	fields: AccountField[],
	values: Record<string, string>
): string | null {
	for (const { name, optional } of fields)
		if (!optional && !values[name]) return `${name} is missing`;
	for (const { name } of fields)
		if (!LOGIN_LINE.test(values[name] ?? '')) return `${name} must be printable text on one line.`;
	const first = fields[0];
	if (first && !SECRET.test(values[first.name] ?? ''))
		return `${first.name}: use 8-4096 printable characters with no spaces.`;
	return null;
}

/** `lane 1, 2`, or `not used`. */
export function usedBy(lanes: number[]): string {
	return lanes.length ? `lane ${lanes.join(', ')}` : 'not used';
}

/** The config fields with `key_ref` offering the vault's keys and account logins, and
 * `proxy_ref` its proxies. */
export function withVaultChoices(keys: ConfigKey[], vault: VaultKey[]): ConfigKey[] {
	const ids = (...kinds: KeyKind[]) => vault.filter((k) => kinds.includes(k.kind)).map((k) => k.id);
	return keys.map((key) => {
		if (key.key === 'key_ref') return { ...key, choices: ids('key', 'account') };
		if (key.key === 'proxy_ref') return { ...key, choices: ids('proxy') };
		return key;
	});
}
