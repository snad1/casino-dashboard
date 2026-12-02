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
	it('keeps picked lanes that still exist, else shows every lane', () => {
		expect(visibleLanes([2, 9], [1, 2, 4])).toEqual([2]);
		expect(visibleLanes([9], [1, 2, 4])).toEqual([1, 2, 4]);
		expect(visibleLanes(null, [1, 4])).toEqual([1, 4]);
	});
});

describe('laneShown', () => {
	it('shows a lane that just started unless a live pick leaves it out', () => {
		expect(laneShown(null, [1, 2], 7)).toBe(true);
		expect(laneShown([2], [1, 2], 7)).toBe(false);
		expect(laneShown([9], [1, 2], 7)).toBe(true);
	});
});

describe('laneFilter', () => {
	beforeEach(() => store.clear());

	it('keeps the pick per service in this browser and resets when every lane is back', () => {
		laneFilter.set('wolfbet', [4, 2, 2]);
		expect(laneFilter.get('wolfbet')).toEqual([2, 4]);
		expect(store.get('casino.lanes.wolfbet')).toBe('2,4');
		expect(laneFilter.get('goated')).toBeNull();
		laneFilter.toggle('wolfbet', 1, [1, 2, 4]);
		expect(laneFilter.get('wolfbet')).toBeNull();
		expect(store.has('casino.lanes.wolfbet')).toBe(false);
	});

	it('hides one lane out of all of them', () => {
		laneFilter.toggle('shuffle', 3, [1, 3, 5]);
		expect(laneFilter.get('shuffle')).toEqual([1, 5]);
	});
});
