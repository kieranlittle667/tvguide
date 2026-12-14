import copy
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from tvguide.personal import enrich, parse_event, PersonalClient, refresh_personal
from tvguide.profiles import network_for, SKY_BOUQUETS
from tvguide.sky import refresh_sky
from tvguide.store import database, replace_source
from tvguide.web import create_app
from tvguide.demo import dataset
from tvguide.worker import run_once

class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.db=str(self.root/"guide.sqlite")
        self.event={"start_time":"2026-12-14T20:00:00+00:00","duration":"PT2H",
                    "program_id":"original-film","main_title":"An original test film",
                    "event_locator":"broadcast-one","genre":"urn:example:1"}
    def tearDown(self):self.temp.cleanup()
    def detail(self,**access):
        return {"data":{"programs":[{"events":[{"start_time":self.event["start_time"],
            "event_locator":"broadcast-one","access_services":{"tv":access}}]}]}}
    def test_unverified_genre_is_not_guessed_as_news(self):
        event={**self.event,"genre":"urn:fvc:metadata:cs:ContentSubjectCS:2014-07:2"}
        self.assertEqual(parse_event(event,"channel-one")["kind"],"other")
    def test_explicit_access_flags_only(self):
        item=parse_event(self.event,"channel-one")
        enrich(item,self.event,self.detail(audio_description=True,subtitles=False,signing="true"))
        self.assertIs(item["ad"],True)
        self.assertIs(item["subtitles"],False)
        self.assertIsNone(item["signed"])
        self.assertIn("checked",item)
    def test_other_broadcast_same_time_not_reused(self):
        detail=self.detail(audio_description=True)
        detail["data"]["programs"][0]["events"][0]["event_locator"]="different-broadcast"
        item=parse_event(self.event,"channel-one")
        enrich(item,self.event,detail)
        self.assertIsNone(item["ad"])
        self.assertNotIn("checked",item)
    def test_new_unknown_flag_does_not_inherit_old_yes(self):
        item=parse_event(self.event,"channel-one")
        item.update(ad=True,checked="2026-12-01T00:00:00+00:00")
        enrich(item,self.event,self.detail(subtitles=True))
        self.assertIsNone(item["ad"])
        self.assertIs(item["subtitles"],True)
    def test_missing_flags_are_not_marked_checked(self):
        item=parse_event(self.event,"channel-one")
        enrich(item,self.event,self.detail())
        self.assertNotIn("checked",item)
    def test_different_platform_service_has_different_identity(self):
        self.assertNotEqual(parse_event(self.event,"a")["id"],parse_event(self.event,"b")["id"])
    def test_personal_adapters_refuse_public_mode(self):
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"true"}):
            for function in (refresh_personal,refresh_sky):
                with self.assertRaises(ValueError):function(self.db,self.root)
            with self.assertRaises(ValueError):run_once(self.db,self.root)
    def test_initial_ne24_profiles_need_no_network(self):
        with patch("urllib.request.urlopen",side_effect=AssertionError("Unexpected request")):
            for platform,expected in (("freeview","64369"),("freesat","28835"),("freely","64961")):
                self.assertEqual(network_for(platform,"north-east",self.root),expected)
        self.assertEqual(SKY_BOUQUETS["north-east"],(4101,13))
    def test_private_selection_queues_once_without_upstream_fetch(self):
        app=create_app({"TESTING":True,"DATABASE":self.db,"PUBLIC":False,"PERSONAL":True})
        with patch("urllib.request.urlopen",side_effect=AssertionError("Web view must not fetch")):
            for _ in range(2):
                response=app.test_client().get("/?region=wales&platform=sky&platform=freeview")
                self.assertEqual(response.status_code,200)
        with database(self.db) as db:
            rows=db.execute("SELECT platform,region FROM guide_requests").fetchall()
        self.assertEqual({tuple(row) for row in rows},{("sky","wales"),("freeview","wales")})
    def test_cross_site_request_does_not_queue(self):
        app=create_app({"TESTING":True,"DATABASE":self.db,"PUBLIC":False,"PERSONAL":True})
        app.test_client().get("/",headers={"Sec-Fetch-Site":"cross-site"})
        with database(self.db) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM guide_requests").fetchone()[0],0)
    def test_public_mode_never_queues_personal_imports(self):
        app=create_app({"TESTING":True,"DATABASE":self.db,"PUBLIC":True,"PERSONAL":True})
        app.test_client().get("/")
        with database(self.db) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM guide_requests").fetchone()[0],0)
    def test_missing_response_is_cached(self):
        error=HTTPError("https://example.invalid/missing",404,"Missing",{},io.BytesIO())
        client=PersonalClient(self.root,require_status=False)
        with patch("urllib.request.urlopen",side_effect=error) as fetch:
            self.assertEqual(client.get("/missing",{},allow_missing=True),{})
            self.assertEqual(client.get("/missing",{},allow_missing=True),{})
            self.assertEqual(fetch.call_count,1)
    def test_rate_limit_persists_backoff(self):
        error=HTTPError("https://example.invalid/limited",429,"Limited",{"Retry-After":"7200"},io.BytesIO())
        client=PersonalClient(self.root)
        with patch("urllib.request.urlopen",side_effect=error) as fetch:
            with self.assertRaises(RuntimeError):client.get("/limited",{})
            with self.assertRaises(RuntimeError):client.get("/different",{})
            self.assertEqual(fetch.call_count,1)
        saved=json.loads((self.root/"request-budget.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["last_http_status"],429)
        self.assertGreater(saved["backoff_until"],time.time()+7100)
    def test_first_import_failure_respects_retry_delay_without_metadata(self):
        with database(self.db) as db,db:
            db.execute("INSERT INTO guide_requests(platform,region,requested) VALUES ('freeview','north-east',?)",(int(time.time()),))
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"false"}),patch("tvguide.worker.refresh_personal",side_effect=RuntimeError("offline")) as refresh:
            run_once(self.db,self.root)
            run_once(self.db,self.root)
            self.assertEqual(refresh.call_count,1)
            with database(self.db) as db,db:
                db.execute("UPDATE guide_requests SET next_attempt=0")
            run_once(self.db,self.root)
            self.assertEqual(refresh.call_count,2)
    def test_worker_failure_retains_schedule_and_delays(self):
        replace_source(self.db,dataset())
        with database(self.db) as db,db:
            db.execute("INSERT INTO guide_requests(platform,region,requested) VALUES ('sky','north-east',?)",(int(time.time()),))
            before=db.execute("SELECT COUNT(*) FROM programmes").fetchone()[0]
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"false"}),patch("tvguide.worker.refresh_sky",side_effect=RuntimeError("private payload")):
            result=run_once(self.db,self.root)
        self.assertNotIn("private payload",json.dumps(result))
        with database(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM programmes").fetchone()[0],before)
            job=db.execute("SELECT * FROM guide_requests").fetchone()
            self.assertGreater(job["next_attempt"],time.time()+3500)
    def test_sky_failure_does_not_replace_previous_days(self):
        replace_source(self.db,dataset())
        service={"services":[{"c":101,"t":"Fictional service","sid":"x"}]}
        schedule={"schedule":[{"sid":"x","events":[{"eid":1,"t":"Original programme","st":1797278400,"d":3600,"ad":True}]}]}
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"false"}),patch("tvguide.sky.PersonalClient") as constructor:
            constructor.return_value.get.side_effect=[service,schedule,RuntimeError("Pause")]
            with patch("tvguide.sky.replace_source") as replace:
                with self.assertRaises(RuntimeError):refresh_sky(self.db,self.root,days=2)
                replace.assert_not_called()

if __name__=="__main__":unittest.main()
