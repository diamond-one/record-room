"""Resumable public-feed research. Historical candidates never become saved sources implicitly."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from discovery import CHANNEL, VIDEO, read_channel

DATASET_URL = 'https://zenodo.org/records/4650046/files/df_channels_en.tsv.gz?download=1'
DATASET_MD5 = 'aa4d90892aeaae40089b5825c87607c8'
SOURCE_URL = 'https://zenodo.org/records/4650046'
MAX_COMPRESSED = 12 * 1024 * 1024
REJECT = re.compile(r'\b(?:nursery|rhymes?|kids?|children|tutorials?|lessons?|karaoke|reactions?|unboxing)\b|\b(?:baby shark|type beats?)\b|[-–—]\s*topic\s*$', re.I)
WEIGHTS = {'vinyl':12,'archive':12,'obscure':12,'rare':10,'groove':8,'soul':8,'funk':8,
           'jazz':8,'library':8,'gospel':6,'psyched':6,'world':3,'records':5,'record':4,
           'disco':5,'afro':5,'brazil':5,'latin':5,'70s':5,'60s':5,'45s':5,'oldies':6}


def candidate_score(name):
    lower = name.casefold()
    return sum(weight for word,weight in WEIGHTS.items() if word in lower)


def historical_candidates(path):
    """Bound decompression and rows; do not mistake historical counts for live uploads."""
    result, seen = [], set()
    with gzip.open(path, 'rt', encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream, delimiter='\t')
        if not {'category_cc','channel','name_cc'}.issubset(reader.fieldnames or []):
            raise ValueError('The channel archive has an unexpected format.')
        size = 0
        for index,row in enumerate(reader):
            size += sum(len(value or '') for value in row.values())
            if index > 200000 or size > 100 * 1024 * 1024:
                raise ValueError('The channel archive exceeded its expected size.')
            identifier = row.get('channel','')
            name = row.get('name_cc','').strip()[:160]
            if row.get('category_cc') != 'Music' or not CHANNEL.fullmatch(identifier) or not name or identifier in seen or REJECT.search(name):
                continue
            seen.add(identifier)
            result.append({'key':identifier,'channel_id':identifier,'name':name,
                           'url':'https://www.youtube.com/channel/'+identifier,'genres':[],
                           'score':candidate_score(name),'source':'YouNiverse 2019 channel metadata',
                           'source_url':SOURCE_URL})
    return sorted(result,key=lambda channel:(-channel['score'],channel['name'].casefold(),channel['key']))


def download_candidates(data, stopped):
    if stopped.is_set():return None
    data.mkdir(parents=True,exist_ok=True)
    archive = data/'youniverse-channels.tsv.gz'
    def valid():
        if not archive.is_file() or archive.stat().st_size > MAX_COMPRESSED:
            return False
        return hashlib.md5(archive.read_bytes(),usedforsecurity=False).hexdigest() == DATASET_MD5
    if not valid():
        staged = archive.with_suffix('.part')
        try:
            request = Request(DATASET_URL,headers={'User-Agent':'RecordRoom/0.2 (public channel research)'})
            with urlopen(request,timeout=25) as response, staged.open('wb') as output:
                total = 0
                while chunk := response.read(64 * 1024):
                    if stopped.is_set():
                        return None
                    total += len(chunk)
                    if total > MAX_COMPRESSED:
                        raise ValueError('The channel archive download exceeded 12 MB.')
                    output.write(chunk)
            if hashlib.md5(staged.read_bytes(),usedforsecurity=False).hexdigest() != DATASET_MD5:
                raise ValueError('The channel archive did not pass its integrity check. Try again later.')
            staged.replace(archive)
        finally:
            staged.unlink(missing_ok=True)
    return historical_candidates(archive)


class ChannelBuilder:
    def __init__(self, data, library, exclusions, *, loader=download_candidates, reader=read_channel, delay=.8):
        self.data = Path(data)/'channel-builder'
        self.state_path = self.data/'state.json'
        self.checkpoint = self.data/'checks.jsonl'
        self.library, self.exclusions = library, exclusions
        self.loader, self.reader, self.delay = loader, reader, delay
        self.lock = threading.RLock()
        self.stopped = threading.Event()
        self.closed = threading.Event()
        self.thread = None
        self.results = {}
        self.candidates = []
        self.phase, self.error = 'idle', ''
        self.target, self.candidate_limit, self.candidate_count = 2000, 18000, 0
        try:
            saved = json.loads(self.state_path.read_text(encoding='utf-8'))
            self.target = max(1,min(2000,int(saved.get('target',2000))))
            self.candidate_count = max(0,int(saved.get('candidateCount',0)))
            self.phase = 'paused' if saved.get('phase') in ('preparing','checking','pausing') else saved.get('phase','idle')
            self.error = str(saved.get('error',''))[:500]
        except (OSError,ValueError,TypeError):
            pass
        try:
            with self.checkpoint.open(encoding='utf-8') as stream:
                for index,line in enumerate(stream):
                    if index > 40000:break
                    if len(line)>100000:continue
                    try:
                        item = json.loads(line)
                        if (isinstance(item,dict) and isinstance(item.get('key'),str) and len(item['key'])<=300
                                and item.get('status') in ('working','empty','failed','ignored')
                                and isinstance(item.get('name'),str)
                                and (item.get('status')!='working' or
                                     (isinstance(item.get('channel_id'),str) and CHANNEL.fullmatch(item['channel_id'])
                                      and isinstance(item.get('records'),list) and len(item['records'])<=10
                                      and all(isinstance(record,dict) and isinstance(record.get('youtubeId'),str) and VIDEO.fullmatch(record['youtubeId']) for record in item['records'])))):
                            self.results[item['key']] = item
                    except (ValueError,TypeError):continue
        except OSError:pass

    def _save(self):
        self.data.mkdir(parents=True,exist_ok=True)
        staged = self.state_path.with_suffix('.tmp')
        staged.write_text(json.dumps({'phase':self.phase,'target':self.target,'candidateCount':self.candidate_count,'error':self.error}),encoding='utf-8')
        staged.replace(self.state_path)

    def _record(self, result):
        self.data.mkdir(parents=True,exist_ok=True)
        with self.checkpoint.open('a',encoding='utf-8') as stream:
            # A leading newline also isolates a partial final line after an interrupted write.
            stream.write('\n'+json.dumps(result,ensure_ascii=False)+'\n')
        self.results[result['key']] = result

    def _working(self):
        unique = {}
        for result in self.results.values():
            if result.get('status') == 'working' and self.exclusions.filter(result.get('records',[])):
                unique[result['channel_id']] = result
        return unique

    def _saved_ids(self):
        with self.library.lock:
            return {channel.get('channel_id') or self.library.states.get(channel['key'],{}).get('channel_id') for channel in self.library.channels} - {None}

    def snapshot(self, *, offset=0, query=''):
        with self.lock:
            working = self._working()
            saved = self._saved_ids()
            suggestions = sorted(working.values(),key=lambda item:(item['channel_id'] in saved,-item.get('score',0),item['name'].casefold()))
            if query:
                suggestions = [item for item in suggestions if query.casefold() in item['name'].casefold()]
            rows = [{key:item.get(key) for key in ('key','channel_id','name','url','score','source','source_url','checkedAt')} |
                    {'saved':item['channel_id'] in saved,'count':len(self.exclusions.filter(item.get('records',[])))} for item in suggestions[offset:offset+30]]
            return {'phase':self.phase,'running':bool(self.thread and self.thread.is_alive()),'target':self.target,
                    'checked':len(self.results),'working':len(working),'alreadySaved':len(set(working)&saved),
                    'toReview':len(set(working)-saved),'candidates':self.candidate_count,
                    'failed':sum(item.get('status')=='failed' for item in self.results.values()),
                    'error':self.error,'results':rows,'totalResults':len(suggestions),'offset':offset,
                    'sourceUrl':SOURCE_URL,'method':'public-feeds'}

    def start(self, target=2000):
        if type(target) is not int or not 1 <= target <= 2000:
            raise ValueError('Choose a working-feed target between 1 and 2,000.')
        with self.lock:
            if self.closed.is_set():raise RuntimeError('Channel research is closing.')
            if self.thread and self.thread.is_alive():raise RuntimeError('The source search is already running or pausing.')
            self.target, self.error, self.phase = target, '', 'preparing'
            self.stopped.clear()
            self._save()
            self.thread = threading.Thread(target=self._run,daemon=True,name='channel-builder')
            self.thread.start()
        return self.snapshot()

    def pause(self):
        with self.lock:
            self.stopped.set()
            if self.thread and self.thread.is_alive():self.phase='pausing'
            self._save()
        return self.snapshot()

    def _run(self):
        try:
            historical = self.loader(self.data,self.stopped)
            if historical is None or self.stopped.is_set():return
            with self.library.lock:
                seeds=[]
                for channel in self.library.channels:
                    if not channel['url']:continue
                    known=self.library.states.get(channel['key'],{})
                    identifier=channel.get('channel_id') or known.get('channel_id')
                    seed=dict(channel,score=1000,source='Your channel sources',source_url=channel['url'])
                    if isinstance(identifier,str) and CHANNEL.fullmatch(identifier):
                        seed.update(key=identifier,channel_id=identifier,url='https://www.youtube.com/channel/'+identifier,name=known.get('name') or channel['name'])
                    seeds.append(seed)
            seen, candidates = set(), []
            for candidate in seeds+historical:
                if candidate['key'] not in seen:
                    seen.add(candidate['key']);candidates.append(candidate)
            with self.lock:
                self.candidates = candidates[:self.candidate_limit]
                self.candidate_count = len(self.candidates)
                self.phase = 'checking'
                self._save()
            consecutive_errors = 0
            for candidate in self.candidates:
                if self.stopped.is_set():break
                with self.lock:
                    if len(self._working()) >= self.target:break
                    previous = self.results.get(candidate['key'])
                    if previous and (previous.get('status')!='failed' or time.time()-previous.get('checkedAt',0)<86400):continue
                result = dict(candidate,checkedAt=time.time(),status='failed',records=[])
                try:
                    resolved = self.reader(candidate)
                    if self.stopped.is_set():break
                    if not CHANNEL.fullmatch(resolved.get('channel_id','')):raise ValueError('No canonical channel ID was returned.')
                    records = self.exclusions.filter(resolved['records'])
                    records = [record for record in records if not REJECT.search(record.get('title',''))][:10]
                    if REJECT.search(resolved['name']):records=[]
                    result.update(name=str(resolved['name'])[:160],channel_id=resolved['channel_id'],url='https://www.youtube.com/channel/'+resolved['channel_id'],records=records,status='working' if records else 'empty')
                    consecutive_errors = 0
                except HTTPError as error:
                    result['error']=f'Public feed returned HTTP {error.code}.'
                    if error.code in (403,429):
                        with self.lock:self.error='YouTube is limiting public feed checks. Progress is saved; resume later.'
                        self.stopped.set();break
                    consecutive_errors = 0 if error.code in (404,410) else consecutive_errors+1
                except ValueError as error:
                    result['error']=str(error)[:200]
                    # Unresolved handles and unsupported redirects are candidate failures,
                    # not evidence that the internet connection has stopped working.
                    consecutive_errors=0
                except Exception:
                    result['error']='Could not reach or read the public channel feed.'
                    consecutive_errors += 1
                with self.lock:self._record(result)
                if consecutive_errors >= 12:
                    with self.lock:self.error='Several feeds could not be reached. Progress is saved; check your connection before resuming.'
                    self.stopped.set();break
                if self.stopped.wait(self.delay):break
            with self.lock:
                self.phase = 'paused' if self.stopped.is_set() else 'done' if len(self._working())>=self.target else 'exhausted'
        except Exception as error:
            with self.lock:
                self.phase='error'
                self.error=str(error)[:300] if isinstance(error,ValueError) else 'Could not prepare the public channel archive. Check your connection and resume.'
        finally:
            with self.lock:
                if self.phase in ('preparing','checking','pausing'):self.phase='paused'
                try:self._save()
                except OSError:self.phase='error';self.error='Search progress could not be saved. Check folder access before resuming.'

    def preview(self, identifier):
        with self.lock:
            result = self._working().get(identifier)
            if not result:raise ValueError('Choose a channel with a working feed.')
            return {'name':result['name'],'url':result['url'],'records':self.exclusions.filter(result['records'])}

    def add_source(self, identifier):
        with self.lock:
            result = self._working().get(identifier)
            if not result:raise ValueError('Choose a channel with a working feed.')
            checked = {'name':result['name'],'channel_id':identifier,'records':self.exclusions.filter(result['records'])}
        return self.library.add_channel({'url':result['url'],'name':result['name'],'genres':[]}, checked=checked)

    def ignore(self, identifier):
        with self.lock:
            result=self._working().get(identifier)
            if not result:raise ValueError('Choose a channel from the search results.')
            for item in list(self.results.values()):
                if item.get('channel_id')==identifier:self._record(dict(item,status='ignored'))
        return self.snapshot()

    def export(self):
        with self.lock:
            channels=[{'name':item['name'],'url':item['url'],'channel_id':item['channel_id'],'genres':[],
                       'research':{'source':item.get('source'),'source_url':item.get('source_url'),'feedCheckedAt':item['checkedAt'],'method':'public-feeds'}} for item in self._working().values()]
            return {'schemaVersion':2,'channels':channels,'report':{'target':self.target,'working':len(channels),'checked':len(self.results),'method':'public-feeds'}}

    def close(self):
        self.closed.set()
        self.stopped.set()
