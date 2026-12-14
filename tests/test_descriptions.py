import copy
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from flask import template_rendered
from tvguide.descriptions import refresh_descriptions
from tvguide.store import database, replace_source
from tvguide.web import create_app

class DescriptionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.temp.name)/"guide.sqlite")
        self.now=datetime.now(timezone.utc).replace(microsecond=0)
        def data(source,platform,channel,name,number,description):
            return {"source":{"id":source,"name":platform,"credit":"Original test data","permission":"Private original test fixture","public_display_allowed":False},
                "channels":[{"id":channel,"name":name,"lineups":[{"platform":platform,"region":"north-east","number":number}]}],
                "programmes":[{"id":"programme-one","channel":channel,"title":"Original programme","subtitle":"","description":description,"kind":"other","start":self.now.isoformat(),"stop":(self.now+timedelta(hours=1)).isoformat(),"ad":None,"subtitles":None,"signed":None}]}
        self.own=data("freeview-north-east","freeview","own","BBC ONE NE&C","1","")
        self.donor=data("sky-north-east","sky","donor","BBC One NE HD","101","An original episode synopsis.")
        self.donor["programmes"][0].update(ad=True,subtitles=True,signed=True)
        replace_source(self.path,self.own,public=False)
        replace_source(self.path,self.donor,public=False)
    def tearDown(self):self.temp.cleanup()
    def refresh(self):
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"false"}),patch("urllib.request.urlopen",side_effect=AssertionError("Must not fetch")):
            return refresh_descriptions(self.path)
    def view(self,query="",public=False):
        app=create_app({"TESTING":True,"DATABASE":self.path,"PUBLIC":public,"NOW":self.now})
        contexts=[]
        def capture(sender,template,context,**extra):contexts.append(context)
        template_rendered.connect(capture,app)
        try:
            response=app.test_client().get("/?platform=freeview"+query)
            self.assertEqual(response.status_code,200)
            return response.get_data(as_text=True),contexts[-1]
        finally:template_rendered.disconnect(capture,app)
    def test_description_fallback_keeps_access_flags_unknown(self):
        self.assertEqual(self.refresh(),{"freeview-north-east":1})
        body,context=self.view()
        self.assertIn("An original episode synopsis.",body)
        self.assertIn("Synopsis: Sky.",body)
        with database(self.path) as db:
            row=db.execute("SELECT * FROM programmes WHERE source_id='freeview-north-east'").fetchone()
            self.assertIsNone(row["ad"]);self.assertIsNone(row["subtitles"]);self.assertEqual(row["description"],"")
    def test_now_next_displays_description_but_not_donor_access_flags(self):
        self.refresh()
        body,_=self.view("&view=now-next")
        self.assertIn("An original episode synopsis.",body)
        self.assertIn("Audio description: Unknown",body)
        with database(self.path) as db:
            self.assertIsNone(db.execute("SELECT ad FROM programmes WHERE source_id='freeview-north-east'").fetchone()[0])
    def test_fallback_description_is_searchable(self):
        self.refresh()
        _,context=self.view("&q=original+episode+synopsis")
        self.assertEqual(context["total"],1)
    def test_public_site_cannot_show_or_search_private_donor_text(self):
        self.refresh()
        with database(self.path) as db,db:db.execute("UPDATE sources SET public_allowed=1 WHERE id='freeview-north-east'")
        body,_=self.view(public=True)
        self.assertNotIn("An original episode synopsis.",body)
        _,context=self.view("&q=original+episode+synopsis",public=True)
        self.assertEqual(context["total"],0)
    def test_expired_donor_is_hidden_before_next_worker_pass(self):
        self.refresh()
        with database(self.path) as db,db:db.execute("UPDATE sources SET expires='2000-01-01T00:00:00+00:00' WHERE id='sky-north-east'")
        body,_=self.view()
        self.assertNotIn("An original episode synopsis.",body)
        self.refresh()
        with database(self.path) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM programme_descriptions").fetchone()[0],0)
    def test_own_description_wins(self):
        self.own["programmes"][0]["description"]="Own source synopsis."
        replace_source(self.path,self.own,public=False)
        self.refresh()
        body,_=self.view()
        self.assertIn("Own source synopsis.",body)
        self.assertNotIn("Synopsis: Sky.",body)
    def test_different_title_time_duration_channel_or_region_is_rejected(self):
        for change in ("title","start","stop","channel","region"):
            with self.subTest(change=change):
                donor=copy.deepcopy(self.donor)
                if change=="title":donor["programmes"][0]["title"]="Another programme"
                elif change in ("start","stop"):
                    original=datetime.fromisoformat(donor["programmes"][0][change])
                    donor["programmes"][0][change]=(original+timedelta(minutes=1)).isoformat()
                elif change=="channel":donor["channels"][0]["name"]="BBC FOUR HD"
                else:donor["channels"][0]["lineups"][0]["region"]="north-west"
                replace_source(self.path,donor,public=False)
                self.refresh()
                with database(self.path) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM programme_descriptions").fetchone()[0],0)
    def test_conflicting_descriptions_are_rejected(self):
        donor=copy.deepcopy(self.donor)
        second=copy.deepcopy(donor["channels"][0]);second["id"]="other";donor["channels"].append(second)
        programme=copy.deepcopy(donor["programmes"][0]);programme.update(id="other",channel="other",description="Conflicting synopsis.");donor["programmes"].append(programme)
        replace_source(self.path,donor,public=False)
        self.refresh()
        with database(self.path) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM programme_descriptions").fetchone()[0],0)
    def test_known_episode_mismatch_is_rejected(self):
        self.own["programmes"][0]["subtitle"]="Series 1: 2. Original episode"
        self.donor["programmes"][0]["subtitle"]="S1E3"
        replace_source(self.path,self.own,public=False);replace_source(self.path,self.donor,public=False)
        self.refresh()
        with database(self.path) as db:self.assertEqual(db.execute("SELECT COUNT(*) FROM programme_descriptions").fetchone()[0],0)
    def test_regions_do_not_share_description_matches(self):
        own=copy.deepcopy(self.own);donor=copy.deepcopy(self.donor)
        own["source"]["id"]="freeview-north-west";donor["source"]["id"]="sky-north-west"
        own["channels"][0]["lineups"][0]["region"]="north-west"
        donor["channels"][0]["lineups"][0]["region"]="north-west"
        donor["programmes"][0]["description"]="Original North West synopsis."
        replace_source(self.path,own,public=False);replace_source(self.path,donor,public=False)
        self.refresh()
        body,_=self.view("&region=north-west")
        self.assertIn("Original North West synopsis.",body)
        self.assertNotIn("An original episode synopsis.",body)
    def test_unchanged_sources_are_not_rebuilt(self):
        self.refresh()
        self.assertEqual(self.refresh(),{})
    def test_matching_is_refused_in_public_mode(self):
        with patch.dict(os.environ,{"GUIDE_PUBLIC":"true"}):
            with self.assertRaises(ValueError):refresh_descriptions(self.path)

if __name__=="__main__":unittest.main()
