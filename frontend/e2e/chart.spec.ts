import { expect, test } from '@playwright/test';
import { stubApi, viewerMe } from './stub';

const SNAPSHOT = {
	op: 'snapshot',
	topic: 'svc:wolfbet',
	lanes: {
		1: { status: 'running', profit: 0.5, session_id: 3, currency: 'trx' },
		2: { status: 'running', profit: 0.1, session_id: 4, currency: 'trx', key_ref: 'alt' }
	},
	tape: []
};

type Socket = import('@playwright/test').WebSocketRoute;

async function chartRig(page: import('@playwright/test').Page, failSeries = false) {
	const queries: URLSearchParams[] = [];
	const sockets: Socket[] = [];
	await stubApi(page, {
		'GET /wolfbet/daily': () => ({
			status: 200,
			json: {
				days: Array.from({ length: 30 }, (_, i) => ({
					day: new Date(Date.UTC(2026, 10, i + 1)).toISOString().slice(0, 10),
					bets: 10,
					wins: 6,
					wagered: 1,
					profit: i === 29 ? 0.75 : 0.1
				}))
			}
		}),
		'GET /wolfbet/keys': () => ({ status: 200, json: { keys: [] } }),
		'GET /wolfbet/series/keys': (_body, url) => {
			queries.push(url.searchParams);
			const to = Date.parse(url.searchParams.get('to') ?? '');
			const t = (offset: number) => new Date(to - offset).toISOString();
			return {
				status: 200,
				json: {
					res: '1s',
					series: [
						{ key: 'alt', currency: 'trx', points: [[t(30_000), 40]] },
						{ key: 'default', currency: 'trx', points: [[t(30_000), 100]] }
					]
				}
			};
		},
		'GET /auth/me': () => ({ status: 200, json: viewerMe }),
		'POST /ws-ticket': () => ({ status: 200, json: { ticket: 'one-time', expires_in: 30 } }),
		'GET /wolfbet/comments': () => ({ status: 200, json: { items: [] } }),
		'GET /wolfbet/ingest': () => ({ status: 200, json: { last_run: null } }),
		'GET /wolfbet/series': (_body, url) => {
			queries.push(url.searchParams);
			if (failSeries) return { status: 500, json: { detail: 'boom' } };
			const from = Date.parse(url.searchParams.get('from') ?? '');
			const to = Date.parse(url.searchParams.get('to') ?? '');
			const res = to - from > 86_400_000 ? '1m' : '1s';
			const t = (offset: number) => new Date(to - offset).toISOString();
			return {
				status: 200,
				json: {
					res,
					series: [
						{
							lane: 1,
							points: [
								[t(60_000), 0.5],
								[t(30_000), 0.25]
							]
						},
						{ lane: 2, points: [[t(30_000), -0.2]] }
					]
				}
			};
		},
		'GET /wolfbet/sessions': () => ({ status: 200, json: { items: [], next_cursor: null } })
	});
	await page.routeWebSocket(/\/ws\?ticket=/, (ws) => {
		sockets.push(ws);
		ws.onMessage(() => ws.send(JSON.stringify(SNAPSHOT)));
	});
	return { queries, socket: () => sockets.at(-1) as Socket };
}

const spanSeconds = (q: URLSearchParams) =>
	(Date.parse(q.get('to') ?? '') - Date.parse(q.get('from') ?? '')) / 1000;

test('the chart loads the last hour per lane and switches to account balances and 7 days', async ({
	page
}) => {
	const { queries } = await chartRig(page);
	await page.goto('/wolfbet/live');
	const chart = page.getByRole('figure', { name: /Profit per lane, last 1h/ });
	await expect(chart).toHaveAccessibleName(/total \+0\.55/);
	await expect(page.getByTitle('Resolution')).toHaveText('1s');
	const lines = page.getByRole('list', { name: 'Lines' });
	await expect(lines.getByRole('button')).toHaveText([/Lane 1/, /Lane 2/, /All lanes/]);
	expect(queries[0]?.get('metric')).toBe('profit');
	expect(spanSeconds(queries[0] as URLSearchParams)).toBeCloseTo(3600, -1);

	await page.getByRole('button', { name: 'balance', exact: true }).click();
	await expect(page.getByRole('figure', { name: /Balance per account/ })).toBeVisible();
	await expect(lines.getByRole('button')).toHaveText([/alt TRX/, /default TRX/]);

	await page.getByRole('button', { name: 'profit' }).click();
	await page.getByRole('button', { name: '7d' }).click();
	await expect(page.getByTitle('Resolution')).toHaveText('1m');
	expect(spanSeconds(queries.at(-1) as URLSearchParams)).toBeCloseTo(7 * 86400, -1);
});

test('a lane chip hides that lane from the chart and the tape, and a new lane gets a line', async ({
	page
}) => {
	const { socket } = await chartRig(page);
	await page.goto('/wolfbet/live');
	const lines = page.getByRole('list', { name: 'Lines' });
	await expect(lines.getByRole('button')).toHaveCount(3);
	await lines.getByRole('button', { name: /Lane 2/ }).click();
	await expect(lines.getByRole('button')).toHaveText([/Lane 1/, /Shown lanes/]);
	await expect(page.getByText('Lanes 1', { exact: true })).toBeVisible();

	await page.locator('summary', { hasText: '1 of 2' }).click();
	await page.getByRole('button', { name: 'All lanes', exact: true }).click();
	await expect(lines.getByRole('button')).toHaveCount(3);

	const now = Math.floor(Date.now() / 1000);
	socket().send(
		JSON.stringify({
			op: 'tick',
			topic: 'svc:wolfbet',
			lanes: { 3: { status: 'running', profit: 0.3, session_id: 9 } },
			candles: [{ lane: 3, t: now, profit: [0, 0.3, 0, 0.3], balance: [10, 10, 10, 10] }],
			tape: []
		})
	);
	await expect(lines.getByRole('button', { name: /Lane 3/ })).toBeVisible();
});

test('daily cards show today and the last two weeks', async ({ page }) => {
	await chartRig(page);
	await page.goto('/wolfbet/live');
	const daily = page.getByRole('region', { name: 'Daily totals' });
	await expect(daily.getByText('Today')).toBeVisible();
	await expect(daily).toContainText('+0.75');
	await expect(
		daily.getByRole('img', { name: /Profit per day, last 14 days: 14 bars/ })
	).toBeVisible();
});

test('a failed history load says so and keeps the chart', async ({ page }) => {
	await chartRig(page, true);
	await page.goto('/wolfbet/live');
	await expect(page.getByRole('alert')).toHaveText(
		"Couldn't load the chart history. Retrying when you change the range."
	);
	await expect(page.getByRole('figure', { name: /Profit per lane/ })).toBeVisible();
});
