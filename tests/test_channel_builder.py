import gzip
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from channel_builder import ChannelBuilder, historical_candidates, download_candidates
from discovery import ChannelLibrary, normalize_channels
from exclusions import ExcludedRecords


def candidate(number,name=None):
    identifier='UC'+str(number).zfill(22)
    return {'key':identifier,'channel_id':identifier,'name':name or 'Rare vinyl '+str(number),
            'url':'https://www.youtube.com/channel/'+identifier,'genres':[],'score':12,'source':'Test archive','source_url':'https://example.test/archive'}


def resolved(channel):
    identifier=channel['channel_id']
    return {'channel_id':identifier,'name':channel['name'],'records':[
        {'id':'v'+str(index).zfill(10),'youtubeId':'v'+str(index).zfill(10),'title':'Jazz recording '+str(index),'channelId':identifier,'channel':channel['name'],'genres':[]} for index in range(5)]}


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.library=ChannelLibrary(self.root,reader=lambda _:self.fail('Adding a checked feed must not fetch again'))
        self.exclusions=ExcludedRecords(self.root/'data')
        self.rows=[candidate(index) for index in range(4)]
        self.builder=ChannelBuilder(self.root/'data',self.library,self.exclusions,loader=lambda *_:self.rows,reader=resolved,delay=0)

    def tearDown(self):
        self.builder.close()
        if self.builder.thread:self.builder.thread.join(timeout=2)
        self.library.close();self.temp.cleanup()

    def finish(self):
        self.builder.thread.join(timeout=3)
        self.assertFalse(self.builder.thread.is_alive())
        return self.builder.snapshot()

    def test_candidates_are_checked_before_counting_and_never_added_implicitly(self):
        self.builder.start(2);state=self.finish()
        self.assertEqual((state['phase'],state['working'],state['checked']),('done',2,2))
        self.assertEqual(self.library.channels,[])
        self.assertEqual(len(self.builder.export()['channels']),2)
        self.assertEqual(self.builder.preview(self.rows[0]['channel_id'])['records'][0]['title'],'Jazz recording 0')

    def test_add_caches_evidence_without_overwriting_sources_or_refetching(self):
        self.builder.start(1);self.finish()
        state=self.builder.add_source(self.rows[0]['channel_id'])
        self.assertEqual(state['total'],1);self.assertEqual(state['working'],1)
        self.assertEqual(len(state['records']),5)
        self.assertTrue(self.builder.snapshot()['results'][0]['saved'])
        with self.assertRaises(ValueError):self.builder.add_source(self.rows[0]['channel_id'])

    def test_resume_and_restart_keep_checks_and_expand_goal_without_rechecking(self):
        calls=[]
        self.builder.reader=lambda channel:(calls.append(channel['key']) or resolved(channel))
        self.builder.start(1);self.finish()
        restarted=ChannelBuilder(self.root/'data',self.library,self.exclusions,loader=lambda *_:self.rows,reader=self.builder.reader,delay=0)
        try:
            self.assertEqual(restarted.snapshot()['working'],1)
            restarted.start(3);restarted.thread.join(timeout=3)
            self.assertEqual(restarted.snapshot()['working'],3)
            self.assertEqual(len(calls),3)
        finally:restarted.close()

    def test_pause_during_request_does_not_commit_late_results(self):
        entered,release=threading.Event(),threading.Event()
        def reader(channel):entered.set();release.wait(2);return resolved(channel)
        self.builder.reader=reader;self.builder.start(2)
        self.assertTrue(entered.wait(2));self.builder.pause();release.set()
        state=self.finish();self.assertEqual(state['phase'],'paused');self.assertEqual(state['checked'],0)
        self.builder.reader=resolved;self.builder.start(2);self.assertEqual(self.finish()['working'],2)

    def test_rate_limit_pauses_without_marking_the_candidate_unavailable(self):
        self.builder.reader=lambda _:(_ for _ in ()).throw(HTTPError('https://youtube.com',429,'Too many requests',{},None))
        self.builder.start(2);state=self.finish()
        self.assertEqual(state['phase'],'paused');self.assertEqual(state['checked'],0)
        self.assertIn('limiting',state['error'])
        self.builder.reader=resolved;self.builder.start(2);self.assertEqual(self.finish()['working'],2)

    def test_many_deleted_historical_channels_do_not_stop_the_search(self):
        self.rows[:]=[candidate(index) for index in range(14)]
        def reader(channel):
            if channel['key']!=self.rows[-1]['key']:raise HTTPError(channel['url'],404,'Gone',{},None)
            return resolved(channel)
        self.builder.reader=reader;self.builder.start(1);state=self.finish()
        self.assertEqual(state['phase'],'done');self.assertEqual(state['failed'],13)

    def test_unresolved_handles_do_not_pause_other_public_feed_checks(self):
        self.rows[:]=[candidate(index) for index in range(14)]
        def reader(channel):
            if channel['key']!=self.rows[-1]['key']:raise ValueError('YouTube redirected outside the supported source.')
            return resolved(channel)
        self.builder.reader=reader;self.builder.start(1);state=self.finish()
        self.assertEqual(state['phase'],'done');self.assertEqual(state['failed'],13)

    def test_saved_canonical_feed_id_avoids_handle_resolution_and_duplicates(self):
        source={'key':'https://www.youtube.com/@collector','url':'https://www.youtube.com/@collector','name':'Collector','genres':[],'channel_id':None}
        self.library.channels=[source]
        self.library.states[source['key']]={'channel_id':self.rows[0]['channel_id'],'name':'Known collector'}
        calls=[]
        self.builder.reader=lambda channel:(calls.append(channel) or resolved(channel))
        self.builder.start(1);state=self.finish()
        self.assertEqual(calls[0]['url'],self.rows[0]['url'])
        self.assertEqual(calls[0]['channel_id'],self.rows[0]['channel_id'])
        self.assertTrue(state['results'][0]['saved'])

    def test_empty_or_obviously_unsuitable_feeds_do_not_count_as_working(self):
        def reader(channel):
            result=resolved(channel)
            if channel['key']==self.rows[0]['key']:result['name']='Music lessons for kids'
            else:result['records']=[]
            return result
        self.builder.reader=reader;self.builder.start(2);state=self.finish()
        self.assertEqual(state['working'],0);self.assertEqual(state['phase'],'exhausted')
        self.assertEqual(self.builder.export()['channels'],[])

    def test_resolved_aliases_count_once(self):
        self.builder.reader=lambda _:resolved(self.rows[0])
        self.builder.start(2);state=self.finish()
        self.assertEqual(state['working'],1);self.assertEqual(state['phase'],'exhausted')

    def test_ignored_channels_stay_ignored_and_excluded_videos_stay_out(self):
        self.builder.start(2);self.finish()
        identifier=self.rows[0]['channel_id'];self.builder.ignore(identifier)
        self.assertEqual(self.builder.snapshot()['working'],1)
        self.exclusions.add(['v0000000000'])
        self.assertEqual(len(self.builder.preview(self.rows[1]['channel_id'])['records']),4)
        self.builder.start(2);self.assertEqual(self.finish()['working'],2)
        self.assertNotIn(identifier,[row['channel_id'] for row in self.builder.export()['channels']])

    def test_checkpoint_partial_tail_and_malformed_rows_do_not_break_resume(self):
        self.builder.start(1);self.finish()
        with self.builder.checkpoint.open('a') as stream:
            stream.write('\n'+json.dumps({'key':'bad','status':'working','name':'Bad'})+'\n{"partial":')
        restarted=ChannelBuilder(self.root/'data',self.library,self.exclusions,loader=lambda *_:self.rows,reader=resolved,delay=0)
        try:
            self.assertEqual(restarted.snapshot()['working'],1)
            restarted.start(2);restarted.thread.join(timeout=3)
            again=ChannelBuilder(self.root/'data',self.library,self.exclusions)
            try:self.assertEqual(again.snapshot()['working'],2)
            finally:again.close()
        finally:restarted.close()

    def test_invalid_targets_and_unknown_candidate_actions_are_rejected(self):
        for target in [True,0,2001,'2000']:
            with self.assertRaises(ValueError):self.builder.start(target)
        for action in [self.builder.preview,self.builder.add_source,self.builder.ignore]:
            with self.assertRaises(ValueError):action('unknown')


class ArchiveTests(unittest.TestCase):
    def test_historical_filter_deduplicates_and_ranks_without_claiming_live_status(self):
        with tempfile.TemporaryDirectory() as folder:
            archive=Path(folder)/'channels.gz'
            with gzip.open(archive,'wt') as stream:
                stream.write('category_cc\tchannel\tname_cc\n')
                for category,number,name in [('Music',1,'Music Time'),('Music',2,'Rare Soul Vinyl'),('Music',3,'Nursery Rhymes'),('Music',4,'Singer - Topic'),('Gaming',5,'Jazz'),('Music',2,'Duplicate')]:
                    stream.write(f"{category}\t{candidate(number)['key']}\t{name}\n")
            rows=historical_candidates(archive)
            self.assertEqual([row['name'] for row in rows],['Rare Soul Vinyl','Music Time'])
            self.assertTrue(all('status' not in row for row in rows))

    def test_prepaused_download_never_starts_a_network_request(self):
        with tempfile.TemporaryDirectory() as folder,patch('channel_builder.urlopen') as network:
            stopped=threading.Event();stopped.set()
            self.assertIsNone(download_candidates(Path(folder),stopped));network.assert_not_called()

    def test_source_capacity_supports_growth_past_original_two_thousand_limit(self):
        self.assertEqual(len(normalize_channels([candidate(index) for index in range(2001)])),2001)
