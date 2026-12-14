"""Private Everyone TV adapters. Never eligible for public display."""
import hashlib
import json
import os
import re
import time as clock
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from .store import replace_source, database

LONDON=ZoneInfo("Europe/London")
BASE="https://www.freeview.co.uk"

class PersonalClient:
    def __init__(self,cache,maximum=300,base=BASE,headers=None,require_status=True):
        self.base=base;self.headers=headers or {};self.require_status=require_status
        self.root=Path(cache);self.root.mkdir(parents=True,exist_ok=True)
        self.requests=0;self.maximum=maximum;self.last=0;self.last_fetched=0
        self.state_path=self.root/"request-budget.json"
        try:self.state=json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:self.state={}
        today=datetime.now(timezone.utc).date().isoformat()
        if self.state.get("date")!=today:self.state={"date":today,"requests":0,"backoff_until":self.state.get("backoff_until",0),"last_request_at":self.state.get("last_request_at",0)}
    def save(self):
        self.state_path.write_text(json.dumps(self.state),encoding="utf-8")
    def get(self,path,params,ttl=43200,allow_missing=False):
        url=self.base+path+("?" + urllib.parse.urlencode(params) if params else "")
        target=self.root/(hashlib.sha256(url.encode()).hexdigest()+".json")
        if target.exists() and clock.time()-target.stat().st_mtime<ttl:
            self.last_fetched=target.stat().st_mtime
            return json.loads(target.read_text(encoding="utf-8"))
        if clock.time()<self.state.get("backoff_until",0):
            raise RuntimeError("Official source requested a backoff")
        if self.state["requests"]>=self.maximum:
            raise RuntimeError("Personal-use daily request budget reached")
        clock.sleep(max(0,1.1-(clock.monotonic()-self.last),min(1.1,1.1-(clock.time()-self.state.get("last_request_at",0)))))
        headers={"User-Agent":"AccessibleTVGuide/0.2 personal-use guide","Accept":"application/json"}
        self.state["requests"]+=1;self.requests+=1;self.state["last_request_at"]=clock.time();self.save()
        self.last=clock.monotonic()
        headers.update(self.headers)
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=20) as response:
                payload=response.read(16*1024*1024+1)
                if len(payload)>16*1024*1024:raise ValueError("Official response exceeds size limit")
                data=json.loads(payload)
                if self.require_status and data.get("status")!="success":raise ValueError("Official response did not report success")
        except urllib.error.HTTPError as error:
            if allow_missing and error.code==404:
                error.close()
                target.write_text("{}",encoding="utf-8")
                self.last_fetched=target.stat().st_mtime
                return {}
            from .feeds import retry_seconds
            self.state["backoff_until"]=clock.time()+max(3600,retry_seconds(error.headers.get("Retry-After"),clock.time()))
            self.state["last_http_status"]=error.code
            self.save();error.close()
            raise RuntimeError("Official source HTTP error; fetching paused") from None
        temporary=target.with_suffix(".tmp")
        temporary.write_text(json.dumps(data),encoding="utf-8");temporary.replace(target)
        self.last_fetched=target.stat().st_mtime
        return data

def duration(value):
    match=re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",value)
    if not match:raise ValueError("Unsupported duration")
    return sum(int(n or 0)*factor for n,factor in zip(match.groups(),(3600,60,1)))

def parse_event(event,channel):
    start=datetime.fromisoformat(event["start_time"])
    if start.utcoffset() is None:raise ValueError("Official event lacks timezone")
    stop=start+timedelta(seconds=duration(event["duration"]))
    genre=event.get("genre","")
    kind={"1":"film","4":"sport"}.get(genre.rsplit(":",1)[-1],"other")
    return {"id":hashlib.sha256((channel+"|"+event["start_time"]+"|"+event.get("program_id","")).encode()).hexdigest(),
        "channel":channel,"title":event["main_title"],"subtitle":event.get("secondary_title") or "",
        "description":"","kind":kind,"start":start.isoformat(),"stop":stop.isoformat(),
        "ad":None,"subtitles":None,"signed":None}

def enrich(item,event,detail,checked_at=None):
    for programme in detail.get("data",{}).get("programs",[]):
        if programme.get("program_id") and programme["program_id"]!=event.get("program_id"):
            continue
        for broadcast in programme.get("events",[]):
            locator=event.get("event_locator")
            other=broadcast.get("event_locator")
            same=(locator==other) if locator and other else broadcast.get("start_time")==event.get("start_time")
            if not same:continue
            synopsis=programme.get("synopsis")
            if isinstance(synopsis,dict):
                item["description"]=next((synopsis[k] for k in ("long","medium","short") if synopsis.get(k)),"")
            access=broadcast.get("access_services",{}).get("tv",{})
            for local,remote in (("ad","audio_description"),("subtitles","subtitles"),("signed","signing")):
                value=access.get(remote)
                item[local]=value if type(value) is bool else None
            if any(item.get(key) is not None for key in ("ad","subtitles","signed")):
                item["checked"]=datetime.fromtimestamp(checked_at or clock.time(),timezone.utc).isoformat()
            else:item.pop("checked",None)
            return


def refresh_personal(db_path,cache,region="north-east",days=7,detail_limit=30,progress=None,platform="freeview",request_budget=300):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":
        raise ValueError("Personal-use data requires GUIDE_PUBLIC=false and private network access")
    from .profiles import network_for
    from .catalogue import PLATFORMS,REGIONS
    if platform not in {"freeview","freesat","freely"}:raise ValueError("Unknown platform")
    network=network_for(platform,region,Path(cache).parent)
    client=PersonalClient(cache,maximum=request_budget,base="https://www."+platform+".co.uk")
    channel_response=client.get("/api/channel-list",{"nid":network},86400)
    channels=[]
    known=set()
    for row in channel_response["data"]["services"]:
        if row.get("origination_type")!="tv":continue
        number=str(row.get("logical_channel_number",""))
        if not number.isdigit():continue
        cid=str(row["service_id"]);known.add(cid)
        channels.append({"id":cid,"name":row["title"],"lineups":[{"platform":platform,"region":region,"number":number}]})
    today=datetime.now(LONDON).date()
    programmes={};events={}
    for offset in range(min(max(1,days),7)):
        start=int(datetime.combine(today+timedelta(days=offset),time.min,LONDON).timestamp())
        bulk=client.get("/api/tv-guide",{"nid":network,"start":start})
        for channel in bulk["data"]["programs"]:
            cid=str(channel["service_id"])
            if cid not in known:continue
            for event in channel.get("events",[]):
                if not event.get("main_title") or not event.get("program_id"):continue
                item=parse_event(event,cid)
                programmes[item["id"]]=item;events[item["id"]]=event
        if progress:progress({"days_loaded":offset+1,"programmes":len(programmes),"requests":client.requests})
    dataset={"source":{"id":platform+"-"+region,"name":PLATFORMS[platform]+", "+REGIONS[region][1],
        "credit":"Listings supplied by "+PLATFORMS[platform]+" / Everyone TV for private personal use.",
        "permission":"Private use under the "+PLATFORMS[platform]+" website terms, checked 14 December 2026. No public redistribution.",
        "public_display_allowed":False},"channels":channels,"programmes":list(programmes.values())}
    # Reuse only the exact same service/broadcast identity, with an explicit metadata age.
    source_id=platform+"-"+region
    with database(db_path) as db:
        previous={row["id"]:row for row in db.execute("SELECT id,description,ad,subtitles,signed,checked FROM programmes WHERE source_id=? AND checked IS NOT NULL",(source_id,))}
    for item in programmes.values():
        old=previous.get(item["id"])
        if old:
            for key in ("description","ad","subtitles","signed"):item[key]=old[key] if key=="description" or old[key] is None else bool(old[key])
            item["checked"]=datetime.fromtimestamp(old["checked"],timezone.utc).isoformat()
    # Make the real schedule available before slow, cached metadata enrichment.
    replace_source(db_path,dataset,public=False)
    # Looking up the exact broadcast can also supply other showings of that episode.
    # Reuse only matching programme/service/broadcast identities in this platform.
    now=clock.time()
    with database(db_path) as db:
        interest={row["programme_id"]:row["requested"] for row in db.execute(
            "SELECT programme_id,requested FROM metadata_interest WHERE source_id=? AND requested>?",(source_id,int(now)-2*86400))}
    with database(db_path) as db:
        attempts={row["programme_id"]:row["attempted"] for row in db.execute("SELECT programme_id,attempted FROM metadata_attempts WHERE source_id=? AND attempted>?",(source_id,int(now)-86400))}
    upcoming=[p for p in programmes.values() if datetime.fromisoformat(p["stop"]).timestamp()>now]
    related={}
    for item in upcoming:
        related.setdefault((item["channel"],events[item["id"]]["program_id"]),[]).append(item)
    def priority(item):
        return (0 if item["id"] in interest else 1,
            0 if not item.get("checked") else 1,
            -interest.get(item["id"],0),
            0 if datetime.fromisoformat(item["start"]).timestamp()<=now else 1,
            item["start"],item["channel"])
    count=0;paused_until=0
    for item in sorted(upcoming,key=priority):
        if item.get("checked") and datetime.fromisoformat(item["checked"]).timestamp()>now-86400:continue
        if item["id"] in attempts:continue
        if count>=detail_limit:break
        event=events[item["id"]]
        params={"sid":item["channel"],"nid":network,"pid":event["program_id"],
            "start_time":event["start_time"],"duration":event["duration"]}
        try:
            detail=client.get("/api/program",params,86400,allow_missing=True)
        except RuntimeError:
            paused_until=client.state.get("backoff_until",0)
            if client.state.get("requests",0)>=client.maximum:
                tomorrow=datetime.now(timezone.utc).date()+timedelta(days=1)
                paused_until=max(paused_until,datetime.combine(tomorrow,time.min,timezone.utc).timestamp())
            break
        for matching in related[(item["channel"],event["program_id"])]:
            enrich(matching,events[matching["id"]],detail,checked_at=getattr(client,"last_fetched",clock.time()))
        with database(db_path) as db,db:
            db.execute("INSERT INTO metadata_attempts VALUES (?,?,?) ON CONFLICT(source_id,programme_id) DO UPDATE SET attempted=excluded.attempted",(source_id,item["id"],int(getattr(client,"last_fetched",clock.time()))))
            db.execute("DELETE FROM metadata_attempts WHERE attempted<?",(int(now)-7*86400,))
        count+=1
        if count%25==0:
            replace_source(db_path,dataset,public=False)
            if progress:progress({"details_processed":count,"requests":client.requests})
    replace_source(db_path,dataset,public=False)
    return {"programmes":len(programmes),"upcoming":len(upcoming),
        "access_known":sum(p["ad"] is not None for p in upcoming),
        "details_processed":count,"paused_until":int(paused_until),"requests":client.requests}
