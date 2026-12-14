# TV guide

A small private UK TV guide with filters for audio description, subtitles, sign language and films. Compare Freeview, Sky, Freesat and Freely, with regional channel numbers and UK local times. The programme guide uses tables in channel-number order, then date and time order. A separate Now and next view shows the current and next broadcast on each channel.

It uses ordinary HTML controls, works without JavaScript and can be installed as a mobile web app. Flask and SQLite run in Docker.

The optional official-source adapters are for personal use behind LAN or tailnet access controls. Sky supplies access flags with its schedule. The other platforms need individual lookups for access information. All programme types are eligible, with priority given to broadcasts you view or search for. Request limits mean filtered results can remain incomplete. The guide shows the actual date range and metadata coverage.

- [Run it locally](docs/development.md)
- [Deploy privately with Docker and Nginx Proxy Manager](docs/deployment.md)
- [Listings sources and limits](docs/data-sources.md)
- [Use the guide](docs/user-guide.md)
- [Test results and limitations](docs/validation.md)

There are no pre-built downloads. The personal deployment at https://tvguide.kieranl.me requires LAN or tailnet access.

The code is MIT licensed. That licence does not cover third-party listings, channel logos or programme artwork.
