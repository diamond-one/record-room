import json
from pathlib import Path
import shutil
import tempfile
import unittest

from discovery import ChannelLibrary
from seeding import seed_collection

ROOT=Path(__file__).resolve().parents[1]


class StarterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.data=self.root/'profile'
        (self.root/'resources').mkdir()
        shutil.copy2(ROOT/'resources'/'starter-library.json',self.root/'resources'/'starter-library.json')

    def tearDown(self):self.temp.cleanup()

    def test_first_install_has_ready_public_sources_and_no_private_crate(self):
        self.assertTrue(seed_collection(self.root,self.data))
        library=ChannelLibrary(self.root,data_directory=self.data)
        try:
            state=library.snapshot();self.assertEqual(state['total'],6);self.assertEqual(state['working'],6)
            self.assertEqual(len(state['records']),60)
            self.assertFalse((self.data/'library.json').exists())
            self.assertFalse((self.data/'downloads.json').exists())
            self.assertTrue(all(source['research']['source_url']=='https://zenodo.org/records/4650046' for source in library.channels))
        finally:library.close()

    def test_legacy_empty_installer_is_upgraded_without_touching_other_files(self):
        self.data.mkdir();(self.data/'channels.json').write_text('{"channels":[]}')
        private=self.data/'library.json';private.write_text('{"records":[],"privateTest":true}')
        before=private.read_bytes()
        self.assertTrue(seed_collection(self.root,self.data))
        self.assertEqual(private.read_bytes(),before)
        self.assertEqual(len(json.loads((self.data/'channels.json').read_text(encoding='utf-8'))['channels']),6)

    def test_existing_sources_and_deliberately_empty_collections_are_never_replaced(self):
        self.data.mkdir()
        for content in [{'schemaVersion':2,'channels':[]},{'channels':[{'name':'Your source','url':'https://www.youtube.com/@collector'}]}]:
            path=self.data/'channels.json';path.write_text(json.dumps(content));before=path.read_bytes()
            self.assertFalse(seed_collection(self.root,self.data));self.assertEqual(path.read_bytes(),before)

    def test_existing_cached_listings_survive_legacy_empty_upgrade(self):
        self.data.mkdir();(self.data/'channels.json').write_text('{"channels":[]}')
        (self.data/'discovery.json').write_text(json.dumps({'states':{},'records':[{'youtubeId':'abcdefghijk','title':'Existing cached record'}]}))
        seed_collection(self.root,self.data)
        self.assertIn('abcdefghijk',[record['youtubeId'] for record in json.loads((self.data/'discovery.json').read_text(encoding='utf-8'))['records']])

    def test_missing_starter_does_not_create_or_change_a_collection(self):
        (self.root/'resources'/'starter-library.json').unlink()
        self.assertFalse(seed_collection(self.root,self.data));self.assertFalse(self.data.exists())


class SourceTransferTests(unittest.TestCase):
    def test_merge_adds_sources_and_deduplicates_resolved_aliases_without_losing_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);library=ChannelLibrary(root)
            try:
                identifier='UC'+'1'*22
                library.import_channels([{'url':'https://www.youtube.com/@collector','name':'Existing'}],refresh=False)
                key=library.channels[0]['key'];library.states[key]={'channel_id':identifier,'status':'ready'}
                library.records['abcdefghijk']={'youtubeId':'abcdefghijk','channelId':identifier,'title':'Cached'}
                library.merge_sources([{'url':'https://www.youtube.com/channel/'+identifier,'name':'Alias'},{'url':'https://www.youtube.com/@another','name':'Another'}],refresh=False)
                self.assertEqual([channel['name'] for channel in library.channels],['Existing','Another'])
                self.assertIn('abcdefghijk',library.records)
                exported=library.export_sources();self.assertEqual(len(exported['channels']),2)
                self.assertNotIn('records',exported)
                self.assertEqual(library.states[key]['status'],'ready')
            finally:library.close()
