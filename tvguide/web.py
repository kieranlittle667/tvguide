import os
import json
import hashlib
from collections import OrderedDict
from datetime import datetime, date, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from flask import Flask, render_template, request, abort, Response, jsonify, send_from_directory
from .catalogue import PLATFORMS, REGIONS
from .store import database

LONDON = ZoneInfo("Europe/London")
PAGE_SIZE = 50
GUIDE_CHANNELS_PER_PAGE = 10

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(DATABASE=os.getenv("GUIDE_DATABASE", "data/guide.sqlite"),
        PUBLIC=os.getenv("GUIDE_PUBLIC", "true").lower() == "true", PERSONAL=os.getenv("GUIDE_PERSONAL","false").lower()=="true", NOW=None,
        MAX_CONTENT_LENGTH=16384, TRUSTED_HOSTS=os.getenv("GUIDE_HOSTS", "localhost,127.0.0.1,tvguide.kieranl.me").split(","))
    if test_config:
        app.config.update(test_config)

    def now():
        return app.config["NOW"] or datetime.now(timezone.utc)

    def active_sources(db):
        rows = db.execute("SELECT * FROM sources ORDER BY name").fetchall()
        return [dict(row) for row in rows if
            (not app.config["PUBLIC"] or row["public_allowed"]) and
            (not row["expires"] or datetime.fromisoformat(row["expires"].replace("Z","+00:00")) > now())]

    @app.after_request
    def headers(response):
        response.headers.update({
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            "Cache-Control": "no-store" if not request.path.startswith("/static/") else "public, max-age=3600",
        })
        return response

    @app.template_filter("uktime")
    def uktime(value, fmt="%H:%M"):
        return datetime.fromtimestamp(value, LONDON).strftime(fmt)

    @app.template_filter("iso")
    def iso(value):
        return datetime.fromtimestamp(value, timezone.utc).isoformat()

    @app.template_filter("importtime")
    def importtime(value):
        return datetime.fromisoformat(value).astimezone(LONDON).strftime("%d %B %Y at %H:%M %Z")

    @app.get("/healthz")
    def health():
        with database(app.config["DATABASE"]) as db:
            db.execute("SELECT 1").fetchone()
        return jsonify(status="ok")

    @app.get("/sources")
    def sources():
        with database(app.config["DATABASE"]) as db:
            items = active_sources(db)
        return render_template("sources.html", sources=items)

    @app.get("/offline")
    def offline():
        return render_template("offline.html")

    @app.get("/sw.js")
    def service_worker():
        return send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")

    @app.get("/")
    def guide():
        error = None
        channel_notice=""
        view=request.args.get("view","guide")
        channel_value=request.args.get("channel","")
        service_type=request.args.get("service","tv")
        channel_key=None
        args = request.args
        platforms = list(dict.fromkeys(args.getlist("platform"))) or (list(PLATFORMS) if view=="on-now" else ["freeview"])
        region = args.get("region", "north-east")
        period = args.get("range", "today")
        kind = args.get("kind", "")
        q = args.get("q", "").strip()
        flags = {name: args.get(name) == "1" for name in ("ad","subtitles","signed")}
        if args.get("preset") == "described-films":
            kind, flags["ad"], period = "film", True, "week"
        if service_type=="radio":kind="";flags=dict.fromkeys(flags,False)
        if view=="on-now":channel_value="";kind="";q="";flags=dict.fromkeys(flags,False);period="today"
        current = now().astimezone(LONDON)
        today = current.date()
        start_date = args.get("from", today.isoformat())
        end_date = args.get("to", (today+timedelta(days=6)).isoformat())
        try:
            if service_type not in {"tv","radio"}:raise ValueError("Choose TV or Radio")
            if view not in {"guide","now-next","on-now"}:raise ValueError("Choose a guide view")
            if channel_value:
                key=json.loads(channel_value)
                if not isinstance(key,list) or len(key)!=2 or any(not isinstance(v,str) or len(v)>limit for v,limit in zip(key,(100,150))):raise ValueError("Invalid channel")
                channel_key=tuple(key)
                channel_value=json.dumps(key,separators=(",",":"))
            if any(p not in PLATFORMS for p in platforms) or region not in REGIONS:
                raise ValueError("Choose a listed platform and region.")
            if kind not in ("","film","series","sport","news","other") or len(q)>160:
                raise ValueError("Choose a listed programme type and a search of at most 160 characters.")
            page = int(args.get("page", "1"))
            if view=="on-now":page=1
            if page<1 or page>10000:
                raise ValueError("Invalid results page.")
            if period == "today":
                begin, end = today, today+timedelta(days=1)
            elif period == "tomorrow":
                begin, end = today+timedelta(days=1), today+timedelta(days=2)
            elif period == "week":
                begin, end = today, today+timedelta(days=7-today.weekday())
            elif period == "seven":
                begin, end = today, today+timedelta(days=7)
            elif period == "available":
                begin, end = today, today+timedelta(days=366)
            elif period == "custom":
                begin, last = date.fromisoformat(start_date), date.fromisoformat(end_date)
                end = last+timedelta(days=1)
                if last<begin or (last-begin).days>365:
                    raise ValueError("Choose an end date on or after the start, within one year.")
            else:
                raise ValueError("Choose a listed date range.")
        except (ValueError, OverflowError):
            error = "Check the selected options and dates. The end date must be on or after the start, within one year."
            platforms, region, period, page = ["freeview"], "north-east", "today", 1
            kind, q, flags = "", "", dict.fromkeys(flags, False)
            view,channel_key,channel_value="guide",None,""
            service_type="tv"
            begin, end = today, today+timedelta(days=1)
        lower = int(datetime.combine(begin,time.min,LONDON).timestamp())
        upper = int(datetime.combine(end,time.min,LONDON).timestamp())
        # Upcoming and currently airing broadcasts only, unless historical dates were explicitly requested.
        if period != "custom":
            lower = max(lower, int(now().timestamp()))
        with database(app.config["DATABASE"]) as db:
            if not app.config["PUBLIC"] and app.config["PERSONAL"] and not error and request.headers.get("Sec-Fetch-Site")!="cross-site":
                with db:
                    for platform in list(dict.fromkeys(platforms+(["sky"] if any(p in {"freeview","freesat","freely"} for p in platforms) else []))):
                        db.execute("INSERT INTO guide_requests(platform,region,requested,status) VALUES (?,?,?,'Waiting for listings.') ON CONFLICT(platform,region) DO UPDATE SET requested=excluded.requested",
                            (platform,region,int(now().timestamp())))
            requests=[dict(row) for row in db.execute("SELECT platform,status,next_attempt FROM guide_requests WHERE region=?",(region,))]
            source_items = active_sources(db)
            source_ids = [s["id"] for s in source_items]
            valid_sources = ",".join("?" for _ in source_ids) or "NULL"
            chosen = ",".join("?" for _ in platforms)
            # A specific regional mapping replaces a national fallback for the same service/platform.
            match = f"""l.platform IN ({chosen}) AND
                (l.region=? OR (l.region='*' AND NOT EXISTS (
                    SELECT 1 FROM lineups r WHERE r.source_id=l.source_id
                    AND r.channel_id=l.channel_id AND r.platform=l.platform AND r.region=?)))
                AND p.source_id IN ({valid_sources}) AND COALESCE(ct.service_type,'tv')=?"""
            params = [*source_ids,*platforms,region,region,*source_ids,service_type]
            base = """ FROM programmes p JOIN channels c ON c.source_id=p.source_id AND c.id=p.channel_id
                LEFT JOIN channel_types ct ON ct.source_id=c.source_id AND ct.channel_id=c.id
                JOIN lineups l ON l.source_id=p.source_id AND l.channel_id=p.channel_id
                LEFT JOIN programme_descriptions d ON d.source_id=p.source_id AND d.programme_id=p.id AND d.donor_source_id IN ("""+valid_sources+") WHERE "+match
            description_sql="CASE WHEN p.description!='' THEN p.description ELSE COALESCE(d.description,'') END"
            rank="MIN(CASE l.platform WHEN 'freeview' THEN 0 WHEN 'sky' THEN 10000 WHEN 'freesat' THEN 20000 ELSE 30000 END + CAST(l.number AS INTEGER))"
            if view=="on-now":
                channel_match=match.replace("p.source_id","c.source_id")
                channel_rows=db.execute("SELECT c.id,c.source_id,c.name,"+rank+" channel_order,json_group_array(DISTINCT json_object('platform',l.platform,'number',l.number,'subscription',l.subscription)) mappings FROM channels c LEFT JOIN channel_types ct ON ct.source_id=c.source_id AND ct.channel_id=c.id JOIN lineups l ON l.source_id=c.source_id AND l.channel_id=c.id WHERE "+channel_match+" GROUP BY c.source_id,c.id ORDER BY channel_order,c.name,c.source_id",[*platforms,region,region,*source_ids,service_type]).fetchall()
            else:
                channel_rows=db.execute("SELECT c.id,c.source_id,c.name,"+rank+" channel_order,json_group_array(DISTINCT json_object('platform',l.platform,'number',l.number,'subscription',l.subscription)) mappings"+base+" GROUP BY c.source_id,c.id ORDER BY channel_order,c.name,c.source_id",params).fetchall()
            channel_options=[]
            for row in channel_rows:
                option=dict(row);option["mappings"]=sorted(json.loads(row["mappings"]),key=lambda m:(list(PLATFORMS).index(m["platform"]),int(m["number"])))
                option["value"]=json.dumps([row["source_id"],row["id"]],separators=(",",":"))
                option["label"]=" / ".join(m["number"] for m in option["mappings"])+", "+row["name"]+" ("+", ".join(PLATFORMS[m["platform"]] for m in option["mappings"])+(", radio" if service_type=="radio" else "")+")"
                channel_options.append(option)
            if channel_key and channel_key not in {(c["source_id"],c["id"]) for c in channel_options}:
                channel_notice="That station is unavailable here. Showing all stations." if service_type=="radio" else "That channel is unavailable here. Showing all channels."
                channel_key,channel_value=None,""
            if channel_key:
                base+=" AND p.source_id=? AND p.channel_id=?"
                params.extend(channel_key)
            # The regional match gives each programme one row per platform.
            # Channel and programme IDs are only unique within their source.
            instant=int(now().timestamp())
            coverage = db.execute("""
                SELECT l.platform, MIN(p.start) first, MAX(p.stop) last,
                    COUNT(DISTINCT json_array(p.source_id,p.channel_id)) channels,
                    COUNT(*) airings, COUNT(p.ad) access_known,
                    COUNT(CASE WHEN p.stop>? THEN 1 END) upcoming,
                    COUNT(CASE WHEN p.stop>? THEN p.ad END) upcoming_known
                """+base+" GROUP BY l.platform", [instant,instant,*params]).fetchall()
            pause=db.execute("SELECT paused_until FROM metadata_status WHERE id=1").fetchone()
            metadata_pause=pause[0] if pause and pause[0]>now().timestamp() else 0
            groups=OrderedDict();now_next=[];on_now_groups=OrderedDict();rows=[];total_channels=0;page_count=0;first_channel=0;last_channel=0
            if view in {"now-next","on-now"}:
                channels=[c for c in channel_options if not channel_key or (c["source_id"],c["id"])==channel_key]
                total=len(channels);total_channels=total;page_count=(total+PAGE_SIZE-1)//PAGE_SIZE
                first_channel=(page-1)*PAGE_SIZE+1 if total else 0;last_channel=min(page*PAGE_SIZE,total)
                if view=="now-next":
                    if page>max(1,(total+PAGE_SIZE-1)//PAGE_SIZE):abort(404)
                    channels=channels[(page-1)*PAGE_SIZE:page*PAGE_SIZE]
                else:
                    page_count=1 if total else 0;first_channel=1 if total else 0;last_channel=total
                if channels:
                    pairs=",".join("(?,?)" for _ in channels)
                    pair_params=[v for c in channels for v in (c["source_id"],c["id"])]
                    def first_broadcast(condition,values,order):
                        query="WITH ranked AS (SELECT p.*,"+description_sql+" description_rendered,CASE WHEN p.description='' THEN d.donor_source_id END description_donor,ROW_NUMBER() OVER(PARTITION BY p.source_id,p.channel_id ORDER BY p.start "+order+",p.id) ordinal FROM programmes p LEFT JOIN programme_descriptions d ON d.source_id=p.source_id AND d.programme_id=p.id AND d.donor_source_id IN ("+valid_sources+") WHERE (p.source_id,p.channel_id) IN ("+pairs+") AND "+condition+") SELECT * FROM ranked WHERE ordinal=1"
                        found={}
                        for row in db.execute(query,[*source_ids,*pair_params,*values]):
                            item=dict(row);item["description"]=item.pop("description_rendered");item["description_from"]="Sky" if item.get("description_donor") else None
                            found[(item["source_id"],item["channel_id"])]=item
                        return found
                    instant=int(now().timestamp())
                    current_airings=first_broadcast("start<=? AND stop>?",[instant,instant],"DESC")
                    next_airings=first_broadcast("start>?",[instant],"ASC") if view=="now-next" else {}
                    for channel in channels:
                        key=(channel["source_id"],channel["id"])
                        now_next.append({**channel,"current":current_airings.get(key),"following":next_airings.get(key)})
                if view=="on-now":
                    for provider in platforms:
                        provider_rows=[]
                        for channel in now_next:
                            for mapping in channel['mappings']:
                                if mapping['platform']==provider:provider_rows.append({**channel,'number':mapping['number']})
                        if provider_rows:on_now_groups[provider]=sorted(provider_rows,key=lambda c:(int(c['number']),c['name'],c['source_id']))
                    total=sum(len(rows) for rows in on_now_groups.values());total_channels=total;last_channel=total
                visible=[item for c in now_next for item in (c["current"],c["following"]) if item]
                pending_candidates=[]
            else:
                conditions = ["p.stop>?", "p.start<?"]
                filters = [lower,upper]
                if kind:
                    conditions.append("p.kind=?");filters.append(kind)
                for name,value in flags.items():
                    if value:conditions.append("p."+name+"=1")
                if q:
                    conditions.append("(p.title LIKE ? ESCAPE '\\' OR ("+description_sql+") LIKE ? ESCAPE '\\')")
                    term="%"+q.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
                    filters.extend([term,term])
                condition=" AND "+" AND ".join(conditions)
                group=" GROUP BY p.source_id,p.id "
                total=db.execute("SELECT COUNT(*) FROM (SELECT p.id"+base+condition+group+")",[*params,*filters]).fetchone()[0]
                matching_channels=db.execute("SELECT c.source_id,c.id,"+rank+" channel_order"+base+condition+" GROUP BY c.source_id,c.id ORDER BY channel_order,c.name,c.source_id",[*params,*filters]).fetchall()
                total_channels=len(matching_channels);page_count=(total_channels+GUIDE_CHANNELS_PER_PAGE-1)//GUIDE_CHANNELS_PER_PAGE
                if page>max(1,page_count):abort(404)
                first_channel=(page-1)*GUIDE_CHANNELS_PER_PAGE+1 if total_channels else 0;last_channel=min(page*GUIDE_CHANNELS_PER_PAGE,total_channels)
                selected_channels=matching_channels[(page-1)*GUIDE_CHANNELS_PER_PAGE:page*GUIDE_CHANNELS_PER_PAGE]
                if selected_channels:
                    pairs=','.join('(?,?)' for _ in selected_channels);values=[v for c in selected_channels for v in (c['source_id'],c['id'])]
                    rows=db.execute("SELECT p.*,"+description_sql+" description_rendered,CASE WHEN p.description='' THEN d.donor_source_id END description_donor,c.name channel_name,"+rank+" channel_order,json_group_array(DISTINCT json_object('platform',l.platform,'number',l.number,'subscription',l.subscription)) mappings"+base+condition+" AND (p.source_id,p.channel_id) IN ("+pairs+")"+group+" ORDER BY channel_order,c.name,p.source_id,p.channel_id,p.start,p.id",[*params,*filters,*values]).fetchall()
                visible=[dict(row) for row in rows]
                pending_candidates=[]
                requested_flags=[name for name,value in flags.items() if value]
                if requested_flags:
                    # Queue relevant unknown broadcasts even when the access filter hides them.
                    possible=["p.stop>?","p.start<?"]
                    values=[lower,upper]
                    if kind:possible.append("p.kind=?");values.append(kind)
                    if q:
                        possible.append("(p.title LIKE ? ESCAPE '\\' OR ("+description_sql+") LIKE ? ESCAPE '\\')")
                        values.extend([term,term])
                    possible.extend("(p."+name+" IS NULL OR p."+name+"=1)" for name in requested_flags)
                    possible.append("("+" OR ".join("p."+name+" IS NULL" for name in requested_flags)+")")
                    pending_candidates=[dict(row) for row in db.execute("SELECT p.*"+base+" AND "+" AND ".join(possible)+group+" ORDER BY p.start,p.id LIMIT 50",[*params,*values])]
                for row in visible:
                    row["description"]=row.pop("description_rendered")
                    row["description_from"]="Sky" if row.get("description_donor") else None
                    row["dom_id"]=hashlib.sha256((row["source_id"]+"|"+row["id"]).encode()).hexdigest()[:20]
                    row["mappings"]=sorted(json.loads(row["mappings"]),key=lambda m:(list(PLATFORMS).index(m["platform"]),int(m["number"])))
                    row["is_now"]=row["start"]<=now().timestamp()<row["stop"]
                    groups.setdefault((row["source_id"],row["channel_id"]),[]).append(row)
            if not app.config["PUBLIC"] and app.config["PERSONAL"] and not error and request.headers.get("Sec-Fetch-Site")!="cross-site":
                instant=int(now().timestamp())
                with db:
                    for item in visible+pending_candidates:
                        if item["stop"]>instant and item["source_id"].split("-",1)[0] in {"freeview","freesat","freely"} and (item["ad"] is None or not item.get("checked") or item["checked"]<instant-86400):
                            db.execute("INSERT INTO metadata_interest VALUES (?,?,?) ON CONFLICT(source_id,programme_id) DO UPDATE SET requested=excluded.requested",(item["source_id"],item["id"],instant))
                    db.execute("DELETE FROM metadata_interest WHERE requested<?",(instant-7*86400,))
        def page_url(number):
            values = args.to_dict(flat=False)
            values["page"] = [str(number)]
            values["platform"] = platforms
            values.update({"region":[region],"range":[period],"kind":[kind]})
            values.pop("preset",None)
            for k,v in flags.items():
                values[k] = ["1"] if v else []
            return "/?"+urlencode([(k,v) for k,items in values.items() for v in items])+"#results"
        def view_url(value,keep_channel=True):
            values=[("platform",p) for p in platforms]+[("region",region),("service",service_type),("view",value)]
            if channel_value and keep_channel:values.append(("channel",channel_value))
            return "/?"+urlencode(values)+"#results"
        def channel_guide_url(value):
            return "/?"+urlencode([("platform",p) for p in platforms]+[("region",region),("service",service_type),("view","guide"),("channel",value)])+"#results"
        return render_template("guide.html", platforms=PLATFORMS, selected=platforms, regions=REGIONS,
            on_now_groups=on_now_groups,service_type=service_type,total_channels=total_channels,first_channel=first_channel,last_channel=last_channel,region=region, period=period, kind=kind, q=q, flags=flags, start_date=start_date,end_date=end_date,
            channel_guide_url=channel_guide_url,channel_notice=channel_notice,view=view,view_url=view_url,channel_options=channel_options,channel_value=channel_value,now_next=now_next,
            groups=groups,total=total,page=page,pages=page_count,previous=page_url(page-1),
            next_url=page_url(page+1),metadata_pause=metadata_pause,metadata_incomplete=any(r["upcoming_known"]<r["upcoming"] for r in coverage),coverage=coverage,sources=source_items,
            synthetic=any(s["synthetic"] for s in source_items),error=error,requests=requests,personal=app.config["PERSONAL"] and not app.config["PUBLIC"]),400 if error else 200

    return app
