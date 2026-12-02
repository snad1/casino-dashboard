const STORE = 'casino.lanes';

/**
 * Which lanes each service's chart, bet tape and lane cards show: `null` is every lane. The
 * choice is kept in this browser per service; it only narrows what is shown and never widens
 * what the api lets a user see.
 */
class LaneFilter {
	#selected: Record<string, number[] | null> = $state({});

	get(service: string): number[] | null {
		return service in this.#selected ? (this.#selected[service] ?? null) : read(service);
	}

	set(service: string, lanes: number[] | null): void {
		const value = lanes?.length ? [...new Set(lanes)].sort((a, b) => a - b) : null;
		this.#selected[service] = value;
		if (typeof localStorage === 'undefined') return;
		if (value === null) localStorage.removeItem(`${STORE}.${service}`);
		else localStorage.setItem(`${STORE}.${service}`, value.join(','));
	}

	/** Shows or hides one lane, out of the lanes that exist now; hiding the last shows all. */
	toggle(service: string, lane: number, known: number[]): void {
		const shown = visibleLanes(this.get(service), known);
		const next = shown.includes(lane) ? shown.filter((n) => n !== lane) : [...shown, lane];
		this.set(service, next.length === known.length ? null : next);
	}
}

function read(service: string): number[] | null {
	if (typeof localStorage === 'undefined') return null;
	const lanes = (localStorage.getItem(`${STORE}.${service}`) ?? '')
		.split(',')
		.map(Number)
		.filter((n) => Number.isInteger(n) && n > 0);
	return lanes.length ? lanes : null;
}

/**
 * The lanes to show out of `known`: the picked ones that still exist, or every lane when
 * nothing is picked or none of the picked lanes exists any more.
 */
export function visibleLanes(selected: number[] | null, known: number[]): number[] {
	const kept = selected?.filter((n) => known.includes(n)) ?? [];
	return kept.length ? kept : known;
}

/** Whether `lane` is shown; a lane that just started shows unless a live pick leaves it out. */
export function laneShown(selected: number[] | null, known: number[], lane: number): boolean {
	if (selected === null || !selected.some((n) => known.includes(n))) return true;
	return selected.includes(lane);
}

export const laneFilter = new LaneFilter();
