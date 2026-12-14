"""Private Sky schedule adapter using the official Sky backend, not a redistributed feed."""
import os
from datetime import datetime, timedelta, timezone
from .personal import PersonalClient
from .store import replace_source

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
        channels.append({"id":sid,"name":service["t"],"lineups":[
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
