"""One complete cross-feature journey with two independent browser sessions."""
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from app import create_app
from backup import create_backup
from services.email_verification import EmailVerificationService
from services.user_service import UserService
from services.room_service import RoomService
from tests.test_room_backend import FakeFirebase, room_form
from tests.test_review_backend import review_form
from tests.test_handover_backend import handover_form


class TwoUserAcceptanceTests(unittest.TestCase):
    def test_signup_room_photo_review_handover_restart_and_backup(self):
        with tempfile.TemporaryDirectory() as folder, patch('socket.socket.connect', side_effect=AssertionError('Network forbidden')):
            db = FakeFirebase(); sent = []
            def app_factory():
                app = create_app(lambda: RoomService(db), lambda: UserService(db),
                    verification_service_factory=lambda: EmailVerificationService(db),
                    email_sender=lambda email, code: sent.append(code) or True)
                app.config.update(TESTING=True, SECRET_KEY='isolated-test', ROOM_UPLOAD_FOLDER=folder)
                return app
            app = app_factory(); owner, student = app.test_client(), app.test_client()
            def token(client, path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()
            for client, uid in [(owner, 'owner'), (student, 'student')]:
                csrf = token(client, '/signup'); email = uid+'@ewha.ac.kr'
                self.assertEqual(client.post('/signup/send-code', data=dict(email=email, csrf_token=csrf)).status_code, 200)
                self.assertEqual(client.post('/signup/verify-code', data=dict(email=email, code=sent[-1], csrf_token=csrf)).status_code, 200)
                result = client.post('/signup', data=dict(id=uid, nickname=uid, email=email,
                    pw='Acceptance123!', pw_confirm='Acceptance123!', purpose='both', agree='on', csrf_token=csrf))
                self.assertEqual(result.status_code, 200)
                csrf = token(client, '/login')
                self.assertEqual(client.post('/login', data=dict(id=uid, pw='Acceptance123!', csrf_token=csrf)).status_code, 302)
            data = io.BytesIO(); Image.new('RGB', (20, 20), 'green').save(data, 'PNG'); data.seek(0)
            result = owner.post('/rooms/register?format=json', data=dict(room_form(),
                csrf_token=token(owner, '/rooms/register'), pictures=(data, 'my-room.png')))
            self.assertEqual(result.status_code, 201); rid = result.json['room_id']
            filename = db.store['rooms'][rid]['images'][0]
            self.assertEqual(student.get('/rooms/?q=대현동&format=json').json['total'], 1)
            self.assertIn('/reviews/register?room_id='+rid, student.get('/rooms/'+rid).text)
            result = student.post('/reviews/register', data=dict(review_form(rid),
                csrf_token=token(student, '/reviews/register?room_id='+rid)))
            self.assertEqual(result.status_code, 303); review_url = result.location
            self.assertEqual(owner.get(review_url+'/edit').status_code, 403)
            result = student.post(review_url+'/edit', data=dict(review_form(rid, title='수정한 후기'),
                csrf_token=token(student, review_url+'/edit')))
            self.assertEqual(result.status_code, 303)
            self.assertIn('수정한 후기', owner.get(review_url).text)
            result = owner.post('/handover/register', data=dict(handover_form(rid),
                csrf_token=token(owner, '/handover/register?room_id='+rid)))
            self.assertEqual(result.status_code, 303); handover_url = result.location
            result = student.post(handover_url+'/claim', data=dict(csrf_token=token(student, handover_url)))
            self.assertEqual(result.status_code, 303)
            hid = handover_url.rsplit('/', 1)[-1]
            self.assertEqual(db.store['handovers'][hid]['receiver_id'], 'student')
            self.assertEqual(db.store['handovers'][hid]['status'], 'reserved')
            # A new app instance still serves images from the same persistent folder.
            restarted = app_factory().test_client()
            csrf = token(restarted, '/login')
            self.assertEqual(restarted.post('/login', data=dict(id='student', pw='Acceptance123!', csrf_token=csrf)).status_code, 302)
            for prefix in ['/rooms/photos/', '/static/room_uploads/']:
                with restarted.get(prefix+filename) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data, (Path(folder)/filename).read_bytes())
            with tempfile.TemporaryDirectory() as backup_parent:
                manifest = create_backup(db, folder, Path(backup_parent)/'backup')
                self.assertTrue(manifest['complete'])
                self.assertIn(filename, manifest['photos'])

    def test_old_links_reach_current_teammate_screens(self):
        app = create_app()
        client = app.test_client()
        for old, target in [('/frontend/ieumbang/login.html', '/login'),
                            ('/frontend/ieumbang/signup.html', '/signup'),
                            ("/frontend/ieumbang-Mary%27sPart/ReviewList.html?room_id=test", '/reviews/?room_id=test')]:
            self.assertEqual(client.get(old).location, target)
        page = client.get('/login').text
        self.assertIn('/find-id', page)
        self.assertNotIn('original-backend-data', page)
