from datetime import datetime, timedelta, timezone
from .catalogue import PLATFORMS,REGIONS
def dataset(now=None):
    now=(now or datetime.now(timezone.utc)).replace(hour=19,minute=0,second=0,microsecond=0)
    channels=[]
    for n,name in enumerate(["Demo One","Demo Films","Demo Stories"],1):
        channels.append({"id":"demo-"+str(n),"name":name,"lineups":[
            {"platform":platform,"region":region,"number":str(10*n+p),"subscription":platform=="sky" and n==2}
            for p,platform in enumerate(PLATFORMS) for region in REGIONS]})
    programmes=[]
    for day in range(14):
        for n,channel in enumerate(channels):
            start=now+timedelta(days=day,hours=n)
            programmes.append({"id":str(day)+"-"+str(n),"channel":channel["id"],
                "title":["The lighthouse journey","A winter adventure","Stories by the sea"][n],
                "subtitle":"Fictional demonstration programme","description":"This is an invented listing for testing the guide. It is not a real broadcast.",
                "kind":"film" if n<2 else "series","start":start.isoformat(),"stop":(start+timedelta(hours=2)).isoformat(),
                "ad":True if n==0 else False if n==1 else None,"subtitles":True,"signed":True if n==2 else None})
    return {"source":{"id":"demonstration","name":"Fictional demonstration data","credit":"Original test fixtures, not live listings.",
        "permission":"Original synthetic data supplied with the source code under its MIT licence.",
        "public_display_allowed":True,"synthetic":True},"channels":channels,"programmes":programmes}
