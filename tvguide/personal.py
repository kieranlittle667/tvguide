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
    def __init__(self,cache,maximum=None,base=BASE,headers=None,require_status=True,
                 minimum_interval=1.1,pace_path=None):
        self.base=base;self.headers=headers or {};self.require_status=require_status
        self.root=Path(cache);self.root.mkdir(parents=True,exist_ok=True)
        self.requests=0;self.maximum=maximum;self.last_fetched=0;self.next_refresh_at=0
        self.minimum_interval=minimum_interval
        self.state_path=self.root/"request-budget.json"
        self.pace_path=Path(pace_path) if pace_path else self.state_path
        self.state=self.read_state(self.state_path)
        self.roll_day()
        if self.pace_path!=self.state_path:
            shared=self.read_state(self.pace_path)
            until=max([shared.get("backoff_until",0)]+[self.read_state(self.pace_path.parent/p/"request-budget.json").get("backoff_until",0) for p in ("freeview","freesat","freely")])
            if until>shared.get("backoff_until",0):
                shared["backoff_until"]=until;self.write_state(self.pace_path,shared)
    @staticmethod
    def read_state(path):
        try:return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:return {}
    @staticmethod
    def write_state(path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value),encoding="utf-8");temporary.replace(path)
    def roll_day(self):
        today=datetime.now(timezone.utc).date().isoformat()
        if self.state.get("date")!=today:
            self.state.update(date=today,requests=0)
    def save(self):self.write_state(self.state_path,self.state)
    def get(self,path,params,ttl=43200,allow_missing=False):
        url=self.base+path+("?"+urllib.parse.urlencode(params) if params else "")
        target=self.root/(hashlib.sha256(url.encode()).hexdigest()+".json")
        policy_path=target.with_suffix(".http.json")
        policy=self.read_state(policy_path)
        def lifetime():return 0 if policy.get("revalidate") else max(ttl,policy.get("max_age",0))
        if target.exists() and clock.time()-target.stat().st_mtime<lifetime():
            self.last_fetched=target.stat().st_mtime
            self.next_refresh_at=self.last_fetched+lifetime()
            return json.loads(target.read_text(encoding="utf-8"))
        self.state=self.read_state(self.state_path) or self.state;self.roll_day()
        pace=self.state if self.pace_path==self.state_path else self.read_state(self.pace_path)
        if clock.time()<max(self.state.get("backoff_until",0),pace.get("backoff_until",0)):
            raise RuntimeError("Official source requested a backoff")
        if self.maximum is not None and self.state["requests"]>=self.maximum:
            raise RuntimeError("Personal-use daily request budget reached")
        clock.sleep(min(self.minimum_interval,max(0,self.minimum_interval-(clock.time()-pace.get("last_request_at",0)))))
        headers={"User-Agent":"AccessibleTVGuide/0.4 personal-use guide","Accept":"application/json"}
        headers.update(self.headers)
        if target.exists():
            if policy.get("etag"):headers["If-None-Match"]=policy["etag"]
            if policy.get("modified"):headers["If-Modified-Since"]=policy["modified"]
        self.state["requests"]+=1;self.requests+=1
        pace["last_request_at"]=clock.time();self.state["last_request_at"]=pace["last_request_at"]
        def save_pace():
            self.save()
            if self.pace_path!=self.state_path:self.write_state(self.pace_path,pace)
        def pause(status,retry=0):
            failures=pace.get("failures",0)+1
            until=clock.time()+max(retry,min(86400,3600*2**min(failures-1,5)))
            pace.update(failures=failures,backoff_until=until,last_http_status=status)
            self.state.update(backoff_until=until,last_http_status=status)
            save_pace()
        save_pace()
        response_headers={};not_modified=False
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=20) as response:
                response_headers=response.headers
                payload=response.read(16*1024*1024+1)
                if len(payload)>16*1024*1024:raise ValueError("Official response exceeds size limit")
                data=json.loads(payload)
                if not isinstance(data,dict):raise ValueError("Official response is not an object")
                if self.require_status and data.get("status")!="success":raise ValueError("Official response did not report success")
        except urllib.error.HTTPError as error:
            response_headers=error.headers
            if error.code==304 and target.exists():
                data=json.loads(target.read_text(encoding="utf-8"));not_modified=True
            elif allow_missing and error.code==404:data={}
            else:
                from .feeds import retry_seconds
                pause(error.code,retry_seconds(error.headers.get("Retry-After"),clock.time()))
                error.close()
                raise RuntimeError("Official source HTTP error; fetching paused") from None
            error.close()
        except (urllib.error.URLError,TimeoutError,OSError,ValueError):
            pause(0)
            raise RuntimeError("Official source unavailable; fetching paused") from None
        pace.update(failures=0,backoff_until=0);self.state["backoff_until"]=0;save_pace()
        if not not_modified:policy={}
        control=response_headers.get("Cache-Control","").lower()
        age=re.search(r"(?:^|,)\s*max-age=(\d+)",control)
        if age:policy["max_age"]=int(age[1])
        if "no-cache" in control:policy["revalidate"]=True
        elif control:policy["revalidate"]=False
        for name,key in (("ETag","etag"),("Last-Modified","modified")):
            if response_headers.get(name):policy[key]=response_headers[name]
        self.last_fetched=clock.time();self.next_refresh_at=self.last_fetched+lifetime()
        if "no-store" in control:
            target.unlink(missing_ok=True);policy_path.unlink(missing_ok=True)
        else:
            if not_modified:os.utime(target,None)
            else:self.write_state(target,data)
            self.write_state(policy_path,policy)
            self.last_fetched=target.stat().st_mtime
        return data


def everyone_client(cache):
    return PersonalClient(cache,maximum=None,base="https://www."+Path(cache).name+".co.uk",
                          minimum_interval=2,pace_path=Path(cache).parent/"everyone-tv-state.json")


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
            return True
    return False


def refresh_personal(db_path,cache,region="north-east",days=7,detail_limit=30,progress=None,platform="freeview",request_budget=None):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":
        raise ValueError("Personal-use data requires GUIDE_PUBLIC=false and private network access")
    from .profiles import network_for
    from .catalogue import PLATFORMS,REGIONS
    if platform not in {"freeview","freesat","freely"}:raise ValueError("Unknown platform")
    network=network_for(platform,region,Path(cache).parent)
    client=PersonalClient(cache,maximum=request_budget,base="https://www."+platform+".co.uk",
        minimum_interval=2,pace_path=Path(cache).parent/"everyone-tv-state.json")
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
    from .metadata import prepare_snapshot,fetch_details
    install=prepare_snapshot(db_path,dataset,events,network)
    replace_source(db_path,dataset,public=False,after_replace=install)
    result=fetch_details(db_path,Path(cache).parent,limit=detail_limit,source_ids=[platform+"-"+region],clients={platform:client}) if detail_limit else {}
    with database(db_path) as db:
        row=db.execute("SELECT COUNT(*) upcoming,SUM(ad IS NOT NULL) known FROM programmes WHERE source_id=? AND stop>?",(platform+"-"+region,clock.time())).fetchone()
    return {"programmes":len(programmes),"upcoming":row["upcoming"],"access_known":row["known"] or 0,
            "details_processed":result.get("processed",0),"paused_until":result.get("paused_until",0),"requests":client.requests}
