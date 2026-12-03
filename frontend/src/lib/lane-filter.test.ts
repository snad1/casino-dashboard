import { beforeEach, describe, expect, it } from 'vitest';
import { laneFilter, laneShown, visibleLanes } from './lane-filter.svelte';

const store = new Map<string, string>();
Object.assign(globalThis, {
	localStorage: {
		getItem: (k: string) => store.get(k) ?? null,
		setItem: (k: string, v: string) => void store.set(k, v),
		removeItem: (k: string) => void store.delete(k)
	}
});

describe('visibleLanes', () => {
	it('shows every lane not hidden, or all when every one is hidden', () => {
		expect(visibleLanes([2], [1, 2, 4])).toEqual([1, 4]);
		expect(visibleLanes([1, 2, 4], [1, 2, 4])).toEqual([1, 2, 4]);
		expect(visibleLanes([], [1, 4])).toEqual([1, 4]);
	});
});

describe('laneShown', () => {
	it('shows a lane that was never hidden, one that started later included', () => {
		expect(laneShown([], [1, 2], 7)).toBe(true);
		expect(laneShown([2], [1, 2, 10], 10)).toBe(true);
		expect(laneShown([2], [1, 2], 2)).toBe(false);
		expect(laneShown([1, 2], [1, 2], 2)).toBe(true);
	});
});

describe('laneFilter', () => {
	beforeEach(() => store.clear());

	it('keeps the hidden lanes per service and clears them when every lane is back', () => {
		laneFilter.toggle('wolfbet', 2, [1, 2, 4]);
		expect(laneFilter.hidden('wolfbet')).toEqual([2]);
		expect(store.get('casino.lanes.hidden.wolfbet')).toBe('2');
		expect(laneFilter.hidden('goated')).toEqual([]);
		laneFilter.toggle('wolfbet', 2, [1, 2, 4]);
		expect(laneFilter.hidden('wolfbet')).toEqual([]);
		expect(store.has('casino.lanes.hidden.wolfbet')).toBe(false);
	});

	it('shows only one lane and then all of them', () => {
		laneFilter.show('shuffle', [3], [1, 3, 5]);
		expect(laneFilter.hidden('shuffle')).toEqual([1, 5]);
		laneFilter.show('shuffle', null, [1, 3, 5]);
		expect(laneFilter.hidden('shuffle')).toEqual([]);
	});

	it('never hides every lane', () => {
		laneFilter.toggle('duckdice', 1, [1, 2]);
		laneFilter.toggle('duckdice', 2, [1, 2]);
		expect(laneFilter.hidden('duckdice')).toEqual([]);
	});

	it('drops the older pick of shown lanes, which hid every new lane', () => {
		store.set('casino.lanes.stake', '1,8,12');
		expect(laneFilter.hidden('stake')).toEqual([]);
		expect(store.has('casino.lanes.stake')).toBe(false);
	});
});
