/** Pure helpers behind the app shell: the sidebar's remembered state, the profile button's
 * initials and how many balance chips fit in the header. */

import type { IconName } from '#lib/icons';

export type NavLink = { href: string; label: string; icon: IconName; group: string };

const SIDEBAR = 'casino.sidebar';

export function readCollapsed(store: Pick<Storage, 'getItem'> | undefined): boolean {
	return store?.getItem(SIDEBAR) === 'collapsed';
}

export function writeCollapsed(store: Pick<Storage, 'setItem'> | undefined, collapsed: boolean) {
	store?.setItem(SIDEBAR, collapsed ? 'collapsed' : 'open');
}

/** Two letters for the profile button: from the email's name part, or TG for a Telegram user. */
export function initials(email: string | null | undefined): string {
	const name = email?.split('@')[0] ?? '';
	const [first = '', second = ''] = name.split(/[._-]+/).filter(Boolean);
	if (!first) return 'TG';
	return (second ? first.charAt(0) + second.charAt(0) : first.slice(0, 2)).toUpperCase();
}

export const CHIP_WIDTH = 176;
const MORE_WIDTH = 56;

/** How many of `total` balance chips fit in `width` px, leaving room for the "+N" button
 * whenever some are left out. On a phone none may fit: then "+N" holds them all, so the
 * header never overflows. */
export function chipsThatFit(width: number, total: number): number {
	if (total * CHIP_WIDTH <= width) return total;
	return Math.max(0, Math.min(total, Math.floor((width - MORE_WIDTH) / CHIP_WIDTH)));
}
