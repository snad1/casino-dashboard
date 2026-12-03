# UX patterns

Every screen of the dashboard follows the patterns below. Each one names where it was observed, how this dashboard applies it, and the accessibility rule it must meet. The patterns are described in our own words from public documentation; no branding, layout copy, screenshot or asset from any product is reused.

Sources were checked on 2026-11-19. Where a page could not be opened directly, the section says so.

Wireframes: [`wireframes/`](wireframes/) (dashboard, control, config, terminal, analytics, alerts, mobile). Tokens: [`frontend/src/lib/theme/tokens.css`](../../frontend/src/lib/theme/tokens.css).

## Sources

| Source | What we took from it |
|---|---|
| Binance Spot layout, help centre: [How to Spot Trade on Binance Website](https://www.binance.com/en/support/faq/115003765031), [Your Guide to Binance Spot Trading](https://www.binance.com/en/academy/articles/your-guide-to-binance-spot-trading) | Numbered regions: 24 h stats bar on top, chart in the centre, book and trades beside it, orders/history panel at the bottom |
| Binance Futures, help centre: [How to Customize the Binance Futures Trading Interface](https://www.binance.com/en/support/faq/a784518335b0492a9ebfa4a72e1ca092) | Modules can be added, removed, reordered and resized; a user choice of up/down colours; a "back to default layout" reset |
| Bybit, help centre: [How to Close Your Perpetual & Futures Position](https://www.bybit.com/en/help-center/article/How-to-close-Position) (direct fetch timed out; content from the search index summary) | "Close all" shows a confirmation window by default and warns about market price and slippage; the confirmation can be turned off in preferences |
| TradingView Lightweight Charts: [docs](https://tradingview.github.io/lightweight-charts/docs) (the chart library this dashboard ships) | Line, area and baseline series; `update()` for live points instead of `setData()`; one chart per container; theming through layout options |
| FreqUI, freqtrade's open-source web UI (GPL-3.0): [docs](https://www.freqtrade.io/en/stable/freq-ui/), [repo](https://github.com/freqtrade/frequi) | Dashboard of bot status and performance; trade view where the bot is started and stopped; settings for timezone and up/down candle colours; light and dark themes |
| Hummingbot Dashboard (Apache-2.0): [overview](https://hummingbot.org/dashboard/), [kill switch](https://hummingbot.org/client/global-configs/kill-switch/) | Separate pages for credentials, config, backtest, deploy and manage instances; a kill switch that stops a bot at a set performance threshold |
| W3C: [WCAG 2.2](https://www.w3.org/TR/WCAG22/) | 1.4.1 use of colour, 1.4.3 and 1.4.11 contrast, 2.3.3 animation from interactions, 2.5.8 target size |

## 1. Layout grid

**Observed:** exchange trading pages put a stats bar on top and the chart in the centre, with live lists beside it and history below; regions can be resized or hidden (Binance Spot and Futures). Bot UIs split overview and trading into separate pages (FreqUI, Hummingbot).

**We apply:**

| Width | Layout |
|---|---|
| ≥ 1280 px | Sidebar on the left; ticker header across the top; three panes: sessions (left, 260 px), chart (centre) with the lane cards row under it, bet tape (right, 284 px); system panel along the bottom |
| 768 to 1279 px | Two panes: sessions collapse into a drawer; the tape moves under the chart |
| < 768 px | One column with a bottom tab bar (see section 9) |

A service opens on **Overview** (`/<service>`): fixed numbers for a chosen window (Today, Yesterday, 7 days, 30 days or a custom date and time) as a grid of stat cards, then breakdowns, top sessions and export. **Live** (`/<service>/live`) holds the chart, daily cards, lanes and tape. The old `/<service>/analytics` link redirects to Overview with its query.

**Sidebar:** the "Casino Bots" name with a die mark on top, then one icon and label per page, grouped by service, Admin and Telegram. A toggle collapses it to a 64 px icon rail; the choice is kept in `localStorage`. Hovering or focusing the rail widens it over the page, so labels stay one move away. In rail mode each link keeps its label as its accessible name.

Panels keep fixed positions; there is no drag-and-drop layout in the first version. Gutter 16 px (`p-4`); radii from `--radius-md`. Wireframe: [`dashboard.svg`](wireframes/dashboard.svg).

## 2. Ticker header

**Observed:** a stats strip above the chart shows the pair, last price and 24 h change (Binance Spot).

**We apply:** a sticky 56 px header with service name, session profit/loss, bps, link status and one compact chip per account balance. Chips that do not fit the row wait behind a "+N" button that opens a grid, so the header never scrolls; with several keys each chip also picks that key for the page (`aria-pressed`), and "All keys" clears it. The profile menu sits at the far right (section 11). The status is one of `live`, `stale`, `down` or `events off`, the same values the lane snapshot uses. Each status has a word and an icon, not only a colour. The global "Stop all" sits at the far right, apart from navigation (section 8).

**Accessibility:** status changes are announced through a polite live region, at most once per change.

## 3. Bet tape

**Observed:** a scrolling list of recent trades beside the chart, newest on top, with buy and sell in two colours (Binance Spot "market trades"; FreqUI trade list).

**We apply:**

- Fixed 28 px rows in a virtualised list holding at most 2 000 rows.
- Columns: time, lane, amount, multiplier, result, profit, balance.
- Numbers in `font-mono` with `tabular-nums`, so digits stay aligned while they change.
- Win or loss shown three ways: `text-profit` or `text-loss`, a ▲/▼ icon, and an explicit sign.
- Hovering or focusing the tape pauses insertion. A "Pause tape" button stays in the header so a keyboard can stop it; while paused it reads "N new" and resumes the tape.
- The tape follows the chart's lane filter, and each row's lane carries that lane's line colour.

## 4. Profit and loss colour and delta animation

**Observed:** green for up and red for down, with the colour pair selectable in settings (Binance "colour preference", FreqUI candle colour setting).

**We apply:**

- Profit uses `--color-profit` and loss uses `--color-loss`. Every value also carries a sign and an arrow, because colour alone fails WCAG 1.4.1 and the green/red pair is the most common colour-vision confusion.
- When a value changes, its cell background flashes the matching colour at low opacity for `--motion-flash` (300 ms) with `--motion-ease`.
- Under `prefers-reduced-motion` the token becomes 0 ms, so there is no flash (WCAG 2.3.3); the arrow and sign still update.
- Swapping the up/down colours is a possible later setting. It only needs the two tokens redefined.

## 5. Chart controls

**Observed:** a toolbar over the chart for interval, chart type and settings; live data appended rather than redrawn (Binance Spot chart, Lightweight Charts docs).

**We apply:**

- A toolbar row: profit/balance, range presets 5 m, 15 m, 1 h, 6 h, 24 h, 7 d, 30 d, an update rate (Live, 1 s, 2 s, 5 s) and "Go live", which scrolls back to now. The server picks the resolution within its point budget; the chosen one shows at the end of the row.
- Profit draws one line per lane plus a thicker total; balance draws one line per account (key and currency), since lanes on one key share its balance.
- A legend under the toolbar has one toggle chip per line with its colour, name and latest value, so a line is never told apart by colour alone.
- A "Lanes" filter picks which lanes the chart, the bet tape and the lane cards show. It is kept per service in the browser and only narrows what the api already allows.
- Each lane keeps its colour from `--color-series-1..8` by lane id, so filtering never repaints other lines; lanes past eight reuse the palette with a dashed line.
- Live points are added with `update()`; history is loaded with `setData()` only on a range change.
- Session start and stop are shown as series markers when one lane is shown.
- Chart colours come from the tokens and are read again when the colour scheme changes.

## 6. Settings drawer

**Observed:** settings open in a panel next to the content and come back to defaults with one reset (Binance Futures "Styles"); bot config lives on its own page (Hummingbot).

**We apply:** a right-side drawer, 400 px on desktop and full screen on mobile.

1. **Pick a field:** a dropdown for enums, or an input with its bounds shown.
2. **Save:** runs the server-side dry run.
3. **Confirm:** lists each change as `old → new` with any warnings.
4. **Apply:** shows the result as a toast.

"Back" returns to edit without losing input. Secrets are masked and never editable here. Focus moves into the drawer when it opens and back to the trigger when it closes. Wireframe: [`config.svg`](wireframes/config.svg).

## 7. Confirm modal wording

**Observed:** a closing action opens a confirmation window by default and states the consequence (market price, slippage) before it runs (Bybit).

**We apply** two levels:

| Level | Title | Body | Confirm | Button |
|---|---|---|---|---|
| Basic (pause, resume, reload, start) | Verb + target: "Pause lane 2?" | One line of effect: "Lane 2 stops placing bets until you resume it." | Click | Repeats the verb: "Pause lane 2" |
| Destructive (stop, restart, reset, lanes change) | Verb + target + service: "Reset statistics for wolfbet?" | What is lost and what is kept: "The current database is archived and a fresh one starts. Sessions stay in the archive." | Type the service name, plus a fresh second factor | The exact action: "Reset statistics" |

Sample copy:

- **Stop:** "Stop wolfbet? All lanes stop after their current bet. Open sessions are saved."
- **Restart:** "Restart wolfbet? Lanes stop and start again; the live view shows them as down for a few seconds."
- **Lanes:** "Change lanes from 3 to 2? Lane 3 stops and its session ends."

"Cancel" is always the left, secondary button. Enter never confirms a destructive action. Wireframe: [`control.svg`](wireframes/control.svg).

## 8. Pause and stop placement

**Observed:** start and stop sit with the bot's trade view (FreqUI); a kill switch stops a bot at a threshold (Hummingbot).

**We apply:**

- Per-lane Pause, Resume and Stop sit on each lane card.
- Service-wide actions live on the Control page.
- The one global "Stop all" sits in the header's far right, with a dashed danger outline. It is never next to "Save" or a nav link.
- A control the role cannot use stays visible but disabled, with the reason as text (for example "Needs operator role").
- Danger actions sit in a separate "Danger zone" block.

## 9. Mobile

**Observed:** exchanges ship a separate compact mobile layout rather than shrinking the desktop grid (Binance Futures layout modes).

**We apply:**

- Below 768 px: a compact ticker (profit/loss, status, bps) with "Stop all"; then the chart, the lane cards stacked one per row, and a collapsed tape showing the last 5 bets.
- A bottom tab bar with icons: Overview, Live, Sessions, Control, Alerts. A menu button in the header opens the full sidebar as a drawer; Escape, the backdrop or any navigation closes it.
- The header drops the service name and bps below 640 px; every balance chip may move behind "+N".
- Touch targets are at least 44 × 44 px (`--touch-target`). That is above the WCAG 2.5.8 minimum of 24 px.
- Drawers and modals open full screen.

Wireframe: [`mobile.svg`](wireframes/mobile.svg).

## 10. Loaders

**We apply:** feedback on every click, at once.

- Navigation: a 2 px accent bar at the top of the page while the next route loads (`role="progressbar"`); it does not animate under `prefers-reduced-motion`.
- Buttons: `Button` and `ActionButton` take `busy`, which disables the button, sets `aria-busy` and shows a spinner in front of the label.
- First load of a page: a `Skeleton` with real text ("Loading the numbers...") and pulse blocks shaped like the content, in a `role="status"` region, so first paint is contentful.

## 11. Profile menu

**We apply:** one button with the user's initials replaces the old header dropdowns. It opens a panel with the email and roles, a "Switch service" list (health shown in words: "no events", "not installed"), a Two-factor link and Sign out. Switching keeps the same page for the new service where it exists, otherwise opens its Overview. Escape or a click outside closes the panel; Escape returns focus to the button (`aria-expanded`, `aria-controls`).

## 12. Dark theme tokens

**Observed:** dark trading UIs with a light option, and user-chosen up/down colours (FreqUI themes, Binance colour preference).

**We apply:** `tokens.css` defines everything through Tailwind's `@theme static`, so it generates utilities (`bg-canvas`, `bg-surface`, `bg-raised`, `border-line`, `border-line-strong`, `text-ink`, `text-muted`, `text-accent`, `text-profit`, `text-loss`, `text-warn`, `text-info`). Components use only these utilities, never a literal colour.

- Dark is the default. Light follows `prefers-color-scheme` unless the page sets `data-theme`.
- Fonts are system stacks only, so no font download.
- Spacing has a 4 px base. Radii are 4, 8 and 12 px.
- Motion tokens: `--motion-flash` and `--motion-ease`.

The palette is our own and is not taken from any exchange.

### Contrast (WCAG 2.2: 4.5:1 for text, 3:1 for UI components)

| Pair | Dark | Light |
|---|---|---|
| `ink` on canvas / surface / raised | 15.77 / 13.94 / 12.44 | 17.83 / 19.44 / 16.60 |
| `muted` on canvas / surface / raised | 7.80 / 6.90 / 6.15 | 7.17 / 7.81 / 6.67 |
| `accent` on canvas / surface / raised | 11.55 / 10.21 / 9.11 | 5.99 / 6.53 / 5.57 |
| `profit` on canvas / surface / raised | 8.26 / 7.30 / 6.51 | 4.98 / 5.43 / 4.64 |
| `loss` on canvas / surface / raised | 6.43 / 5.69 / 5.07 | 5.17 / 5.63 / 4.81 |
| `warn` on canvas / surface / raised | 15.73 / 13.91 / 12.41 | 5.28 / 5.75 / 4.91 |
| `info` on canvas / surface / raised | 9.23 / 8.16 / 7.28 | 5.51 / 6.01 / 5.13 |
| `on-accent` on `accent` (button label, current nav item) | 11.55 | 6.53 |
| `focus` on canvas / surface (focus ring) | 11.55 / 10.21 | 5.99 / 6.53 |
| `line-strong` on canvas / surface / raised (input borders) | 4.15 / 3.67 / 3.27 | 4.35 / 4.74 / 4.05 |

`line` is only for decorative dividers (1.45 and 1.28 dark, 1.29 and 1.41 light), never for the edge of a control.
