"""Private imports are scheduled only for platform/region selections made in the guide."""
import json
import os
import time
from pathlib import Path
from .store import database
from .personal import refresh_personal
from .sky import refresh_sky

def run_once(db_path,cache_root):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":
        raise ValueError("Personal worker requires private mode")
    from .descriptions import refresh_descriptions
    refresh_descriptions(db_path)
    now=int(time.time())
    with database(db_path) as db:
        jobs=[dict(row) for row in db.execute(
            "SELECT * FROM guide_requests WHERE requested>? AND next_attempt<=? ORDER BY updated,requested DESC LIMIT 8",
            (now-14*86400,now)).fetchall()]
    results=[]
    for job in jobs:
        platform,region=job["platform"],job["region"]
        try:
            path=Path(cache_root)/platform
            if platform=="sky":
                result=refresh_sky(db_path,path,region)
            else:
                result=refresh_personal(db_path,path,region,detail_limit=30,platform=platform)
            partial=platform!="sky" and result["access_known"]<result["upcoming"]
            due=int(time.time())+(300 if partial else 43200)
            status="Checking access details." if partial else "Ready"
            if result.get("paused_until",0)>time.time():
                due=result["paused_until"]
                status="Access checks paused."
        except Exception as error:
            result={"status":"retained previous data","error_type":type(error).__name__}
            due=int(time.time())+3600
            status="Refresh failed. Keeping the previous listings."
        with database(db_path) as db,db:
            db.execute("UPDATE guide_requests SET updated=?,next_attempt=?,status=? WHERE platform=? AND region=?",
                (int(time.time()),due,status,platform,region))
        results.append({"platform":platform,"region":region,**result})
    descriptions=refresh_descriptions(db_path)
    if descriptions:results.append({"descriptions":descriptions})
    return results
