# Dashboard design (stage 2)

**The person.** Someone on the operations team, at a desk or on a phone during an incident,
holding the ops token. They know the fleet by deployment id and advisory id.

**Their questions.**
1. What should we fix first, and why that one? (decide) — "Fix first": the five heaviest open
   exposures by today's weight (severity × criticality, ×10 exploited, ×5 overdue), each with its
   reason in words and links to its deployment and advisory.
2. What falls due next? (watch) — "Falls due next": open exposures not yet overdue, nearest
   fix-by first, with "due in N days (day D)".
3. Is it better or worse than before, by how much? (compare) — the line under the summary:
   risk and open exposures up or down since the reading before (Refresh).
4. Everything about one deployment or advisory (find) — type a deployment id, or follow a
   link: its record (team, criticality, windows, last scan, packages) and its open exposures.
5. The required view: the five figures of `GET /summary` and the first 50 exposures of
   `GET /exposures` in the chosen ecosystem, in the service's order.

**The states.** Before open (token, ecosystem, Open, Refresh; nothing of the fleet), error
(token not the ops token or empty: a red message, the fleet hidden), reading (controls disabled,
"Reading the fleet…", `aria-busy`), opened with many / one / no exposures, filtered, refreshed
(the change line), a failed reading (amber note with "Try again"; the last good reading stays),
longest texts (64-character ids, names and versions wrap inside their cells), largest figures
(digits grouped by spacing only; the text stays the plain integer).

**The look.** One column, a dark header naming the page, a toolbar card with the token,
the ecosystem and the two buttons in fixed places, five summary cards, then the views
(Today, Deployments, Advisories, Packages, each with its own `#/` address) and the
50-row exposure list as a grid (stacked label/value cards under 640 px). States are coloured
pills: exploited red, overdue amber, open green, each with its word. Every control is at
least 44 × 44 px with a visible focus ring; no inline styles; nothing loaded from another host.
