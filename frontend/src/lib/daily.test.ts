import { describe, expect, it } from 'vitest';
import { periods, strip, type DayTotal } from './daily';

const day = (n: number, profit: number, bets = 10, wins = 5): DayTotal => ({
	day: `2026-11-${String(n).padStart(2, '0')}`,
	profit,
	bets,
	wins,
	wagered: bets * 0.1
});

describe('periods', () => {
	const days = Array.from({ length: 30 }, (_, i) => day(i + 1, i === 29 ? -1 : 1));

	it('sums today, yesterday, the last week and the month from days ending today', () => {
		const [today, yesterday, week, month] = periods(days);
		expect(today).toMatchObject({ label: 'Today', profit: -1, bets: 10, winRate: 50 });
		expect(yesterday?.profit).toBe(1);
		expect(week?.profit).toBe(5);
		expect(month?.profit).toBe(28);
	});

	it('has no win rate for a day without bets', () => {
		expect(periods([day(1, 0, 0, 0)])[0]?.winRate).toBeNull();
	});
});

describe('strip', () => {
	it('keeps the last two weeks as signed bars', () => {
		const bars = strip(Array.from({ length: 20 }, (_, i) => day(i + 1, i - 10)));
		expect(bars).toHaveLength(14);
		expect(bars.at(-1)).toMatchObject({ value: 9, text: '+9.00' });
		expect(bars[0]?.text).toBe('-4.00');
	});
});
