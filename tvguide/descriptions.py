"""Reuse descriptions from matching private Sky listings. Never copy access flags."""
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from .catalogue import REGIONS
from .store import database

def normalise(value):
    return "".join(c for c in unicodedata.normalize("NFKC",value).casefold() if c.isalnum() or c=="+")

def channel_key(name, number):
    name=normalise(re.sub(r"\s*HD$","",name,flags=re.I))
    if name.startswith("bbcone") and number in {"1","101"}:return "bbc-one-regional"
    if name.startswith("bbctwo") and number in {"2","102"}:return "bbc-two-regional"
    if name.startswith("itv1") and number in {"3","103"}:return "itv1-regional"
    if name=="channel5" or name.startswith("channel5+"):return "5"+name[len("channel5"):]
    return name

def title_key(value):
    return normalise(re.sub(r"^New:\s*","",value,flags=re.I))

def episode(value):
    for pattern in (r"\bS(\d+)\s*(?:E|Ep)\s*(\d+)\b",r"\bSeries\s*:?\s*(\d+)\s*[,;:]\s*(?:episode\s*)?(\d+)\b"):
        found=re.search(pattern,value,re.I)
        if found:return tuple(map(int,found.groups()))
    return None

def refresh_descriptions(db_path):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":
        raise ValueError("Private description matching requires private mode")
    now=datetime.now(timezone.utc)
    def active(source):
        return source and (not source["expires"] or datetime.fromisoformat(source["expires"].replace("Z","+00:00"))>now)
    counts={}
    with database(db_path) as db:
        sources={r["id"]:dict(r) for r in db.execute("SELECT * FROM sources")}
        cached_region=None;index={}
        for source_id,source in sorted(sources.items(),key=lambda entry:entry[0].partition("-")[2]):
            platform,_,region=source_id.partition("-")
            if platform not in {"freeview","freesat","freely"} or region not in REGIONS:continue
            donor_id="sky-"+region;donor=sources.get(donor_id)
            if not active(source) or not active(donor):
                with db:
                    db.execute("DELETE FROM programme_descriptions WHERE source_id=?",(source_id,))
                    db.execute("DELETE FROM description_refresh_state WHERE source_id=?",(source_id,))
                continue
            state=db.execute("SELECT * FROM description_refresh_state WHERE source_id=?",(source_id,)).fetchone()
            if state and state["source_imported"]==source["imported"] and state["donor_imported"]==donor["imported"]:continue
            def channels(sid,provider):
                return {r["id"]:channel_key(r["name"],str(r["number"])) for r in db.execute(
                    "SELECT c.id,c.name,MIN(CAST(l.number AS INTEGER)) number FROM channels c JOIN lineups l ON l.source_id=c.source_id AND l.channel_id=c.id WHERE c.source_id=? AND l.platform=? AND l.region=? GROUP BY c.id",(sid,provider,region))}
            matches=[]
            if region!=cached_region:
                index={}
                wanted=set()
                for provider in ("freeview","freesat","freely"):
                    if provider+"-"+region in sources:wanted.update(channels(provider+"-"+region,provider).values())
                donor_channels=channels(donor_id,"sky")
                for row in db.execute("SELECT * FROM programmes WHERE source_id=? AND description!=''",(donor_id,)):
                    key=(donor_channels.get(row["channel_id"]),row["start"],row["stop"],title_key(row["title"]))
                    if key[0] in wanted:index.setdefault(key,set()).add((row["description"].strip(),episode(row["subtitle"])))
                cached_region=region
            own_channels=channels(source_id,platform)
            for row in db.execute("SELECT * FROM programmes WHERE source_id=? AND description=''",(source_id,)):
                key=(own_channels.get(row["channel_id"]),row["start"],row["stop"],title_key(row["title"]))
                own_episode=episode(row["subtitle"])
                descriptions={text for text,donor_episode in index.get(key,set())
                    if text and not (own_episode and donor_episode and own_episode!=donor_episode)}
                if len(descriptions)==1:
                    matches.append((source_id,row["id"],donor_id,descriptions.pop(),int(time.time())))
            with db:
                db.execute("DELETE FROM programme_descriptions WHERE source_id=?",(source_id,))
                db.executemany("INSERT INTO programme_descriptions VALUES (?,?,?,?,?)",matches)
                db.execute("INSERT INTO description_refresh_state VALUES (?,?,?) ON CONFLICT(source_id) DO UPDATE SET source_imported=excluded.source_imported,donor_imported=excluded.donor_imported",(source_id,source["imported"],donor["imported"]))
            counts[source_id]=len(matches)
    return counts
