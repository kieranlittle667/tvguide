import copy
import io
import json
import os
import tempfile
import time
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError,URLError
from tvguide.personal import PersonalClient,parse_event,everyone_client
from tvguide.metadata import prepare_snapshot,fetch_details
from tvguide.store import database,replace_source
from tvguide.worker import run_once

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.db=str(self.root/'guide.sqlite')
        self.env=patch.dict(os.environ,{'GUIDE_PUBLIC':'false'});self.env.start()
        self.now=datetime.now(timezone.utc).replace(microsecond=0)
        self.calls=[];outer=self
        class Client:
            state={};last_fetched=0;next_refresh_at=0
            def get(client,path,params,*args,**kwargs):
                outer.calls.append(params)
                with database(outer.db) as db:rows=db.execute('SELECT event FROM metadata_queue WHERE source_id=?',(outer.current_source(params),)).fetchall()
                events=[json.loads(r[0]) for r in rows if json.loads(r[0])['program_id']==params['pid']]
                return {'data':{'programs':[{'program_id':params['pid'],'synopsis':{'short':'Original test synopsis'},'events':[{**e,'access_services':{'tv':{'audio_description':True,'subtitles':True,'signing':False}}} for e in events]}]}}
        self.client=Client()
    def tearDown(self):self.env.stop();self.temp.cleanup()
    def current_source(self,params):return params['nid']
    def install(self,platform='freeview',count=4,repeat=False,region='north-east'):
        source=platform+'-'+region;events={};programmes=[]
        for n in range(count):
            event={'program_id':'shared' if repeat else 'original-'+str(n),'main_title':'Original programme '+str(n),'start_time':(self.now+timedelta(hours=n+24)).isoformat(),'duration':'PT30M','event_locator':'broadcast-'+str(n)}
            item=parse_event(event,'channel');events[item['id']]=event;programmes.append(item)
        dataset={'source':{'id':source,'name':'Original fixture','permission':'Original test data','public_display_allowed':False},'channels':[{'id':'channel','name':'Original channel','lineups':[{'platform':platform,'region':region,'number':'1'}]}],'programmes':programmes}
        callback=prepare_snapshot(self.db,dataset,events,source)
        replace_source(self.db,dataset,False,after_replace=callback)
        return source,dataset,events
    def fetch(self,sources,limit=30,client=None):
        return fetch_details(self.db,self.root,limit=limit,source_ids=sources,clients={p:client or self.client for p in ('freeview','freesat','freely')},time_limit=100)
    def known(self,source):
        with database(self.db) as db:return db.execute('SELECT COUNT(*) FROM programmes WHERE source_id=? AND ad IS NOT NULL',(source,)).fetchone()[0]
    def test_more_than_300_broadcasts_complete_across_restarts(self):
        source,_,_=self.install(count=325)
        for _ in range(12):self.fetch([source],limit=30)
        self.assertEqual(self.known(source),325);self.assertEqual(len(self.calls),325)
        self.fetch([source]);self.assertEqual(len(self.calls),325)
    def test_platforms_make_fair_progress_across_batches(self):
        sources=[self.install(p,count=4)[0] for p in ('freeview','freesat','freely')]
        for _ in range(3):self.fetch(sources,limit=1)
        self.assertEqual([self.known(s) for s in sources],[1,1,1])
    def test_regions_do_not_share_access_flags(self):
        sources=[self.install(region=r)[0] for r in ('north-east','wales')]
        self.fetch([sources[0]]);self.assertEqual(self.known(sources[1]),0)
    def test_one_verified_response_completes_repeat_broadcasts(self):
        source,_,_=self.install(count=4,repeat=True);self.fetch([source])
        self.assertEqual(self.known(source),4);self.assertEqual(len(self.calls),1)
    def test_repeat_with_different_locator_is_not_inferred(self):
        source,_,_=self.install(count=2,repeat=True);original=self.client.get
        def one(*args,**kwargs):
            detail=original(*args,**kwargs);detail['data']['programs'][0]['events']=detail['data']['programs'][0]['events'][:1];return detail
        self.client.get=one;self.fetch([source],limit=1);self.assertEqual(self.known(source),1)
    def test_queue_survives_schedule_refresh_without_daily_rechecks(self):
        source,_,_=self.install();self.fetch([source]);self.calls.clear();self.install();self.fetch([source])
        self.assertEqual(self.calls,[]);self.assertEqual(self.known(source),4)
    def test_schedule_duration_change_resets_flags_and_queue(self):
        source,data,events=self.install(count=1);self.fetch([source]);item=data['programmes'][0]
        item['stop']=(self.now+timedelta(hours=25)).isoformat();events[item['id']]['duration']='PT1H'
        hook=prepare_snapshot(self.db,data,events,source);replace_source(self.db,data,False,after_replace=hook)
        self.assertEqual(self.known(source),0);self.fetch([source]);self.assertEqual(len(self.calls),2)
    def test_changed_locator_resets_known_flags(self):
        source,data,events=self.install(count=1);self.fetch([source]);events[data['programmes'][0]['id']]['event_locator']='replacement'
        hook=prepare_snapshot(self.db,data,events,source);replace_source(self.db,data,False,after_replace=hook)
        self.assertEqual(self.known(source),0)
    def test_missing_fields_retry_later_without_spinning(self):
        source,_,_=self.install(count=2);self.client.get=lambda *a,**k:{}
        self.assertEqual(self.fetch([source])['processed'],2)
        self.assertEqual(self.fetch([source])['processed'],0);self.assertEqual(self.known(source),0)
    def test_partial_flags_remain_unknown_and_have_bounded_retry(self):
        source,_,_=self.install(count=1);original=self.client.get
        def partial(*a,**k):
            detail=original(*a,**k);del detail['data']['programs'][0]['events'][0]['access_services']['tv']['audio_description'];return detail
        self.client.get=partial;self.fetch([source]);self.assertEqual(self.known(source),0)
        self.assertEqual(self.fetch([source])['processed'],0)
    def test_past_broadcasts_are_not_fetched(self):
        source,_,_=self.install(count=1)
        with database(self.db) as db,db:db.execute('UPDATE programmes SET stop=?',(int(time.time())-1,))
        self.fetch([source]);self.assertEqual(self.calls,[])
    def test_near_air_refresh_is_done_once_after_initial_check(self):
        source,_,_=self.install(count=1);self.fetch([source]);self.calls.clear()
        with database(self.db) as db,db:
            row=db.execute('SELECT * FROM programmes').fetchone();event=json.loads(db.execute('SELECT event FROM metadata_queue').fetchone()[0])
            from tvguide.metadata import signature
            item=dict(row);item['channel']=item['channel_id'];item['start']=int(time.time())+3600;item['stop']=item['start']+1800
            event['start_time']=datetime.fromtimestamp(item['start'],timezone.utc).isoformat()
            db.execute('UPDATE programmes SET start=?,stop=?,checked=?',(item['start'],item['stop'],int(time.time())-86400))
            db.execute('UPDATE metadata_queue SET signature=?,event=?,next_attempt=0',(signature(item,event),json.dumps(event)))
        self.fetch([source]);self.assertEqual(len(self.calls),1)
        self.fetch([source]);self.assertEqual(len(self.calls),1)
    def test_no_network_when_time_slice_has_expired(self):
        source,_,_=self.install();fetch_details(self.db,self.root,source_ids=[source],clients={'freeview':self.client},time_limit=0)
        self.assertEqual(self.calls,[])
    def test_obsolete_hash_cache_files_are_pruned_but_settings_remain(self):
        from tvguide.metadata import prune_cache
        directory=self.root/'freeview';directory.mkdir();hashed=directory/('a'*64+'.json');hashed.write_text('{}')
        settings=directory/'request-budget.json';settings.write_text('{}');old=time.time()-15*86400
        os.utime(hashed,(old,old));os.utime(settings,(old,old));prune_cache(self.root)
        self.assertFalse(hashed.exists());self.assertTrue(settings.exists())
    def test_public_mode_refuses_queue(self):
        source,_,_=self.install()
        with patch.dict(os.environ,{'GUIDE_PUBLIC':'true'}):
            with self.assertRaises(ValueError):self.fetch([source])
    def test_expired_source_is_not_fetched(self):
        source,_,_=self.install()
        with database(self.db) as db,db:db.execute("UPDATE sources SET expires='2000-01-01T00:00:00Z'")
        self.fetch([source]);self.assertEqual(self.calls,[])
    def test_failed_import_rolls_back_queue_changes(self):
        source,data,events=self.install(count=1)
        def broken(db):
            db.execute('DELETE FROM metadata_queue');raise RuntimeError('fixture failure')
        with self.assertRaises(RuntimeError):replace_source(self.db,data,False,after_replace=broken)
        with database(self.db) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM metadata_queue').fetchone()[0],1)
    def test_detail_queue_continues_between_schedule_imports(self):
        source,_,_=self.install(count=4)
        with database(self.db) as db,db:
            db.execute("INSERT INTO guide_requests VALUES ('freeview','north-east',?,0,?,'Checking access details.')",(int(time.time()),int(time.time())+20000))
        with patch('tvguide.worker.refresh_personal') as refresh,patch('tvguide.personal.everyone_client',return_value=self.client):run_once(self.db,self.root)
        refresh.assert_not_called();self.assertEqual(self.known(source),4)
    def test_bootstrap_ignores_legacy_midnight_cap_pause(self):
        source,data,_=self.install(count=1)
        with database(self.db) as db,db:
            db.execute('DELETE FROM metadata_sources');db.execute('DELETE FROM metadata_queue')
            db.execute("INSERT INTO guide_requests VALUES ('freeview','north-east',?,0,?,'Access checks paused.')",(int(time.time()),int(time.time())+20000))
        with patch('tvguide.worker.refresh_personal',return_value={'upcoming':1,'access_known':0}) as refresh,patch('tvguide.metadata.fetch_details',return_value={}):run_once(self.db,self.root)
        refresh.assert_called_once();self.assertEqual(refresh.call_args.kwargs['detail_limit'],0)

class ClientTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    class Response:
        def __init__(self,headers=None):self.headers=headers or {}
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def read(self,n):return b'{"status":"success","data":{}}'
    def test_everyone_client_has_no_daily_cutoff(self):
        client=everyone_client(self.root/'freeview');client.state.update(requests=99999);client.save()
        with patch('urllib.request.urlopen',return_value=self.Response()),patch('tvguide.personal.clock.sleep'):
            client.get('/api/program',{'pid':'original'})
        self.assertIsNone(client.maximum);self.assertEqual(client.requests,1)
    def test_shared_pacing_survives_new_clients_and_platform_changes(self):
        with patch('tvguide.personal.clock.time',return_value=10000),patch('tvguide.personal.clock.sleep') as sleep,patch('urllib.request.urlopen',return_value=self.Response()):
            everyone_client(self.root/'freeview').get('/one',{})
            everyone_client(self.root/'freesat').get('/two',{})
            everyone_client(self.root/'freely').get('/three',{})
        self.assertEqual([c.args[0] for c in sleep.call_args_list],[0,2,2])
    def test_provider_backoff_is_shared_across_platforms(self):
        error=HTTPError('https://example.invalid',429,'Limited',{'Retry-After':'7200'},io.BytesIO())
        with patch('urllib.request.urlopen',side_effect=error) as fetch:
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freeview').get('/one',{})
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freely').get('/two',{})
        self.assertEqual(fetch.call_count,1)
    def test_legacy_provider_pause_is_carried_into_shared_pacing(self):
        directory=self.root/'freeview';directory.mkdir()
        (directory/'request-budget.json').write_text(json.dumps({'date':'2000-01-01','requests':300,'backoff_until':time.time()+7200}))
        with patch('urllib.request.urlopen',side_effect=AssertionError('Provider is paused')):
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freely').get('/one',{})
    def test_network_error_pauses_following_requests(self):
        with patch('urllib.request.urlopen',side_effect=URLError('unavailable')) as fetch:
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freeview').get('/one',{})
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freesat').get('/two',{})
        self.assertEqual(fetch.call_count,1)
    def test_http_cache_revalidates_with_etag(self):
        client=PersonalClient(self.root)
        with patch('urllib.request.urlopen',return_value=self.Response({'ETag':'"fixture"'})):
            client.get('/one',{},ttl=0)
        error=HTTPError('https://example.invalid',304,'Not modified',{},io.BytesIO())
        with patch('urllib.request.urlopen',side_effect=error) as fetch,patch('tvguide.personal.clock.sleep'):
            data=client.get('/one',{},ttl=0)
        self.assertEqual(fetch.call_args.args[0].get_header('If-none-match'),'"fixture"');self.assertEqual(data['status'],'success')
    def test_provider_cache_lifetime_prevents_early_revalidation(self):
        client=PersonalClient(self.root)
        with patch('urllib.request.urlopen',return_value=self.Response({'Cache-Control':'max-age=86400'})) as fetch:
            client.get('/one',{},ttl=0);client.get('/one',{},ttl=0)
        self.assertEqual(fetch.call_count,1)
    def test_no_store_response_is_not_written_to_cache(self):
        client=PersonalClient(self.root)
        with patch('urllib.request.urlopen',return_value=self.Response({'Cache-Control':'no-store'})):client.get('/one',{})
        self.assertEqual([p.name for p in self.root.glob('*.json')],['request-budget.json'])
    def test_invalid_response_pauses_all_platforms(self):
        response=self.Response();response.read=lambda n:b'[]'
        with patch('urllib.request.urlopen',return_value=response) as fetch:
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freeview').get('/one',{})
            with self.assertRaises(RuntimeError):everyone_client(self.root/'freely').get('/two',{})
        self.assertEqual(fetch.call_count,1)
    def test_full_response_replaces_previous_cache_validators(self):
        client=PersonalClient(self.root)
        with patch('urllib.request.urlopen',return_value=self.Response({'ETag':'"old"'})):client.get('/one',{},ttl=0)
        with patch('urllib.request.urlopen',return_value=self.Response()),patch('tvguide.personal.clock.sleep'):client.get('/one',{},ttl=0)
        with patch('urllib.request.urlopen',return_value=self.Response()) as fetch,patch('tvguide.personal.clock.sleep'):client.get('/one',{},ttl=0)
        self.assertIsNone(fetch.call_args.args[0].get_header('If-none-match'))
    def test_warm_cache_can_be_used_during_provider_backoff(self):
        client=everyone_client(self.root/'freeview')
        with patch('urllib.request.urlopen',return_value=self.Response()):client.get('/one',{})
        pace=client.read_state(client.pace_path);pace['backoff_until']=time.time()+7200;client.write_state(client.pace_path,pace)
        with patch('urllib.request.urlopen',side_effect=AssertionError('Must use cache')):client.get('/one',{})

if __name__=='__main__':unittest.main()
