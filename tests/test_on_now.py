import copy
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from flask import template_rendered
from tvguide.catalogue import PLATFORMS
from tvguide.store import database,replace_source
from tvguide.web import create_app

NOW=datetime(2026,12,14,12,tzinfo=timezone.utc)

class OnNowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=str(Path(self.temp.name)/'guide.sqlite')
        self.data={'source':{'id':'original','name':'Original fixture','permission':'Original test data','public_display_allowed':True},'channels':[],'programmes':[]}
        for n in range(65):
            cid='channel-'+str(n)
            self.data['channels'].append({'id':cid,'name':'Original TV '+str(n),'lineups':[{'platform':p,'region':'north-east','number':str(n+1)} for p in PLATFORMS]})
            self.add_programme(cid,cid+'-current',NOW-timedelta(minutes=10),NOW+timedelta(minutes=20),'Current programme '+str(n))
            self.add_programme(cid,cid+'-next',NOW+timedelta(minutes=20),NOW+timedelta(minutes=50),'Future programme '+str(n))
        self.data['channels'].append({'id':'unlisted','name':'Original channel without listings','lineups':[{'platform':'sky','region':'north-east','number':'999'}]})
        self.data['channels'].append({'id':'radio','name':'Original radio','service_type':'radio','lineups':[{'platform':'sky','region':'north-east','number':'0101'}]})
        self.add_programme('radio','radio-current',NOW-timedelta(minutes=20),NOW+timedelta(minutes=40),'Original radio programme')
        replace_source(self.path,self.data)
        self.app=create_app({'TESTING':True,'DATABASE':self.path,'NOW':NOW})
    def tearDown(self):self.temp.cleanup()
    def add_programme(self,cid,pid,start,stop,title):
        self.data['programmes'].append({'id':pid,'channel':cid,'title':title,'start':start.isoformat(),'stop':stop.isoformat()})
    def get(self,query=''):
        contexts=[]
        def capture(sender,template,context,**kwargs):contexts.append(context)
        template_rendered.connect(capture,self.app)
        try:
            response=self.app.test_client().get('/?view=on-now'+query);self.assertEqual(response.status_code,200)
            return response.get_data(as_text=True),contexts[-1]
        finally:template_rendered.disconnect(capture,self.app)
    def test_default_shows_all_providers_and_more_than_fifty_channels(self):
        body,context=self.get()
        self.assertEqual(context['selected'],list(PLATFORMS))
        self.assertEqual(set(context['on_now_groups']),set(PLATFORMS))
        self.assertEqual(context['total'],261);self.assertEqual(context['pages'],1)
        self.assertEqual(len(context['on_now_groups']['freeview']),65)
        self.assertEqual(len(context['on_now_groups']['sky']),66)
        self.assertNotIn('Next channels',body)
        self.assertNotIn('Original radio programme',body)
    def test_selected_provider_shows_every_channel_in_number_order(self):
        _,context=self.get('&platform=sky')
        rows=context['on_now_groups']['sky'];self.assertEqual(len(rows),66)
        self.assertEqual([int(r['number']) for r in rows],list(range(1,66))+[999])
        self.assertEqual(set(context['on_now_groups']),{'sky'})
    def test_current_programme_is_not_replaced_with_next(self):
        body,context=self.get('&platform=sky')
        self.assertIn('Current programme 0',body);self.assertNotIn('Future programme 0',body)
        self.assertTrue(all(row['following'] is None for row in context['on_now_groups']['sky']))
    def test_channel_without_programmes_is_kept(self):
        body,context=self.get('&platform=sky')
        self.assertIn('Original channel without listings',body);self.assertIn('No current listing.',body)
        self.assertIsNone(context['on_now_groups']['sky'][-1]['current'])
    def test_ended_programme_is_not_called_current(self):
        self.app.config['NOW']=NOW+timedelta(hours=2)
        _,context=self.get('&platform=sky')
        self.assertTrue(all(row['current'] is None for row in context['on_now_groups']['sky']))
    def test_legacy_channel_search_access_and_page_filters_cannot_hide_channels(self):
        _,context=self.get('&platform=sky&channel=invalid&q=nomatch&ad=1&kind=film&page=2')
        self.assertEqual(context['total'],66);self.assertEqual(context['page'],1)
        self.assertEqual(context['channel_value'],'');self.assertFalse(context['flags']['ad'])
    def test_radio_is_separate_and_keeps_its_number(self):
        body,context=self.get('&platform=sky&service=radio')
        self.assertEqual(context['total'],1);self.assertEqual(context['on_now_groups']['sky'][0]['number'],'0101')
        self.assertIn('(radio)',body);self.assertNotIn('Current programme 0',body)
        self.assertIn('scope="col">Station',body)
        self.assertNotIn('Audio description:',body)
    def test_channel_links_keep_provider_region_and_service(self):
        _,context=self.get('&platform=sky&service=radio')
        row=context['on_now_groups']['sky'][0];link=context['channel_guide_url'](row['value'])
        for value in ('platform=sky','region=north-east','service=radio','view=guide','channel='):self.assertIn(value,link)
    def test_private_source_does_not_leak_catalogue_to_public_on_now(self):
        data=copy.deepcopy(self.data);data['source']['public_display_allowed']=False
        replace_source(self.path,data,False)
        body,context=self.get()
        self.assertEqual(context['total'],0);self.assertNotIn('Original channel without listings',body)
    def test_table_has_native_headers_and_no_programme_filter_controls(self):
        body,_=self.get('&platform=sky')
        for text in ('scope="col">Number','scope="col">Channel','scope="col">On now','scope="row"','Refresh On now'):self.assertIn(text,body)
        self.assertNotIn('name="channel"',body);self.assertNotIn('name="kind"',body)
        self.assertNotIn('name="q"',body);self.assertNotIn('<legend>Access services</legend>',body)

if __name__=='__main__':unittest.main()
