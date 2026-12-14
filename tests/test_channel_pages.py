import copy
import hashlib
import json
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from flask import template_rendered
from tvguide.store import database,replace_source
from tvguide.sky import refresh_sky,sync_cached_sky_types
from tvguide.web import create_app

NOW=datetime(2026,12,14,12,tzinfo=timezone.utc)

class ChannelPageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.path=str(self.root/'guide.sqlite')
        self.data={'source':{'id':'original','name':'Original fixture','permission':'Original test data','public_display_allowed':True},'channels':[],'programmes':[]}
        for index in range(12):
            cid='tv-'+str(index);number=str(101+index)
            self.data['channels'].append({'id':cid,'name':'Original TV '+number,'service_type':'tv','lineups':[{'platform':'sky','region':'north-east','number':number}]})
            for programme in range(60):
                start=NOW+timedelta(minutes=30*programme)
                self.data['programmes'].append({'id':cid+'-'+str(programme),'channel':cid,'title':'Original programme','start':start.isoformat(),'stop':(start+timedelta(minutes=30)).isoformat(),'ad':True})
        self.data['channels'].append({'id':'radio','name':'Original Radio','service_type':'radio','lineups':[{'platform':'sky','region':'north-east','number':'0101'}]})
        self.data['programmes'].append({'id':'radio-1','channel':'radio','title':'Original radio programme','start':NOW.isoformat(),'stop':(NOW+timedelta(hours=1)).isoformat()})
        replace_source(self.path,self.data)
        self.app=create_app({'TESTING':True,'DATABASE':self.path,'NOW':NOW})
    def tearDown(self):self.temp.cleanup()
    def get(self,query=''):
        contexts=[]
        def capture(sender,template,context,**kwargs):contexts.append(context)
        template_rendered.connect(capture,self.app)
        try:
            response=self.app.test_client().get('/?platform=sky&range=available'+query)
            self.assertEqual(response.status_code,200)
            return response.get_data(as_text=True),contexts[-1]
        finally:template_rendered.disconnect(capture,self.app)
    def test_page_contains_complete_schedules_for_ten_tv_channels(self):
        body,context=self.get()
        self.assertEqual(context['total'],720);self.assertEqual(context['total_channels'],12)
        self.assertEqual(len(context['groups']),10)
        self.assertTrue(all(len(group)==60 for group in context['groups'].values()))
        self.assertIn('110: Original TV 110',body);self.assertIn('Next channels',body)
        self.assertIn('Channels 1 to 10 of 12',body)
        self.assertNotIn('Original Radio',body)
    def test_second_page_starts_at_next_complete_channel(self):
        _,first=self.get();body,second=self.get('&page=2')
        self.assertEqual(set(first['groups'])&set(second['groups']),set())
        self.assertEqual(len(second['groups']),2)
        self.assertEqual(sum(len(g) for g in second['groups'].values()),120)
        self.assertIn('111: Original TV 111',body);self.assertIn('112: Original TV 112',body)
        self.assertNotIn('Next channels',body)
    def test_pagination_keeps_filters_and_service(self):
        _,context=self.get('&ad=1&service=tv&q=Original')
        link=context['next_url']
        for part in ['service=tv','ad=1','q=Original','platform=sky']:self.assertIn(part,link)
    def test_radio_is_separate_and_keeps_zero_in_number(self):
        body,context=self.get('&service=radio&ad=1&kind=film')
        self.assertEqual(context['total'],1);self.assertEqual(context['total_channels'],1)
        self.assertIn('0101: Original Radio (radio)',body)
        self.assertNotIn('Original TV',body)
        self.assertNotIn('<legend>Access services</legend>',body)
        self.assertNotIn('scope="col">Audio description',body)
        self.assertFalse(context['flags']['ad'])
        self.assertIn('service=radio',context['view_url']('now-next'))
    def test_radio_now_next_labels_station_without_tv_access_fields(self):
        body,context=self.get('&service=radio&view=now-next')
        self.assertEqual(context['total'],1)
        self.assertIn('Now and next: 1 station',body)
        self.assertIn('scope="col">Station',body)
        self.assertIn('class="channel-number">0101',body)
        self.assertNotIn('Audio description:',body)
        self.assertIn('service=radio',context['channel_guide_url'](context['now_next'][0]['value']))
    def test_channel_filter_has_full_selected_schedule(self):
        channel=json.dumps(['original','tv-11'],separators=(',',':'))
        _,context=self.get('&'+urlencode({'channel':channel}))
        self.assertEqual(context['total_channels'],1);self.assertEqual(context['pages'],1)
        self.assertEqual(sum(len(g) for g in context['groups'].values()),60)
    def test_invalid_service_is_an_accessible_validation_error(self):
        response=self.app.test_client().get('/?service=unknown')
        self.assertEqual(response.status_code,400)
        self.assertIn('role="alert"',response.get_data(as_text=True))
    def test_bad_service_type_rejected_without_replacing_existing_guide(self):
        data=copy.deepcopy(self.data);data['channels'][0]['service_type']='invalid'
        with self.assertRaises(ValueError):replace_source(self.path,data)
        with database(self.path) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM programmes').fetchone()[0],721)
    def test_existing_database_migrates_leading_zero_sky_radio(self):
        with database(self.path) as db,db:db.execute('DROP TABLE channel_types')
        with database(self.path) as db:
            value=db.execute("SELECT service_type FROM channel_types WHERE channel_id='radio'").fetchone()[0]
        self.assertEqual(value,'radio')
    def test_cached_catalogue_reconciles_nonstandard_audio_number_without_http(self):
        data=copy.deepcopy(self.data);data['source']['id']='sky-north-east';data['channels'][-1]['lineups'][0]['number']='996';data['channels'][-1]['service_type']='tv'
        replace_source(self.path,data)
        with database(self.path) as db,db:db.execute("DELETE FROM channel_type_imports WHERE source_id='sky-north-east'")
        directory=self.root/'sky';directory.mkdir();url='https://awk.epgsky.com/hawk/linear/services/4101/13'
        services=[{'sid':c['id'],'sf':'RA' if c['id']=='radio' else 'HD'} for c in data['channels']]
        (directory/(hashlib.sha256(url.encode()).hexdigest()+'.json')).write_text(json.dumps({'services':services}))
        with patch('urllib.request.urlopen',side_effect=AssertionError('No network needed')):sync_cached_sky_types(self.path,self.root)
        with database(self.path) as db:self.assertEqual(db.execute("SELECT service_type FROM channel_types WHERE source_id='sky-north-east' AND channel_id='radio'").fetchone()[0],'radio')
    def test_sky_import_uses_official_radio_flag(self):
        services={'services':[{'sid':'tv','c':'101','t':'Original TV','sf':'HD'},{'sid':'radio','c':'0101','t':'Original station','sf':'RA'}]}
        schedule={'schedule':[{'sid':sid,'events':[{'eid':1,'t':'Original programme','st':int(NOW.timestamp()),'d':3600}]} for sid in ('tv','radio')]}
        with patch.dict('os.environ',{'GUIDE_PUBLIC':'false'}),patch('tvguide.sky.PersonalClient') as constructor:
            constructor.return_value.get.side_effect=[services,schedule]
            with patch('tvguide.sky.replace_source') as replace:
                refresh_sky(self.path,self.root,days=1)
                channels=replace.call_args.args[1]['channels']
        self.assertEqual([c['service_type'] for c in channels],['tv','radio'])

if __name__=='__main__':unittest.main()
