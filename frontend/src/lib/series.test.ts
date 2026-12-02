import { describe, expect, it } from 'vitest';
import type { Candle } from '#lib/live/protocol';
import {
	BalanceFolder,
	ProfitFolder,
	TOTAL,
	capPoints,
	keyBalanceLines,
	keyLine,
	laneBalanceLines,
	laneLine,
	needsReload,
	profitLines,
	pushPoint,
	slotOf,
	zoomedRange
} from './series';

const T0 = Date.UTC(2026, 0, 5, 10) / 1000;
const iso = (s: number) => new Date(s * 1000).toISOString();
const all = () => true;

describe('profitLines', () => {
	const series = [
		{
			lane: 1,
			points: [[iso(T0), 1] as [string, number | null], [iso(T0 + 1), -0.5], [iso(T0 + 2), null]]
		},
		{ lane: 2, points: [[iso(T0), 2] as [string, number | null]] }
	];

	it('runs each lane from the start of the range and sums the shown lanes into the total', () => {
		const lines = profitLines(series, all);
		expect(lines.get(laneLine(1))).toEqual([
			{ time: T0, value: 1 },
			{ time: T0 + 1, value: 0.5 }
		]);
		expect(lines.get(laneLine(2))).toEqual([{ time: T0, value: 2 }]);
		expect(lines.get(TOTAL)).toEqual([
			{ time: T0, value: 3 },
			{ time: T0 + 1, value: 2.5 }
		]);
	});

	it('leaves hidden lanes out of their own line and of the total', () => {
		const lines = profitLines(series, (lane) => lane === 2);
		expect([...lines.keys()]).toEqual([laneLine(2), TOTAL]);
		expect(lines.get(TOTAL)).toEqual([{ time: T0, value: 2 }]);
	});
});

describe('balance lines', () => {
	it('keeps each lane and each account on its own line', () => {
		const lanes = laneBalanceLines([{ lane: 3, points: [[iso(T0), 50]] }], all);
		expect(lanes.get(laneLine(3))).toEqual([{ time: T0, value: 50 }]);
		const keys = keyBalanceLines([
			{ key: 'default', currency: 'trx', points: [[iso(T0), 100]] },
			{ key: 'alt', currency: 'trx', points: [[iso(T0), 7]] }
		]);
		expect([...keys.keys()]).toEqual([keyLine('default', 'trx'), keyLine('alt', 'trx')]);
	});
});

describe('pushPoint and capPoints', () => {
	it('appends later points, replaces the same time and drops older ones', () => {
		const points = [{ time: 10, value: 1 }];
		expect(pushPoint(points, { time: 10, value: 2 })).toBe(true);
		expect(pushPoint(points, { time: 20, value: 3 })).toBe(true);
		expect(pushPoint(points, { time: 5, value: 9 })).toBe(false);
		expect(points).toEqual([
			{ time: 10, value: 2 },
			{ time: 20, value: 3 }
		]);
		pushPoint(points, { time: 30, value: 4 }, 2);
		expect(points.map((p) => p.time)).toEqual([20, 30]);
	});

	it('caps to the newest points', () => {
		const points = Array.from({ length: 5 }, (_, i) => ({ time: i, value: i }));
		expect(capPoints(points, 2)).toEqual([
			{ time: 3, value: 3 },
			{ time: 4, value: 4 }
		]);
	});
});

describe('slotOf', () => {
	it('keeps a lane on its own colour and dashes the second round of eight', () => {
		expect(slotOf(1)).toEqual({ slot: 1, dashed: false });
		expect(slotOf(8)).toEqual({ slot: 8, dashed: false });
		expect(slotOf(9)).toEqual({ slot: 1, dashed: true });
		expect(slotOf(17)).toEqual({ slot: 1, dashed: false });
	});
});

const candle = (lane: number, t: number, profit: number[], balance = [100, 100, 100, 100]) =>
	({ lane, t, profit, balance }) as Candle;

describe('ProfitFolder', () => {
	it('continues each lane and the total from history and buckets by resolution', () => {
		const history = new Map([
			[laneLine(1), [{ time: T0, value: 10 }]],
			[TOTAL, [{ time: T0, value: 12 }]]
		]);
		const folder = new ProfitFolder('1m', history, all);
		expect(folder.add(candle(1, T0 + 5, [1, 1, 1, 1.5]), 7)).toEqual([
			[laneLine(1), { time: T0, value: 10.5 }],
			[TOTAL, { time: T0, value: 12.5 }]
		]);
		expect(folder.add(candle(1, T0 + 61, [1.5, 2, 1, 1]), 7)).toEqual([
			[laneLine(1), { time: T0 + 60, value: 10 }],
			[TOTAL, { time: T0 + 60, value: 12 }]
		]);
	});

	it('starts a new lane from zero, counts a new session whole and skips hidden lanes', () => {
		const folder = new ProfitFolder('1s', new Map(), (lane) => lane !== 3);
		folder.add(candle(2, T0, [5, 5, 5, 5]), 1);
		expect(folder.add(candle(2, T0 + 1, [0.2, 0.2, 0.2, 0.2]), 2)).toEqual([
			[laneLine(2), { time: T0 + 1, value: 0.2 }],
			[TOTAL, { time: T0 + 1, value: 0.2 }]
		]);
		expect(folder.add(candle(3, T0 + 2, [1, 1, 1, 9]), 2)).toEqual([]);
	});
});

describe('BalanceFolder', () => {
	it('gives an account the highest balance of its lanes and follows a lane to a new key', () => {
		const a = keyLine('default', 'trx');
		const b = keyLine('alt', 'trx');
		const keyOf: Record<number, string> = { 1: a, 2: a };
		const folder = new BalanceFolder(
			'1s',
			new Map([[a, [{ time: T0 + 10, value: 50 }]]]),
			(lane) => keyOf[lane] ?? null
		);
		expect(folder.add(candle(1, T0 + 5, [0, 0, 0, 0], [1, 1, 1, 1]))).toEqual([]);
		folder.add(candle(1, T0 + 11, [0, 0, 0, 0], [60, 60, 60, 60]));
		expect(folder.add(candle(2, T0 + 11, [0, 0, 0, 0], [61, 61, 61, 61]))).toEqual([
			[a, { time: T0 + 11, value: 61 }]
		]);
		keyOf[2] = b;
		expect(folder.add(candle(2, T0 + 12, [0, 0, 0, 0], [5, 5, 5, 5]))).toEqual([
			[b, { time: T0 + 12, value: 5 }]
		]);
		expect(folder.add(candle(1, T0 + 13, [0, 0, 0, 0], [59, 59, 59, 59]))).toEqual([
			[a, { time: T0 + 13, value: 59 }]
		]);
		expect(folder.add(candle(9, T0 + 13, [0, 0, 0, 0], [1, 1, 1, 1]))).toEqual([]);
	});
});

describe('needsReload', () => {
	const loaded = { from: 1000, to: 4600 };
	it('reloads when the view leaves the history or zooms in a lot', () => {
		expect(needsReload(null, loaded)).toBe(true);
		expect(needsReload(loaded, { from: 500, to: 4600 })).toBe(true);
		expect(needsReload(loaded, { from: 3000, to: 4600 })).toBe(true);
		expect(needsReload(loaded, { from: 1200, to: 4700 })).toBe(false);
	});
});

describe('zoomedRange', () => {
	const visible = { from: 1000, to: 4600 };
	it('reaches before the first point when zoomed out past it', () => {
		const range = zoomedRange(-30.5, 1000, 60, visible, 4000);
		expect(range).toEqual({ from: 1000 - 31 * 60, to: 4600 });
		expect(needsReload({ from: 1000, to: 4600 }, range)).toBe(true);
	});
	it('keeps the visible range inside the data and runs to now', () => {
		expect(zoomedRange(5, 1000, 60, visible, 5000)).toEqual({ from: 1000, to: 5000 });
	});
	it('keeps the visible range when there is no data', () => {
		expect(zoomedRange(-10, null, 60, visible, 4000)).toEqual(visible);
	});
});
