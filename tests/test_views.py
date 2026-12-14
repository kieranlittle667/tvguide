import copy
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from flask import template_rendered
from tvguide.demo import dataset
from tvguide.personal import PersonalClient, parse_event, refresh_personal
from tvguide.store import database, replace_source
from tvguide.web import create_app

class ViewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.temp.name)/"guide.sqlite")
        self.now=datetime(2026,12,14,19,30,tzinfo=timezone.utc)
        self.data=dataset(self.now)
        replace_source(self.path,self.data)
        self.app=create_app({"TESTING":True,"DATABASE":self.path,"NOW":self.now})
        self.contexts=[]
        def capture(sender,template,context,**extra):self.contexts.append(context)
        self.capture=capture
        template_rendered.connect(capture,self.app)
    def tearDown(self):
        template_rendered.disconnect(self.capture,self.app)
        self.temp.cleanup()
    def get(self,url):
        r=self.app.test_client().get(url)
        self.assertEqual(r.status_code,200)
        return r.get_data(as_text=True),self.contexts[-1]
    def test_coverage_counts_reused_ids_separately_for_each_source(self):
        other=copy.deepcopy(self.data)
        other["source"]["id"]="second"
        for item in other["programmes"]:
            item["ad"]=None
        replace_source(self.path,other)
        _,context=self.get("/?platform=freeview&platform=sky")
        self.assertEqual(len(context["coverage"]),2)
        for row in context["coverage"]:
            self.assertEqual(row["channels"],6)
            self.assertEqual(row["airings"],84)
            self.assertEqual(row["access_known"],28)
            self.assertEqual(row["upcoming"],84)
            self.assertEqual(row["upcoming_known"],28)
    def test_imported_long_channel_id_can_be_selected(self):
        channel=self.data["channels"][0]
        for item in self.data["programmes"]:
            if item["channel"]==channel["id"]:
                item["channel"]="c"*150
        channel["id"]="c"*150
        replace_source(self.path,self.data)
        _,context=self.get("/?view=on-now&platform=freeview")
        _,filtered=self.get(context["channel_guide_url"](context["channel_options"][0]["value"]))
        self.assertEqual(list(filtered["groups"]),[("demonstration",channel["id"])])
    def test_channel_order_then_date_order(self):
        _,context=self.get("/?range=available")
        rows=[p for group in context["groups"].values() for p in group]
        order=[(int(p["mappings"][0]["number"]),p["start"]) for p in rows]
        self.assertEqual(order,sorted(order))
        self.assertEqual(len(context["groups"]),3)
    def test_programme_table_has_caption_and_headers(self):
        body,_=self.get("/")
        for text in ['scope="row"','scope="col">Audio description','<caption class="sr-only">Demo One, Freeview 10','Skip to results','Skip to guide filters']:
            self.assertIn(text,body)
        self.assertNotIn('class="programme-list"',body)
    def test_channel_number_is_a_column_in_now_next(self):
        body,context=self.get("/?view=now-next")
        self.assertIn('scope="col">Number</th>',body)
        self.assertIn('class="channel-number">10</td>',body)
    def test_full_guide_heading_contains_channel_number(self):
        body,_=self.get("/")
        self.assertIn('>10: Demo One</h3>',body)
    def test_now_next_means_actual_current_and_first_future(self):
        _,context=self.get("/?view=now-next&ad=1&kind=film&q=unmatched")
        channels=context["now_next"]
        self.assertEqual(len(channels),3)
        self.assertEqual(channels[0]["current"]["id"],"0-0")
        self.assertEqual(channels[0]["following"]["id"],"1-0")
        self.assertIsNone(channels[1]["current"])
        self.assertEqual(channels[1]["following"]["id"],"0-1")
        self.assertIsNone(channels[2]["following"]["ad"])
    def test_now_next_does_not_relabel_ended_programme_as_current(self):
        self.app.config["NOW"]=self.now.replace(hour=23)
        _,context=self.get("/?view=now-next")
        self.assertTrue(all(c["current"] is None for c in context["now_next"]))
    def test_next_broadcast_can_be_missing(self):
        data=copy.deepcopy(self.data)
        data["programmes"]=[p for p in data["programmes"] if p["id"]=="0-0"]
        replace_source(self.path,data)
        _,context=self.get("/?view=now-next")
        self.assertIsNone(context["now_next"][0]["following"])
    def test_channel_filter_and_next_view_link(self):
        value=json.dumps(["demonstration","demo-2"],separators=(",",":"))
        from urllib.parse import urlencode
        _,context=self.get("/?"+urlencode({"channel":value,"range":"available"}))
        self.assertEqual(len(context["groups"]),1)
        self.assertTrue(all(p["channel_id"]=="demo-2" for group in context["groups"].values() for p in group))
        self.assertIn("channel=",context["view_url"]("now-next"))
    def test_unavailable_channel_resets_with_explanation(self):
        _,context=self.get('/?channel=%5B%22missing%22,%22missing%22%5D')
        self.assertTrue(context["channel_notice"])
        self.assertEqual(context["channel_value"],"")
    def test_visible_nonfilms_queue_access_checks(self):
        data=copy.deepcopy(self.data)
        data["source"].update(id="freeview-north-east",public_display_allowed=False)
        replace_source(self.path,data,public=False)
        self.app.config.update(PUBLIC=False,PERSONAL=True)
        self.get("/?view=now-next")
        with database(self.path) as db:
            ids={r[0] for r in db.execute("SELECT programme_id FROM metadata_interest")}
        self.assertIn("0-2",ids)
    def test_access_filter_queues_hidden_unknown_nonfilms(self):
        data=copy.deepcopy(self.data)
        data["source"].update(id="freely-north-east",public_display_allowed=False)
        replace_source(self.path,data,public=False)
        self.app.config.update(PUBLIC=False,PERSONAL=True)
        self.get("/?ad=1&kind=series")
        with database(self.path) as db:
            ids={r[0] for r in db.execute("SELECT programme_id FROM metadata_interest")}
        self.assertIn("0-2",ids)
    def test_cross_site_view_does_not_queue_metadata(self):
        self.app.config.update(PUBLIC=False,PERSONAL=True)
        self.app.test_client().get("/?view=now-next",headers={"Sec-Fetch-Site":"cross-site"})
        with database(self.path) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM metadata_interest").fetchone()[0],0)

class AllProgrammeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.path=str(self.root/"guide.sqlite")
        now=datetime.now(timezone.utc).replace(microsecond=0)
        self.events=[]
        for n,(pid,genre) in enumerate([("film","1"),("news","2"),("sport","4"),("drama","8"),("news","2")]):
            self.events.append({"program_id":pid,"main_title":"Original test "+pid,"genre":"urn:original:"+genre,
                "start_time":(now+timedelta(hours=n+1)).isoformat(),"duration":"PT30M","event_locator":"broadcast-"+str(n)})
        events=self.events
        class Client:
            def __init__(client):
                client.requests=0;client.maximum=300;client.state={"requests":0,"backoff_until":0};client.lookups=[]
            def get(client,path,params,*args,**kwargs):
                if path=="/api/channel-list":return {"data":{"services":[{"service_id":"one","title":"Original channel","origination_type":"tv","logical_channel_number":1}]}}
                if path=="/api/tv-guide":return {"data":{"programs":[{"service_id":"one","events":events}]}}
                client.requests+=1;client.lookups.append(params)
                matches=[e for e in events if e["program_id"]==params["pid"]]
                return {"data":{"programs":[{"program_id":params["pid"],"events":[{**e,"access_services":{"tv":{"audio_description":True,"subtitles":True,"signing":False}}} for e in matches]}]}}
        self.client=Client()
    def tearDown(self):self.temp.cleanup()
    def refresh(self,platform="freeview",limit=30):
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"false"}),patch("tvguide.personal.PersonalClient",return_value=self.client),patch("tvguide.profiles.network_for",return_value="original-network"):
            return refresh_personal(self.path,self.root,platform=platform,days=1,detail_limit=limit)
    def test_all_genres_checked_on_each_platform(self):
        for platform in ("freeview","freesat","freely"):
            with self.subTest(platform=platform):
                self.client.requests=0;self.client.lookups=[]
                result=self.refresh(platform)
                self.assertEqual(result["access_known"],5)
                self.assertEqual({p["pid"] for p in self.client.lookups},{"film","news","sport","drama"})
                self.assertTrue(all("start_time" in p and "start" not in p for p in self.client.lookups))
    def test_one_response_covers_matching_repeat_broadcasts(self):
        self.refresh()
        self.assertEqual(sum(p["pid"]=="news" for p in self.client.lookups),1)
    def test_viewing_priority_beats_film_and_start_time(self):
        item=parse_event(self.events[3],"one")
        with database(self.path) as db,db:
            db.execute("INSERT INTO metadata_interest VALUES (?,?,?)",("freeview-north-east",item["id"],int(time.time())))
        self.refresh(limit=1)
        self.assertEqual(self.client.lookups[0]["pid"],"drama")
    def test_old_known_flags_are_retained_during_schedule_refresh(self):
        self.refresh()
        with database(self.path) as db,db:
            db.execute("UPDATE programmes SET checked=?",(int(time.time())-3*86400,))
        result=self.refresh(limit=0)
        self.assertEqual(result["access_known"],5)
    def test_missing_details_are_not_retried_every_pass(self):
        original=self.client.get
        def missing(path,*args,**kwargs):
            result=original(path,*args,**kwargs)
            return {} if path=="/api/program" else result
        self.client.get=missing
        self.assertEqual(self.refresh()["access_known"],0)
        self.client.lookups=[]
        self.assertEqual(self.refresh()["access_known"],0)
        self.assertEqual(self.client.lookups,[])
    def test_provider_backoff_survives_daily_counter_reset(self):
        from datetime import date
        (self.root/"request-budget.json").write_text(json.dumps({"date":"2000-01-01","requests":999,"backoff_until":time.time()+7200}),encoding="utf-8")
        client=PersonalClient(self.root)
        self.assertEqual(client.state["requests"],0)
        with patch("urllib.request.urlopen",side_effect=AssertionError("Must not fetch")):
            with self.assertRaises(RuntimeError):client.get("/blocked",{})

if __name__=="__main__":unittest.main()
