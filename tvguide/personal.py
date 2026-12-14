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
        self.requests=0;self.maximum=maximum;self.last=0
        self.state_path=self.root/"request-budget.json"
        try:self.state=json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:self.state={}
        today=datetime.now(timezone.utc).date().isoformat()
        if self.state.get("date")!=today:self.state={"date":today,"requests":0,"backoff_until":0}
    def save(self):
        self.state_path.write_text(json.dumps(self.state),encoding="utf-8")
    def get(self,path,params,ttl=43200,allow_missing=False):
        url=self.base+path+("?" + urllib.parse.urlencode(params) if params else "")
        target=self.root/(hashlib.sha256(url.encode()).hexdigest()+".json")
        if target.exists() and clock.time()-target.stat().st_mtime<ttl:
            return json.loads(target.read_text(encoding="utf-8"))
        if clock.time()<self.state.get("backoff_until",0):
            raise RuntimeError("Official source requested a backoff")
        if self.state["requests"]>=self.maximum:
            raise RuntimeError("Personal-use daily request budget reached")
        clock.sleep(max(0,1.1-(clock.monotonic()-self.last)))
        headers={"User-Agent":"AccessibleTVGuide/0.1 personal-use guide","Accept":"application/json"}
        self.state["requests"]+=1;self.requests+=1;self.save()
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
                return {}
            from .feeds import retry_seconds
            self.state["backoff_until"]=clock.time()+max(3600,retry_seconds(error.headers.get("Retry-After"),clock.time()))
            self.state["last_http_status"]=error.code
            self.save();error.close()
            raise RuntimeError("Official source HTTP error; fetching paused") from None
        temporary=target.with_suffix(".tmp")
        temporary.write_text(json.dumps(data),encoding="utf-8");temporary.replace(target)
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
    kind={"1":"film","2":"news","4":"sport"}.get(genre.rsplit(":",1)[-1],"other")
    return {"id":hashlib.sha256((channel+"|"+event["start_time"]+"|"+event.get("program_id","")).encode()).hexdigest(),
        "channel":channel,"title":event["main_title"],"subtitle":event.get("secondary_title") or "",
        "description":"","kind":kind,"start":start.isoformat(),"stop":stop.isoformat(),
        "ad":None,"subtitles":None,"signed":None}

def enrich(item,event,detail):
    for programme in detail.get("data",{}).get("programs",[]):
        synopsis=programme.get("synopsis")
        if isinstance(synopsis,dict):
            item["description"]=next((synopsis[k] for k in ("long","medium","short") if synopsis.get(k)),"")
        for broadcast in programme.get("events",[]):
            same_locator=event.get("event_locator") and broadcast.get("event_locator")==event["event_locator"]
            has_locators=event.get("event_locator") and broadcast.get("event_locator")
            same_start=broadcast.get("start_time")==event.get("start_time")
            if not (same_locator if has_locators else same_start):continue
            access=broadcast.get("access_services",{}).get("tv",{})
            for local,remote in (("ad","audio_description"),("subtitles","subtitles"),("signed","signing")):
                value=access.get(remote)
                if type(value) is bool:item[local]=value
            if any(item.get(key) is not None for key in ("ad","subtitles","signed")):
                item["checked"]=datetime.now(timezone.utc).isoformat()
            return

def refresh_personal(db_path,cache,region="north-east",days=7,film_details=800,progress=None,platform="freeview",request_budget=300):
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
        previous={row["id"]:row for row in db.execute("SELECT id,description,ad,subtitles,signed,checked FROM programmes WHERE source_id=? AND checked>?",(source_id,int(clock.time())-86400))}
    for item in programmes.values():
        old=previous.get(item["id"])
        if old:
            for key in ("description","ad","subtitles","signed"):item[key]=old[key] if key=="description" or old[key] is None else bool(old[key])
            item["checked"]=datetime.fromtimestamp(old["checked"],timezone.utc).isoformat()
    # Make the real schedule available before slow, cached metadata enrichment.
    replace_source(db_path,dataset,public=False)
    films=[p for p in programmes.values() if p["kind"]=="film"]
    count=0
    before_details=client.requests
    for item in sorted(films,key=lambda p:p["start"]):
        if item.get("checked"):
            count+=1;continue
        if client.requests-before_details>=film_details:break
        event=events[item["id"]]
        params={"sid":item["channel"],"nid":network,"pid":event["program_id"],"start":event["start_time"],"duration":event["duration"]}
        try:
            detail=client.get("/api/program",params,86400,allow_missing=True)
        except RuntimeError:
            if progress:progress({"metadata":"paused","films_processed":count,"requests":client.requests})
            break
        enrich(item,event,detail);count+=1
        if count%25==0:
            replace_source(db_path,dataset,public=False)
            if progress:progress({"films_processed":count,"film_airings":len(films),"requests":client.requests})
    replace_source(db_path,dataset,public=False)
    return {"programmes":len(programmes),"film_airings":len(films),"films_processed":sum(bool(p.get("checked")) for p in films),
        "films_with_ad":sum(p["ad"] is True for p in films),"requests":client.requests}
