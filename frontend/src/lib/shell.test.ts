import { describe, expect, it } from 'vitest';
import { CHIP_WIDTH, chipsThatFit, initials, readCollapsed, writeCollapsed } from './shell';

function memory() {
	const items = new Map<string, string>();
	return {
		getItem: (k: string) => items.get(k) ?? null,
		setItem: (k: string, v: string) => void items.set(k, v)
	};
}

describe('sidebar state', () => {
	it('starts open and remembers a collapse', () => {
		const store = memory();
		expect(readCollapsed(store)).toBe(false);
		writeCollapsed(store, true);
		expect(readCollapsed(store)).toBe(true);
		writeCollapsed(store, false);
		expect(readCollapsed(store)).toBe(false);
	});

	it('is open where there is no storage', () => {
		expect(readCollapsed(undefined)).toBe(false);
	});
});

describe('initials', () => {
	it.each([
		['jane.doe@example.test', 'JD'],
		['owner@example.test', 'OW'],
		['a_b@x.y', 'AB'],
		[null, 'TG'],
		['', 'TG']
	])('%s gives %s', (email, want) => {
		expect(initials(email)).toBe(want);
	});
});

describe('balance chips', () => {
	it('shows every chip when they all fit', () => {
		expect(chipsThatFit(CHIP_WIDTH * 3, 3)).toBe(3);
	});

	it('leaves room for the +N button when some do not fit', () => {
		expect(chipsThatFit(CHIP_WIDTH * 3, 12)).toBe(2);
	});

	it('puts every chip behind +N when not even one fits', () => {
		expect(chipsThatFit(CHIP_WIDTH, 5)).toBe(0);
		expect(chipsThatFit(100, 0)).toBe(0);
	});
});
