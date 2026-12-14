# TV guide

A private UK TV guide for Freeview, Sky, Freesat and Freely. It has regional channel numbers, programme search and filters for audio description, subtitles and signing.

On now lists every channel, its number and current programme on one page, grouped by provider. TV and radio are separate. Now and next has separate number and channel columns. The full guide lists each channel’s programmes in date order. Missing descriptions can come from an exact match in the Sky listings; access flags stay with their original platform.

It runs in Docker with Flask and SQLite. The interface uses native HTML controls and tables, and works without JavaScript.

The personal deployment at https://tvguide.kieranl.me is available on the LAN and tailnet. There are no pre-built downloads.

- [Run locally](docs/development.md)
- [Docker deployment](docs/deployment.md)
- [Data sources](docs/data-sources.md)
- [User guide](docs/user-guide.md)
- [Validation](docs/validation.md)

The code is MIT licensed. Programme listings have separate usage terms.
