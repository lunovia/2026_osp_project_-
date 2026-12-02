"""A 담당자: 회원가입(+ 로그인·로그아웃은 2단계) route.

B 담당자의 방 페이지는 로그인하지 않은 사용자를 url_for('login')으로 보낸다.
그 endpoint 이름(signup, login, logout)을 그대로 쓰기 위해 Blueprint 대신
app에 직접 등록한다.
"""
import secrets

from flask import current_app, redirect, render_template, request, session, url_for

from services.user_service import PURPOSES, ValidationError, parse_signup


def register_auth_routes(app, service_factory):
    """service_factory는 요청마다 새 UserService를 만든다. 테스트에서는 가짜 DB를 주입한다."""

    def csrf_token():
        return session.setdefault('auth_csrf', secrets.token_urlsafe(32))

    def check_csrf():
        # 다른 웹사이트가 몰래 가입 요청을 보내지 못하도록 폼의 숨은 토큰을 확인한다.
        submitted = request.form.get('csrf_token', '')
        if not secrets.compare_digest(submitted.encode(), csrf_token().encode()):
            raise ValidationError('요청이 만료되었어요. 다시 시도해 주세요.')

    def signup_page(status=200, **values):
        return render_template('auth/signup.html', csrf_token=csrf_token(),
                               purposes=PURPOSES, **values), status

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
