# Validation

## Completed locally

- 38 Python regression tests passed, covering filters, regional channel numbers, unknown access flags, atomic imports, permissions and expiry, date boundaries, input escaping, XML entities, private import queues and persistent HTTP backoff.
- Headless Chrome checks passed at 1280 and 320 pixels, and dark mode at 420 pixels, without horizontal overflow.
- axe WCAG 2 A/AA, 2.1 AA and 2.2 AA reported no violations in the tested guide views.
- The film preset, platform comparison, Wales selection, keyboard skip link, filtering without JavaScript and explicit PWA offline fallback passed.
- Private North East schedules were imported from all four official sources. At the initial check, Freeview, Freesat and Freely supplied seven days; Sky supplied nine.
- Freeview/Freesat/Freely detail responses were checked for explicit per-broadcast TV access flags. Sky flags came from its schedule response. Unknown flags remain unknown.

Browser checks passed with both labelled fictional fixtures and the private live North East dataset. Local live-data checks do not establish complete coverage or the correctness of every listing.

## Known limits and remaining checks

- Freeview, Freesat and Freely film metadata is incomplete and collected within request limits. Other programme types may have no access flags yet. AD searches are not an exhaustive list.
- Freely paused further requests after an HTTP error during the initial detail pass. The existing schedule was retained.
- North East regional profiles were checked. Other UK choices use representative postcodes or regional Sky bouquets and still need live verification.
- Docker build/runtime, private DNS, certificates, NPM restrictions and outside-network denial await deployment approval and testing.
- Installation on a physical phone and manual desktop/mobile screen-reader operation have not been tested.

Automated accessibility checks are not screen-reader testing.
