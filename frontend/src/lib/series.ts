import type { components } from '#lib/api/schema';
import type { Candle } from '#lib/live/protocol';

export type Metric = 'profit' | 'balance';
export type Resolution = components['schemas']['SeriesOut']['res'];
export type Preset = '5m' | '15m' | '1h' | '6h' | '24h' | '7d' | '30d';
export interface Point {
	time: number;
	value: number;
}
export interface Range {
	from: number;
	to: number;
}
/** One chart line: `total`, `lane:<id>` or `key:<key>|<currency>`. */
export type LineId = string;
export type Lines = Map<LineId, Point[]>;

export const TOTAL: LineId = 'total';
export const laneLine = (lane: number): LineId => `lane:${lane}`;
export const keyLine = (key: string, currency: string): LineId => `key:${key}|${currency}`;

export const RES_SECONDS: Record<Resolution, number> = {
	'1s': 1,
	'1m': 60,
	'1h': 3600,
	'1d': 86400
};
export const PRESET_SECONDS: Record<Preset, number> = {
	'5m': 300,
	'15m': 900,
	'1h': 3600,
	'6h': 6 * 3600,
	'24h': 86400,
	'7d': 7 * 86400,
	'30d': 30 * 86400
};
export const PRESETS = Object.keys(PRESET_SECONDS) as Preset[];
export const MAX_POINTS = 10_000;
export const SERIES_SLOTS = 8;

export function rangeFor(preset: Preset, now: number): Range {
	return { from: now - PRESET_SECONDS[preset], to: now };
}

/**
 * A line's palette slot (1 to 8) and whether it is dashed, from a stable number such as the
 * lane id: the colour follows the lane, so hiding other lanes never repaints it. Past eight
 * the colours repeat dashed, so two lines never look the same.
 */
export function slotOf(n: number): { slot: number; dashed: boolean } {
	const index = Math.max(0, n - 1);
	return {
		slot: (index % SERIES_SLOTS) + 1,
		dashed: Math.floor(index / SERIES_SLOTS) % 2 === 1
	};
}

type Raw = ReadonlyArray<ReadonlyArray<string | number | null>>;

function* timed(points: Raw): Generator<Point> {
	for (const [iso, value] of points) {
		if (typeof iso !== 'string' || typeof value !== 'number') continue;
		yield { time: Math.floor(Date.parse(iso) / 1000), value };
	}
}

/**
 * Profit lines from `/series`: each shown lane's running total from the start of the range,
 * and `total`, the running sum of the shown lanes. Profit arrives as a sum per bucket.
 */
export function profitLines(
	series: ReadonlyArray<{ lane: number; points: Raw }>,
	shown: (lane: number) => boolean
): Lines {
	const lines: Lines = new Map();
	const sums = new Map<number, number>();
	for (const one of series) {
		if (!shown(one.lane)) continue;
		let total = 0;
		const points: Point[] = [];
		for (const point of timed(one.points)) {
			total += point.value;
			points.push({ time: point.time, value: total });
			sums.set(point.time, (sums.get(point.time) ?? 0) + point.value);
		}
		lines.set(laneLine(one.lane), points);
	}
	let total = 0;
	lines.set(
		TOTAL,
		[...sums.entries()]
			.sort(([a], [b]) => a - b)
			.map(([time, value]) => ({ time, value: (total += value) }))
	);
	return lines;
}

/** Each shown lane's own balance line, for a source with no per-account history. */
export function laneBalanceLines(
	series: ReadonlyArray<{ lane: number; points: Raw }>,
	shown: (lane: number) => boolean
): Lines {
	return new Map(
		series
			.filter((one) => shown(one.lane))
			.map((one) => [laneLine(one.lane), [...timed(one.points)]])
	);
}

/** One balance line per casino account, from `/series/keys`. */
export function keyBalanceLines(
	series: ReadonlyArray<{ key: string; currency: string; points: Raw }>
): Lines {
	return new Map(series.map((one) => [keyLine(one.key, one.currency), [...timed(one.points)]]));
}

/**
 * Adds a live point to a line in place: a later time appends, the same time replaces, an
 * earlier one is dropped. Returns whether the point was taken.
 */
export function pushPoint(points: Point[], point: Point, max = MAX_POINTS): boolean {
	const last = points.at(-1);
	if (last && point.time < last.time) return false;
	if (last && point.time === last.time) last.value = point.value;
	else points.push(point);
	if (points.length > max) points.splice(0, points.length - max);
	return true;
}

export function capPoints(points: Point[], max = MAX_POINTS): Point[] {
	return points.length > max ? points.slice(points.length - max) : points;
}

/** Whether the visible range needs fresh history: it left the loaded range, or zoomed in 2x. */
export function needsReload(loaded: Range | null, visible: Range): boolean {
	if (loaded === null) return true;
	if (visible.from < loaded.from) return true;
	const loadedSpan = loaded.to - loaded.from;
	const visibleSpan = visible.to - visible.from;
	return visibleSpan > 0 && visibleSpan * 2 <= loadedSpan;
}

/**
 * The time span the chart shows. The chart's own visible time range stops at the first point,
 * so zooming out past it would never ask for older history; a logical range that starts before
 * the first bar is turned back into time from that bar and the resolution step.
 */
export function zoomedRange(
	logicalFrom: number,
	firstTime: number | null,
	step: number,
	visible: Range,
	now: number
): Range {
	const from =
		firstTime !== null && logicalFrom < 0
			? firstTime + Math.floor(logicalFrom) * step
			: visible.from;
	return { from, to: Math.max(visible.to, now) };
}

const bucket = (t: number, res: Resolution) => Math.floor(t / RES_SECONDS[res]) * RES_SECONDS[res];

/**
 * Folds live 1 s candles into the profit lines at the chart's resolution, continuing from
 * the last history value of each lane and of the total. Candles carry the lane's session
 * profit, so a line grows by the change in the close; a new session starts from zero, so its
 * first close is all new profit. Lanes not shown are skipped; a lane with no history yet
 * starts from zero, which is how a new lane gets its line.
 */
export class ProfitFolder {
	#closes = new Map<number, { session: number | null; close: number }>();
	#lanes = new Map<number, Point>();
	#total: Point;

	constructor(
		readonly res: Resolution,
		lines: Lines,
		readonly shown: (lane: number) => boolean
	) {
		for (const [id, points] of lines) {
			const last = points.at(-1);
			if (last && id.startsWith('lane:')) this.#lanes.set(Number(id.slice(5)), { ...last });
		}
		const total = lines.get(TOTAL)?.at(-1);
		this.#total = total ? { ...total } : { time: 0, value: 0 };
	}

	add(candle: Candle, session: number | null): Array<[LineId, Point]> {
		if (!this.shown(candle.lane)) return [];
		const open = candle.profit[0];
		const close = candle.profit[3];
		if (open === undefined || close === undefined) return [];
		const time = bucket(candle.t, this.res);
		const lane = this.#lanes.get(candle.lane) ?? { time: 0, value: 0 };
		if (time < lane.time) return [];
		const seen = this.#closes.get(candle.lane);
		const delta =
			seen === undefined ? close - open : seen.session !== session ? close : close - seen.close;
		this.#closes.set(candle.lane, { session, close });
		const lanePoint = { time, value: lane.value + delta };
		this.#lanes.set(candle.lane, lanePoint);
		this.#total = { time: Math.max(this.#total.time, time), value: this.#total.value + delta };
		return [
			[laneLine(candle.lane), { ...lanePoint }],
			[TOTAL, { ...this.#total }]
		];
	}
}

/**
 * Folds live candles into balance lines: `lineOf` names the line a lane's balance belongs to
 * (its own, or its account's), or null to skip it. An account's value is the highest of its
 * lanes' latest balances, as they read the same casino balance.
 */
export class BalanceFolder {
	#balances = new Map<LineId, Map<number, number>>();
	#lineOfLane = new Map<number, LineId>();
	#lastTime = new Map<LineId, number>();

	constructor(
		readonly res: Resolution,
		lines: Lines,
		readonly lineOf: (lane: number) => LineId | null
	) {
		for (const [id, points] of lines) {
			const last = points.at(-1);
			if (last) this.#lastTime.set(id, last.time);
		}
	}

	add(candle: Candle): Array<[LineId, Point]> {
		const close = candle.balance[3];
		const id = this.lineOf(candle.lane);
		if (close === undefined || id === null) return [];
		const time = bucket(candle.t, this.res);
		if (time < (this.#lastTime.get(id) ?? 0)) return [];
		const before = this.#lineOfLane.get(candle.lane);
		if (before !== undefined && before !== id) this.#balances.get(before)?.delete(candle.lane);
		this.#lineOfLane.set(candle.lane, id);
		const lanes = this.#balances.get(id) ?? new Map<number, number>();
		lanes.set(candle.lane, close);
		this.#balances.set(id, lanes);
		this.#lastTime.set(id, time);
		return [[id, { time, value: Math.max(...lanes.values()) }]];
	}
}
