"""A 담당자: 회원가입·로그인·로그아웃 route.

B 담당자의 방 페이지는 로그인하지 않은 사용자를 url_for('login')으로 보낸다.
그 endpoint 이름(signup, login, logout)을 그대로 쓰기 위해 Blueprint 대신
app에 직접 등록한다. 로그인 정보는 EwhaMarket과 같은 세션 key 'id'를 쓴다.
"""
import secrets

from flask import current_app, redirect, render_template, request, session, url_for

from services.user_service import PURPOSES, ValidationError, parse_signup


def _safe_next(target):
    """로그인 뒤 돌아갈 주소. 우리 사이트 안의 주소(/로 시작)만 허용한다."""
    if target and target.startswith('/') and not target.startswith('//') and '\\' not in target:
        return target
    return url_for('rooms.room_list')


def register_auth_routes(app, service_factory):
    """service_factory는 요청마다 새 UserService를 만든다. 테스트에서는 가짜 DB를 주입한다."""

    def csrf_token():
        return session.setdefault('auth_csrf', secrets.token_urlsafe(32))

    def check_csrf():
        # 다른 웹사이트가 몰래 가입·로그인 요청을 보내지 못하도록 폼의 숨은 토큰을 확인한다.
        submitted = request.form.get('csrf_token', '')
        if not secrets.compare_digest(submitted.encode(), csrf_token().encode()):
            raise ValidationError('요청이 만료되었어요. 다시 시도해 주세요.')

    def signup_page(status=200, **values):
        return render_template('auth/signup.html', csrf_token=csrf_token(),
                               purposes=PURPOSES, **values), status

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
            return redirect(url_for('rooms.room_list'))
        if request.method == 'GET':
            return signup_page()
        try:
            check_csrf()
            data = parse_signup(request.form)
            user = service_factory().create_user(data)
        except ValidationError as exc:
            # 비밀번호 칸은 다시 채워 주지 않고, 나머지 입력값만 돌려준다.
            return signup_page(400, error=str(exc), form=request.form)
        except Exception:
            current_app.logger.exception('Signup failed')
            return signup_page(503, error='회원가입을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
                               form=request.form)
        return render_template('auth/signup_done.html', nickname=user['nickname'])

    @app.route('/login', methods=['GET', 'POST'], endpoint='login')
    def login():
        if session.get('id'):
            return redirect(url_for('rooms.room_list'))
        if request.method == 'GET':
            return login_page()
        try:
            check_csrf()
            user = service_factory().authenticate(request.form.get('id'), request.form.get('pw'))
        except ValidationError as exc:
            return login_page(400, error=str(exc), user_id=request.form.get('id', ''))
        except Exception:
            current_app.logger.exception('Login failed')
            return login_page(503, error='로그인을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.',
                              user_id=request.form.get('id', ''))
        if user is None:
            # 아이디가 없는지, 비밀번호가 틀렸는지는 알려 주지 않는다. (아이디 추측 방지)
            return login_page(401, error='아이디 또는 비밀번호가 맞지 않아요.',
                              user_id=request.form.get('id', ''))
        target = _safe_next(request.form.get('next'))
        # 로그인 전 세션을 비우고 새로 시작한다. (세션 고정 공격 방지)
        session.clear()
        session['id'] = user['id']
        session['nickname'] = user.get('nickname', user['id'])
        return redirect(target)

    @app.route('/logout', methods=['GET', 'POST'], endpoint='logout')
    def logout():
        session.clear()
        return redirect(url_for('login'))
