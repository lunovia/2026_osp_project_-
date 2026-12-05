import re
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch

from app import create_app
from backup import snapshot
from services.inquiry_service import InquiryService, InquiryConflict, QUESTIONS, TIME_SLOTS, seoul_today
from services.room_service import RoomService, parse_room
from services.user_service import UserService
from tests.original_helpers import frontend_data
from tests.test_room_backend import FakeFirebase, room_form
from tests.test_handover_backend import PyrebaseLikeFirebase


class InquiryRouteTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        self.db = FakeFirebase(); self.rooms = RoomService(self.db); self.users = UserService(self.db)
        self.app = create_app(lambda: self.rooms, lambda: self.users)
        self.app.config.update(TESTING=True, SECRET_KEY='inquiry-test', ROOM_UPLOAD_FOLDER=self.folder.name)
        self.clients = {}
        for uid in ('owner', 'student', 'outsider'):
            self.users.create_user(dict(id=uid, pw='Password123!', nickname=uid, email=uid+'@ewha.ac.kr', purpose='both'))
            client = self.app.test_client(); self.clients[uid] = client
            token = re.search(rb'name="csrf_token" value="([^"]+)"', client.get('/login').data)[1].decode()
            self.assertEqual(client.post('/login', data=dict(id=uid, pw='Password123!', csrf_token=token)).status_code, 302)
        self.room_id = self.rooms.insert_room(parse_room(room_form(), 'owner'), [])

    def inbox(self, uid):
        return self.clients[uid].get('/inquiries/?format=json').json

    def form(self, uid='student', **changes):
        data = frontend_data(self.clients[uid].get('/inquiries/new?room_id='+self.room_id))
        return dict(room_id=self.room_id, type='ask', questions=[QUESTIONS[0]], msg='안녕하세요',
                    csrf_token=data['csrf_token'], request_id=data['request_id']) | changes

    def send(self, **changes):
        response = self.clients['student'].post('/inquiries/', data=self.form(**changes))
        self.assertEqual(response.status_code, 201, response.text)
        return response.json['inquiry_id']

    def reply(self, uid, identifier, message):
        return self.clients[uid].post('/inquiries/'+identifier+'/reply', data=dict(
            reply=message, csrf_token=self.inbox(uid)['csrf_token']))

    def test_question_two_sessions_owner_reply_and_restart(self):
        identifier = self.send()
        self.assertEqual(self.inbox('student')['inquiries'][0]['inquiry_id'], identifier)
        self.assertEqual(self.inbox('owner')['inquiries'][0]['sender_id'], 'student')
        self.assertEqual(self.inbox('outsider')['inquiries'], [])
        self.assertEqual(self.reply('owner', identifier, '네, 오후에 햇빛이 잘 들어요.').status_code, 200)
        record = self.inbox('student')['inquiries'][0]
        self.assertEqual((record['reply'], record['status']), ('네, 오후에 햇빛이 잘 들어요.', 'replied'))
        # A new Flask app uses the same persisted DB, not the browser's localStorage.
        restarted = create_app(lambda: self.rooms, lambda: self.users)
        restarted.config.update(TESTING=True, SECRET_KEY='inquiry-test')
        client = restarted.test_client()
        with client.session_transaction() as session: session['id'] = 'student'
        response = client.get('/inquiries/'+identifier)
        self.assertEqual(response.json['inquiry']['reply'], record['reply'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertIn(identifier, snapshot(self.db)['inquiries'])

    def test_visit_request_is_pending_not_an_automatic_booking(self):
        date = (seoul_today()+timedelta(days=2)).isoformat()
        identifier = self.send(type='visit', date=date, time=TIME_SLOTS[1])
        record = self.db.store['inquiries'][identifier]
        self.assertEqual((record['date'], record['time'], record['status']), (date, TIME_SLOTS[1], 'pending'))
        self.assertEqual(record['questions'], [])
        self.assertNotIn('handovers', self.db.store)
        self.assertEqual(self.reply('owner', identifier, '그날 오후 2시 괜찮아요.').status_code, 200)
        self.assertEqual(self.inbox('student')['inquiries'][0]['status'], 'replied')

    def test_private_records_and_owner_only_reply(self):
        identifier = self.send()
        self.assertEqual(self.clients['outsider'].get('/inquiries/'+identifier).status_code, 404)
        self.assertEqual(self.reply('outsider', identifier, 'spoof').status_code, 404)
        self.assertEqual(self.reply('student', identifier, 'spoof').status_code, 403)
        self.assertEqual(self.db.store['inquiries'][identifier]['reply'], '')

    def test_session_and_room_determine_sender_owner_and_title(self):
        identifier = self.send(sender_id='outsider', owner_id='student', room_title='spoof')
        record = self.db.store['inquiries'][identifier]
        self.assertEqual((record['sender_id'], record['owner_id']), ('student', 'owner'))
        self.assertEqual(record['room_title'], self.rooms.get_room(self.room_id)['title'])

    def test_retries_do_not_duplicate_or_overwrite_a_message_or_reply(self):
        data = self.form(); client = self.clients['student']
        first = client.post('/inquiries/', data=data); again = client.post('/inquiries/', data=data)
        self.assertEqual(first.json['inquiry_id'], again.json['inquiry_id'])
        self.assertEqual(len(self.db.store['inquiries']), 1)
        self.assertEqual(client.post('/inquiries/', data=data | dict(msg='changed')).status_code, 409)
        identifier = first.json['inquiry_id']
        self.assertEqual(self.reply('owner', identifier, '원래 답변').status_code, 200)
        self.assertEqual(self.reply('owner', identifier, '원래 답변').status_code, 200)
        self.assertEqual(self.reply('owner', identifier, 'changed').status_code, 409)
        self.assertEqual(self.db.store['inquiries'][identifier]['reply'], '원래 답변')

    def test_login_csrf_own_room_and_missing_room(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get('/inquiries/').status_code, 302)
        self.assertEqual(anonymous.get('/inquiries/?format=json').status_code, 401)
        self.assertEqual(anonymous.post('/inquiries/', data={}).status_code, 401)
        student = self.clients['student']; owner = self.clients['owner']
        self.assertEqual(student.post('/inquiries/', data=self.form(csrf_token='wrong')).status_code, 400)
        self.assertEqual(owner.get('/inquiries/new?room_id='+self.room_id).status_code, 403)
        owner_csrf = self.inbox('owner')['csrf_token']
        self.assertEqual(owner.post('/inquiries/', data=self.form(csrf_token=owner_csrf)).status_code, 403)
        self.assertEqual(student.post('/inquiries/', data=self.form(room_id='0'*32)).status_code, 404)
        self.assertEqual(student.get('/inquiries/new?room_id=missing').status_code, 404)
        self.assertNotIn('inquiries', self.db.store)

    def test_server_validation_rejects_invalid_questions_dates_times_and_lengths(self):
        cases = [dict(type='other'), dict(questions=[]), dict(questions=['injected']), dict(msg='x'*201),
                 dict(request_id='../bad'), dict(type='visit', date='2026-99-99', time=TIME_SLOTS[0]),
                 dict(type='visit', date=seoul_today().isoformat(), time=TIME_SLOTS[0]),
                 dict(type='visit', date=(seoul_today()+timedelta(days=366)).isoformat(), time=TIME_SLOTS[0]),
                 dict(type='visit', date=(seoul_today()+timedelta(days=1)).isoformat(), time='midnight')]
        for changes in cases:
            with self.subTest(changes=changes):
                self.assertEqual(self.clients['student'].post('/inquiries/', data=self.form(**changes)).status_code, 400)
        self.assertNotIn('inquiries', self.db.store)
        identifier = self.send()
        for value in ['', 'x'*1001]: self.assertEqual(self.reply('owner', identifier, value).status_code, 400)

    def test_source_links_real_data_xss_and_menu(self):
        client = self.clients['student']
        response = client.get('/frontend/files/inquiry.html?id='+self.room_id+'&mode=visit', follow_redirects=True)
        data = frontend_data(response)
        self.assertEqual(data['room']['room_id'], self.room_id)
        self.assertEqual(data['time_slots'], list(TIME_SLOTS))
        self.assertIn('/inquiries/', response.text)
        identifier = self.send(msg='</script><script>alert(1)</script>')
        page = client.get('/frontend/files/inbox.html', follow_redirects=True)
        self.assertNotIn('<script>alert(1)</script>', page.text)
        self.assertNotIn('ieumbang_inquiries', page.text)
        self.assertEqual(frontend_data(page)['inquiries'][0]['inquiry_id'], identifier)
        self.assertEqual(client.get('/frontend/files/inbox.html?tab=recv').location, '/inquiries/?tab=recv')

    def test_db_failure_returns_service_error_without_fake_success(self):
        form = self.form()
        with patch.object(InquiryService, 'create', side_effect=OSError('offline')):
            self.assertEqual(self.clients['student'].post('/inquiries/', data=form).status_code, 503)
        with patch.object(InquiryService, 'list_for_user', side_effect=OSError('offline')):
            self.assertEqual(self.clients['student'].get('/inquiries/?format=json').status_code, 503)
        self.assertNotIn('inquiries', self.db.store)


class InquiryStorageTests(unittest.TestCase):
    def test_firebase_omitted_empty_visit_questions_do_not_break_idempotency(self):
        db = FakeFirebase(); service = InquiryService(db)
        data = dict(sender_id='student', owner_id='owner', room_id='a'*32, room_title='방',
                    type='visit', questions=[], date='2026-12-10', time=TIME_SLOTS[0], msg='')
        identifier = service.create(data, 'b'*32)
        del db.store['inquiries'][identifier]['questions']
        self.assertEqual(service.create(data, 'b'*32), identifier)
        self.assertEqual(service.list_for_user('owner')[0]['questions'], [])

    def test_pyrebase_mutable_paths_never_write_to_database_root(self):
        db = PyrebaseLikeFirebase(); service = InquiryService(db)
        data = dict(sender_id='student', owner_id='owner', room_id='a'*32, room_title='방',
                    type='ask', questions=[QUESTIONS[0]], date='', time='', msg='hello')
        identifier = service.create(data, 'b'*32)
        service.reply(identifier, 'owner', '답변')
        self.assertEqual(set(db.store), {'inquiries'})
        self.assertEqual(service.list_for_user('student')[0]['reply'], '답변')

    def test_conditional_reply_conflict_keeps_first_reply(self):
        class RacingFirebase(FakeFirebase):
            def child(self, key): return RacingFirebase(self.store, (*self.path, key))
            def get_etag(self): return {'ETag': 'old', 'value': self.get().val()}
            def conditional_set(self, value, etag):
                winner = dict(self.get().val(), reply='먼저 보낸 답변', status='replied')
                self.set(winner)
                return {'ETag': 'new', 'value': winner}
        db = RacingFirebase({'inquiries': {'a'*32: dict(owner_id='owner', sender_id='student', reply='')}})
        with self.assertRaises(InquiryConflict): InquiryService(db).reply('a'*32, 'owner', '늦은 답변')
        self.assertEqual(db.store['inquiries']['a'*32]['reply'], '먼저 보낸 답변')
