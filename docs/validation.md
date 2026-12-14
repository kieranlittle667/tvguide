# Validation

## Local revision

- 121 Python tests pass.
- Programme pages contain up to ten complete channel schedules. Tests cover more than fifty programmes on one channel, page boundaries, selected-channel schedules and filters across pages.
- TV excludes radio by default. Tests cover the separate radio guide and Now and next, leading zeros in station numbers, radio labels, hidden TV access controls and invalid service types.
- Sky imports use the official radio service flag. Existing entries are reconciled from the cached catalogue, including the non-standard audio service on channel 996, without HTTP requests.
- On now tests cover all four providers, more than fifty channels, channels without listings, actual current broadcasts, provider-specific numbers, radio, filter isolation and private-source exclusion.
- Existing metadata fetching, pacing, backoff, privacy, search and description tests still pass.

The cached Sky guide showed TV channels 101 to 110 on the first programme page and continued at 111 on the next. Radio started at 0101 in its own view. These checks passed at 1280 and 320 pixels.

Both guide views also passed the existing headless Chrome checks at 1280 and 320 pixels, plus 420 pixels in dark mode. The tested pages had no axe WCAG A/AA violations or page-wide horizontal overflow. Radio pages passed the same axe checks at 1280 and 320 pixels. Table headers, keyboard scrolling, filter-result focus, no-JavaScript filters and offline styles passed.

The On now page also passed desktop and mobile checks at 1280, 320 and 420 pixels, including dark mode, native table headers, mobile keyboard scrolling, radio separation and no-JavaScript operation. All four providers were present, with every channel shown on one page and no axe WCAG A/AA violations in the tested views.

The separate preview database contains real cached listings. No upstream requests were needed for these checks.

## Limits

Manual screen-reader operation has not been tested.
