"""실제 Firebase 없이 A 담당자의 물려주기 로직을 검증한다."""
import io
import re
import tempfile
import json
import unittest

from services.handover_service import HandoverService, parse_handover
from services.room_service import RoomService, ValidationError, parse_room
from tests.test_room_backend import FakeFirebase, room_form


def handover_form(rid, **changes):
    return {'room_id': rid, 'item': '1인용 책상', 'condition': 'good', 'price': '0',
            'available_until': '2026-12-20', 'description': '서랍 레일까지 멀쩡해요.'} | changes


class PyrebaseLikeFirebase(FakeFirebase):
    """실제 pyrebase처럼 child()가 자기 경로를 늘려 self를 돌려주고, set/get 후 경로를 비운다."""
    def __init__(self, store=None):
        super().__init__(store, ())

    def child(self, key):
        self.path = (*self.path, key)
        return self

    def set(self, data):
        try:
            super().set(data)
        finally:
            self.path = ()

    def get(self):
        try:
            return super().get()
        finally:
            self.path = ()


class EtagFirebase(PyrebaseLikeFirebase):
    """pyrebase의 get_etag / conditional_set 흉내. 저장할 때 ETag가 다르면 {'ETag','value'}를 돌려준다.
    before_save에 함수를 넣으면 'ETag를 받은 뒤 ~ 저장하기 전' 사이에 실행한다. (동시에 누르는 상황)"""
    before_save = None

    def _current(self):
        node = self.store
        for key in self.path:
            node = node.get(key) if isinstance(node, dict) else None
        return node

    def get_etag(self):
        try:   # Pyrebase4 최신 버전처럼 {'ETag', 'value'}를 돌려준다.
            return {'ETag': str(hash(json.dumps(self._current(), sort_keys=True))), 'value': self._current()}
        finally:
            self.path = ()

    def conditional_set(self, data, etag):
        path = self.path
        if self.before_save:
            hook, self.before_save = self.before_save, None
            self.path = ()
            hook()
            self.path = path
        current_etag = str(hash(json.dumps(self._current(), sort_keys=True)))
        if current_etag != etag:
            self.path = ()
            return {'ETag': current_etag, 'value': None}
        self.set(data)
        return data


class HandoverServiceTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        self.room_id = RoomService(self.db).insert_room(parse_room(room_form(), 'owner_a'), ['a.png'])
        self.service = HandoverService(self.db)

    def test_two_students_claim_at_the_same_time(self):
        db = EtagFirebase()
        room_id = RoomService(db).insert_room(parse_room(room_form(), 'owner_a'), [])
        service = HandoverService(db)
        hid = service.insert_handover(parse_handover(handover_form(room_id), 'owner_a'), [])
        # 학생 A가 ETag를 받은 직후, 학생 B의 신청이 먼저 저장되는 상황
        db.before_save = lambda: HandoverService(db).claim(hid, 'student_b')
        with self.assertRaises(ValidationError) as ctx:
            service.claim(hid, 'student_a')
        self.assertIn('먼저 예약', str(ctx.exception))
        saved = db.store['handovers'][hid]
        self.assertEqual((saved['status'], saved['receiver_id']), ('reserved', 'student_b'))  # B의 예약이 지켜짐
        self.assertEqual(set(db.store), {'rooms', 'handovers'})

    def test_claim_with_etag_when_nobody_else(self):
        db = EtagFirebase()
        room_id = RoomService(db).insert_room(parse_room(room_form(), 'owner_a'), [])
        service = HandoverService(db)
        hid = service.insert_handover(parse_handover(handover_form(room_id), 'owner_a'), [])
        self.assertEqual(service.claim(hid, 'student_a')['receiver_id'], 'student_a')

    def add(self, **changes):
        return self.service.insert_handover(parse_handover(handover_form(self.room_id, **changes), 'owner_a'), [])

    def test_parse_and_save_available(self):
        saved = self.service.get_handover(self.add())
        self.assertEqual(saved['status'], 'available')
        self.assertEqual(saved['status_label'], '나눔 중')
        self.assertEqual(saved['price'], 0)
        self.assertEqual(saved['receiver_id'], '')
        self.assertEqual(saved['images'], [])

    def test_invalid_input(self):
        bad = [dict(room_id='x/y'), dict(item=''), dict(condition='broken'), dict(price='-1'),
               dict(price='abc'), dict(available_until='12월 20일')]
        for change in bad:
            with self.assertRaises(ValidationError, msg=change):
                parse_handover(handover_form(self.room_id, **change), 'owner_a')
        self.assertEqual(parse_handover(handover_form(self.room_id, price=''), 'owner_a')['price'], 0)

    def test_claim_changes_status_and_receiver(self):
        handover_id = self.add()
        claimed = self.service.claim(handover_id, 'student_b')
        self.assertEqual(claimed['status'], 'reserved')
        self.assertEqual(claimed['receiver_id'], 'student_b')
        with self.assertRaisesRegex(ValidationError, '이미'):
            self.service.claim(handover_id, 'student_c')
        with self.assertRaises(LookupError):
            self.service.claim('0' * 32, 'student_b')

    def test_claim_with_pyrebase_like_db(self):
        # 실제 Firebase 라이브러리와 같은 방식에서도 물건 기록 안에만 저장되는지 확인한다.
        db = PyrebaseLikeFirebase()
        room_id = RoomService(db).insert_room(parse_room(room_form(), 'owner_a'), ['a.png'])
        service = HandoverService(db)
        handover_id = service.insert_handover(parse_handover(handover_form(room_id), 'owner_a'), [])
        service.claim(handover_id, 'student_b')
        self.assertEqual(sorted(db.store), ['handovers', 'rooms'])  # 맨 바깥에 잘못 저장된 값 없음
        saved = db.store['handovers'][handover_id]
        self.assertEqual((saved['status'], saved['receiver_id']), ('reserved', 'student_b'))
        self.assertNotIn('status_label', saved)
        self.assertEqual(service.list_handovers(status='reserved')[0]['handover_id'], handover_id)

    def test_owner_cannot_claim(self):
        with self.assertRaisesRegex(ValidationError, '내가 등록한'):
            self.service.claim(self.add(), 'owner_a')

    def test_list_filters(self):
        first = self.add(item='책상')
        self.add(item='냄비')
        self.service.claim(first, 'student_b')
        self.assertEqual([h['item'] for h in self.service.list_handovers(status='available')], ['냄비'])
        self.assertEqual(len(self.service.list_handovers(room_id=self.room_id)), 2)
        self.assertEqual(self.service.list_handovers(room_id='0' * 32), [])


try:
    from app import create_app
except ImportError:  # Flask/Pillow 미설치 환경
    create_app = None


@unittest.skipIf(create_app is None, 'Flask/Pillow not installed')
class HandoverRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        self.room_id = RoomService(self.db).insert_room(parse_room(room_form(), 'owner_a'), ['a.png'])
        app = create_app(service_factory=lambda: RoomService(self.db),
                         handover_service_factory=lambda: HandoverService(self.db))
        app.config.update(TESTING=True, ROOM_UPLOAD_FOLDER=tempfile.mkdtemp())
        self.client = app.test_client()

    def login(self, user_id):
        with self.client.session_transaction() as session:
            session['id'] = user_id

    def token(self, path):
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()

    @staticmethod
    def png():
        from PIL import Image
        data = io.BytesIO()
        Image.new('RGB', (8, 8), 'white').save(data, 'PNG')
        data.seek(0)
        return data, 'desk.png'

    def register(self):
        token = self.token('/handover/register?room_id=' + self.room_id)
        response = self.client.post('/handover/register', data=dict(
            handover_form(self.room_id), csrf_token=token, pictures=[self.png()]),
            content_type='multipart/form-data')
        self.assertEqual(response.status_code, 303)
        return response.location.rsplit('/', 1)[-1]

    def test_login_required(self):
        self.assertIn('/login', self.client.get('/handover/').location)

    def test_full_flow_register_and_claim(self):
        self.login('owner_a')
        self.assertIn('/handover/register?room_id=', self.client.get(f'/rooms/{self.room_id}').data.decode())
        handover_id = self.register()
        self.assertEqual(len(self.db.store['handovers'][handover_id]['images']), 1)
        owner_view = self.client.get(f'/handover/{handover_id}').data.decode()
        self.assertIn('내가 등록한 물건', owner_view)
        self.assertNotIn('받을게요</button>', owner_view)

        self.login('student_b')
        self.assertNotIn('/handover/register?room_id=', self.client.get(f'/rooms/{self.room_id}').data.decode())
        token = self.token(f'/handover/{handover_id}')
        response = self.client.post(f'/handover/{handover_id}/claim', data={'csrf_token': token})
        self.assertEqual(response.status_code, 303)
        saved = self.db.store['handovers'][handover_id]
        self.assertEqual((saved['status'], saved['receiver_id']), ('reserved', 'student_b'))
        self.assertIn('내가 받기로 한 물건', self.client.get(response.location).data.decode())

        self.login('student_c')
        again = self.client.post(f'/handover/{handover_id}/claim', data={'csrf_token': token})
        self.assertEqual(again.status_code, 400)
        self.assertIn('이미 다른 학생이 예약한 물건이에요', again.data.decode())
        self.assertIn('이미 예약된 물건이에요', again.data.decode())       # 받을게요 버튼 대신
        self.assertEqual(self.db.store['handovers'][handover_id]['receiver_id'], 'student_b')

    def test_only_own_room_and_csrf(self):
        self.login('student_b')
        self.assertIn('내가 내놓은 방이 있어야', self.client.get('/handover/register').data.decode())
        response = self.client.post('/handover/register', data=dict(handover_form(self.room_id), csrf_token='bad'))
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('handovers', self.db.store)

    def test_list_json_and_missing(self):
        self.login('owner_a')
        self.register()
        data = self.client.get('/handover/?status=available&format=json').json
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['handovers'][0]['room_title'], '채광 좋은 방')
        self.assertEqual(self.client.get('/handover/?status=weird').status_code, 400)
        self.assertEqual(self.client.get('/handover/' + '0' * 32).status_code, 404)


if __name__ == '__main__':
    unittest.main()
