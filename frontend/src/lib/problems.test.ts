import { describe, expect, it } from 'vitest';
import { AGENT_SILENT, problems } from './problems';

describe('problems', () => {
	it('names a lane that is down while another lane bets, with the lane to start', () => {
		const lanes = {
			7: { status: 'running' },
			5: { status: 'down' },
			1: { status: 'paused' }
		} as const;
		expect(problems(lanes, 'ok')).toEqual([{ text: 'Lane 5 is not betting.', lane: 5 }]);
	});

	it('lists nothing while the whole bot is off on purpose or all is well', () => {
		expect(problems({ 1: { status: 'down' }, 5: { status: 'down' } }, 'ok')).toEqual([]);
		expect(problems({ 1: { status: 'running' }, 5: { status: 'stale' } }, 'ok')).toEqual([]);
		expect(problems({}, undefined)).toEqual([]);
	});

	it('says when the bot host stops answering', () => {
		expect(problems({ 1: { status: 'running' } }, 'unavailable')).toEqual([{ text: AGENT_SILENT }]);
	});

	describe('a lane the casino blocks', () => {
		it.each([
			['kasada', 'Lane 3: blocked by Kasada, change the IP or proxy'],
			['login', 'Lane 3: Stake refused the login. Rotate its key on the Keys page.'],
			['cloudflare', 'Lane 3: Cloudflare is blocking it']
		] as const)('names lane 3 for %s, with no Start button', (reason, text) => {
			const lanes = {
				1: { status: 'running' },
				3: { status: 'down', block_reason: reason }
			} as const;
			expect(problems(lanes, 'ok', 'Stake')).toEqual([{ text }]);
		});

		it.each([
			[
				'flaresolverr',
				'Stake: FlareSolverr is not answering. Start it with: stakectl flaresolverr start'
			],
			['worker_key', 'Stake: the Worker refused the proxy key (STAKE_PROXY_KEY)']
		] as const)('says %s once for the service, however many lanes hit it', (reason, text) => {
			const lanes = {
				2: { status: 'running', block_reason: reason },
				4: { status: 'down', block_reason: reason }
			} as const;
			expect(problems(lanes, 'ok', 'Stake')).toEqual([{ text }]);
		});

		it('gives each lane one line, its block in place of "is not betting."', () => {
			const lanes = {
				1: { status: 'running' },
				2: { status: 'down', block_reason: 'kasada' },
				3: { status: 'down' }
			} as const;
			expect(problems(lanes, 'ok', 'Stake').map((p) => p.text)).toEqual([
				'Lane 2: blocked by Kasada, change the IP or proxy',
				'Lane 3 is not betting.'
			]);
		});

		it('shows a block even when no lane bets, as a block is never off on purpose', () => {
			const lanes = {
				1: { status: 'down', block_reason: 'login' },
				2: { status: 'down' }
			} as const;
			expect(problems(lanes, 'ok', 'Stake')).toEqual([
				{ text: 'Lane 1: Stake refused the login. Rotate its key on the Keys page.' }
			]);
		});

		it('leaves out a lane stopped on purpose and a lane with no block', () => {
			const lanes = {
				1: { status: 'stopped', block_reason: 'kasada' },
				2: { status: 'running', block_reason: null }
			} as const;
			expect(problems(lanes, 'ok', 'Stake')).toEqual([]);
		});
	});
});
