"""Private imports are scheduled only for platform/region selections made in the guide."""
import json
import os
import time
from pathlib import Path
from .store import database
from .personal import refresh_personal
from .sky import refresh_sky

REFRESH_FAILED = "Refresh failed. Keeping the previous listings."

def run_once(db_path,cache_root):
    if os.getenv("GUIDE_PUBLIC","true").lower()!="false":
        raise ValueError("Personal worker requires private mode")
    from .sky import sync_cached_sky_types
    sync_cached_sky_types(db_path,cache_root)
    from .descriptions import refresh_descriptions
    refresh_descriptions(db_path)
    now=int(time.time())
    with database(db_path) as db:
        jobs=[dict(row) for row in db.execute(
            # Bootstrap older listings without a metadata queue, but honour
            # the retry delay if that import or the first one has failed.
            """SELECT * FROM guide_requests WHERE requested>? AND (
                next_attempt<=? OR (
                    status<>? AND platform IN ('freeview','freesat','freely')
                    AND NOT EXISTS (SELECT 1 FROM metadata_sources m
                        WHERE m.source_id=guide_requests.platform||'-'||guide_requests.region)
                )
            ) ORDER BY updated,requested DESC LIMIT 8""",
            (now-14*86400,now,REFRESH_FAILED)).fetchall()]
    results=[]
    for job in jobs:
        platform,region=job["platform"],job["region"]
        try:
            path=Path(cache_root)/platform
            if platform=="sky":
                result=refresh_sky(db_path,path,region)
            else:
                result=refresh_personal(db_path,path,region,detail_limit=0,platform=platform)
            due=int(time.time())+43200
            status="Listings loaded."
            if result.get("paused_until",0)>time.time():
                due=result["paused_until"]
                status="Access checks paused."
        except Exception as error:
            result={"status":"retained previous data","error_type":type(error).__name__}
            due=int(time.time())+3600
            status=REFRESH_FAILED
        with database(db_path) as db,db:
            db.execute("UPDATE guide_requests SET updated=?,next_attempt=?,status=? WHERE platform=? AND region=?",
                (int(time.time()),due,status,platform,region))
        results.append({"platform":platform,"region":region,**result})
    from .metadata import fetch_details
    metadata=fetch_details(db_path,cache_root)
    results.append(metadata)
    descriptions=refresh_descriptions(db_path)
    if descriptions:results.append({"descriptions":descriptions})
    return results
