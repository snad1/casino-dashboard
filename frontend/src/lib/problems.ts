import { laneLabel } from '#lib/lanes';
import type { BlockReason, Lanes, SystemMessage } from '#lib/live/protocol';

export interface Problem {
	text: string;
	/** The lane a Start button would bring back, when there is one. */
	lane?: number;
}

export const AGENT_SILENT = 'The bot host is not answering; actions and live numbers may be late.';

/** Blocks that sit outside any one lane: named once, with the service. */
const SERVICE_BLOCKS: Partial<Record<BlockReason, (service: string) => string>> = {
	flaresolverr: (s) =>
		`${s}: FlareSolverr is not answering. Start it with: stakectl flaresolverr start`,
	worker_key: (s) => `${s}: the Worker refused the proxy key (STAKE_PROXY_KEY)`
};

const LANE_BLOCKS: Partial<Record<BlockReason, (lane: string, service: string) => string>> = {
	kasada: (l) => `${l}: blocked by Kasada, change the IP or proxy`,
	login: (l, s) => `${l}: ${s} refused the login. Rotate its key on the Keys page.`,
	cloudflare: (l) => `${l}: Cloudflare is blocking it`
};

/** What needs the owner now: a lane the casino blocks, a lane that should bet but doesn't while
 * others do, and a bot host that stopped answering. A lane stopped on purpose is left out, and
 * an idle lane is not listed while the whole bot is off on purpose. */
export function problems(
	lanes: Lanes,
	agent: SystemMessage['agent'] | undefined,
	service = ''
): Problem[] {
	const out: Problem[] = [];
	if (agent === 'unavailable') out.push({ text: AGENT_SILENT });
	const betting = Object.values(lanes).some((l) => l.status === 'running' || l.status === 'paused');
	const seen = new Set<BlockReason>();
	for (const [key, lane] of Object.entries(lanes).sort(([a], [b]) => Number(a) - Number(b))) {
		const reason = lane.status === 'stopped' ? null : lane.block_reason;
		const label = laneLabel(Number(key), lanes);
		const serviceText = reason ? SERVICE_BLOCKS[reason] : undefined;
		const laneText = reason ? LANE_BLOCKS[reason] : undefined;
		if (reason && serviceText) {
			if (!seen.has(reason)) out.push({ text: serviceText(service) });
			seen.add(reason);
		} else if (laneText) out.push({ text: laneText(label, service) });
		else if (betting && lane.status === 'down')
			out.push({ text: `${label} is not betting.`, lane: Number(key) });
	}
	return out;
}
