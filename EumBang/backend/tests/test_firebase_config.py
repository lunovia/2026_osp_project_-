"""Credential selection tests; mock files and never contact Firebase."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import mock_open, patch

from database import _auth_file, _firebase_config


class FirebaseConfigTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.config = dict(apiKey='test-only', authDomain='example.firebaseapp.com',
                           databaseURL='https://example.invalid', storageBucket='example')

    def load(self, filename='eumbang_firebase_auth.json', config=None, exists=True):
        payload = self.config if config is None else config
        with patch('database.Path.open', mock_open(read_data=json.dumps(payload))), \
                patch('database.Path.is_file', return_value=exists):
            return _firebase_config(Path('/test/authentication') / filename)

    def test_prefers_eumbang_config(self):
        with patch('database.Path.is_file', return_value=True):
            self.assertEqual(_auth_file().name, 'eumbang_firebase_auth.json')

    def test_legacy_config_fallback(self):
        with patch('database.Path.is_file', return_value=False):
            self.assertEqual(_auth_file().name, 'firebase_auth.json')
        self.assertNotIn('serviceAccount', self.load('firebase_auth.json'))

    def test_explicit_config_path(self):
        os.environ['FIREBASE_AUTH_FILE'] = '/test/custom.json'
        self.assertEqual(_auth_file(), Path('/test/custom.json'))

    def test_sibling_account_without_modifying_json(self):
        config = self.load()
        self.assertEqual(config['serviceAccount'], '/test/authentication/eumbang_service_account.json')
        self.assertNotIn('serviceAccount', self.config)

    def test_missing_sibling_retains_unauthenticated_config(self):
        self.assertNotIn('serviceAccount', self.load(exists=False))

    def test_explicit_account_overrides_and_resolves_path(self):
        os.environ['FIREBASE_SERVICE_ACCOUNT_FILE'] = '/test/server-key.json'
        self.assertEqual(self.load()['serviceAccount'], '/test/server-key.json')
        del os.environ['FIREBASE_SERVICE_ACCOUNT_FILE']
        config = self.config | {'serviceAccount': 'relative-key.json'}
        self.assertEqual(self.load(config=config)['serviceAccount'], '/test/authentication/relative-key.json')

    def test_missing_explicit_account_fails(self):
        os.environ['FIREBASE_SERVICE_ACCOUNT_FILE'] = '/test/missing-key.json'
        with self.assertRaises(FileNotFoundError):
            self.load(exists=False)

    def test_invalid_config_fails(self):
        for config in ([], {}, self.config | {'serviceAccount': 42}):
            with self.subTest(config_type=type(config).__name__), self.assertRaises(ValueError):
                self.load(config=config)


if __name__ == '__main__':
    unittest.main()
