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

Freeview, Freesat and Freely share one request stream, with at least two seconds between request starts. Requests are sequential across platforms and regions. There is no daily cutoff for these access checks. Sky keeps its existing 400-request daily cap; that is an app setting, not a published provider quota.

Schedule imports and programme-detail checks run separately. Schedules are cached for twelve hours and channel lists for twenty-four. The persistent detail queue covers every upcoming broadcast in selected regions, regardless of programme type. Each batch handles up to thirty lookups or sixty-five seconds of work, then saves progress. Platforms and regions take turns. Unchecked broadcasts come first, with viewed programmes prioritised within that group.

An unchanged broadcast keeps its known flags. It is checked again within six hours of transmission if its last check was earlier. Changes to title, episode label, time, duration or broadcast locator invalidate the old match. A response can fill other showings only when their programme, service and broadcast identities match. Access timestamps record when the response was fetched or revalidated.

Detail responses have a six-hour cache. Longer provider cache lifetimes are honoured, and ETag or Last-Modified validators are used when supplied. A no-store response is not written to the response cache. Missing responses and absent flags are retried after six hours, then twelve and twenty-four hours. They are not retried on every worker pass. Expired response cache files are removed after fourteen days.

HTTP errors and network failures pause all three Everyone TV adapters. Retry-After is honoured, with a minimum one-hour pause that increases on repeated failures, up to twenty-four hours. Restarts and date changes preserve provider backoff. Old per-platform backoff is carried into the shared request state during upgrade. Cached data remains usable while fetching is paused.

The first full pass takes hours and may take more than a day, depending on the number of regions, cached responses and repeat broadcasts. New listings join the queue on later schedule imports. A source can omit access flags even after a successful lookup; those fields stay Unknown. The guide shows how many upcoming programmes have known AD status.

North East network references use Blyth's published library postcode, not a home address. Other regions resolve a representative postcode through [Postcodes.io](https://api.postcodes.io/docs/overview/) and the platform's own network lookup. [Postcode data licensing](https://api.postcodes.io/docs/licences/) applies separately. These are regional references, not predictions of reception at every address.

Sky bouquet references are factual regional identifiers cross-checked for North East against the receiver and official catalogue. Other regional identifiers are referenced from the [regional table](https://github.com/Permanently/sky-epg-xmltv/blob/main/data/regions.json); no listings are taken from that repository. Other regional services still need live verification.

## Matched descriptions from Sky

The private worker can fill an empty description from the Sky data already stored for that region. The match requires the same channel, programme title, start and end time. Case, punctuation, a leading New: label and known simulcast channel names are normalised. Known episode mismatches and conflicting candidate descriptions are rejected.

The fallback is stored separately from the original programme. Own-source descriptions take precedence. The Sky source must remain eligible for display; expired or private-only donor text is also excluded from search when it is not eligible. Access flags are never taken from the donor.

The worker queues a Sky guide for a region when an Everyone TV platform is requested. It reuses cached Sky data and stays within the existing Sky request cap. There are no extra per-programme requests for these descriptions.

Matching runs locally even when upstream requests are paused. Unchanged source snapshots are skipped, and only one region's matching index is held in memory.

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

The Everyone TV adapters import TV channels. Sky also supplies radio.

A channel can include service_type as tv or radio. It defaults to tv for existing feeds. TV and radio are shown separately. Sky imports use the official catalogue’s RA service-format flag for radio. Existing Sky entries are reconciled from the cached official catalogue without new requests.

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
