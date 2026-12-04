"""A 담당자: 아이디 찾기·비밀번호 재설정 route.

- 아이디 찾기: 학교 이메일을 넣으면 그 메일로 아이디를 보낸다.
- 비밀번호 재설정: 아이디 + 학교 이메일 → 인증번호 메일 → 번호 확인 → 새 비밀번호.
  인증번호는 회원가입과 같은 EmailVerificationService를 쓰되, 기록 위치만 password_codes로 나눈다.

보안상 '이 이메일로 가입한 사람이 있는지'를 화면에 드러내지 않는다.
(아무 메일이나 넣어 가입 여부를 알아내는 것을 막기 위해 항상 같은 안내를 보여 준다.)
"""
import secrets

from flask import current_app, redirect, render_template, request, session, url_for

from services.email_verification import CODE_TTL, VerificationError
from services.user_service import ValidationError, is_ewha_email


def register_recovery_routes(app, service_factory, verification_factory, send_text):
    """verification_factory(): 비밀번호 재설정용 인증번호 기록 객체를 만든다.
    send_text(email, subject, body): 메일을 보낸다. 실제로 보냈으면 True, 개발 모드면 False."""

    def csrf_token():
        return session.setdefault('auth_csrf', secrets.token_urlsafe(32))

    def find_id_limits():
        # 인증번호 기록 객체의 '30초 안에 다시 보내기 금지' 규칙만 빌려 쓴다. (기록 위치: find_id_limits)
        limiter = verification_factory()
        limiter.node = 'find_id_limits'
        return limiter

    def check_csrf():
        submitted = request.form.get('csrf_token', '')
        if not secrets.compare_digest(submitted.encode(), csrf_token().encode()):
            raise ValidationError('요청이 만료되었어요. 다시 시도해 주세요.')

    def page(mode, status=200, **values):
        return render_template('auth/recover.html', mode=mode, csrf_token=csrf_token(),
                               code_ttl=CODE_TTL, **values), status

    def dev_note(sent):
        return '' if sent else '개발 모드: 메일 대신 서버 터미널에 내용을 출력했어요.'

    # ---------------- 아이디 찾기 ----------------
    @app.route('/find-id', methods=['GET', 'POST'], endpoint='find_id')
    def find_id():
        if request.method == 'GET':
            return page('find')
        email = (request.form.get('email') or '').strip().lower()
        try:
            check_csrf()
            if not is_ewha_email(email):
                raise ValidationError('가입할 때 쓴 학교 이메일(@ewha.ac.kr)을 입력해 주세요.')
            user = service_factory().find_by_email(email)
            sent = True
            if user:
                # 같은 메일로 아이디 메일을 연달아 보내지 못하게 30초 제한 (남의 메일함 도배 방지)
                try:
                    find_id_limits().issue(email)
                except VerificationError as exc:
                    raise ValidationError(str(exc).replace('인증번호를', '메일을')) from None
                sent = send_text(email, '[이음방] 아이디 안내',
                                 f'안녕하세요, 이음방이에요.\n\n'
                                 f'{email} 로 가입한 아이디는 [{user["id"]}] 이에요.\n\n'
                                 f'본인이 요청하지 않았다면 이 메일은 무시해도 괜찮아요.')
        except ValidationError as exc:
            return page('find', 400, error=str(exc), email=email)
        except Exception:
            current_app.logger.exception('Find id failed')
            return page('find', 503, error='메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요.', email=email)
        return page('find_sent', email=email, note=dev_note(sent))

    # ---------------- 비밀번호 재설정 ----------------
    @app.route('/reset-password', methods=['GET', 'POST'], endpoint='reset_password')
    def reset_password():
        pending = session.get('reset_pending') or {}
        if request.method == 'GET':
            if request.args.get('restart'):
                session.pop('reset_pending', None)
                session.pop('reset_user', None)
                return redirect(url_for('reset_password'))
            if session.get('reset_user'):
                return page('reset_new')
            if pending:
                return page('reset_code', email=pending['email'])
            return page('reset_request')

        step = request.form.get('step', '')
        try:
            check_csrf()
            if step == 'request':
                return send_reset_code()
            if step == 'code':
                return check_reset_code(pending)
            if step == 'new':
                return save_new_password()
        except ValidationError as exc:
            mode = {'request': 'reset_request', 'code': 'reset_code', 'new': 'reset_new'}.get(step, 'reset_request')
            return page(mode, 400, error=str(exc), email=pending.get('email', ''),
                        user_id=request.form.get('id', ''))
        except Exception:
            current_app.logger.exception('Reset password failed')
            return page('reset_request', 503, error='잠시 후 다시 시도해 주세요.')
        return redirect(url_for('reset_password'))

    def send_reset_code():
        user_id = (request.form.get('id') or '').strip().lower()
        email = (request.form.get('email') or '').strip().lower()
        if not user_id or not is_ewha_email(email):
            raise ValidationError('아이디와 가입할 때 쓴 학교 이메일(@ewha.ac.kr)을 입력해 주세요.')
        session.pop('reset_user', None)
        user = service_factory().get_user(user_id)
        sent = True
        if user and user.get('email') == email:
            try:
                code = verification_factory().issue(email)
            except VerificationError as exc:
                raise ValidationError(str(exc)) from None
            try:
                sent = send_text(email, '[이음방] 비밀번호 재설정 인증번호',
                                 f'안녕하세요, 이음방이에요.\n\n'
                                 f'비밀번호 재설정 인증번호는 [{code}] 이에요.\n'
                                 f'3분 안에 입력해 주세요.\n\n'
                                 f'본인이 요청하지 않았다면 이 메일은 무시해도 괜찮아요. 비밀번호는 바뀌지 않아요.')
            except Exception:
                verification_factory().cancel(email)
                raise
        # 아이디·이메일이 맞지 않아도 같은 화면으로 넘어간다. (그때는 어떤 번호도 통과하지 않음)
        session['reset_pending'] = {'id': user_id, 'email': email}
        return page('reset_code', email=email, note=dev_note(sent))

    def check_reset_code(pending):
        if not pending:
            raise ValidationError('처음부터 다시 시도해 주세요.')
        try:
            verification_factory().verify(pending['email'], request.form.get('code'))
        except VerificationError as exc:
            # 번호가 아예 없을 때(=아이디·이메일이 안 맞았을 때)도 '틀렸다'고만 알려 준다.
            message = '인증번호가 올바르지 않아요. 다시 입력해 주세요.' if exc.kind == 'missing' else str(exc)
            raise ValidationError(message) from None
        user = service_factory().get_user(pending['id'])
        if not user or user.get('email') != pending['email']:
            raise ValidationError('인증번호가 올바르지 않아요.')
        session.pop('reset_pending', None)
        session['reset_user'] = pending['id']
        return page('reset_new')

    def save_new_password():
        user_id = session.get('reset_user')
        if not user_id:
            raise ValidationError('인증이 만료되었어요. 처음부터 다시 시도해 주세요.')
        pw = request.form.get('pw') or ''
        if pw != (request.form.get('pw_confirm') or ''):
            raise ValidationError('비밀번호 확인이 일치하지 않아요.')
        service_factory().set_password(user_id, pw)
        session.pop('reset_user', None)
        return page('reset_done', user_id=user_id)
