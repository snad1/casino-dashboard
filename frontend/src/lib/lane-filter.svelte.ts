const STORE = 'casino.lanes.hidden';
/** The older pick, which listed the shown lanes and so hid every lane added after it. */
const OLD_STORE = 'casino.lanes';

/**
 * Which lanes each service's chart, bet tape and lane cards leave out. Only lanes the user
 * hid are kept, so a lane that starts later always shows. The choice is kept in this browser
 * per service; it only narrows what is shown and never widens what the api lets a user see.
 */
class LaneFilter {
	#hidden: Record<string, number[]> = $state({});

	hidden(service: string): number[] {
		return service in this.#hidden ? (this.#hidden[service] ?? []) : read(service);
	}

	#save(service: string, lanes: number[]): void {
		const value = [...new Set(lanes)].sort((a, b) => a - b);
		this.#hidden[service] = value;
		if (typeof localStorage === 'undefined') return;
		if (value.length === 0) localStorage.removeItem(`${STORE}.${service}`);
		else localStorage.setItem(`${STORE}.${service}`, value.join(','));
	}

	/** Shows only `lanes` out of `known`; `null` shows every lane. */
	show(service: string, lanes: number[] | null, known: number[]): void {
		this.#save(service, lanes === null ? [] : known.filter((n) => !lanes.includes(n)));
	}

	/** Shows or hides one lane; hiding the last lane shown shows them all again. */
	toggle(service: string, lane: number, known: number[]): void {
		const hidden = this.hidden(service).filter((n) => known.includes(n));
		const next = hidden.includes(lane) ? hidden.filter((n) => n !== lane) : [...hidden, lane];
		this.#save(service, known.every((n) => next.includes(n)) ? [] : next);
	}
}

function read(service: string): number[] {
	if (typeof localStorage === 'undefined') return [];
	localStorage.removeItem(`${OLD_STORE}.${service}`);
	return (localStorage.getItem(`${STORE}.${service}`) ?? '')
		.split(',')
		.map(Number)
		.filter((n) => Number.isInteger(n) && n > 0);
}

/** The lanes to show out of `known`: all but the hidden ones, or all when every one is hidden. */
export function visibleLanes(hidden: number[], known: number[]): number[] {
	const shown = known.filter((n) => !hidden.includes(n));
	return shown.length ? shown : known;
}

/** Whether `lane` is shown: it was not hidden, or every known lane was. */
export function laneShown(hidden: number[], known: number[], lane: number): boolean {
	if (!hidden.includes(lane)) return true;
	return known.length > 0 && known.every((n) => hidden.includes(n));
}

export const laneFilter = new LaneFilter();
