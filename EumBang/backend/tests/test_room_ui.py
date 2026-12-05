"""Real source HTML/styles plus server authentication, uploads and related data."""
import io
import re
import tempfile
import unittest
from html.parser import HTMLParser

from PIL import Image
from app import create_app
from routes.original_frontend import FRONTEND, PAGES
from services.handover_service import HandoverService
from services.review_service import ReviewService
from services.room_service import RoomService, ValidationError, parse_room
from services.user_service import UserService
from services.email_verification import EmailVerificationService
from tests.original_helpers import frontend_data
from tests.test_room_backend import FakeFirebase, room_form


class Structure(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.tags = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in ('script', 'base') or (tag == 'input' and values.get('name') == 'csrf_token'):
            return
        if tag == 'link' and values.get('href') in ('/static/css/room-dashboard.css', '/static/css/room-insights.css'):
            return  # Scoped styles for the new visit controls, not replacement source markup.
        self.tags.append((tag, attrs))

    handle_startendtag = handle_starttag


class RoomUIIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = FakeFirebase()
        self.rooms, self.users = RoomService(self.db), UserService(self.db)
        self.sent = []
        self.clock = [1000.0]
        self.verifier = EmailVerificationService(self.db, now=lambda: self.clock[0])
        def sender(email, code):
            self.sent.append((email, code))
            return True
        self.app = create_app(lambda: self.rooms, lambda: self.users,
                              lambda: ReviewService(self.db), lambda: HandoverService(self.db),
                              lambda: self.verifier, sender)
        self.app.config.update(TESTING=True, SECRET_KEY='source-ui-test',
                               ROOM_UPLOAD_FOLDER=self.folder.name)
        self.client = self.app.test_client()
        self.users.create_user(dict(id='student', pw='password123', nickname='학생',
                                    email='student@ewha.ac.kr', purpose='both'))

    def token(self, response):
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    def login(self):
        page = self.client.get('/login')
        result = self.client.post('/frontend-api/auth/login', data=dict(id='student',
            pw='password123', csrf_token=self.token(page)))
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json['ok'])
        return result.json['csrf_token']

    def room(self, owner='student', **changes):
        return self.rooms.insert_room(parse_room(room_form(**changes), owner), [])

    def png(self):
        data = io.BytesIO()
        Image.new('RGB', (10, 10), 'white').save(data, 'PNG')
        data.seek(0)
        return data, 'sample.png'

    def test_login_returns_to_requested_source_page(self):
        response = self.client.get('/rooms/register')
        self.assertIn('/login?next=', response.location)
        page = self.client.get(response.location)
        result = self.client.post('/login', data=dict(id='student', pw='password123',
            csrf_token=self.token(page), next='/rooms/register'))
        self.assertEqual(result.location, '/rooms/register')
        self.assertEqual(frontend_data(self.client.get(result.location))['page'], 'post')

    def test_all_source_page_structures_are_identical(self):
        self.login()
        room = self.room()
        review = ReviewService(self.db).insert_review(dict(room_id=room, reviewer_id='other',
            title='실제 후기', pros='좋아요', cons='', rating=4, ratings={}, period='6m_1y'), [])
        for path, key in [('/rooms/home','home'), ('/rooms/','map'),
                          ('/rooms/register','post'), ('/rooms/'+room,'detail'),
                          ('/rooms/drafts','drafts'),
                          ('/frontend/files/inquiry.html?id='+self.room(owner='other'),'inquiry'),
                          ('/frontend/files/inbox.html','inbox')]:
            with self.subTest(page=key):
                page = self.client.get(path, follow_redirects=True)
                self.assertEqual(page.status_code, 200)
                expected=(FRONTEND/PAGES[key]).read_text().replace('<div id="ieum-header"></div>', '').replace('../ieumbang/common.css', '/static/css/common.css').replace('href="common.css"', 'href="/static/css/common.css"')
                if key == 'inbox': expected=expected.replace('class="ieum-page"', 'class="ieum-scroll"')
                self.assertEqual(Structure(re.sub(r'<div class="ieum-hd-wrap">.*?</header>\s*</div>', '', page.text, flags=re.S)).tags, Structure(expected).tags)
                self.assertLess(page.text.index('class="ieum-hd"'), page.text.index('/static/js/common.js'))
                self.assertIn('data-k="share"', page.text)
                self.assertNotIn('room-bindings.css', page.text)
                self.assertNotIn('/static/rooms.css', page.text)
                self.assertNotIn('room-shell', page.text)

    def test_source_css_and_common_js_are_byte_identical(self):
        for source in list(FRONTEND.rglob('*.css')) + [FRONTEND/'ieumbang/common.js']:
            with self.subTest(asset=source.name):
                relative = source.relative_to(FRONTEND).as_posix()
                with self.client.get('/frontend/'+relative) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data, source.read_bytes())

    def test_upload_original_page_and_both_photo_urls(self):
        self.login()
        page = self.client.get('/rooms/register')
        result = self.client.post('/rooms/register?format=json', data=dict(room_form(
            residence_period='1년 6개월', recommendations=['학교 통학'], owner_light='4.8', owner_overall_rating='4'),
            csrf_token=self.token(page), pictures=self.png()))
        self.assertEqual(result.status_code, 201)
        room_id = result.json['room_id']
        record = self.rooms.get_room(room_id)
        self.assertEqual(record['owner_id'], 'student')
        self.assertEqual(record['owner_ratings']['light'], 4.8)
        self.assertEqual(record['owner_overall_rating'], 4)
        self.assertEqual(record['residence_period'], '1년 6개월')
        self.assertEqual(record['recommendations'], ['학교 통학'])
        data = frontend_data(self.client.get('/frontend/files/detail.html?id='+room_id))
        self.assertEqual(data['room']['room_id'], room_id)
        self.assertEqual(data['room']['images'], record['images'])
        for prefix in ('/rooms/photos/', '/static/room_uploads/'):
            with self.client.get(prefix+record['images'][0]) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, 'image/png')

    def test_filtered_api_preserves_all_map_points_and_pagination(self):
        self.login()
        for i in range(6):
            self.room(monthly_rent=str(40+i))
        result = self.client.get('/rooms?q=대현동&facility=세탁기&facility=냉장고&sort=rent_asc&page=2&format=json').json
        self.assertEqual(result['total'], 6)
        self.assertEqual(len(result['rooms']), 2)
        self.assertEqual(len(result['map_points']), 6)
        # The source's scroll list receives every room, not a fake total or just one page.
        data = frontend_data(self.client.get('/rooms/'))
        self.assertEqual(len(data['rooms']), 6)

    def test_empty_missing_and_optional_coordinates(self):
        self.login()
        self.assertEqual(frontend_data(self.client.get('/rooms/'))['rooms'], [])
        room_id = self.room(latitude='', longitude='')
        data = frontend_data(self.client.get('/rooms/'+room_id))
        self.assertEqual(data['room']['images'], [])
        self.assertIsNone(data['room']['latitude'])
        self.assertEqual(self.client.get('/rooms/'+'0'*32).status_code, 404)

    def test_json_validation_does_not_create_records(self):
        self.login()
        page = self.client.get('/rooms/register')
        result = self.client.post('/rooms/register?format=json', data=dict(
            room_form(monthly_rent='-1'), csrf_token=self.token(page), pictures=self.png()))
        self.assertEqual(result.status_code, 400)
        self.assertIn('월세', result.json['error'])
        self.assertNotIn('rooms', self.db.store)

    def test_asset_path_isolation(self):
        for path in ('/frontend/../backend/database.py', '/frontend/../authentication/firebase_auth.json',
                     '/rooms/design-assets/ieumbang/auth.js'):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.login()
        self.assertEqual(self.client.get('/rooms/photos/missing.png').status_code, 404)

    def test_bootstrap_escapes_user_content(self):
        self.login()
        room_id = self.room(title='</script><script>alert(1)</script>')
        page = self.client.get('/rooms/'+room_id)
        self.assertNotIn('<script>alert(1)</script>', page.text)
        self.assertEqual(frontend_data(page)['room']['title'], '</script><script>alert(1)</script>')
        self.app.config['KAKAO_MAP_JS_KEY'] = 'public-test-key'
        self.assertEqual(frontend_data(self.client.get('/rooms/'))['kakao_key'], 'public-test-key')
        with self.client.get('/frontend/ieumbang/kakao-config.js') as config:
            self.assertIn('public-test-key', config.text)

    def test_oversized_request_returns_413(self):
        self.login()
        page = self.client.get('/rooms/register')
        self.app.config['MAX_CONTENT_LENGTH'] = 100
        result = self.client.post('/rooms/register?format=json',
            data=dict(room_form(), csrf_token=self.token(page)))
        self.assertEqual(result.status_code, 413)

    def test_drafts_are_per_account_and_require_login(self):
        self.assertEqual(self.client.get('/rooms/drafts').status_code, 302)
        self.login()
        page = self.client.get('/rooms/drafts')
        self.assertIn('eumbang_room_drafts:student', page.text)
        self.assertNotIn("K='ieumbang_drafts'", page.text)

    def test_owner_rating_validation(self):
        for changes in [dict(owner_light='nan'),dict(owner_water='5.1'),
                        dict(owner_safety='-1'),dict(owner_overall_rating='nan'),dict(recommendations=['invalid'])]:
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                parse_room(room_form(**changes), 'student')

    def test_related_records_and_handover_filter(self):
        self.login()
        first,second = self.room(),self.room()
        service = HandoverService(self.db)
        data = dict(owner_id='student',item='책상',description='',condition='good',price=0,available_until='')
        handover_id = service.insert_handover(dict(data,room_id=first),[])
        reserved = service.insert_handover(dict(data,room_id=second),[])
        service.claim(reserved,'other')
        result = self.client.get('/rooms/?with_handover=1&format=json').json
        self.assertEqual([r['room_id'] for r in result['rooms']],[first])
        page = frontend_data(self.client.get('/rooms/'+first))
        self.assertEqual(page['handovers'][0]['handover_id'],handover_id)
        self.assertEqual(page['handover_register_url'],'/handover/register?room_id='+first)

    def test_map_area_search_before_pagination(self):
        self.login()
        for _ in range(6):
            self.room(latitude='37.55',longitude='126.94')
        self.room(latitude='37.8',longitude='127.2')
        self.room(latitude='',longitude='')
        result = self.client.get('/rooms/?south=37.5&north=37.6&west=126.9&east=127&page=2&format=json').json
        self.assertEqual((result['total'],len(result['rooms']),len(result['map_points'])),(6,2,6))
        self.assertEqual(self.client.get('/rooms/?south=nan&format=json').status_code,400)

    def test_auth_api_csrf_failed_login_and_logout(self):
        page = self.client.get('/login')
        self.assertEqual(self.client.post('/frontend-api/auth/login',
            data=dict(id='student',pw='password123',csrf_token='bad')).status_code,400)
        failed = self.client.post('/frontend-api/auth/login',
            data=dict(id='student',pw='wrongpass',csrf_token=self.token(page)))
        self.assertEqual(failed.status_code,401)
        token = self.login()
        self.assertEqual(self.client.post('/frontend-api/auth/logout',data=dict(csrf_token=token)).status_code,200)
        self.assertEqual(self.client.get('/frontend/files/index.html').status_code,302)

    def test_old_domain_only_email_alias_is_unavailable(self):
        page = self.client.get('/signup')
        token = self.token(page)
        result = self.client.post('/frontend-api/auth/email',data=dict(email='new@ewha.ac.kr',csrf_token=token))
        self.assertEqual(result.status_code,404)
        self.assertNotIn('new',self.db.store['users'])

    def test_original_signup_uses_same_validation_hash_and_session(self):
        token = self.token(self.client.get('/signup'))
        self.assertEqual(self.client.post('/signup/send-code',data=dict(email='another@ewha.ac.kr',csrf_token=token)).status_code,200)
        self.assertEqual(self.client.post('/signup/verify-code',data=dict(email='another@ewha.ac.kr',code=self.sent[-1][1],csrf_token=token)).status_code,200)
        result = self.client.post('/frontend-api/auth/signup',data=dict(id='another',nickname='새학생',
            email='another@ewha.ac.kr',pw='password123',pw_confirm='password123',purpose='both',phone='010-1234-5678',agree='on',csrf_token=token))
        self.assertEqual(result.status_code,201)
        self.assertNotIn('pw',self.db.store['users']['another'])
        self.assertNotEqual(self.db.store['users']['another']['pw_hash'],'password123')
        self.assertEqual(self.db.store['users']['another']['phone'],'01012345678')
        with self.client.session_transaction() as session:
            self.assertEqual(session['id'],'another')
            self.assertNotIn('verified_email',session)

    def test_every_signup_url_rejects_skipped_email_verification(self):
        token = self.token(self.client.get('/signup'))
        form = dict(id='another',nickname='새학생',email='another@ewha.ac.kr',pw='password123',
                    pw_confirm='password123',purpose='both',agree='on',csrf_token=token)
        for path in ('/frontend-api/auth/signup','/signup?format=json','/signup'):
            with self.subTest(path=path):
                result = self.client.post(path,data=form)
                self.assertEqual(result.status_code,400)
                self.assertNotIn('another',self.db.store['users'])
                if result.is_json:
                    self.assertIn('인증',result.json['error'])

    def test_source_signup_requires_same_email_and_consent(self):
        token = self.token(self.client.get('/signup'))
        self.client.post('/signup/send-code',data=dict(email='another@ewha.ac.kr',csrf_token=token))
        self.client.post('/signup/verify-code',data=dict(email='another@ewha.ac.kr',code=self.sent[-1][1],csrf_token=token))
        form = dict(id='another',nickname='새학생',email='wrong@ewha.ac.kr',pw='password123',
                    pw_confirm='password123',purpose='both',agree='on',csrf_token=token)
        result = self.client.post('/frontend-api/auth/signup',data=form)
        self.assertEqual(result.status_code,400)
        self.assertEqual(result.json['field'],'email')
        form.update(email='another@ewha.ac.kr',agree='')
        result = self.client.post('/frontend-api/auth/signup',data=form)
        self.assertEqual(result.status_code,400)
        self.assertEqual(result.json['field'],'agree')
        self.assertNotIn('another',self.db.store['users'])

    def test_expired_code_cannot_unlock_source_signup(self):
        token = self.token(self.client.get('/signup'))
        self.client.post('/signup/send-code',data=dict(email='another@ewha.ac.kr',csrf_token=token))
        self.clock[0] += 181
        result = self.client.post('/signup/verify-code',data=dict(email='another@ewha.ac.kr',code=self.sent[-1][1],csrf_token=token))
        self.assertEqual(result.status_code,400)
        self.assertEqual(result.json['kind'],'expired')
        result = self.client.post('/frontend-api/auth/signup',data=dict(id='another',nickname='새학생',
            email='another@ewha.ac.kr',pw='password123',pw_confirm='password123',purpose='both',agree='on',csrf_token=token))
        self.assertEqual(result.status_code,400)
        self.assertNotIn('another',self.db.store['users'])

    def test_original_review_form_json_upload(self):
        self.login()
        room_id = self.room(owner='other')
        page = self.client.get('/reviews/register?room_id='+room_id)
        self.assertIn('value="'+room_id+'"', page.text)
        result = self.client.post('/reviews/register?format=json',data=dict(
            room_id=room_id,title='실제 후기',pros='좋아요',cons='',period='6m_1y',rating='4',
            light='5',noise='3',safety='4',accuracy='4',csrf_token=self.token(page),pictures=self.png()))
        self.assertEqual(result.status_code,201)
        data = self.client.get('/reviews/'+result.json['review_id']+'?format=json').json
        self.assertEqual(data['review']['ratings']['light'],5)
        self.assertEqual(len(data['review']['images']),1)


if __name__ == '__main__':
    unittest.main()
