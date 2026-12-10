"""Registry checks use in-memory Data Table rows; no live writes."""
import copy
import unittest
from unittest.mock import patch
import channel_registry as registry

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {'id': 1, 'channel_key': 'kenh-1', 'channel_slot': 'kênh 1', 'channel_name': 'Channel One',
             'folder_path': 'C:/channels/one', 'profile_path': 'C:/channels/one/channel_profile.md',
             'source_handle': '@source_one', 'source_url': 'https://example.test/one', 'updatedAt': '2026-12-01T00:00:00Z'},
            {'id': 2, 'channel_key': 'kenh-2', 'channel_slot': 'kênh 2', 'channel_name': 'Channel Two',
             'folder_path': 'C:/channels/two', 'profile_path': 'C:/channels/two/channel_profile.md',
             'source_handle': '@source_two', 'source_url': 'https://example.test/two', 'updatedAt': '2026-12-01T00:00:00Z'}
        ]
        self.patcher = patch.object(registry, '_request', self.request)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def request(self, method='GET', body=None):
        if method == 'GET':
            return {'rows': copy.deepcopy(self.rows)}
        row = next((r for r in self.rows if r['id'] == body['row_id'] and r['updatedAt'] == body['expected_updated_at']), None)
        if row is None:
            raise registry.RegistryConflict('stale row')
        row.update(body['values'])
        row['updatedAt'] = '2026-12-04T00:00:00Z'
        return {'updated': True, 'row': copy.deepcopy(row)}

    def test_every_channel_resolves_from_table(self):
        for channel in registry.listing()['channels']:
            selected = registry.resolve({'channel_key': channel['channel_key'], 'episode': 'Video99'})
            self.assertEqual(selected['folder_path'], channel['folder_path'])
            self.assertEqual(selected['channel'], str(channel['slot']))
            self.assertEqual(selected['source_handle'], channel['source_handle'])
        self.assertIn('n8n Data Table', registry.listing()['storage'])

    def test_unknown_missing_mismatched_or_invalid_episode_fails(self):
        for data in ({}, {'channel_key': 'missing'}, {'channel': '999'},
                     {'channel_key': 'kenh-2', 'channel': '1'},
                     {'channel_key': 'kenh-2', 'episode': '../Video11'}):
            with self.assertRaises(ValueError):
                registry.resolve(data)

    def test_duplicate_identity_fails(self):
        self.rows.append(copy.deepcopy(self.rows[0]))
        with self.assertRaises(ValueError):
            registry.listing()

    def test_table_unavailable_does_not_fall_back_to_json(self):
        with patch.object(registry, '_request', side_effect=registry.RegistryUnavailable('table unavailable')):
            with self.assertRaises(registry.RegistryUnavailable):
                registry.listing()

if __name__ == '__main__':
    unittest.main()
