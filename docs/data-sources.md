# Listings data

## Private official-source adapters

The private guide reads the official Freeview, Freesat, Freely and Sky backends. These adapters are undocumented and may change or stop working. They require GUIDE_PUBLIC=false and private network access; none permits public redistribution. The public source repository contains code and original test fixtures, not listings or caches.

- [Freeview site terms](https://www.freeview.co.uk/site-terms-use)
- [Freesat website terms](https://www.freesat.co.uk/legal-policies/website-terms)
- [Freely site terms](https://www.freely.co.uk/legal-policies/site-terms-use)
- [Sky website terms](https://www.sky.com/help/articles/skycom-terms-and-conditions): personal non-commercial home use only.

These terms were checked on 14 December 2026. No paid subscription or separate redistribution permission has been obtained. Private access does not override provider conditions.

Freeview, Freesat and Freely supply up to seven days in the tested guide. Sky is queried until the first empty future day, with a fourteen-day ceiling; nine days were available at the initial check. The guide shows the actual imported horizon.

Everyone TV's bulk schedules omit access flags. The adapter checks individual programme details for every programme type, matching the programme, service and broadcast locator or start time before reading explicit TV audio-description, subtitles and signing booleans. Programmes you view or search for are prioritised, including relevant unknown broadcasts hidden by an access filter. Past broadcasts are not queued for new lookups. It never copies a flag between platforms. Missing details stay unknown and are excluded by accessibility filters. Sky supplies flags with its bulk schedules. Everyone TV film and sport categories are recognised from the official frontend's genre identifiers. Other genre identifiers are kept as other rather than guessing a category.

Requests are spaced at least 1.1 seconds apart. Schedules are cached for twelve hours, catalogues and details for twenty-four. Each Everyone TV platform has a shared 300-request daily cap across regions; Sky has 400. The worker makes up to thirty programme-detail lookups per regional pass, subject to those caps. Cache hits do not spend upstream requests. An empty or missing result is not looked up again on every pass. It only refreshes regions selected within the last fourteen days. HTTP errors pause fetching for at least an hour; Retry-After may extend that. A date change resets the daily counter without clearing provider backoff. Missing future Sky dates and missing programme details are cached rather than repeatedly requested. Known flags for an unchanged broadcast are retained if a refresh is deferred. Repeated showings can share a response only when their individual broadcast identities match. A refreshed missing flag becomes unknown. Access timestamps record the original fetch, including when a cached response is used.

These limits are not enough to check every broadcast across a full week. All programme types are supported, but this is not complete access-service coverage. A permitted bulk source would be needed to guarantee that.

The initial local research/import used a larger one-off limit. That does not reset the saved daily counters or bypass the Freely backoff.

North East network references use Blyth's published library postcode, not a home address. Other regions resolve a representative postcode through [Postcodes.io](https://api.postcodes.io/docs/overview/) and the platform's own network lookup. [Postcode data licensing](https://api.postcodes.io/docs/licences/) applies separately. These are regional references, not predictions of reception at every address.

Sky bouquet references are factual regional identifiers cross-checked for North East against the receiver and official catalogue. Other regional identifiers are referenced from the [regional table](https://github.com/Permanently/sky-epg-xmltv/blob/main/data/regions.json); no listings are taken from that repository. Other regional services still need live verification.

## Matched descriptions from Sky

The private worker can fill an empty description from the Sky data already stored for that region. The match requires the same channel, programme title, start and end time. Case, punctuation, a leading New: label and known simulcast channel names are normalised. Known episode mismatches and conflicting candidate descriptions are rejected.

The fallback is stored separately from the original programme. Own-source descriptions take precedence. The Sky source must remain eligible for display; expired or private-only donor text is also excluded from search when it is not eligible. Access flags are never taken from the donor.

The worker queues a Sky guide for a region when an Everyone TV platform is requested. It reuses cached Sky data and stays within the existing Sky request cap. There are no extra per-programme requests for these descriptions.

Matching runs locally even when upstream requests are paused. Unchanged source snapshots are skipped, and only one region's matching index is held in memory.

The 300- and 400-request caps are app defaults, not published provider quotas.

## Optional licensed feeds

config/feeds.json is empty. Canonical JSON and XMLTV imports remain available for separately permitted sources. Public use requires an explicit public-display grant; personal-source data is never shown in public mode.

## Connect a feed

1. Obtain the source's permission or applicable licence. Record its permitted audience, attribution, retention, refresh interval and any expiry.
2. Copy config/catalogue.example.json to config/catalogue.json. Replace the example with the provider's actual channel IDs and regional platform numbers.
3. Copy config/feed.example.json to config/feeds.json and fill in the authorised endpoint and its allowed HTTPS hosts.
4. Pass any required credential through a server environment variable. Add that variable explicitly to the Compose refresh service; don't put credentials in URLs, catalogue files, the browser or Git.
5. Run a refresh and check region, platform, dates and access flags against the source before enabling regular updates.

```sh
docker compose run --rm refresh python -m tvguide refresh
```

For a manually supplied permitted JSON export:

```sh
docker compose run --rm -v /absolute/path/export.json:/import.json:ro refresh python -m tvguide import /import.json
```

Public imports require public_display_allowed: true. Private imports require GUIDE_PUBLIC=false and real access protection at the reverse proxy. That environment variable only controls data eligibility; it does not add authentication.

The source.permission field records the actual grant or licence. Filling it in does not itself grant permission. Withdrawn permission should be handled by removing that source from the database, not by leaving its old rows available.

## Canonical format

A dataset contains source, channels and programmes.

A source has id, name, credit, permission, public_display_allowed, optional permission_expires as an ISO timestamp with timezone, and optional synthetic for invented test data.

Each channel has id, name and lineups. Each line-up has platform (freeview, sky, freesat or freely), region (one of the keys in tvguide/catalogue.py, or * for a national fallback), number as a numeric string, and optional subscription as a boolean.

A regional entry overrides its national fallback for the same service and platform. Separate regional or platform broadcasts must have separate service IDs if their schedule or access flags differ. Don't map one platform's AD flag onto another platform without evidence.

Each programme has id, channel, title, start and stop. Dates require an explicit timezone. Optional fields are subtitle, description, kind (film, series, sport, news or other), and ad, subtitles and signed. Each access-service field is true, false or null; null means not supplied.

See tvguide/demo.py for a complete, explicitly fictional dataset.

## XMLTV

Only channels declared in the catalogue are imported. Channel numbers are never inferred from display names. Explicit film/movie categories are recognised. Standard subtitles and deaf-signed elements are supported. AD needs an explicit audio-described extension; standard XMLTV does not define it. A source-specific adapter is needed when a provider encodes AD elsewhere. Flags aren't guessed from ordinary synopsis words.

XML entities are blocked. Compressed downloads and expanded input have size limits. A complete import is validated and committed as one transaction; failures preserve the previous schedule.

## Refresh behaviour

Only the worker fetches feeds. Searches query SQLite without upstream requests. Private selections can queue a regional import.

Refreshes use the greater of the configured minimum interval, one hour and any returned cache lifetime. ETag and Last-Modified allow 304 responses. HTTP 429/503 honours Retry-After and retains the previous schedule. Other failures also retain the previous data and delay the next attempt.

Only explicitly allowed public HTTPS hosts are accepted, including redirects. Authentication headers are not sent to another host on redirect. No incoming web route accepts a feed URL or uploads.

Configured generic feeds import every supplied day without promising a fixed horizon. The current All available upcoming listings view is bounded to the next year to prevent accidental huge queries.
