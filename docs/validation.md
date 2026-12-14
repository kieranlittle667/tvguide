# Validation

## Local revision

- 100 Python tests pass.
- A 325-broadcast test completes through successive worker runs, beyond the old daily cutoff.
- Queue tests cover restart recovery, platform and region fairness, verified repeat broadcasts, changed identities, atomic schedule replacement, migration from the old cap pause, missing flags and near-air rechecks.
- HTTP tests cover shared two-second pacing, shared provider backoff, legacy backoff migration, network failures, ETag revalidation, provider cache lifetimes and no-store responses.
- Existing matching, privacy, expiry, search, table and filter tests remain in the suite.

The real-cache migration check queued all upcoming broadcasts from 67,608 stored programmes across Freeview, Freesat and Freely, using a separate local database without upstream requests.

Three paced live programme requests also passed through the new queue into a separate local database: Freeview and Freesat returned explicit AD=true, and a non-film Freely listing returned explicit AD=false. All three supplied subtitles and signing flags. This checks the fetch-and-save path, not full-guide coverage.

Both views passed headless Chrome checks at 1280 and 320 pixels, plus 420 pixels in dark mode. The tested views had no axe WCAG A/AA violations or page-wide horizontal overflow. Native table headers, channel numbers, keyboard table scrolling, filter-result focus, no-JavaScript filtering and offline styles passed.

## Limits

A successful programme lookup can still omit access flags. Missing fields remain Unknown and are retried later. The first full pass needs time to work through the queue.

The new Linux image, deployed worker and manual screen-reader operation have not been tested.
