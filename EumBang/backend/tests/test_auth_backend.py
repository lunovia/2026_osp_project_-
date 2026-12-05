"""실제 Firebase 없이 A 담당자의 회원가입·로그인·로그아웃 로직을 검증한다."""
import re
import unittest
import unittest.mock

from services.email_verification import (EmailVerificationService, VerificationError,
                                         build_message, load_mail_config)
from services.handover_service import HandoverService
from services.review_service import ReviewService
from services.room_service import RoomService
from services.user_service import UserService, ValidationError, is_ewha_email, parse_signup
from tests.test_room_backend import FakeFirebase


def signup_form(**changes):
    return {'id': 'ewha_in', 'pw': 'password123', 'pw_confirm': 'password123',
            'nickname': '이화인', 'email': 'ewha_in@ewha.ac.kr', 'purpose': 'find', 'agree': 'on'} | changes


class SignupServiceTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        self.service = UserService(self.db)

    def test_set_password_with_pyrebase_paths(self):
        from tests.test_handover_backend import PyrebaseLikeFirebase
        db = PyrebaseLikeFirebase()
        users = UserService(db)
        users.create_user({'id': 'ewha_in', 'pw': 'password123', 'nickname': '이화인',
                           'email': 'ewha_in@ewha.ac.kr', 'purpose': 'find'})
        users.set_password('ewha_in', 'newpass123')
        self.assertEqual(set(db.store), {'users'})
        self.assertIsNotNone(users.authenticate('ewha_in', 'newpass123'))
        self.assertEqual(users.find_by_email('ewha_in@ewha.ac.kr')['id'], 'ewha_in')
        self.assertIsNone(users.find_by_email('x@ewha.ac.kr'))
        with self.assertRaises(ValidationError):
            users.set_password('ewha_in', 'short')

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
                         user_service_factory=lambda: UserService(self.db),
                         review_service_factory=lambda: ReviewService(self.db),
                         handover_service_factory=lambda: HandoverService(self.db),
                         verification_service_factory=lambda: EmailVerificationService(self.db),
                         email_sender=lambda email, code: False,
                         text_sender=lambda email, subject, body: False)
        app.config['TESTING'] = True
        self.client = app.test_client()
        # 인증번호 단계는 EmailVerificationRouteTests에서 따로 검사하고, 여기서는 인증을 마친 상태로 시작한다.
        self.mark_verified()

    def mark_verified(self, email='ewha_in@ewha.ac.kr'):
        with self.client.session_transaction() as session:
            session['verified_email'] = email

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

    def test_signup_needs_agreement_and_marks_field(self):
        response = self.client.post('/signup', data=signup_form(csrf_token=self.token(), agree=''))
        self.assertEqual(response.status_code, 400)
        self.assertIn('동의해 주세요', response.data.decode())
        self.assertNotIn('users', self.db.store)
        response = self.client.post('/signup', data=signup_form(csrf_token=self.token(), nickname='a'))
        html = response.data.decode()
        self.assertIn('data-view="account"', html)
        self.assertRegex(html, r'class="input err" id="nick"')

    def test_signup_optional_phone(self):
        response = self.client.post('/signup', data=signup_form(csrf_token=self.token(), phone='010-1234-5678'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.db.store['users']['ewha_in']['phone'], '01012345678')
        self.mark_verified('o@ewha.ac.kr')
        response = self.client.post('/signup', data=signup_form(csrf_token=self.token(), id='other1',
                                                                email='o@ewha.ac.kr', phone='12'))
        self.assertEqual(response.status_code, 400)
        self.assertIn('전화번호', response.data.decode())

    def test_login_error_shows_design_error_state(self):
        response = self.client.post('/login', data=dict(id='nobody', pw='wrongpass1',
                                                        csrf_token=self.token('/login')))
        html = response.data.decode()
        self.assertIn('data-state="error"', html)
        self.assertIn('value="nobody"', html)
        self.assertNotIn('wrongpass1', html)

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
        # 로그인 후 방 목록이 열리고, 공통 메뉴(base.html)를 쓰는 화면에 닉네임이 보인다.
        self.assertEqual(self.client.get('/rooms/').status_code, 200)
        page = self.client.get('/reviews/')
        self.assertEqual(page.status_code, 200)
        from tests.original_helpers import frontend_data
        self.assertIn('<b>이화인</b> 님', page.text)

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
        self.assertTrue(self.client.get('/').location.endswith('/rooms/home'))


class EmailVerificationServiceTests(unittest.TestCase):
    def setUp(self):
        self.clock = [1000.0]
        self.service = EmailVerificationService(FakeFirebase(), now=lambda: self.clock[0])

    def test_code_is_six_digits_and_not_stored_in_plain_text(self):
        code = self.service.issue('a@ewha.ac.kr')
        self.assertRegex(code, r'^\d{6}$')
        self.assertNotIn(code, str(self.service.db.store))
        self.assertTrue(self.service.verify('a@ewha.ac.kr', code))
        with self.assertRaises(VerificationError):   # 한 번 쓰면 끝
            self.service.verify('a@ewha.ac.kr', code)

    def test_expired_code(self):
        code = self.service.issue('a@ewha.ac.kr')
        self.clock[0] += 181
        with self.assertRaises(VerificationError) as ctx:
            self.service.verify('a@ewha.ac.kr', code)
        self.assertEqual(ctx.exception.kind, 'expired')

    def test_too_many_wrong_codes(self):
        code = self.service.issue('a@ewha.ac.kr')
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(4):
            with self.assertRaises(VerificationError) as ctx:
                self.service.verify('a@ewha.ac.kr', wrong)
            self.assertEqual(ctx.exception.kind, 'invalid')
        with self.assertRaises(VerificationError) as ctx:
            self.service.verify('a@ewha.ac.kr', wrong)
        self.assertEqual(ctx.exception.kind, 'expired')
        with self.assertRaises(VerificationError):   # 맞는 번호도 이제는 안 됨
            self.service.verify('a@ewha.ac.kr', code)

    def test_resend_wait(self):
        self.service.issue('a@ewha.ac.kr')
        with self.assertRaises(VerificationError) as ctx:
            self.service.issue('a@ewha.ac.kr')
        self.assertEqual(ctx.exception.kind, 'wait')
        self.clock[0] += 31
        self.service.issue('a@ewha.ac.kr')

    def test_mail_message(self):
        message = build_message('eumbang.ewha@gmail.com', 'a@ewha.ac.kr', '123456')
        self.assertIn('이음방', message['From'])
        self.assertEqual(message['To'], 'a@ewha.ac.kr')
        self.assertIn('123456', message.get_content())

    def test_mail_config_from_environment(self):
        with unittest.mock.patch.dict('os.environ', {'EUMBANG_MAIL_USER': 'x@gmail.com',
                                                     'EUMBANG_MAIL_APP_PASSWORD': 'abcd'}):
            self.assertEqual(load_mail_config(), {'user': 'x@gmail.com', 'app_password': 'abcd'})


@unittest.skipIf(create_app is None, 'Flask/Pillow not installed')
class EmailVerificationRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        self.sent = []
        self.fail_mail = False

        def sender(email, code):
            if self.fail_mail:
                raise OSError('smtp down')
            self.sent.append((email, code))
            return True

        app = create_app(service_factory=lambda: RoomService(self.db),
                         user_service_factory=lambda: UserService(self.db),
                         verification_service_factory=lambda: EmailVerificationService(self.db),
                         email_sender=sender, text_sender=lambda email, subject, body: False)
        app.config['TESTING'] = True
        self.client = app.test_client()
        page = self.client.get('/signup')
        self.csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()

    def send(self, email='ewha_in@ewha.ac.kr'):
        return self.client.post('/signup/send-code', data={'email': email, 'csrf_token': self.csrf})

    def verify(self, code, email='ewha_in@ewha.ac.kr'):
        return self.client.post('/signup/verify-code', data={'email': email, 'code': code,
                                                             'csrf_token': self.csrf})

    def test_full_signup_with_email_code(self):
        response = self.send(' EWHA_IN@ewha.ac.kr ')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['email'], 'ewha_in@ewha.ac.kr')
        self.assertFalse(response.json['dev_mode'])
        email, code = self.sent[-1]
        self.assertEqual(email, 'ewha_in@ewha.ac.kr')
        self.assertNotIn(code, response.get_data(as_text=True))   # 번호는 화면으로 새지 않는다
        self.assertEqual(self.verify(code).status_code, 200)
        response = self.client.post('/signup', data=signup_form(csrf_token=self.csrf))
        self.assertEqual(response.status_code, 200)
        self.assertIn('ewha_in', self.db.store['users'])
        with self.client.session_transaction() as session:
            self.assertNotIn('verified_email', session)

    def test_signup_without_verification_is_rejected(self):
        response = self.client.post('/signup', data=signup_form(csrf_token=self.csrf))
        self.assertEqual(response.status_code, 400)
        self.assertIn('인증을 먼저', response.data.decode())
        self.assertNotIn('users', self.db.store)

    def test_verified_email_must_match_signup_email(self):
        self.send()
        self.verify(self.sent[-1][1])
        response = self.client.post('/signup', data=signup_form(csrf_token=self.csrf, email='other@ewha.ac.kr'))
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('users', self.db.store)

    def test_wrong_code(self):
        self.send()
        code = self.sent[-1][1]
        response = self.verify('000000' if code != '000000' else '111111')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json['kind'], 'invalid')
        self.assertIn('남은 횟수 4번', response.json['error'])

    def test_send_code_checks_email(self):
        self.assertEqual(self.send('a@gmail.com').status_code, 400)
        UserService(self.db).create_user({'id': 'taken', 'pw': 'password123', 'nickname': '이화',
                                          'email': 'ewha_in@ewha.ac.kr', 'purpose': 'find'})
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(self.sent, [])

    def test_send_code_needs_csrf_and_waits(self):
        response = self.client.post('/signup/send-code', data={'email': 'ewha_in@ewha.ac.kr', 'csrf_token': 'bad'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.send().status_code, 429)

    def test_mail_failure_can_retry_immediately(self):
        self.fail_mail = True
        self.assertEqual(self.send().status_code, 503)
        self.fail_mail = False
        self.assertEqual(self.send().status_code, 200)


@unittest.skipIf(create_app is None, 'Flask/Pillow not installed')
class AccountRecoveryTests(unittest.TestCase):
    """아이디 찾기 · 비밀번호 재설정"""

    def setUp(self):
        self.db = FakeFirebase()
        self.mails = []

        def text_sender(email, subject, body):
            self.mails.append((email, subject, body))
            return True

        app = create_app(service_factory=lambda: RoomService(self.db),
                         user_service_factory=lambda: UserService(self.db),
                         verification_service_factory=lambda: EmailVerificationService(self.db),
                         email_sender=lambda email, code: False, text_sender=text_sender)
        app.config['TESTING'] = True
        self.client = app.test_client()
        UserService(self.db).create_user({'id': 'ewha_in', 'pw': 'password123', 'nickname': '이화인',
                                          'email': 'ewha_in@ewha.ac.kr', 'purpose': 'find'})
        page = self.client.get('/find-id')
        self.csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()

    def post(self, path, **data):
        return self.client.post(path, data=dict(data, csrf_token=self.csrf))

    def test_login_page_links(self):
        page = self.client.get('/login').data.decode()
        self.assertIn('href="/find-id"', page)
        self.assertIn('/reset-password?restart=1', page)

    def test_find_id_sends_mail_only_to_member(self):
        response = self.post('/find-id', email='EWHA_IN@ewha.ac.kr')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.mails[-1][0], 'ewha_in@ewha.ac.kr')
        self.assertIn('[ewha_in]', self.mails[-1][2])
        self.assertNotIn('ewha_in]', response.data.decode())            # 아이디는 화면이 아니라 메일로만
        unknown = self.post('/find-id', email='nobody@ewha.ac.kr')
        self.assertEqual(unknown.status_code, 200)                      # 가입 여부를 드러내지 않음
        self.assertIn('가입한 계정이 있다면', unknown.data.decode())
        self.assertEqual(len(self.mails), 1)
        self.assertEqual(self.post('/find-id', email='a@gmail.com').status_code, 400)

    def test_find_id_resend_wait(self):
        self.assertEqual(self.post('/find-id', email='ewha_in@ewha.ac.kr').status_code, 200)
        again = self.post('/find-id', email='ewha_in@ewha.ac.kr')
        self.assertEqual(again.status_code, 400)
        self.assertIn('메일을 방금 보냈어요', again.data.decode())
        self.assertEqual(len(self.mails), 1)

    def code_from_mail(self):
        return re.search(r'\[(\d{6})\]', self.mails[-1][2]).group(1)

    def test_reset_password_full_flow(self):
        response = self.post('/reset-password', step='request', id='ewha_in', email='ewha_in@ewha.ac.kr')
        self.assertIn('인증번호 입력', response.data.decode())
        code = self.code_from_mail()
        wrong = '000000' if code != '000000' else '111111'
        self.assertEqual(self.post('/reset-password', step='code', code=wrong).status_code, 400)
        # 인증 전에는 새 비밀번호를 저장할 수 없다.
        self.assertEqual(self.post('/reset-password', step='new', pw='newpass123', pw_confirm='newpass123').status_code, 400)
        response = self.post('/reset-password', step='code', code=code)
        self.assertIn('새 비밀번호', response.data.decode())
        self.assertEqual(self.post('/reset-password', step='new', pw='newpass123', pw_confirm='other123').status_code, 400)
        response = self.post('/reset-password', step='new', pw='newpass123', pw_confirm='newpass123')
        self.assertIn('비밀번호를 바꿨어요', response.data.decode())
        users = UserService(self.db)
        self.assertIsNone(users.authenticate('ewha_in', 'password123'))
        self.assertIsNotNone(users.authenticate('ewha_in', 'newpass123'))
        self.assertEqual(self.post('/reset-password', step='new', pw='again1234', pw_confirm='again1234').status_code, 400)

    def test_reset_with_wrong_email_sends_nothing(self):
        response = self.post('/reset-password', step='request', id='ewha_in', email='other@ewha.ac.kr')
        self.assertIn('인증번호 입력', response.data.decode())     # 같은 화면 (맞는지 드러내지 않음)
        self.assertEqual(self.mails, [])
        response = self.post('/reset-password', step='code', code='123456')
        self.assertEqual(response.status_code, 400)
        self.assertIn('올바르지 않아요', response.data.decode())

    def test_reset_codes_are_separate_from_signup_codes(self):
        self.post('/reset-password', step='request', id='ewha_in', email='ewha_in@ewha.ac.kr')
        self.assertIn('password_codes', self.db.store)
        self.assertNotIn('email_codes', self.db.store)


if __name__ == '__main__':
    unittest.main()
