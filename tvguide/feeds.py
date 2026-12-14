"""Administrator-configured feeds only. Visitors cannot supply fetch URLs."""
import gzip
import hashlib
import io
import json
import os
import socket
import ipaddress
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from defusedxml import ElementTree as ET
from .store import replace_source

MAX_DOWNLOAD = 16 * 1024 * 1024
MAX_EXPANDED = 48 * 1024 * 1024

def xml_time(value):
    from datetime import datetime
    try:
        return datetime.strptime(value.strip(), "%Y%m%d%H%M%S %z").isoformat()
    except (ValueError, AttributeError):
        raise ValueError("XMLTV times must include seconds and a numeric timezone") from None

def xmltv_dataset(content, catalogue):
    """Channel numbers come from a supplied line-up, never XMLTV display-name guesses."""
    source = catalogue["source"]
    channels = catalogue["channels"]
    known = {item["id"] for item in channels}
    programmes = []
    for _, element in ET.iterparse(io.BytesIO(content), events=("end",)):
        if element.tag != "programme":
            continue
        cid = element.get("channel")
        if cid not in known:
            element.clear()
            continue
        title = element.findtext("title", "")
        start, stop = xml_time(element.get("start")), xml_time(element.get("stop"))
        categories = {(x.text or "").strip().casefold() for x in element.findall("category")}
        kind = "film" if categories & {"film","films","movie","movies"} else "other"
        subtitles = element.findall("subtitles")
        signed = any(x.get("type") == "deaf-signed" for x in subtitles)
        ordinary_subs = any(x.get("type") != "deaf-signed" for x in subtitles)
        # Explicit extensions only. Missing flags stay unknown.
        def explicit(tag):
            item = element.find(tag)
            if item is None:
                return None
            value = (item.text or "").strip().casefold()
            if value in {"","yes","true","1"}:
                return True
            if value in {"no","false","0"}:
                return False
            raise ValueError("Unrecognised XMLTV access-service flag")
        programmes.append({
            "id": hashlib.sha256((cid+"|"+start+"|"+title).encode()).hexdigest(),
            "channel":cid,"title":title,"subtitle":element.findtext("sub-title",""),
            "description":element.findtext("desc",""),"kind":kind,"start":start,"stop":stop,
            "ad":explicit("audio-described"),"subtitles":True if ordinary_subs else None,
            "signed":True if signed else explicit("signed"),
        })
        element.clear()
    return {"source":source,"channels":channels,"programmes":programmes}

def safe_url(url, allowed_hosts):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Feeds must use HTTPS without embedded credentials")
    if not parsed.hostname or parsed.hostname not in allowed_hosts or parsed.port not in (None,443):
        raise ValueError("Feed host is not explicitly allowed")
    for result in socket.getaddrinfo(parsed.hostname,443,type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(result[4][0]).is_global:
            raise ValueError("Feed resolves to a non-public address")
    return url

class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url(newurl,self.hosts)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def retry_seconds(value, now):
    from email.utils import parsedate_to_datetime
    if not value:
        return 3600
    try:
        return max(0,int(value))
    except ValueError:
        try:
            return max(0,int(parsedate_to_datetime(value).timestamp()-now))
        except (ValueError,TypeError):
            return 3600

def refresh(config_path, db_path, public=True):
    config_path = Path(config_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    state_path = Path(db_path).with_suffix(".feed-state.json")
    try:
        state = json.loads(state_path.read_text())
    except FileNotFoundError:
        state = {}
    results = []
    for feed in config.get("feeds",[]):
        if feed.get("format") not in {"xmltv","json"}:
            raise ValueError("Unsupported feed format")
        identity = feed["id"]
        previous = state.setdefault(identity,{})
        now = datetime.now(timezone.utc).timestamp()
        minimum = max(3600,int(feed["minimum_refresh_seconds"]))
        if now < previous.get("next_attempt",0):
            results.append({"id":identity,"status":"not due"})
            continue
        catalogue = json.loads((config_path.parent/feed["catalogue"]).read_text(encoding="utf-8"))
        source = catalogue["source"]
        if public and not source.get("public_display_allowed"):
            raise ValueError("No public-display permission recorded for "+identity)
        if not source.get("permission"):
            raise ValueError("No source permission recorded for "+identity)
        expiry = source.get("permission_expires")
        if expiry and datetime.fromisoformat(expiry.replace("Z","+00:00")).timestamp() <= now:
            raise ValueError("Permission has expired for "+identity)
        if source["id"] != identity:
            raise ValueError("Feed and catalogue source IDs differ")
        hosts = feed["allowed_hosts"]
        url = safe_url(feed["url"],hosts)
        headers = {"User-Agent":"AccessibleTVGuide/0.1 (+https://tvguide.kieranl.me/sources)","Accept-Encoding":"gzip"}
        if previous.get("etag"):
            headers["If-None-Match"] = previous["etag"]
        if previous.get("modified"):
            headers["If-Modified-Since"] = previous["modified"]
        secret_name = feed.get("bearer_token_env")
        if secret_name:
            token = os.environ.get(secret_name)
            if not token:
                raise ValueError("Missing feed credential environment variable")
            headers["Authorization"] = "Bearer "+token
            # Credential-bearing requests must not redirect to another host.
            hosts = [urllib.parse.urlsplit(url).hostname]
        opener = urllib.request.build_opener(CheckedRedirect(hosts))
        previous["next_attempt"] = now+minimum
        try:
            with opener.open(urllib.request.Request(url,headers=headers),timeout=30) as response:
                payload = response.read(MAX_DOWNLOAD+1)
                if len(payload)>MAX_DOWNLOAD:
                    raise ValueError("Feed exceeds download limit")
                compressed = response.headers.get("Content-Encoding")=="gzip" or payload[:2]==b"\x1f\x8b"
                if compressed:
                    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as archive:
                        payload = archive.read(MAX_EXPANDED+1)
                if len(payload)>MAX_EXPANDED:
                    raise ValueError("Feed exceeds expanded limit")
                dataset = xmltv_dataset(payload,catalogue) if feed["format"]=="xmltv" else json.loads(payload)
                if dataset["source"] != source:
                    raise ValueError("Downloaded source declaration differs from approved catalogue")
                count = replace_source(db_path,dataset,public)
                cache_control = response.headers.get("Cache-Control","")
                import re
                match = re.search(r"(?:s-maxage|max-age)=(\d+)",cache_control)
                if match:
                    previous["next_attempt"] = now+max(minimum,int(match[1]))
                previous.update(etag=response.headers.get("ETag"),modified=response.headers.get("Last-Modified"))
                results.append({"id":identity,"status":"updated","programmes":count})
        except urllib.error.HTTPError as error:
            error.close()
            if error.code==304:
                results.append({"id":identity,"status":"unchanged"})
            elif error.code in (429,503):
                previous["next_attempt"] = now+max(minimum,retry_seconds(error.headers.get("Retry-After"),now))
                results.append({"id":identity,"status":"backing off"})
            else:
                raise RuntimeError("Feed request failed with HTTP "+str(error.code)) from None
        finally:
            state_path.parent.mkdir(parents=True,exist_ok=True)
            temporary = state_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state),encoding="utf-8")
            temporary.replace(state_path)
    return results
