"""Private room questions and visit requests, stored separately from A's nodes."""
import hashlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from services.room_service import ValidationError, text_field, valid_room_id

QUESTIONS = (
    '채광은 어떤가요?', '방음은 괜찮나요?', '수압·온수는 잘 나오나요?',
    '관리비는 실제로 얼마나 나오나요?', '밤길은 안전한가요?', '곰팡이·결로는 없나요?',
    '물려주는 물건은 아직 남아 있나요?', '입주 시기를 조정할 수 있나요?',
)
TIME_SLOTS = ('오전 (9–12시)', '오후 (12–18시)', '저녁 (18–21시)')


def seoul_today():
    return datetime.now(ZoneInfo('Asia/Seoul')).date()


def parse_inquiry(form, room, sender_id, today=None):
    if room['owner_id'] == sender_id:
        raise PermissionError('내가 등록한 방에는 문의할 수 없어요.')
    if room.get('status') != 'available':
        raise ValidationError('모집이 마감된 방에는 새 문의를 보낼 수 없어요.')
    kind = form.get('type', '')
    if kind not in ('ask', 'visit'):
        raise ValidationError('문의 종류를 선택해 주세요.')
    questions = list(dict.fromkeys(form.getlist('questions')))
    date, slot = '', ''
    if kind == 'ask':
        if not questions or len(questions) > len(QUESTIONS) or any(q not in QUESTIONS for q in questions):
            raise ValidationError('궁금한 점을 목록에서 하나 이상 골라 주세요.')
    else:
        questions = []
        date, slot = form.get('date', ''), form.get('time', '')
        try:
            requested = datetime.strptime(date, '%Y-%m-%d').date()
            if requested.isoformat() != date:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValidationError('방문 희망 날짜를 올바르게 입력해 주세요.') from None
        today = today or seoul_today()
        if not today < requested <= today + timedelta(days=365):
            raise ValidationError('방문은 내일부터 1년 이내 날짜로 요청해 주세요.')
        if slot not in TIME_SLOTS:
            raise ValidationError('방문 희망 시간대를 골라 주세요.')
    return dict(room_id=room['room_id'], room_title=room['title'], owner_id=room['owner_id'],
                sender_id=sender_id, type=kind, questions=questions, date=date, time=slot,
                msg=text_field(form.get('msg'), '추가 메시지', 200))


class InquiryConflict(ValidationError):
    pass


def normalize_record(record):
    if not isinstance(record, dict):
        return record
    result = dict(record)
    # Realtime Database omits empty lists; a retried visit must still match [] .
    questions = result.get('questions') or []
    if isinstance(questions, dict):
        questions = list(questions.values())
    result['questions'] = questions if isinstance(questions, list) else []
    for field in ('date', 'time', 'msg', 'reply', 'replied_at'):
        result[field] = result.get(field) or ''
    return result


class InquiryService:
    def __init__(self, db):
        self.db = db

    def _ref(self, identifier):
        # Pyrebase mutates its path; always obtain a fresh path for every operation.
        return self.db.child('inquiries').child(identifier)

    def _read(self, identifier):
        if callable(getattr(self.db, 'get_etag', None)):
            tagged = self._ref(identifier).get_etag()
            if isinstance(tagged, dict):
                return normalize_record(tagged['value']), tagged['ETag']
            return normalize_record(self._ref(identifier).get().val()), tagged
        return normalize_record(self._ref(identifier).get().val()), None

    def _save(self, identifier, record, etag):
        if etag is not None:
            result = self._ref(identifier).conditional_set(record, etag)
            if isinstance(result, dict) and set(result) == {'ETag', 'value'}:
                raise InquiryConflict('다른 요청으로 내용이 바뀌었어요. 문의함을 새로 열어 주세요.')
        else:
            self._ref(identifier).set(record)

    def get_for_user(self, identifier, user_id):
        if not valid_room_id(identifier):
            return None
        record = self._ref(identifier).get().val()
        if not isinstance(record, dict) or user_id not in (record.get('sender_id'), record.get('owner_id')):
            return None
        from services.visit_service import VisitService
        return VisitService(self.db).decorate(dict(normalize_record(record), inquiry_id=identifier), user_id)

    def list_for_user(self, user_id):
        raw = self.db.child('inquiries').get().val() or {}
        if not isinstance(raw, dict):
            return []
        records = [dict(normalize_record(record), inquiry_id=key) for key, record in raw.items()
                   if valid_room_id(key) and isinstance(record, dict)
                   and user_id in (record.get('sender_id'), record.get('owner_id'))]
        from services.visit_service import VisitService
        visits, calendars = VisitService(self.db), {}
        for i, record in enumerate(records):
            if record.get('type') == 'visit':
                owner = record['owner_id']
                if owner not in calendars: calendars[owner] = visits.calendar(owner)
                records[i] = visits.decorate(record, user_id, calendars[owner])
        return sorted(records, key=lambda r: r.get('created_at', ''), reverse=True)

    def create(self, data, request_id):
        if not valid_room_id(request_id):
            raise ValidationError('요청이 만료되었어요. 문의 화면을 다시 열어 주세요.')
        identifier = hashlib.sha256((data['sender_id'] + ':' + request_id).encode()).hexdigest()[:32]
        existing, etag = self._read(identifier)
        if isinstance(existing, dict):
            # Retrying the same send returns its existing record, without duplicate messages.
            if all(existing.get(key) == value for key, value in data.items() if key != 'room_title'):
                return identifier
            raise InquiryConflict('이미 보낸 요청이에요. 새 문의 화면에서 다시 작성해 주세요.')
        record = dict(data, created_at=datetime.now(timezone.utc).isoformat(),
                      reply='', replied_at='', status='pending')
        try:
            self._save(identifier, record, etag)
        except InquiryConflict:
            existing = self.get_for_user(identifier, data['sender_id'])
            if existing and all(existing.get(key) == value for key, value in data.items() if key != 'room_title'):
                return identifier
            raise
        return identifier

    def reply(self, identifier, user_id, message):
        if not valid_room_id(identifier):
            raise LookupError(identifier)
        record, etag = self._read(identifier)
        if not isinstance(record, dict) or user_id not in (record.get('owner_id'), record.get('sender_id')):
            raise LookupError(identifier)
        if record['owner_id'] != user_id:
            raise PermissionError('방을 등록한 학생만 답변할 수 있어요.')
        message = text_field(message, '답변', 1000, required=True)
        if record.get('reply'):
            if record['reply'] == message:
                return
            raise InquiryConflict('이미 답변한 문의예요. 기존 답변은 덮어쓰지 않아요.')
        self._save(identifier, dict(record, reply=message, status='replied',
                                   replied_at=datetime.now(timezone.utc).isoformat()), etag)
