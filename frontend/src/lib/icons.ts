/** Stroke paths on a 24 px grid, drawn for this dashboard; `Icon` renders one by name. */
export const ICONS = {
	overview: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
	live: 'M3 12h4l3-7 4 14 3-7h4',
	sessions: 'M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01',
	control: 'M12 3v8M6.3 6.8a8 8 0 1 0 11.4 0',
	config: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4',
	lanes: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5',
	tools: 'M14.5 6.5a4 4 0 0 0-5 5L3.5 17.5l3 3 6-6a4 4 0 0 0 5-5l-2.5 2.5-2.5-.5-.5-2.5z',
	keys: 'M13.5 10.5a4 4 0 1 0-1 1L20 19M17 16l2-2',
	terminal: 'M4 5h16v14H4zM8 10l3 2-3 2M13 15h4',
	alerts: 'M6 16v-5a6 6 0 1 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0',
	users:
		'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20a6 6 0 0 1 12 0M16 5a3 3 0 0 1 0 6M21 20a6 6 0 0 0-4-5.6',
	audit: 'M9 3h6v3H9zM7 4.5H5V21h14V4.5h-2M8 11h8M8 15h5',
	status: 'M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01',
	telegram: 'M21 4 3 11l6 2 2 6 3-4 5 4zM9 13l9-6',
	bot: 'M5 9h14v10H5zM12 5v4M9 13h.01M15 13h.01M9 16h6',
	chevronLeft: 'M15 6l-6 6 6 6',
	chevronRight: 'M9 6l6 6-6 6',
	chevronDown: 'M6 9l6 6 6-6',
	logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
	shield: 'M12 3l7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6z',
	menu: 'M4 6h16M4 12h16M4 18h16',
	close: 'M6 6l12 12M18 6 6 18',
	wallet: 'M4 7h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4zM4 7V5h12M16 13h.01',
	check: 'M5 12l4 4 10-10'
} as const;

export type IconName = keyof typeof ICONS;
