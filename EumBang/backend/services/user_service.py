"""A 담당자: 회원(User) 입력 검증과 Firebase 저장.

EwhaMarket이 쓰는 기존 'user' 노드와 섞이지 않도록 이음방 회원은
'users/{아이디}' 경로에 따로 저장한다. 아이디를 key로 쓰기 때문에
중복 아이디 검사는 그 경로를 한 번 읽어 보는 것으로 끝난다.
비밀번호는 원문을 저장하지 않고 해시(pw_hash)만 저장한다.
"""
import re
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

EWHA_DOMAIN = 'ewha.ac.kr'
PURPOSES = {'find': '방을 구해요', 'offer': '방을 내놓아요', 'both': '둘 다'}
ID_PATTERN = re.compile(r'[a-z0-9_]{4,20}')
EMAIL_LOCAL_PATTERN = re.compile(r'[a-z0-9._%+-]{1,64}')


PHONE_PATTERN = re.compile(r'01[0-9]-?\d{3,4}-?\d{4}')


class ValidationError(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 입력 오류.

    field: 문제가 된 입력 칸 이름. 화면에서 그 칸을 빨갛게 표시하는 데 쓴다.
    """

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def is_ewha_email(email):
    """'아이디@ewha.ac.kr' 모양인지 확인한다. (인증번호 발송은 후순위 작업)"""
    local, at, domain = email.partition('@')
    return at == '@' and domain == EWHA_DOMAIN and EMAIL_LOCAL_PATTERN.fullmatch(local) is not None


def parse_signup(form):
    """회원가입 폼을 검사하고, 저장에 필요한 값만 정리해서 돌려준다."""
    user_id = (form.get('id') or '').strip().lower()
    pw = form.get('pw') or ''
    pw_confirm = form.get('pw_confirm') or ''
    nickname = (form.get('nickname') or '').strip()
    email = (form.get('email') or '').strip().lower()
    purpose = form.get('purpose') or ''
    phone = (form.get('phone') or '').strip()

    if not is_ewha_email(email):
        raise ValidationError('이화여대 학교 이메일(@ewha.ac.kr)로만 가입할 수 있어요.', 'email')
    if not ID_PATTERN.fullmatch(user_id):
        raise ValidationError('아이디는 영어 소문자, 숫자, 밑줄(_)로 4~20자여야 해요.', 'id')
    if not 2 <= len(nickname) <= 12:
        raise ValidationError('닉네임은 2~12자로 입력해 주세요.', 'nickname')
    if phone and not PHONE_PATTERN.fullmatch(phone):
        raise ValidationError('전화번호 형식을 확인해 주세요. 예) 010-1234-5678', 'phone')
    if not 8 <= len(pw) <= 64:
        raise ValidationError('비밀번호는 8~64자로 입력해 주세요.', 'pw')
    if pw != pw_confirm:
        raise ValidationError('비밀번호 확인이 일치하지 않아요.', 'pw_confirm')
    if purpose not in PURPOSES:
        raise ValidationError('이용 목적을 선택해 주세요.', 'purpose')
    if not form.get('agree'):
        raise ValidationError('이용약관 및 개인정보 수집·이용에 동의해 주세요.', 'agree')
    data = {'id': user_id, 'pw': pw, 'nickname': nickname, 'email': email, 'purpose': purpose}
    if phone:
        data['phone'] = phone.replace('-', '')
    return data


class UserService:
    """Firebase의 users 노드를 읽고 쓰는 객체. 테스트에서는 가짜 DB를 넣는다."""

    def __init__(self, db):
        self.db = db

    def get_user(self, user_id):
        if not isinstance(user_id, str) or not ID_PATTERN.fullmatch(user_id):
            return None
        data = self.db.child('users').child(user_id).get().val()
        return data if isinstance(data, dict) else None

    def email_taken(self, email):
        users = self.db.child('users').get().val() or {}
        return any(isinstance(user, dict) and user.get('email') == email for user in users.values())

    def create_user(self, data):
        if self.get_user(data['id']) is not None:
            raise ValidationError('이미 사용 중인 아이디예요.', 'id')
        if self.email_taken(data['email']):
            raise ValidationError('이미 가입된 학교 이메일이에요.', 'email')
        record = {
            'id': data['id'],
            'pw_hash': generate_password_hash(data['pw']),
            'nickname': data['nickname'],
            'email': data['email'],
            'purpose': data['purpose'],
            **({'phone': data['phone']} if data.get('phone') else {}),
            'created_at': datetime.now(timezone.utc).isoformat(),
        }
        self.db.child('users').child(data['id']).set(record)
        return record

    def authenticate(self, user_id, pw):
        """아이디와 비밀번호가 맞으면 회원 정보를, 아니면 None을 돌려준다."""
        user = self.get_user((user_id or '').strip().lower())
        if user is None or not pw:
            return None
        if not check_password_hash(user.get('pw_hash', ''), pw):
            return None
        return user
