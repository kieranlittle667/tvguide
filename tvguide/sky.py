"""Private Sky schedule adapter using the official Sky backend, not a redistributed feed."""
import os
import hashlib
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from .personal import PersonalClient
from .store import replace_source,database

# Read from the owner's Sky Q box and checked against BBC One NE HD in Sky's own catalogue.
from .profiles import SKY_BOUQUETS as BOUQUETS

def refresh_sky(db_path,cache,region="north-east",days=14,progress=None):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":
        raise ValueError("Sky personal-use data requires private access")
    if region not in BOUQUETS:raise ValueError("Sky bouquet not verified for this region")
    client=PersonalClient(cache,400,"https://awk.epgsky.com/hawk/linear",
        {"X-SkyOTT-Territory":"GB"},require_status=False)
    bouquet,sub=BOUQUETS[region]
    service_data=client.get(f"/services/{bouquet}/{sub}",{},86400)
    channels=[];ids=[]
    for service in service_data.get("services",[]):
        number=str(service.get("c",""))
        if not number.isdigit() or not service.get("t"):continue
        if int(number)>=1000:continue
        sid=str(service["sid"]);ids.append(sid)
        channels.append({"id":sid,"name":service["t"],"service_type":"radio" if service.get("sf")=="RA" else "tv","lineups":[
            {"platform":"sky","region":region,"number":number}]})
    if not channels:raise ValueError("No Sky services supplied")
    today=datetime.now(timezone.utc).date();programmes={}
    for offset in range(min(max(1,days),14)):
        date=(today+timedelta(days=offset)).strftime("%Y%m%d")
        count=0
        for index in range(0,len(ids),20):
            batch=ids[index:index+20]
            response=client.get("/schedule/"+date+"/"+",".join(batch),{},43200,allow_missing=True)
            if index==0 and not any(row.get("events") for row in response.get("schedule",[])):
                break
            for schedule in response.get("schedule",[]):
                sid=str(schedule["sid"])
                if sid not in batch:continue
                for event in schedule.get("events",[]):
                    if not event.get("t") or not event.get("d"):continue
                    begin=datetime.fromtimestamp(event["st"],timezone.utc)
                    stop=begin+timedelta(seconds=event["d"])
                    pid=sid+"-"+str(event["eid"])+"-"+str(event["st"])
                    def explicit(name):
                        value=event.get(name)
                        return value if type(value) is bool else None
                    programmes[pid]={"id":pid,"channel":sid,"title":event["t"],"description":event.get("sy") or "",
                        "subtitle":"","kind":"film" if event.get("eg")==6 else "series" if event.get("seasonnumber") else "other",
                        "start":begin.isoformat(),"stop":stop.isoformat(),"ad":explicit("ad"),"subtitles":explicit("s"),"signed":explicit("signed")}
                    count+=1
        if count==0:break
        if progress:progress({"sky_days_loaded":offset+1,"programmes":len(programmes),"requests":client.requests})
    if not programmes:raise ValueError("No Sky schedule supplied")
    dataset={"source":{"id":"sky-"+region,"name":"Sky, "+region.replace("-"," "),
        "credit":"Sky programme listings, for private personal non-commercial home use.",
        "permission":"Personal home use under https://www.sky.com/help/articles/skycom-terms-and-conditions, checked 14 December 2026. Official Sky backend is undocumented and unsupported; no public redistribution.",
        "public_display_allowed":False},"channels":channels,"programmes":list(programmes.values())}
    replace_source(db_path,dataset,public=False)
    return {"programmes":len(programmes),"requests":client.requests}


def sync_cached_sky_types(db_path,cache_root):
    """Classify existing Sky channels from the cached official catalogue, without HTTP."""
    with database(db_path) as db:
        sources=[r[0] for r in db.execute("SELECT id FROM sources WHERE id LIKE 'sky-%' AND NOT EXISTS (SELECT 1 FROM channel_type_imports t WHERE t.source_id=sources.id)")]
    for source in sources:
        region=source[4:]
        if region not in BOUQUETS:continue
        bouquet,sub=BOUQUETS[region]
        url=f"https://awk.epgsky.com/hawk/linear/services/{bouquet}/{sub}"
        path=Path(cache_root)/'sky'/(hashlib.sha256(url.encode()).hexdigest()+'.json')
        if not path.exists():continue
        services=json.loads(path.read_text(encoding='utf-8')).get('services',[])
        types={str(s['sid']):'radio' if s.get('sf')=='RA' else 'tv' for s in services if s.get('sid')}
        with database(db_path) as db,db:
            existing={r[0] for r in db.execute('SELECT id FROM channels WHERE source_id=?',(source,))}
            for channel in existing & types.keys():
                db.execute('INSERT INTO channel_types VALUES (?,?,?) ON CONFLICT(source_id,channel_id) DO UPDATE SET service_type=excluded.service_type',(source,channel,types[channel]))
            if existing and existing<=types.keys():
                db.execute('INSERT INTO channel_type_imports VALUES (?,?)',(source,datetime.now(timezone.utc).isoformat()))
