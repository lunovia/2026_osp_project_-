"""A 담당자: 학교 이메일 인증번호 만들기·보내기·확인하기.

흐름
  1. 회원가입 1단계에서 '인증번호 받기' → 6자리 번호를 만들어 메일로 보낸다.
     번호 자체는 저장하지 않고, 해시값만 Firebase 'email_codes/{이메일 해시}'에 3분 동안 둔다.
  2. '인증하기' → 입력한 번호의 해시가 같으면 인증 완료. 5번 틀리면 다시 받아야 한다.
  3. 인증된 이메일은 Flask 세션에 기록해 두고, 가입할 때 같은 이메일인지 확인한다.

메일 계정(보내는 쪽)
  - 비밀번호를 GitHub에 올리지 않도록, 저장소 밖(무시되는) authentication/eumbang_mail.json
    또는 환경변수 EUMBANG_MAIL_USER / EUMBANG_MAIL_APP_PASSWORD 에서 읽는다.
  - 설정이 없으면 '개발 모드': 메일 대신 서버 터미널에 인증번호를 출력한다.
    (팀원·교수님 컴퓨터에서도 비밀번호 없이 가입 과정을 끝까지 해 볼 수 있다.)
"""
import hashlib
import hmac
import json
import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path

import certifi

CODE_TTL = 180          # 인증번호 유효 시간(초) = 3분
RESEND_WAIT = 30        # 같은 이메일로 다시 보내려면 기다려야 하는 시간(초)
MAX_TRIES = 5           # 틀릴 수 있는 횟수

SMTP_HOST = 'smtp.gmail.com'
SMTP_PORT = 465
SMTP_SSL_PORT = SMTP_PORT
SMTP_STARTTLS_PORT = 587


class VerificationError(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 인증 오류. kind로 화면 상태를 나눈다."""

    def __init__(self, message, kind='invalid'):
        super().__init__(message)
        self.kind = kind


def _email_key(email):
    # Firebase key에는 '.'을 쓸 수 없어서 이메일 대신 해시를 key로 쓴다.
    return hashlib.sha256(email.encode()).hexdigest()[:32]


def _code_hash(email, code):
    return hashlib.sha256(f'{email}:{code}'.encode()).hexdigest()


def load_mail_config():
    """보내는 메일 계정 설정을 읽는다. 없으면 None (개발 모드)."""
    user = os.environ.get('EUMBANG_MAIL_USER')
    password = os.environ.get('EUMBANG_MAIL_APP_PASSWORD')
    if user and password:
        return {'user': user, 'app_password': password}
    path = Path(__file__).resolve().parents[3] / 'authentication' / 'eumbang_mail.json'
    if path.is_file():
        with path.open(encoding='utf-8') as file:
            data = json.load(file)
        if isinstance(data, dict) and data.get('user') and data.get('app_password'):
            return {'user': data['user'], 'app_password': str(data['app_password']).replace(' ', '')}
    return None


def build_message(sender, to_email, code):
    message = EmailMessage()
    message['Subject'] = '[이음방] 학교 이메일 인증번호'
    message['From'] = f'이음방 <{sender}>'
    message['To'] = to_email
    message.set_content(
        f'안녕하세요, 이음방이에요.\n\n'
        f'학교 이메일 인증번호는 [{code}] 이에요.\n'
        f'회원가입 화면에 3분 안에 입력해 주세요.\n\n'
        f'본인이 요청하지 않았다면 이 메일은 무시해도 괜찮아요.\n'
        f'— 이화인을 위한 자취방 릴레이, 이음방'
    )
    return message


def _deliver(mail, message, logger=None):
    """Gmail로 메일 한 통을 보낸다. 465(SSL)가 막히면 587(STARTTLS)로 다시 시도한다."""
    # macOS Python installations may not have the system CA store configured.
    # Use the bundled CA list on both ports, retaining hostname verification.
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_SSL_PORT, timeout=10, context=context) as smtp:
            smtp.login(mail['user'], mail['app_password'])
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise   # 비밀번호 문제는 포트를 바꿔도 같으니 바로 알린다.
    except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError) as first_error:
        if logger is not None:
            logger.warning('SMTP 465 failed (%s); retrying with 587 STARTTLS', first_error)
        with smtplib.SMTP(SMTP_HOST, SMTP_STARTTLS_PORT, timeout=10) as smtp:
            smtp.starttls(context=context)
            smtp.login(mail['user'], mail['app_password'])
            smtp.send_message(message)


def _mail_config(config, dev_only):
    return None if dev_only else (config if config is not None else load_mail_config())


def _dev_print(text, logger):
    if logger is not None:
        logger.warning(text)
    print(text, flush=True)


def make_sender(config=None, logger=None, dev_only=False):
    """send(email, code) 함수를 만든다. 돌려주는 값: 실제 메일을 보냈으면 True, 개발 모드면 False.

    dev_only=True면 메일 설정이 있어도 보내지 않고 터미널에만 출력한다. (로컬 미리보기용)
    """

    def send(to_email, code):
        mail = _mail_config(config, dev_only)
        if mail is None:
            _dev_print(f'[이음방 개발 모드] {to_email} 인증번호: {code}', logger)
            return False
        _deliver(mail, build_message(mail['user'], to_email, code), logger)
        return True

    return send


def make_text_sender(config=None, logger=None, dev_only=False):
    """send(email, subject, body) 함수를 만든다. 아이디 찾기·비밀번호 재설정 메일용.
    돌려주는 값은 make_sender와 같다. (개발 모드면 터미널에 본문을 출력)"""

    def send(to_email, subject, body):
        mail = _mail_config(config, dev_only)
        if mail is None:
            _dev_print(f'[이음방 개발 모드] {to_email} 에게 보낼 메일 — {subject}\n{body}', logger)
            return False
        message = EmailMessage()
        message['Subject'] = subject
        message['From'] = f'이음방 <{mail["user"]}>'
        message['To'] = to_email
        message.set_content(body)
        _deliver(mail, message, logger)
        return True

    return send


class EmailVerificationService:
    """인증번호 기록을 Firebase에 읽고 쓰는 객체. now는 테스트에서 시간을 바꾸려고 받는다."""

    def __init__(self, db, now=time.time, node='email_codes'):
        # node: 기록을 둘 Firebase 경로. 회원가입은 email_codes, 비밀번호 재설정은 password_codes
        self.db = db
        self.now = now
        self.node = node

    def _get(self, email):
        data = self.db.child(self.node).child(_email_key(email)).get().val()
        return data if isinstance(data, dict) else None

    def _set(self, email, record):
        self.db.child(self.node).child(_email_key(email)).set(record)

    def _delete(self, email):
        # Firebase에 null을 쓰면 그 key가 지워진다. (테스트용 가짜 DB도 같은 방법으로 동작)
        self.db.child(self.node).child(_email_key(email)).set(None)

    def issue(self, email):
        """새 인증번호를 만들어 저장하고 돌려준다. (메일 보내기는 route가 한다)"""
        record = self._get(email)
        now = self.now()
        if record and now - record.get('sent_at', 0) < RESEND_WAIT:
            wait = int(RESEND_WAIT - (now - record['sent_at'])) + 1
            raise VerificationError(f'인증번호를 방금 보냈어요. {wait}초 뒤에 다시 받을 수 있어요.', 'wait')
        code = f'{secrets.randbelow(1_000_000):06d}'
        self._set(email, {'hash': _code_hash(email, code), 'sent_at': now,
                          'expires_at': now + CODE_TTL, 'tries': 0})
        return code

    def cancel(self, email):
        """메일 보내기에 실패하면 저장한 번호를 지워서 바로 다시 받을 수 있게 한다."""
        self._delete(email)

    def verify(self, email, code):
        record = self._get(email)
        if record is None:
            raise VerificationError('인증번호를 먼저 받아 주세요.', 'missing')
        if self.now() > record.get('expires_at', 0):
            self._delete(email)
            raise VerificationError('인증 시간이 지났어요. 인증번호를 다시 받아 주세요.', 'expired')
        if record.get('tries', 0) >= MAX_TRIES:
            self._delete(email)
            raise VerificationError('여러 번 틀려서 인증번호가 만료됐어요. 다시 받아 주세요.', 'expired')
        code = (code or '').strip()
        if not hmac.compare_digest(record.get('hash', ''), _code_hash(email, code)):
            record['tries'] = record.get('tries', 0) + 1
            self._set(email, record)
            left = MAX_TRIES - record['tries']
            if left <= 0:
                self._delete(email)
                raise VerificationError('여러 번 틀려서 인증번호가 만료됐어요. 다시 받아 주세요.', 'expired')
            raise VerificationError(f'인증번호가 올바르지 않아요. 다시 입력해 주세요. (남은 횟수 {left}번)', 'invalid')
        self._delete(email)
        return True
