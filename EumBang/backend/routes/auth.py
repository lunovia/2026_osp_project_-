"""A 담당자: 회원가입·로그인·로그아웃 route.

B 담당자의 방 페이지는 로그인하지 않은 사용자를 url_for('login')으로 보낸다.
그 endpoint 이름(signup, login, logout)을 그대로 쓰기 위해 Blueprint 대신
app에 직접 등록한다. 로그인 정보는 EwhaMarket과 같은 세션 key 'id'를 쓴다.
"""
import secrets

from flask import current_app, jsonify, redirect, render_template, request, session, url_for

from services.email_verification import CODE_TTL, VerificationError
from services.user_service import PURPOSES, ValidationError, is_ewha_email, parse_signup


def _safe_next(target):
    """로그인 뒤 돌아갈 주소. 우리 사이트 안의 주소(/로 시작)만 허용한다."""
    if target and target.startswith('/') and not target.startswith('//') and '\\' not in target:
        return target
    return url_for('rooms.room_list')


def register_auth_routes(app, service_factory, verification_factory, send_code):
    """service_factory는 요청마다 새 UserService를 만든다. 테스트에서는 가짜 DB를 주입한다.

    verification_factory: 인증번호 기록용 EmailVerificationService를 만든다.
    send_code(email, code): 인증번호 메일을 보낸다. 실제로 보냈으면 True, 개발 모드면 False.
    """

    def wants_json():
        # Both URLs delegate to these same handlers; the source frontend must
        # not have a separate signup path that skips email verification.
        return request.args.get('format') == 'json' or request.endpoint == 'original_frontend.auth_action'

    def csrf_token():
        return session.setdefault('auth_csrf', secrets.token_urlsafe(32))

    def json_session(user, status=200):
        session.clear()
        session['id'] = user['id']
        session['nickname'] = user.get('nickname', user['id'])
        return jsonify(ok=True, user={'id': user['id'], 'nick': session['nickname']},
                       csrf_token=csrf_token()), status

    def check_csrf():
        # 다른 웹사이트가 몰래 가입·로그인 요청을 보내지 못하도록 폼의 숨은 토큰을 확인한다.
        submitted = request.form.get('csrf_token', '')
        if not secrets.compare_digest(submitted.encode(), csrf_token().encode()):
            raise ValidationError('요청이 만료되었어요. 다시 시도해 주세요.')

    def signup_page(status=200, **values):
        return render_template('auth/signup.html', csrf_token=csrf_token(), purposes=PURPOSES,
                               verified_email=session.get('verified_email', ''),
                               code_ttl=CODE_TTL, **values), status

    def json_error(message, status, kind='invalid'):
        return jsonify(ok=False, error=message, kind=kind), status

    def requested_email():
        return (request.form.get('email') or '').strip().lower()

    @app.post('/signup/send-code', endpoint='send_email_code')
    def send_email_code():
        """회원가입 1단계: 학교 이메일로 인증번호 보내기 (화면의 JS가 fetch로 부른다)."""
        try:
            check_csrf()
        except ValidationError as exc:
            return json_error(str(exc), 400)
        email = requested_email()
        if not is_ewha_email(email):
            return json_error('이화여대 학교 이메일(@ewha.ac.kr)로만 가입할 수 있어요.', 400, 'email')
        try:
            if service_factory().email_taken(email):
                return json_error('이미 가입된 학교 이메일이에요. 로그인해 주세요.', 409, 'email')
            verifier = verification_factory()
            code = verifier.issue(email)
        except VerificationError as exc:
            return json_error(str(exc), 429, exc.kind)
        except Exception:
            current_app.logger.exception('Issuing email code failed')
            return json_error('인증번호를 만들지 못했어요. 잠시 후 다시 시도해 주세요.', 503)
        try:
            sent = send_code(email, code)
        except Exception:
            current_app.logger.exception('Sending email code failed')
            verifier.cancel(email)
            return json_error('인증 메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.', 503)
        session.pop('verified_email', None)
        return jsonify(ok=True, email=email, expires_in=CODE_TTL, dev_mode=not sent)

    @app.post('/signup/verify-code', endpoint='verify_email_code')
    def verify_email_code():
        """회원가입 1단계: 받은 인증번호 확인하기. 맞으면 세션에 인증된 이메일을 기록한다."""
        try:
            check_csrf()
        except ValidationError as exc:
            return json_error(str(exc), 400)
        email = requested_email()
        try:
            verification_factory().verify(email, request.form.get('code'))
        except VerificationError as exc:
            return json_error(str(exc), 400, exc.kind)
        except Exception:
            current_app.logger.exception('Verifying email code failed')
            return json_error('인증번호를 확인하지 못했어요. 잠시 후 다시 시도해 주세요.', 503)
        session['verified_email'] = email
        return jsonify(ok=True, email=email)

    def login_page(status=200, **values):
        return render_template('auth/login.html', csrf_token=csrf_token(),
                               next=request.values.get('next', ''), **values), status

    @app.get('/', endpoint='home')
    def home():
        # 첫 화면: 로그인했으면 방 목록, 아니면 로그인 화면으로 보낸다.
        return redirect(url_for('rooms.room_list' if session.get('id') else 'login'))

    @app.route('/signup', methods=['GET', 'POST'], endpoint='signup')
    def signup():
        if session.get('id'):
            if wants_json():
                return json_error('이미 로그인되어 있어요. 먼저 로그아웃해 주세요.', 409)
            return redirect(url_for('rooms.room_list'))
        if request.method == 'GET':
            return signup_page()
        try:
            check_csrf()
            data = parse_signup(request.form)
            if session.get('verified_email') != data['email']:
                # 인증번호 확인을 건너뛰고 폼만 보내는 경우를 막는다.
                raise ValidationError('학교 이메일 인증을 먼저 완료해 주세요.', 'email')
            user = service_factory().create_user(data)
        except ValidationError as exc:
            if wants_json():
                return jsonify(ok=False, error=str(exc), field=exc.field), 400
            # 비밀번호 칸은 다시 채워 주지 않고, 나머지 입력값만 돌려준다.
            return signup_page(400, error=str(exc), error_field=exc.field, form=request.form)
        except Exception:
            current_app.logger.exception('Signup failed')
            if wants_json():
                return json_error('회원가입을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 503)
            return signup_page(503, error='회원가입을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
                               form=request.form)
        session.pop('verified_email', None)
        if wants_json():
            return json_session(user, 201)
        return render_template('auth/signup_done.html', nickname=user['nickname'])

    @app.route('/login', methods=['GET', 'POST'], endpoint='login')
    def login():
        if session.get('id'):
            if wants_json():
                return jsonify(ok=True, user={'id': session['id'], 'nick': session.get('nickname', session['id'])},
                               csrf_token=csrf_token())
            return redirect(url_for('rooms.room_list'))
        if request.method == 'GET':
            return login_page()
        try:
            check_csrf()
            user = service_factory().authenticate(request.form.get('id'), request.form.get('pw'))
        except ValidationError as exc:
            if wants_json():
                return json_error(str(exc), 400)
            return login_page(400, error=str(exc), user_id=request.form.get('id', ''))
        except Exception:
            current_app.logger.exception('Login failed')
            if wants_json():
                return json_error('로그인을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 503)
            return login_page(503, error='로그인을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
                              user_id=request.form.get('id', ''))
        if user is None:
            if wants_json():
                return json_error('아이디 또는 비밀번호가 맞지 않아요.', 401)
            # 아이디가 없는지, 비밀번호가 틀렸는지는 알려 주지 않는다. (아이디 추측 방지)
            return login_page(401, error='아이디 또는 비밀번호가 맞지 않아요.',
                              user_id=request.form.get('id', ''))
        target = _safe_next(request.form.get('next'))
        if wants_json():
            return json_session(user)
        # 로그인 전 세션을 비우고 새로 시작한다. (세션 고정 공격 방지)
        session.clear()
        session['id'] = user['id']
        session['nickname'] = user.get('nickname', user['id'])
        return redirect(target)

    @app.route('/logout', methods=['GET', 'POST'], endpoint='logout')
    def logout():
        if wants_json():
            try:
                check_csrf()
            except ValidationError as exc:
                return json_error(str(exc), 400)
        session.clear()
        if wants_json():
            return jsonify(ok=True)
        return redirect(url_for('login'))
