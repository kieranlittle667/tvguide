import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
from tvguide.demo import dataset
from tvguide.store import replace_source, database
from tvguide.web import create_app
from tvguide.feeds import xmltv_dataset, safe_url, retry_seconds
from defusedxml.common import DefusedXmlException

NOW=datetime(2026,12,14,12,tzinfo=timezone.utc)

class GuideTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.temp.name)/"guide.sqlite")
        self.data=dataset(NOW)
        replace_source(self.path,self.data)
        self.app=create_app({"TESTING":True,"DATABASE":self.path,"NOW":NOW})
        self.client=self.app.test_client()
    def tearDown(self):
        self.temp.cleanup()
    def test_server_rendering_and_regions(self):
        response=self.client.get("/")
        self.assertEqual(response.status_code,200)
        body=response.get_data(as_text=True)
        for text in ["Demonstration only","Scotland","Wales","Northern Ireland","North East and Cumbria","Skip to main content"]:
            self.assertIn(text,body)
        self.assertIn("Content-Security-Policy",response.headers)
    def test_described_films_week_has_confirmed_flags_only(self):
        body=self.client.get("/?preset=described-films").get_data(as_text=True)
        self.assertIn("7 programmes found",body)
        self.assertIn("The lighthouse journey",body)
        self.assertNotIn("<h4>A winter adventure",body)
        with self.app.app_context():
            pass
        from html.parser import HTMLParser
        class Titles(HTMLParser):
            def __init__(self):super().__init__();self.active=False;self.titles=[]
            def handle_starttag(self,tag,attrs):
                if tag=="h4":self.active=True
            def handle_endtag(self,tag):
                if tag=="h4":self.active=False
            def handle_data(self,text):
                if self.active:self.titles.append(text)
        parser=Titles();parser.feed(body)
        self.assertEqual(parser.titles,["The lighthouse journey"]*7)
    def test_multiple_platforms_do_not_duplicate_airings(self):
        body=self.client.get("/?platform=freeview&platform=sky&preset=described-films").get_data(as_text=True)
        self.assertIn("7 programmes found",body)
        self.assertIn("Freeview 10",body)
        self.assertIn("Sky 11",body)
    def test_region_specific_mapping_overrides_national(self):
        modified=copy.deepcopy(self.data)
        modified["channels"][0]["lineups"]=[{"platform":"freeview","region":"*","number":"10"},{"platform":"freeview","region":"north-east","number":"99"}]
        replace_source(self.path,modified)
        body=self.client.get("/?preset=described-films").get_data(as_text=True)
        self.assertIn("Freeview 99",body)
        self.assertNotIn("Freeview 10",body)
        body=self.client.get("/?region=wales&preset=described-films").get_data(as_text=True)
        self.assertIn("Freeview 10",body)
    def test_unknown_flag_is_not_false_or_confirmed(self):
        body=self.client.get("/?kind=series&ad=1&range=available").get_data(as_text=True)
        self.assertIn("0 programmes found",body)
        body=self.client.get("/?kind=series").get_data(as_text=True)
        self.assertIn("Not supplied",body)
    def test_failed_import_preserves_existing_schedule(self):
        modified=copy.deepcopy(self.data)
        modified["programmes"][0]["channel"]="missing"
        with self.assertRaises(ValueError):replace_source(self.path,modified)
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM programmes").fetchone()[0],42)
    def test_permission_and_expiry_enforced(self):
        modified=copy.deepcopy(self.data);modified["source"]["public_display_allowed"]=False
        with self.assertRaises(ValueError):replace_source(self.path,modified,True)
        modified["source"]["permission_expires"]="2000-01-01T00:00:00Z"
        with self.assertRaises(ValueError):replace_source(self.path,modified,False)
    def test_private_source_never_shown_by_public_site(self):
        modified=copy.deepcopy(self.data);modified["source"]["public_display_allowed"]=False
        replace_source(self.path,modified,False)
        body=self.client.get("/").get_data(as_text=True)
        self.assertIn("0 programmes found",body)
        self.assertNotIn("The lighthouse journey",body)
    def test_expired_permission_is_filtered_at_read_time(self):
        with database(self.path) as db,db:
            db.execute("UPDATE sources SET expires='2000-01-01T00:00:00Z'")
        self.assertNotIn("The lighthouse journey",self.client.get("/").get_data(as_text=True))
    def test_validation_errors_are_accessible(self):
        for query in ["?range=custom&from=2026-12-20&to=2026-12-14","?region=unknown","?platform=unknown","?page=-1"]:
            response=self.client.get("/"+query)
            self.assertEqual(response.status_code,400)
            self.assertIn('role="alert"',response.get_data(as_text=True))
    def test_sql_search_wildcards_are_literals(self):
        self.assertIn("0 programmes found",self.client.get("/?q=%25").get_data(as_text=True))
        self.assertIn("0 programmes found",self.client.get("/?q=%27+OR+1=1--").get_data(as_text=True))
    def test_titles_and_synopses_are_escaped(self):
        self.data["programmes"][0]["title"]='<img src=x onerror=alert(1)>'
        replace_source(self.path,self.data)
        body=self.client.get("/").get_data(as_text=True)
        self.assertIn("&lt;img",body)
        self.assertNotIn("<img src=x",body)
    def test_no_public_import_or_fetch_endpoint(self):
        for endpoint in ["/import","/refresh","/api/fetch"]:
            self.assertEqual(self.client.post(endpoint).status_code,404)
    def test_empty_database_has_honest_empty_state(self):
        app=create_app({"TESTING":True,"DATABASE":str(Path(self.temp.name)/"empty.sqlite"),"NOW":NOW})
        self.assertIn("No listings are connected",app.test_client().get("/").get_data(as_text=True))
    def test_offline_and_pwa_routes(self):
        self.assertEqual(self.client.get("/offline").status_code,200)
        with self.client.get("/static/app.js") as response:
            self.assertIn("serviceWorker",response.get_data(as_text=True))
        with self.client.get("/static/manifest.webmanifest") as response:
            self.assertEqual(response.json["display"],"standalone")
        with self.client.get("/sw.js") as response:
            self.assertEqual(response.status_code,200)
    def test_day_boundaries_use_british_summer_time(self):
        d=copy.deepcopy(self.data)
        d["programmes"]=[dict(d["programmes"][0],start="2027-03-28T23:30:00+00:00",stop="2027-03-29T00:30:00+00:00")]
        replace_source(self.path,d)
        body=self.client.get("/?range=custom&from=2027-03-29&to=2027-03-29").get_data(as_text=True)
        self.assertIn("1 programme found",body)
        self.assertIn("00:30",body)
    def test_out_of_range_page_is_not_an_empty_positive_count(self):
        self.assertEqual(self.client.get("/?page=9999").status_code,404)

    def test_empty_snapshot_keeps_previous_schedule(self):
        broken=copy.deepcopy(self.data);broken["programmes"]=[]
        with self.assertRaises(ValueError):replace_source(self.path,broken)
        self.assertIn("The lighthouse journey",self.client.get("/").get_data(as_text=True))

    def test_id_values_are_unique_across_dates(self):
        import re
        body=self.client.get("/?range=available").get_data(as_text=True)
        ids=re.findall(r' id="([^"]+)"',body)
        self.assertEqual(len(ids),len(set(ids)))

class FeedTests(unittest.TestCase):
    def test_xml_access_flags_and_no_guessed_numbers(self):
        xml=b'<tv><programme channel="service" start="20261214190000 +0000" stop="20261214210000 +0000"><title>Film</title><category>Movie</category><audio-described>yes</audio-described><subtitles type="teletext"/></programme></tv>'
        catalogue={"source":{},"channels":[{"id":"service","name":"Service","lineups":[]}]}
        item=xmltv_dataset(xml,catalogue)["programmes"][0]
        self.assertTrue(item["ad"]);self.assertTrue(item["subtitles"]);self.assertIsNone(item["signed"])
        self.assertEqual(item["kind"],"film")
    def test_xml_entities_are_rejected(self):
        xml=b'<!DOCTYPE tv [<!ENTITY x "boom">]><tv><programme channel="s" start="20261214190000 +0000" stop="20261214210000 +0000"><title>&x;</title></programme></tv>'
        with self.assertRaises(DefusedXmlException):
            xmltv_dataset(xml,{"source":{},"channels":[{"id":"s"}]})
    def test_private_and_unapproved_feed_urls_rejected(self):
        with self.assertRaises(ValueError):safe_url("http://example.com/feed",["example.com"])
        with self.assertRaises(ValueError):safe_url("https://other.example/feed",["example.com"])
        with patch("socket.getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",443))]):
            with self.assertRaises(ValueError):safe_url("https://example.com/feed",["example.com"])
    def test_retry_after_dates_and_seconds(self):
        self.assertEqual(retry_seconds("120",0),120)
        self.assertEqual(retry_seconds("Thu, 01 Jan 1970 00:02:00 GMT",0),120)

if __name__=="__main__":unittest.main()

class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.db=str(self.root/"guide.sqlite")
        self.data=dataset()
        (self.root/"catalogue.json").write_text(json.dumps({"source":self.data["source"],"channels":self.data["channels"]}),encoding="utf-8")
        self.config=self.root/"feeds.json"
        self.config.write_text(json.dumps({"feeds":[{"id":"demonstration","format":"json","url":"https://provider.example/feed","allowed_hosts":["provider.example"],"minimum_refresh_seconds":3600,"catalogue":"catalogue.json"}]}))
        self.network=patch("tvguide.feeds.safe_url",side_effect=lambda url,hosts:url);self.network.start()
    def tearDown(self):
        self.network.stop();self.temp.cleanup()
    def test_conditional_refresh_and_minimum_interval(self):
        from tvguide.feeds import refresh
        class Response:
            headers={"ETag":'"revision-1"',"Last-Modified":"Mon, 14 Dec 2026 00:00:00 GMT"}
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(response,n):return json.dumps(self.data).encode()
        with patch("urllib.request.build_opener") as opener:
            opener.return_value.open.return_value=Response()
            self.assertEqual(refresh(self.config,self.db)[0]["status"],"updated")
            self.assertEqual(refresh(self.config,self.db)[0]["status"],"not due")
            self.assertEqual(opener.return_value.open.call_count,1)
        path=Path(self.db).with_suffix(".feed-state.json")
        state=json.loads(path.read_text());state["demonstration"]["next_attempt"]=0;path.write_text(json.dumps(state))
        import urllib.error
        with patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect=urllib.error.HTTPError("https://provider.example/feed",304,"Unchanged",{},None)
            self.assertEqual(refresh(self.config,self.db)[0]["status"],"unchanged")
            request=opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header("If-none-match"),'"revision-1"')
        with database(self.db) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM programmes").fetchone()[0],42)
    def test_rate_limit_retains_data_and_respects_retry_after(self):
        from tvguide.feeds import refresh
        import urllib.error,time
        replace_source(self.db,self.data)
        with patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect=urllib.error.HTTPError("https://provider.example/feed",429,"Rate limit",{"Retry-After":"7200"},None)
            result=refresh(self.config,self.db)
            self.assertEqual(result[0]["status"],"backing off")
        state=json.loads(Path(self.db).with_suffix(".feed-state.json").read_text())
        self.assertGreater(state["demonstration"]["next_attempt"],time.time()+7100)
        with database(self.db) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM programmes").fetchone()[0],42)

