# Private Docker deployment

## Prepared target

- Docker host: Servarica. Project: tvguide. Deployment directory: /home/klittle/tvguide.
- Existing external Docker network proxy, upstream http://tvguide-web:8080.
- No application host port. Named volume tvguide_guide-data.
- Web: 192 MiB. Worker: 384 MiB. Half a CPU each.
- UID/GID 10001, read-only root filesystem, no Linux capabilities.
- GUIDE_PUBLIC=false and GUIDE_PERSONAL=true, the Compose defaults.

The source has not been uploaded and the production image has not been built or run. Local tests do not establish that the Docker deployment works.

## Address and access

The proposed address is https://tvguide.kieranl.me. Keep the existing public sites unchanged.

1. In Servarica NPM, add an HTTP host for tvguide.kieranl.me pointing to tvguide-web:8080. Restrict it to Tailscale source addresses with an NPM access list. Deny public requests, including requests sent straight to the origin with this Host header. Do not trust a caller-supplied forwarding header for that decision.
2. In the home LAN NPM instance, add the same hostname, forwarding HTTP over Tailscale to the Servarica Tailscale address on port 80. Preserve the Host header. Tailscale encrypts this hop.
3. Issue the home NPM certificate using its existing Cloudflare DNS-challenge configuration. Keep the Cloudflare credential on the home NPM host. Force HTTPS on this host.
4. Add a private DNS entry on the existing primary and secondary LAN resolvers: tvguide.kieranl.me resolves to the home NPM LAN address. Tailnet clients use those resolvers and the existing home subnet route.
5. Check the tailnet DNS fallback on Servarica. If it needs its own override, use the same private home address. Do not change unrelated DNS settings.
6. Verify LAN and tailnet resolution, certificate trust, filters and imports. Verify that an internet request to the Servarica public address is denied.

No public A, AAAA or Cloudflare proxy record is planned. ACME publishes the temporary DNS challenge needed for the trusted certificate. Certificate transparency will expose the hostname, not the listings.

Bare https://tvguide would need a locally trusted certificate authority on every client. Use the fully qualified address for ordinary browser trust and mobile installation.

Private mode controls source eligibility; it does not add authentication. The proxy access restrictions are required before enabling personal-source imports. Anyone allowed through those restrictions can use this personal guide.

## Build and start

After approval of the reviewed source and destinations:

```sh
cd /home/klittle/tvguide
docker compose build --pull
docker compose up -d
docker compose ps
docker compose logs --tail=50 web refresh
```

Open the private guide, select the platforms and region, then apply the filters. That queues a regional import. The worker checks for new selections every thirty seconds when idle. Programme details load in paced batches while work is pending. A first full pass takes hours and may take more than a day. Existing listings remain available during refresh. Run one refresh worker for this cache volume; it shares request pacing across the three Everyone TV platforms.

## Updates and rollback

Back up the Compose configuration, affected NPM/DNS entries and SQLite volume first. Use SQLite's online backup API or stop the writer before copying the database. A copy of only the main file during WAL writes is not a complete backup.

Build under a new versioned image tag, test it, then switch Compose to it. Retain the old image and volume backup. Do not prune unrelated containers or volumes.

Keep credentials, caches, provider responses and databases out of Git and image layers. Guide searches appear in URLs and may be recorded by normal proxy or Gunicorn access logs. No analytics are installed.
