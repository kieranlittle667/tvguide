# Using the TV guide

## Contents

- [Install and get started](#install-and-get-started)
- [Choose a platform and region](#choose-a-platform-and-region)
- [See what is on now and next](#see-what-is-on-now-and-next)
- [Find audio-described films](#find-audio-described-films)
- [Search and read programme details](#search-and-read-programme-details)
- [Keyboard and screen readers](#keyboard-and-screen-readers)
- [Listings and offline use](#listings-and-offline-use)

## Install and get started

Open https://tvguide.kieranl.me on your home LAN or connected tailnet after deployment. An installation isn't required. The local review preview is separate.

On Android, use the browser's Install app or Add to home screen option. On iPhone, use Safari's Share menu, then Add to Home Screen. Browser versions may use slightly different menu names.

The service needs a permitted listings source. If none is connected, it says so. A demonstration banner means the programmes and channel numbers are fictional.

## Choose a platform and region

1. Under Platforms, tick Freeview, Sky, Freesat or Freely. You can compare several.
2. Choose TV region. The initial selection is North East and Cumbria for NE24.
3. Leave Channel set to All channels, or choose a channel by its number and name.
4. Choose When, then select Show programmes.

Region choices cover England, Scotland, Wales and Northern Ireland. They are selectors, not a postcode-to-transmitter prediction. Each connected feed must supply the relevant regional service and channel numbers. Missing regional data isn't replaced with a guessed London schedule.

Sky includes subscription channels where the provider supplies them. Channel numbers are shown in text beside each broadcast.

## See what is on now and next

1. Select Now and next under Guide views.
2. Choose your platforms and TV region. Leave Channel set to All channels or choose one.
3. Select Show channels.

The table lists channel numbers and names, then On now and Next. These are the actual current and first upcoming broadcasts. A missing listing is stated explicitly. Selecting a channel name opens its programme guide. Programme-type, search and access-service filters apply to the programme guide, so they do not hide the actual current or next broadcast.

## Find audio-described films

1. Choose the platforms and region you want.
2. Select Audio-described films this week.
3. Read the matching programmes in channel-number order, then date and time order.

This shows upcoming and currently airing films through Sunday of the current UK calendar week. To look further ahead, select All available upcoming listings, then Show programmes.

You can also select Films under Programme type and tick Audio description manually. Selecting multiple access services requires every selected service to be confirmed.

## Search and read programme details

Search titles and descriptions accepts ordinary text. Select Show programmes to apply it.

The programme guide is ordered by channel number, then date and time within each channel. Each channel has a table with Date and time, Programme and Audio description columns. Use your screen reader's table commands to read the row and column headers. Open Details for a synopsis, subtitles and sign-language flags. Not supplied means unknown.

The page address includes the filters, so you can bookmark or share a search. Avoid putting personal information in a search you share.

## Keyboard and screen readers

The guide uses native checkboxes, select controls, buttons and expandable details. Use Tab and Shift+Tab to move between controls, and your screen reader's usual heading and form commands.

The Skip to main content link bypasses the site header. The guide also has Skip to guide filters and Skip to results links. Applying filters moves to the results heading when JavaScript is available. Without JavaScript, filtering still works through an ordinary page load.

There are no custom shortcuts. The same browser and screen-reader navigation applies on Windows and macOS; use your own screen reader's commands where they differ.

The controls reflow on narrow screens and with enlarged text. Tables keep readable column widths and scroll within their own area. The scroll area can receive keyboard focus; use the browser's scrolling controls or your screen reader's table commands. No action depends on colour or mouse hover.

## Listings and offline use

Times use Europe/London and account for GMT and BST. A programme crossing midnight includes its end date.

Available dates and data freshness shows the supplied date range for each selected platform. The earliest and latest timestamps don't guarantee complete listings between them.

Not supplied is different from No. Access-service filters exclude programmes whose relevant flag is unknown. Sky supplies flags with its schedule. Freeview, Freesat and Freely access details are checked for every programme type. Programmes you view or search for get priority, but the daily request limits are not enough to check a complete week. Results can miss described programmes while their flags are unknown. Refresh the page to see newly checked details.

A newly selected region queues a private import. Open Regional import status to check progress. Allow a few minutes, then select Show programmes again. Provider limits may pause the import for longer.

The PWA caches its shell, not schedules. When offline it asks you to reconnect instead of presenting an old schedule as current.
