import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import smtplib
import ssl as tls_module

from backup import create_backup, digest
from services.email_verification import make_text_sender
from tests.test_room_backend import FakeFirebase


class DeliveryTests(unittest.TestCase):
    def test_real_transport_and_starttls_fallback(self):
        config = dict(user='sender@example.invalid', app_password='test-only')
        for fallback in (False, True):
            with self.subTest(fallback=fallback), patch('smtplib.SMTP_SSL') as ssl, patch('smtplib.SMTP') as tls:
                if fallback:
                    ssl.side_effect = smtplib.SMTPConnectError(421, 'offline')
                self.assertTrue(make_text_sender(config=config)('recipient@example.invalid', 'test', 'test'))
                context = ssl.call_args.kwargs['context']
                self.assertEqual(context.verify_mode, tls_module.CERT_REQUIRED)
                self.assertTrue(context.check_hostname)
                ssl.assert_called_once_with('smtp.gmail.com', 465, timeout=10, context=context)
                transport = tls.return_value.__enter__.return_value if fallback else ssl.return_value.__enter__.return_value
                transport.login.assert_called_once_with(config['user'], config['app_password'])
                transport.send_message.assert_called_once()
                if fallback:
                    tls.assert_called_once_with('smtp.gmail.com', 587, timeout=10)
                    transport.starttls.assert_called_once_with(context=context)
                else:
                    tls.assert_not_called()

    def test_authentication_failure_does_not_retry(self):
        with patch('smtplib.SMTP_SSL', side_effect=smtplib.SMTPAuthenticationError(535, 'bad login')), patch('smtplib.SMTP') as tls:
            with self.assertRaises(smtplib.SMTPAuthenticationError):
                make_text_sender(config=dict(user='test', app_password='test'))('test', 'test', 'test')
            tls.assert_not_called()


class BackupTests(unittest.TestCase):
    def test_read_only_snapshot_integrity_missing_photos_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); uploads = root/'uploads'; uploads.mkdir()
            (uploads/'old.png').write_bytes(b'original-photo')
            db = FakeFirebase(dict(rooms={'room': {'images': ['old.png', 'lost.png']}},
                                   item={'market': 'separate'}, email_codes={'temporary': 'excluded'}))
            before = json.dumps(db.store, sort_keys=True)
            manifest = create_backup(db, uploads, root/'backup')
            self.assertEqual(json.dumps(db.store, sort_keys=True), before)
            self.assertEqual(manifest['missing_photos'], ['lost.png'])
            self.assertFalse(manifest['complete'])
            data = json.loads((root/'backup/database.json').read_text())
            self.assertNotIn('item', data); self.assertNotIn('email_codes', data)
            self.assertEqual(digest((root/'backup/photos/old.png').read_bytes()), manifest['photos']['old.png'])
            self.assertEqual(digest((root/'backup/database.json').read_bytes()), manifest['database_sha256'])
            self.assertEqual((root/'backup/database.json').stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                create_backup(db, uploads, root/'backup')
