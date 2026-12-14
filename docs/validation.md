# Validation

## Revised local build

- 56 Python regression tests pass. New cases cover channel/date ordering, real current and first-future selection, missing broadcasts, channel filtering, hidden unknown broadcasts queued by access filters, every programme type across the three Everyone TV adapters, exact repeat-broadcast reuse, retained known flags, cleared missing flags and provider backoff across a date change.
- Headless Chrome checks pass at 1280 and 320 pixels, plus 420 pixels in dark mode, for both programme tables and Now and next.
- axe WCAG 2 A/AA, 2.1 AA and 2.2 AA checks report no violations in those tested views. There is no page-wide horizontal overflow at the tested widths. Tables scroll within their own areas on narrow screens; keyboard horizontal scrolling is checked.
- Chrome's accessibility tree exposes native tables, column headers and row headers. Keyboard skip links, focus after filtering, channel selection, changing region, filtering without JavaScript and the explicit offline fallback pass.
- Live non-film detail responses from Freeview, Freesat and Freely matched their broadcast identities and supplied explicit AD=false and subtitles=true values. These were individual checks, not full-guide validation. Freeview reached its existing daily cap during the checks; it was not bypassed.

## Remaining checks and limitations

- The revised image has not been built or deployed. The existing deployment previously passed 38 tests inside its Linux image; that is not a Linux test of this revision.
- All programme types can be checked, but the source endpoints require individual lookups. The daily request caps cannot supply complete week-long access metadata. Filters can miss broadcasts with unknown flags.
- Manual desktop/mobile screen-reader operation and installation on a physical phone have not been tested.
- North East regional profiles were checked. Other UK choices still need live verification.

Automated checks and accessibility-tree inspection are not manual screen-reader testing.
