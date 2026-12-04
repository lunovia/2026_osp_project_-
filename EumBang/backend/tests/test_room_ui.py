"""Room UI integration against A's real login and a shared in-memory database."""
import io
import json
import re
import tempfile
import unittest

from PIL import Image

from app import create_app
from services.handover_service import HandoverService
from services.review_service import ReviewService
from services.room_service import RoomService, parse_room
from services.user_service import UserService
from tests.test_room_backend import FakeFirebase, room_form


class RoomUIIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = FakeFirebase()
        self.rooms = RoomService(self.db)
        self.users = UserService(self.db)
        self.app = create_app(lambda: self.rooms, lambda: self.users,
                              lambda: ReviewService(self.db), lambda: HandoverService(self.db))
        self.app.config.update(TESTING=True, SECRET_KEY='room-ui-test',
                               ROOM_UPLOAD_FOLDER=self.folder.name)
        self.client = self.app.test_client()
        self.users.create_user(dict(id='student', pw='password123', nickname='학생',
                                    email='student@ewha.ac.kr', purpose='both'))

    def token(self, response):
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()

    def login(self):
        response = self.client.get('/login')
        response = self.client.post('/login', data=dict(id='student', pw='password123',
                                                       csrf_token=self.token(response)))
        self.assertEqual(response.status_code, 302)

    def room(self, **changes):
        return self.rooms.insert_room(parse_room(room_form(**changes), 'student'), [])

    def test_login_returns_to_original_room_page(self):
        response = self.client.get('/rooms/register')
        self.assertIn('next=/rooms/register', response.location)
        page = self.client.get(response.location)
        response = self.client.post('/login', data=dict(id='student', pw='password123',
                                                       csrf_token=self.token(page), next='/rooms/register'))
        self.assertEqual(response.location, '/rooms/register')

    def test_upload_render_and_both_photo_urls(self):
        self.login()
        page = self.client.get('/rooms/register')
        image = io.BytesIO()
        Image.new('RGB', (10, 10), 'white').save(image, 'PNG')
        image.seek(0)
        response = self.client.post('/rooms/register', data=dict(room_form(),
            csrf_token=self.token(page), pictures=(image, 'sample.png')))
        self.assertEqual(response.status_code, 303)
        detail_url = response.location
        detail = self.client.get(detail_url)
        self.assertEqual(detail.status_code, 200)
        self.assertIn('<b>학생</b> 님', detail.text)   # 공통 메뉴 바(base.html)의 닉네임 표시
        self.assertIn('월세 50만 원', detail.text)
        photo = re.search(r'data-gallery-main src="([^"]+)"', detail.text).group(1)
        with self.client.get(photo) as response:
            self.assertEqual(response.status_code, 200)
        name = photo.rsplit('/', 1)[1]
        # Review/handover templates still use the original static URL.
        with self.client.get('/static/room_uploads/' + name) as response:
            self.assertEqual(response.status_code, 200)
        for path in ('/rooms/', detail_url):
            text = self.client.get(path).text
            # 디자인 원본의 가짜 로그인·메뉴 스크립트(frontend/ieumbang/auth.js, common.js)는 쓰지 않는다.
            # 공통 메뉴 바(base.html)의 /static/js/common.js 는 가짜 로그인이 빠진 Flask용이라 괜찮다.
            self.assertNotIn('auth.js', text)
            self.assertNotIn('ieumbang/common.js', text)
            self.assertIn('class="ieum-hd"', text)
        self.assertIn('/reviews/?room_id=', detail.text)
        self.assertIn('/handover/?room_id=', detail.text)

    def test_full_filtered_map_and_preserved_pagination(self):
        self.login()
        for i in range(6):
            self.room(monthly_rent=str(40 + i))
        response = self.client.get('/rooms?q=대현동&facility=세탁기&facility=냉장고&sort=rent_asc&page=2')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text.count('data-room-id='), 2)
        points = json.loads(re.search(r'id="room-map-data" type="application/json">(.*?)</script>', response.text).group(1))
        self.assertEqual(len(points), 6)
        self.assertIn('facility=%EC%84%B8%ED%83%81%EA%B8%B0', response.text)
        self.assertIn('facility=%EB%83%89%EC%9E%A5%EA%B3%A0', response.text)
        self.assertIn('sort=rent_asc', response.text)
        self.assertIn('aria-current="page"', response.text)

    def test_empty_missing_and_no_coordinates(self):
        self.login()
        self.assertIn('조건에 맞는 방이 없어요', self.client.get('/rooms/').text)
        room_id = self.room(latitude='', longitude='')
        response = self.client.get('/rooms/' + room_id)
        self.assertEqual(response.status_code, 200)
        self.assertIn('등록된 사진이 없어요', response.text)
        self.assertIn('type="application/json">[]</script>', response.text)
        self.assertEqual(self.client.get('/rooms/' + '0' * 32).status_code, 404)

    def test_invalid_form_keeps_fields_and_facilities(self):
        self.login()
        page = self.client.get('/rooms/register')
        response = self.client.post('/rooms/register', data=dict(room_form(monthly_rent='-1'),
                                                               csrf_token=self.token(page)))
        self.assertEqual(response.status_code, 400)
        self.assertIn('value="대현동"', response.text)
        self.assertIn('value="세탁기" checked', response.text)
        self.assertIn('사진은 다시 선택', response.text)

    def test_design_assets_and_external_folder_isolation(self):
        for path in ('ieumbang/common.css', 'files/style.css'):
            with self.client.get('/rooms/design-assets/' + path) as response:
                self.assertEqual(response.status_code, 200)
        for path in ('../backend/app.py', 'ieumbang/auth.js', '../backend/database.py'):
            self.assertEqual(self.client.get('/rooms/design-assets/' + path).status_code, 404)
        self.login()
        self.assertEqual(self.client.get('/rooms/photos/missing.png').status_code, 404)
        self.assertEqual(self.client.get('/static/room_uploads/../app.py').status_code, 404)

    def test_map_payload_escapes_user_content_and_uses_own_room(self):
        self.login()
        first = self.room(title='</script><script>alert(1)</script>')
        self.room(title='다른 방')
        response = self.client.get('/rooms/' + first)
        self.assertNotIn('<script>alert(1)</script>', response.text)
        points = json.loads(re.search(r'id="room-map-data" type="application/json">(.*?)</script>', response.text).group(1))
        self.assertEqual([point['room_id'] for point in points], [first])
        self.app.config['KAKAO_MAP_JS_KEY'] = 'public-test-key'
        self.assertIn('data-key="public-test-key"', self.client.get('/rooms/').text)

    def test_oversized_request_is_not_reported_as_database_failure(self):
        self.login()
        page = self.client.get('/rooms/register')
        self.app.config['MAX_CONTENT_LENGTH'] = 100
        response = self.client.post('/rooms/register', data=dict(room_form(),
                                                               csrf_token=self.token(page)))
        self.assertEqual(response.status_code, 413)
        self.assertIn('업로드 용량 제한', response.text)


if __name__ == '__main__':
    unittest.main()
