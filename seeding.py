"""Install the independently sourced public starter without replacing a user's collection."""
import json
from pathlib import Path

from discovery import normalize_channels, VIDEO


def seed_collection(root, data):
    source=Path(root)/'resources'/'starter-library.json'
    if not source.is_file():return False
    data=Path(data);channels_path=data/'channels.json';cache_path=data/'discovery.json'
    try:
        existing=json.loads(channels_path.read_text(encoding='utf-8'))
        # Only the old unversioned empty installer seed may be migrated. An
        # intentionally emptied, versioned collection must remain empty.
        if not isinstance(existing,dict) or existing.get('channels') or existing.get('schemaVersion') is not None:return False
    except FileNotFoundError:pass
    except (ValueError,OSError):return False
    starter=json.loads(source.read_text(encoding='utf-8'))
    channels=normalize_channels(starter)
    cached=starter.get('discovery',{})
    states=dict(cached.get('states',{}));records={}
    for record in cached.get('records',[]):
        if isinstance(record,dict) and isinstance(record.get('youtubeId'),str) and VIDEO.fullmatch(record['youtubeId']):records[record['youtubeId']]=record
    try:
        previous=json.loads(cache_path.read_text(encoding='utf-8'))
        states.update(previous.get('states',{}))
        for record in previous.get('records',[]):
            if isinstance(record,dict) and isinstance(record.get('youtubeId'),str) and VIDEO.fullmatch(record['youtubeId']):records[record['youtubeId']]=record
    except (FileNotFoundError,ValueError):pass
    data.mkdir(parents=True,exist_ok=True)
    for path,payload in [(cache_path,{'version':1,'states':states,'records':list(records.values())[-50000:]}),
                         (channels_path,{'schemaVersion':2,'starterRevision':starter.get('starterRevision',1),'channels':channels})]:
        staged=path.with_suffix('.seed.tmp');staged.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8');staged.replace(path)
    return True
