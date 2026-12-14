import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from .catalogue import PLATFORMS, REGIONS

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, credit TEXT NOT NULL, permission TEXT NOT NULL,
 public_allowed INTEGER NOT NULL, expires TEXT, imported TEXT NOT NULL, synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS channels (
 source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
 id TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(source_id,id)
);
CREATE TABLE IF NOT EXISTS channel_types (
 source_id TEXT NOT NULL,channel_id TEXT NOT NULL,service_type TEXT NOT NULL CHECK(service_type IN ('tv','radio')),
 PRIMARY KEY(source_id,channel_id),FOREIGN KEY(source_id,channel_id) REFERENCES channels(source_id,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS channel_type_imports (source_id TEXT PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,imported TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lineups (
 source_id TEXT NOT NULL, channel_id TEXT NOT NULL, platform TEXT NOT NULL,
 region TEXT NOT NULL, number TEXT NOT NULL, subscription INTEGER NOT NULL,
 PRIMARY KEY(source_id,channel_id,platform,region),
 FOREIGN KEY(source_id,channel_id) REFERENCES channels(source_id,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS programmes (
 source_id TEXT NOT NULL, id TEXT NOT NULL, channel_id TEXT NOT NULL,
 title TEXT NOT NULL, subtitle TEXT NOT NULL, description TEXT NOT NULL, kind TEXT NOT NULL,
 start INTEGER NOT NULL, stop INTEGER NOT NULL, ad INTEGER, subtitles INTEGER, signed INTEGER, checked INTEGER,
 PRIMARY KEY(source_id,id),
 FOREIGN KEY(source_id,channel_id) REFERENCES channels(source_id,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS guide_requests (
 platform TEXT NOT NULL, region TEXT NOT NULL, requested INTEGER NOT NULL,
 updated INTEGER NOT NULL DEFAULT 0, next_attempt INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'Waiting for the first import.',
 PRIMARY KEY(platform,region)
);
CREATE TABLE IF NOT EXISTS metadata_interest (
 source_id TEXT NOT NULL, programme_id TEXT NOT NULL, requested INTEGER NOT NULL,
 PRIMARY KEY(source_id,programme_id)
);
CREATE TABLE IF NOT EXISTS metadata_attempts (
 source_id TEXT NOT NULL, programme_id TEXT NOT NULL, attempted INTEGER NOT NULL,
 PRIMARY KEY(source_id,programme_id)
);
CREATE TABLE IF NOT EXISTS programme_descriptions (
 source_id TEXT NOT NULL, programme_id TEXT NOT NULL, donor_source_id TEXT NOT NULL,
 description TEXT NOT NULL, matched INTEGER NOT NULL, PRIMARY KEY(source_id,programme_id)
);
CREATE TABLE IF NOT EXISTS description_refresh_state (
 source_id TEXT PRIMARY KEY, source_imported TEXT NOT NULL, donor_imported TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS metadata_queue (
 source_id TEXT NOT NULL, programme_id TEXT NOT NULL, signature TEXT NOT NULL,
 parameters TEXT NOT NULL, event TEXT NOT NULL, attempted INTEGER NOT NULL DEFAULT 0,
 next_attempt INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(source_id,programme_id)
);
CREATE TABLE IF NOT EXISTS metadata_sources (source_id TEXT PRIMARY KEY,last_served INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS metadata_status (id INTEGER PRIMARY KEY CHECK(id=1),paused_until INTEGER NOT NULL,updated INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS metadata_due ON metadata_queue(source_id,next_attempt);
CREATE INDEX IF NOT EXISTS programme_times ON programmes(start,stop);
CREATE INDEX IF NOT EXISTS programme_channel ON programmes(source_id,channel_id,start);
CREATE INDEX IF NOT EXISTS lineup_region ON lineups(platform,region,source_id,channel_id);
"""

@contextmanager
def database(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    migrate_types=not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='channel_types'").fetchone()
    db.executescript(SCHEMA)
    if migrate_types:
        db.execute("INSERT OR IGNORE INTO channel_types SELECT c.source_id,c.id,CASE WHEN EXISTS (SELECT 1 FROM lineups l WHERE l.source_id=c.source_id AND l.channel_id=c.id AND l.platform='sky' AND LENGTH(l.number)=4 AND SUBSTR(l.number,1,1)='0') THEN 'radio' ELSE 'tv' END FROM channels c")
        db.commit()
    if "checked" not in {row[1] for row in db.execute("PRAGMA table_info(programmes)")}:
        db.execute("ALTER TABLE programmes ADD COLUMN checked INTEGER")
        db.execute("UPDATE programmes SET checked=CAST(strftime('%s',(SELECT imported FROM sources WHERE id=programmes.source_id)) AS INTEGER) WHERE ad IS NOT NULL OR subtitles IS NOT NULL OR signed IS NOT NULL")
        db.commit()
    try:
        yield db
    finally:
        db.close()

def text(value, maximum=20000):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError("Invalid text field")
    return value

def timestamp(value):
    date = datetime.fromisoformat(text(value, 40).replace("Z", "+00:00"))
    if date.utcoffset() is None:
        raise ValueError("Schedule timestamps need an explicit UTC offset")
    return int(date.timestamp())

def flag(value):
    if value is not None and type(value) is not bool:
        raise ValueError("Access-service flags must be true, false or null")
    return None if value is None else int(value)

def replace_source(path, dataset, public=True, after_replace=None):
    """Validate before the transaction; a failed import leaves the previous guide intact."""
    source = dataset["source"]
    source_id = text(source["id"], 100)
    if not source_id or not source.get("permission"):
        raise ValueError("A source identity and recorded permission are required")
    if type(source.get("public_display_allowed")) is not bool:
        raise ValueError("Record whether public display is permitted")
    if public and source["public_display_allowed"] is not True:
        raise ValueError("This source is not approved for public display")
    expiry = source.get("permission_expires")
    if expiry and timestamp(expiry) <= datetime.now(timezone.utc).timestamp():
        raise ValueError("Source permission has expired")
    channels, lineups, programmes = [], [], []
    channel_types=[]
    channel_ids, programme_ids, lineup_ids = set(), set(), set()
    for channel in dataset["channels"]:
        cid = text(channel["id"], 150)
        if not cid or cid in channel_ids:
            raise ValueError("Duplicate or missing channel ID")
        channel_ids.add(cid)
        channels.append((source_id, cid, text(channel["name"], 200)))
        service_type=channel.get("service_type","tv")
        if service_type not in {"tv","radio"}:raise ValueError("Invalid channel service type")
        channel_types.append((source_id,cid,service_type))
        for item in channel.get("lineups", []):
            platform, region = item["platform"], item["region"]
            number = text(item["number"], 12)
            identity = (cid, platform, region)
            if platform not in PLATFORMS or region not in {*REGIONS, "*"} or not number.isdigit():
                raise ValueError("Invalid platform, region or channel number")
            if identity in lineup_ids:
                raise ValueError("Duplicate channel line-up")
            lineup_ids.add(identity)
            subscription = item.get("subscription", False)
            if type(subscription) is not bool:
                raise ValueError("Subscription must be true or false")
            lineups.append((source_id, cid, platform, region, number, int(subscription)))
    for item in dataset["programmes"]:
        pid, cid = text(item["id"], 200), text(item["channel"], 150)
        if cid not in channel_ids or not pid or pid in programme_ids:
            raise ValueError("Unknown channel or duplicate programme ID")
        programme_ids.add(pid)
        start, stop = timestamp(item["start"]), timestamp(item["stop"])
        if stop <= start or stop-start > 7*86400:
            raise ValueError("Invalid programme duration")
        kind = item.get("kind", "other")
        if kind not in {"film", "series", "sport", "news", "other"}:
            raise ValueError("Invalid programme category")
        programmes.append((source_id, pid, cid, text(item["title"], 500),
            text(item.get("subtitle", ""), 500), text(item.get("description", "")), kind,
            start, stop, flag(item.get("ad")), flag(item.get("subtitles")), flag(item.get("signed")), timestamp(item["checked"]) if item.get("checked") else int(datetime.now(timezone.utc).timestamp()) if any(item.get(f) is not None for f in ("ad","subtitles","signed")) else None))
    if not channels or not programmes:
        raise ValueError("Empty snapshots are rejected; previous listings retained")
    imported = datetime.now(timezone.utc).isoformat()
    with database(path) as db, db:
        db.execute("DELETE FROM sources WHERE id=?", (source_id,))
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?,?)",
            (source_id, text(source["name"], 200), text(source.get("credit", source["name"]), 500),
             text(source["permission"]), int(source["public_display_allowed"]), expiry, imported,
             int(bool(source.get("synthetic", False)))))
        db.executemany("INSERT INTO channels VALUES (?,?,?)", channels)
        db.executemany("INSERT INTO channel_types VALUES (?,?,?)",channel_types)
        db.execute("INSERT INTO channel_type_imports VALUES (?,?)",(source_id,imported))
        db.executemany("INSERT INTO lineups VALUES (?,?,?,?,?,?)", lineups)
        db.executemany("INSERT INTO programmes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", programmes)
        if after_replace:after_replace(db)
    return len(programmes)
