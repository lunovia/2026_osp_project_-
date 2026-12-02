"""실제 Firebase 없이 A 담당자의 회원가입·로그인·로그아웃 로직을 검증한다."""
import re
import unittest

from services.room_service import RoomService
from services.user_service import UserService, ValidationError, is_ewha_email, parse_signup
from tests.test_room_backend import FakeFirebase


def signup_form(**changes):
    return {'id': 'ewha_in', 'pw': 'password123', 'pw_confirm': 'password123',
            'nickname': '이화인', 'email': 'ewha_in@ewha.ac.kr', 'purpose': 'find'} | changes


class SignupServiceTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        self.service = UserService(self.db)

    def test_ewha_email_only(self):
        self.assertTrue(is_ewha_email('student@ewha.ac.kr'))
        for email in ('student@gmail.com', 'student@ewha.ac.kr.evil.com', 'student@mail.ewha.ac.kr',
                      '@ewha.ac.kr', 'student ewha.ac.kr'):
            self.assertFalse(is_ewha_email(email), email)
        # 대문자로 입력해도 소문자로 바꿔서 통과시킨다.
        self.assertEqual(parse_signup(signup_form(email=' Student@EWHA.AC.KR '))['email'], 'student@ewha.ac.kr')

    def test_invalid_input(self):
        bad = [dict(id='ab'), dict(id='한글아이디'), dict(pw='short', pw_confirm='short'),
               dict(pw_confirm='different1'), dict(nickname='a'), dict(email='a@gmail.com'),
               dict(purpose='')]
        for change in bad:
            with self.assertRaises(ValidationError, msg=change):
                parse_signup(signup_form(**change))

    def test_password_is_hashed(self):
        self.service.create_user(parse_signup(signup_form()))
        saved = self.db.store['users']['ewha_in']
        self.assertNotIn('pw', saved)
        self.assertNotEqual(saved['pw_hash'], 'password123')
        self.assertEqual(saved['email'], 'ewha_in@ewha.ac.kr')

    def test_duplicate_id_and_email(self):
        self.service.create_user(parse_signup(signup_form()))
        with self.assertRaisesRegex(ValidationError, '아이디'):
            self.service.create_user(parse_signup(signup_form(email='other@ewha.ac.kr')))
        with self.assertRaisesRegex(ValidationError, '이메일'):
            self.service.create_user(parse_signup(signup_form(id='other_id')))

    def test_authenticate(self):
        self.service.create_user(parse_signup(signup_form()))
        self.assertEqual(self.service.authenticate(' EWHA_IN ', 'password123')['id'], 'ewha_in')
        self.assertIsNone(self.service.authenticate('ewha_in', 'wrongpass1'))
        self.assertIsNone(self.service.authenticate('nobody', 'password123'))
        self.assertIsNone(self.service.authenticate('ewha_in', ''))
        self.assertIsNone(self.service.authenticate('../user', 'password123'))

    def test_does_not_touch_ewhamarket_users(self):
        self.db.store['user'] = {'old': {'id': 'ewha_in', 'pw': 'x'}}
        self.service.create_user(parse_signup(signup_form()))
        self.assertEqual(self.db.store['user'], {'old': {'id': 'ewha_in', 'pw': 'x'}})


try:
    from app import create_app
except ImportError:  # Flask/Pillow 미설치 환경
    create_app = None


@unittest.skipIf(create_app is None, 'Flask/Pillow not installed')
class SignupRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        app = create_app(service_factory=lambda: RoomService(self.db),
                         user_service_factory=lambda: UserService(self.db))
        app.config['TESTING'] = True
        self.client = app.test_client()

    def token(self, path='/signup'):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()

    def test_signup_success(self):
        response = self.client.post('/signup', data=signup_form(csrf_token=self.token()))
        self.assertEqual(response.status_code, 200)
        self.assertIn('가입이 완료', response.data.decode())
        self.assertIn('ewha_in', self.db.store['users'])

    def test_signup_errors_keep_input(self):
        response = self.client.post('/signup', data=signup_form(csrf_token=self.token(), email='a@gmail.com'))
        self.assertEqual(response.status_code, 400)
        html = response.data.decode()
        self.assertIn('@ewha.ac.kr', html)
        self.assertIn('value="ewha_in"', html)
        self.assertNotIn('password123', html)
        self.assertNotIn('users', self.db.store)

    def test_csrf_required(self):
        self.token()
        response = self.client.post('/signup', data=signup_form(csrf_token='bad'))
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('users', self.db.store)

    def test_logged_in_user_redirected(self):
        with self.client.session_transaction() as session:
            session['id'] = 'ewha_in'
        response = self.client.get('/signup')
        self.assertEqual(response.status_code, 302)


    def signup(self):
        self.client.post('/signup', data=signup_form(csrf_token=self.token()))

    def login(self, pw='password123', **extra):
        return self.client.post('/login', data=dict(id='ewha_in', pw=pw,
                                                    csrf_token=self.token('/login'), **extra))

    def test_login_success_sets_session(self):
        self.signup()
        response = self.login()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith('/rooms/'))
        with self.client.session_transaction() as session:
            self.assertEqual(session['id'], 'ewha_in')
            self.assertEqual(session['nickname'], '이화인')
        # B 담당자의 방 목록이 로그인 후 열리고, 공통 메뉴에 닉네임이 보인다.
        page = self.client.get('/rooms/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('<b>이화인</b> 님', page.data.decode())

    def test_wrong_password(self):
        self.signup()
        response = self.login(pw='wrongpass1')
        self.assertEqual(response.status_code, 401)
        self.assertIn('아이디 또는 비밀번호', response.data.decode())
        with self.client.session_transaction() as session:
            self.assertNotIn('id', session)

    def test_rooms_redirect_to_real_login_page(self):
        response = self.client.get('/rooms/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response.location)
        self.assertEqual(self.client.get('/login').status_code, 200)

    def test_next_only_inside_site(self):
        self.signup()
        self.assertTrue(self.login(next='/rooms/register').location.endswith('/rooms/register'))
        self.client.get('/logout')
        self.assertTrue(self.login(next='https://evil.com').location.endswith('/rooms/'))
        self.client.get('/logout')
        self.assertTrue(self.login(next='//evil.com').location.endswith('/rooms/'))

    def test_logout_clears_session(self):
        self.signup()
        self.login()
        response = self.client.get('/logout')
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            self.assertNotIn('id', session)
        self.assertEqual(self.client.get('/rooms/').status_code, 302)

    def test_home_redirects(self):
        self.assertIn('/login', self.client.get('/').location)
        self.signup()
        self.login()
        self.assertTrue(self.client.get('/').location.endswith('/rooms/'))


if __name__ == '__main__':
    unittest.main()
