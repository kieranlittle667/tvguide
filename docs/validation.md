# Validation

## Local revision

- 70 Python tests pass.
- Description matching is tested for channel, region, title, start/end time, conflicting text, episode mismatches, own-source priority and unchanged access flags.
- Public/private isolation and expired donor descriptions are tested for display and search.
- The cached North East data has 19,608 Freeview programmes. Descriptions increased from 788 to 13,689 using 12,901 matches with Sky. Freesat gained 14,402 descriptions and Freely gained 14,184. No new API requests were used for this cache test.
- Channel numbers have a dedicated column in Now and next and appear in full-guide channel headings.

Both views passed headless Chrome checks at 1280 and 320 pixels, plus 420 pixels in dark mode. The tested pages had no axe WCAG 2 A/AA, 2.1 AA or 2.2 AA violations and no page-wide horizontal overflow. Native table headers, the Number column, keyboard table scrolling, filter-result focus, no-JavaScript filtering and offline styles passed.

## Limits

A matching description does not confirm an access service on another platform. AD, subtitles and signing remain platform-specific.

Descriptions remain missing where there is no suitable Sky listing. The North East cache was checked; other regions still need live checks.

The revised Linux image and manual screen-reader operation have not been tested.
