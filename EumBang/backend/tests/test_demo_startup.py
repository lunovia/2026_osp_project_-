"""Preview startup must supply the existing map key without executing config JS."""
import os
import tempfile
import unittest
from unittest.mock import patch

from demo_rooms import create_demo_app


class DemoStartupTests(unittest.TestCase):
    def test_map_config_is_served_from_existing_source_when_env_absent(self):
        with patch.dict(os.environ, {}, clear=True), tempfile.TemporaryDirectory() as folder:
            with patch('pathlib.Path.read_text', return_value="window.KAKAO_MAP_KEY = '"+'a'*32+"';"):
                app = create_demo_app(folder)
            response = app.test_client().get('/frontend/ieumbang/kakao-config.js')
            self.assertEqual(response.status_code, 200)
            self.assertIn('a'*32, response.text)

    def test_explicit_environment_overrides_source_including_disabled_key(self):
        for key in ('explicit-browser-key', ''):
            with self.subTest(key=key), patch.dict(os.environ, {'KAKAO_MAP_JS_KEY': key}), tempfile.TemporaryDirectory() as folder:
                app = create_demo_app(folder)
                self.assertEqual(app.config['KAKAO_MAP_JS_KEY'], key)

    def test_nonliteral_config_is_not_executed(self):
        with patch.dict(os.environ, {}, clear=True), tempfile.TemporaryDirectory() as folder:
            with patch('pathlib.Path.read_text', return_value="window.KAKAO_MAP_KEY = getSecret();"):
                app = create_demo_app(folder)
            self.assertEqual(app.config['KAKAO_MAP_JS_KEY'], '')
