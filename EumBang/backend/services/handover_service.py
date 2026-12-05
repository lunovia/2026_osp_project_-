"""A 담당자: 물려주기(Handover) 입력 검증과 Firebase 저장.

이사 가는 학생이 자기 방(room_id)에서 쓰던 물건을 등록하고, 다른 학생이
'받을게요'를 누르면 status가 available → reserved로 바뀌고 receiver_id가 저장된다.
저장 위치는 'handovers/{handover_id}'이며 ID는 방·후기와 같은 UUID hex다.
"""
import math
import uuid
from datetime import datetime, timezone

from services.room_service import ValidationError, integer, text_field, valid_room_id, room_revision

CONDITIONS = {'like_new': '새것 같아요', 'good': '사용감이 조금 있어요', 'worn': '사용감이 많아요'}
STATUSES = {'available': '나눔 중', 'reserved': '예약됨', 'completed': '전달 완료'}
PER_PAGE = 9  # 물려주기 화면: 3열 × 3줄
MAX_HANDOVER_IMAGES = 5

valid_handover_id = valid_room_id  # 같은 UUID hex(32자리) 형식


def _date(value):
    value = (value or '').strip()
    if not value:
        return ''
    try:
        return datetime.strptime(value, '%Y-%m-%d').date().isoformat()
    except ValueError:
        raise ValidationError('전달 가능 기한은 날짜 형식(YYYY-MM-DD)으로 입력해 주세요.') from None


def parse_handover(form, owner_id):
    """물건 등록 폼을 검사한다. 등록자는 폼이 아니라 로그인 세션에서 받는다."""
    room_id = (form.get('room_id') or '').strip()
    if not valid_room_id(room_id):
        raise ValidationError('물건을 물려줄 방을 선택해 주세요.')
    condition = form.get('condition') or ''
    if condition not in CONDITIONS:
        raise ValidationError('물건 상태를 선택해 주세요.')
    return {
        'room_id': room_id,
        'owner_id': owner_id,
        'item': text_field(form.get('item'), '물건 이름', 40, required=True),
        'description': text_field(form.get('description'), '설명', 500),
        'condition': condition,
        # 0원은 무료 나눔. 원 단위로 저장한다. (방 가격과 같은 규칙)
        'price': integer(form.get('price') or 0, '가격', 0, 1_000_000),
        'available_until': _date(form.get('available_until')),
    }


def normalize_handover(handover_id, data):
    handover = dict(data)
    handover['handover_id'] = handover_id
    handover['revision'] = room_revision(data)
    handover['pickup'] = handover.get('pickup') if isinstance(handover.get('pickup'), dict) else {}
    handover['delivery_confirmations'] = handover.get('delivery_confirmations') if isinstance(handover.get('delivery_confirmations'), dict) else {}
    images = handover.get('images') or []
    if isinstance(images, dict):
        images = list(images.values())
    handover['images'] = [v for v in images if isinstance(v, str)] if isinstance(images, list) else []
    handover.setdefault('description', '')
    handover.setdefault('available_until', '')
    handover.setdefault('receiver_id', '')
    if handover.get('status') not in STATUSES:
        handover['status'] = 'available'
    handover['status_label'] = STATUSES[handover['status']]
    handover['condition_label'] = CONDITIONS.get(handover.get('condition'), '')
    return handover


def paginate(items, page, per_page=PER_PAGE):
    page_count = max(1, math.ceil(len(items) / per_page))
    page = min(max(page, 1), page_count)
    start = (page - 1) * per_page
    return items[start:start + per_page], page, page_count


class HandoverService:
    """Firebase의 handovers 노드를 읽고 쓰는 객체. 테스트에서는 가짜 DB를 넣는다."""

    def __init__(self, db):
        self.db = db

    def insert_handover(self, data, images):
        handover_id = uuid.uuid4().hex
        record = dict(data, images=list(images), status='available',
                      created_at=datetime.now(timezone.utc).isoformat())
        self.db.child('handovers').child(handover_id).set(record)
        return handover_id

    def get_handover(self, handover_id):
        if not valid_handover_id(handover_id):
            return None
        data = self.db.child('handovers').child(handover_id).get().val()
        return normalize_handover(handover_id, data) if isinstance(data, dict) else None

    def list_handovers(self, room_id=None, status=None):
        raw = self.db.child('handovers').get().val() or {}
        if not isinstance(raw, dict):
            return []
        items = [normalize_handover(key, data) for key, data in raw.items()
                 if valid_handover_id(key) and isinstance(data, dict)]
        if room_id:
            items = [h for h in items if h.get('room_id') == room_id]
        if status:
            items = [h for h in items if h['status'] == status]
        items.sort(key=lambda h: h.get('created_at', ''), reverse=True)
        return items

    def _ref(self, handover_id):
        # 주의: pyrebase의 child()는 새 객체가 아니라 자기 경로를 늘려 쓰고,
        # set()/get()이 끝나면 경로를 비운다. 그래서 경로를 변수에 담아 재사용하면
        # 두 번째 저장부터 DB 맨 바깥에 써진다. 쓸 때마다 self.db.child(...)부터 새로 만든다.
        return self.db.child('handovers').child(handover_id)

    def claim(self, handover_id, receiver_id):
        """'받을게요' 신청. 나눔 중인 남의 물건만 예약할 수 있다.

        동시 예약 방지: 두 학생이 거의 동시에 누르면 둘 다 '나눔 중'을 읽고 둘 다 저장해서
        나중 사람이 앞사람의 예약을 덮어쓸 수 있다. 그래서 Firebase의 ETag(기록의 버전 표시)를
        먼저 받아 두고, 저장할 때 "그 사이 아무도 안 바꿨을 때만 저장"(if-match)하도록 한다.
        그 사이 다른 학생이 먼저 예약했다면 Firebase가 저장을 거절하고, 우리는 '이미 예약됨'을 알린다.
        (테스트용 가짜 DB처럼 ETag 기능이 없으면 일반 저장을 한다.)
        """
        conditional = hasattr(self.db, 'get_etag')
        etag = None
        if conditional:
            tagged = self._ref(handover_id).get_etag()
            # Pyrebase4 최신 버전은 {'ETag': ..., 'value': ...}, 예전 버전은 ETag 문자열만 돌려준다.
            etag = tagged['ETag'] if isinstance(tagged, dict) else tagged
        handover = self.get_handover(handover_id)
        if handover is None:
            raise LookupError(handover_id)
        if handover.get('owner_id') == receiver_id:
            raise ValidationError('내가 등록한 물건은 신청할 수 없어요.')
        if handover['status'] != 'available':
            raise ValidationError('이미 다른 학생이 예약한 물건이에요.')
        # 바뀐 내용을 합친 전체 기록을 한 번에 저장한다.
        record = {key: value for key, value in handover.items()
                  if key not in ('handover_id', 'status_label', 'condition_label', 'revision')}
        record.update(status='reserved', receiver_id=receiver_id,
                      claimed_at=datetime.now(timezone.utc).isoformat())
        if conditional:
            result = self._ref(handover_id).conditional_set(record, etag)
            # ETag가 달라졌으면(=그 사이 누가 먼저 바꿨으면) pyrebase가 {'ETag', 'value'}를 돌려준다.
            if isinstance(result, dict) and set(result) == {'ETag', 'value'}:
                raise ValidationError('아쉽지만 방금 다른 학생이 먼저 예약했어요.')
        else:
            self._ref(handover_id).set(record)
        return self.get_handover(handover_id)
