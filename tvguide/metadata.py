"""Persistent, paced access checks for exact Everyone TV broadcasts."""
import hashlib
import json
import os
import re
import time
from datetime import datetime,timezone
from pathlib import Path
from .store import database

FIELDS=("ad","subtitles","signed")

def stamp(value):
    return int(value) if isinstance(value,(int,float)) else int(datetime.fromisoformat(value).timestamp())

def signature(item,event):
    values=[item["channel"],event.get("program_id"),stamp(item["start"]),stamp(item["stop"]),
            item["title"],item.get("subtitle",""),event.get("event_locator")]
    return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()

def next_check(item,checked,now):
    if all(item.get(k) is not None for k in FIELDS):
        near=stamp(item["start"])-6*3600
        return stamp(item["stop"]) if checked>=near else max(now,near)
    return now+6*3600

def prepare_snapshot(db_path,dataset,events,network):
    """Preserve exact identities and install queue changes in the import transaction."""
    source=dataset["source"]["id"];now=int(time.time())
    with database(db_path) as db:
        previous={r["id"]:dict(r) for r in db.execute("SELECT * FROM programmes WHERE source_id=?",(source,))}
        queued={r["programme_id"]:dict(r) for r in db.execute("SELECT * FROM metadata_queue WHERE source_id=?",(source,))}
        attempted={r["programme_id"]:r["attempted"] for r in db.execute("SELECT * FROM metadata_attempts WHERE source_id=?",(source,))}
    rows=[]
    for item in dataset["programmes"]:
        event=events[item["id"]];sig=signature(item,event);old=previous.get(item["id"]);job=queued.get(item["id"])
        same=old and old["title"]==item["title"] and old["subtitle"]==item.get("subtitle","") and old["start"]==stamp(item["start"]) and old["stop"]==stamp(item["stop"])
        same=same and (not job or job["signature"]==sig)
        if same:
            for key in ("description",*FIELDS):item[key]=old[key] if key=="description" or old[key] is None else bool(old[key])
            if old["checked"]:item["checked"]=datetime.fromtimestamp(old["checked"],timezone.utc).isoformat()
        if stamp(item["stop"])<=now:continue
        if same and job:
            rows.append(tuple(job[k] for k in ("source_id","programme_id","signature","parameters","event","attempted","next_attempt","failures")))
            continue
        checked=old["checked"] if same else None
        last=checked or (attempted.get(item["id"],0) if same else 0)
        due=next_check(item,checked,now) if checked else max(0,last+6*3600) if last else 0
        params={"sid":item["channel"],"nid":network,"pid":event["program_id"],"start_time":event["start_time"],"duration":event["duration"]}
        identity={k:event[k] for k in ("program_id","start_time","duration","event_locator") if k in event}
        rows.append((source,item["id"],sig,json.dumps(params),json.dumps(identity),last,due,0))
    def install(db):
        db.execute("DELETE FROM metadata_queue WHERE source_id=?",(source,))
        db.executemany("INSERT INTO metadata_queue VALUES (?,?,?,?,?,?,?,?)",rows)
        db.execute("INSERT OR IGNORE INTO metadata_sources(source_id) VALUES (?)",(source,))
    return install

def prune_cache(cache_root):
    root=Path(cache_root);marker=root/"metadata-cleanup.json";now=time.time()
    if marker.exists() and now-marker.stat().st_mtime<86400:return
    for platform in ("freeview","freesat","freely"):
        for path in (root/platform).glob("*.json"):
            if re.fullmatch(r"[0-9a-f]{64}(?:\.http)?\.json",path.name) and now-path.stat().st_mtime>14*86400:
                path.unlink()
    root.mkdir(parents=True,exist_ok=True);marker.write_text("{}",encoding="utf-8")

def fetch_details(db_path,cache_root,limit=30,source_ids=None,clients=None,time_limit=65):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":raise ValueError("Access checks require private mode")
    from .personal import everyone_client,enrich
    prune_cache(cache_root)
    clients=clients or {};now=int(time.time());started=time.monotonic();processed=0;paused=0
    with database(db_path) as db:
        if source_ids is None:
            source_ids=[r[0] for r in db.execute("SELECT s.id FROM sources s JOIN guide_requests g ON s.id=g.platform||'-'||g.region WHERE g.platform IN ('freeview','freesat','freely') AND g.requested>? AND (s.expires IS NULL OR julianday(s.expires)>julianday('now'))",(now-14*86400,))]
        eligible={r[0] for r in db.execute("SELECT id FROM sources WHERE expires IS NULL OR julianday(expires)>julianday('now')")}
        sources=[sid for sid in source_ids if sid in eligible and sid.split('-')[0] in {'freeview','freesat','freely'}]
        served={r['source_id']:r['last_served'] for r in db.execute('SELECT * FROM metadata_sources')}
    sources.sort(key=lambda sid:(served.get(sid,0),sid))
    active=list(sources)
    while active and processed<limit and time.monotonic()-started<time_limit:
        source=active.pop(0);platform=source.split('-')[0];now=int(time.time())
        with database(db_path) as db:
            row=db.execute("SELECT q.* FROM metadata_queue q JOIN programmes p ON p.source_id=q.source_id AND p.id=q.programme_id LEFT JOIN metadata_interest i ON i.source_id=q.source_id AND i.programme_id=q.programme_id WHERE q.source_id=? AND q.next_attempt<=? AND p.stop>? ORDER BY CASE WHEN q.attempted=0 THEN 0 ELSE 1 END,CASE WHEN i.requested>? THEN 0 ELSE 1 END,q.next_attempt,p.start,p.id LIMIT 1",(source,now,now,now-2*86400)).fetchone()
        if not row:continue
        job=dict(row);params=json.loads(job["parameters"])
        client=clients.setdefault(platform,None)
        if client is None:client=clients[platform]=everyone_client(Path(cache_root)/platform)
        try:detail=client.get("/api/program",params,6*3600,allow_missing=True)
        except RuntimeError:
            shared=client.read_state(client.pace_path) if hasattr(client,'pace_path') else {}
            paused=max(client.state.get('backoff_until',0),shared.get('backoff_until',0),time.time()+60)
            break
        fetched=getattr(client,'last_fetched',0) or time.time();processed+=1
        with database(db_path) as db,db:
            related=db.execute("SELECT q.*,p.channel_id,p.title,p.subtitle,p.start,p.stop,p.description,p.ad,p.subtitles,p.signed,p.checked FROM metadata_queue q JOIN programmes p ON p.source_id=q.source_id AND p.id=q.programme_id WHERE q.source_id=? AND p.channel_id=? AND p.stop>?",(source,params['sid'],now)).fetchall()
            for related_row in related:
                other=dict(related_row);event=json.loads(other['event'])
                if event.get('program_id')!=params['pid']:continue
                item={k:other[k] for k in ('title','subtitle','start','stop','description',*FIELDS)};item['channel']=other['channel_id']
                if signature(item,event)!=other['signature']:
                    db.execute('DELETE FROM metadata_queue WHERE source_id=? AND programme_id=?',(source,other['programme_id']))
                    db.execute('DELETE FROM metadata_sources WHERE source_id=?',(source,))
                    continue
                matched=enrich(item,event,detail,checked_at=fetched)
                if not matched and other['programme_id']!=job['programme_id']:continue
                complete=matched and all(item.get(k) is not None for k in FIELDS)
                failures=0 if complete else other['failures']+1
                due=next_check(item,fetched,now) if complete else now+min(86400,6*3600*2**min(failures-1,2))
                # A fresh HTTP cache lifetime also applies to a near-air recheck.
                due=max(due,min(other['stop'],getattr(client,'next_refresh_at',0) or 0))
                if matched:
                    checked=int(fetched) if any(item.get(k) is not None for k in FIELDS) else None
                    db.execute('UPDATE programmes SET description=?,ad=?,subtitles=?,signed=?,checked=? WHERE source_id=? AND id=?',(item['description'],*(item.get(k) for k in FIELDS),checked,source,other['programme_id']))
                db.execute('UPDATE metadata_queue SET attempted=?,next_attempt=?,failures=? WHERE source_id=? AND programme_id=?',(int(time.time()),due,failures,source,other['programme_id']))
            db.execute('INSERT INTO metadata_sources VALUES (?,(SELECT COALESCE(MAX(last_served),0)+1 FROM metadata_sources)) ON CONFLICT(source_id) DO UPDATE SET last_served=excluded.last_served',(source,))
        active.append(source)
    now=int(time.time());pending=0
    with database(db_path) as db,db:
        db.execute('DELETE FROM metadata_queue WHERE NOT EXISTS (SELECT 1 FROM programmes p WHERE p.source_id=metadata_queue.source_id AND p.id=metadata_queue.programme_id AND p.stop>?)',(now,))
        db.execute('DELETE FROM metadata_interest WHERE requested<?',(now-14*86400,))
        db.execute('DELETE FROM metadata_attempts WHERE attempted<?',(now-14*86400,))
        db.execute('INSERT INTO metadata_status VALUES (1,?,?) ON CONFLICT(id) DO UPDATE SET paused_until=excluded.paused_until,updated=excluded.updated',(int(paused),now))
        for source in sources:
            pending+=db.execute('SELECT COUNT(*) FROM metadata_queue WHERE source_id=? AND next_attempt<=?',(source,now)).fetchone()[0]
    return {'processed':processed,'metadata_pending':pending,'paused_until':int(paused)}
