import type { components } from '#lib/api/schema';
import { unwrap } from '#lib/api/client';
import { formatProfit } from '#lib/format';
import { api } from '#lib/session.svelte';

export type DayTotal = components['schemas']['DayTotal'];

export interface Period {
	label: string;
	profit: number;
	bets: number;
	wins: number;
	wagered: number;
	/** Percent of bets won; null with no bets. */
	winRate: number | null;
}

export const DAYS = 30;
export const STRIP_DAYS = 14;

/** The service's last `DAYS` days of totals, oldest first and ending today on the bot's clock. */
export function loadDaily(service: string): Promise<{ days: DayTotal[] }> {
	return unwrap(
		api.GET('/{service}/daily', { params: { path: { service }, query: { days: DAYS } } })
	);
}

function sum(label: string, days: DayTotal[]): Period {
	const total = days.reduce(
		(acc, d) => ({
			profit: acc.profit + d.profit,
			bets: acc.bets + d.bets,
			wins: acc.wins + d.wins,
			wagered: acc.wagered + d.wagered
		}),
		{ profit: 0, bets: 0, wins: 0, wagered: 0 }
	);
	return { label, ...total, winRate: total.bets ? (total.wins / total.bets) * 100 : null };
}

/** Today, yesterday, the last 7 and the last 30 days, from days ending today. */
export function periods(days: DayTotal[]): Period[] {
	return [
		sum('Today', days.slice(-1)),
		sum('Yesterday', days.slice(-2, -1)),
		sum('7 days', days.slice(-7)),
		sum('30 days', days.slice(-30))
	];
}

/** The last `STRIP_DAYS` days as signed bars, labelled by weekday and date. */
export function strip(days: DayTotal[]): Array<{ label: string; value: number; text: string }> {
	return days.slice(-STRIP_DAYS).map((d) => ({
		label: new Date(`${d.day}T12:00:00Z`).toLocaleDateString([], {
			weekday: 'short',
			day: 'numeric',
			timeZone: 'UTC'
		}),
		value: d.profit,
		text: formatProfit(d.profit)
	}));
}
