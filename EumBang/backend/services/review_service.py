"""A 담당자: 거주 후기·물려주기 후기(Review) 입력 검증과 Firebase 저장.

후기는 두 종류(kind)다.
  - room: 입주 후기. 살아 본 방(room_id)에 남긴다. 거주 기간·항목별 별점이 있다.
  - handover: 물려주기 후기. '받을게요'로 물건을 받은 학생이 그 물건(handover_id)에 남긴다.

후기는 'reviews/{review_id}'에 저장한다. 방과는 제목이 아니라 B 담당자의
고유 room_id로 연결한다. EwhaMarket의 기존 'review' 노드는 건드리지 않는다.
입력 검사 도구(text_field, integer)와 ValidationError는 B 담당자의 것을 재사용해
방·후기 화면이 같은 방식으로 오류를 보여 주도록 맞춘다.
"""
import math
import uuid
from datetime import datetime, timezone

from services.room_service import ValidationError, integer, text_field, valid_room_id

PERIODS = {'lt6m': '6개월 미만', '6m_1y': '6개월 ~ 1년', '1y_2y': '1년 ~ 2년', 'gt2y': '2년 이상'}
KINDS = {'room': '입주 후기', 'handover': '물려주기 후기'}
RATING_ITEMS = {'light': '채광', 'noise': '방음', 'safety': '보안 · 밤길', 'accuracy': '설명과 일치'}
PER_PAGE = 6  # 후기 디자인(2열 × 3줄)에 맞춤
SORTS = {'new': '최신순', 'score': '별점순', 'helpful': '도움순'}
MAX_REVIEW_IMAGES = 5
REVIEW_TAGS = {'quiet': '조용해요', 'sunny': '채광이 좋아요', 'convenient': '생활이 편리해요',
               'spacious': '공간이 넉넉해요', 'uphill': '언덕이 있어요', 'noise': '소음이 있어요',
               'cold': '겨울에 추워요', 'fees': '관리비 확인이 필요해요'}


def review_tags(form):
    values = form.getlist('tags') if hasattr(form, 'getlist') else form.get('tags', [])
    if not isinstance(values, list) or len(values) > 5 or any(tag not in REVIEW_TAGS for tag in values):
        raise ValidationError('후기 태그는 목록에서 최대 5개까지 선택해 주세요.')
    return list(dict.fromkeys(values))


def summarize_reviews(reviews):
    """Published room reviews only; missing legacy scores never count as zero."""
    rooms = [r for r in reviews if r.get('kind', 'room') == 'room']
    def mean(values):
        values = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and 1 <= v <= 5]
        return {'average': round(sum(values)/len(values), 1) if values else None, 'count': len(values)}
    counts = {tag: sum(tag in r.get('tags', []) for r in rooms) for tag in REVIEW_TAGS}
    overall = mean([r.get('rating') for r in rooms])
    return dict(count=len(rooms), average=overall['average'], rating_count=overall['count'],
                ratings={key: mean([(r.get('ratings') or {}).get(key) for r in rooms]) for key in RATING_ITEMS},
                tags=[dict(id=tag, label=REVIEW_TAGS[tag], count=count)
                      for tag, count in sorted(counts.items(), key=lambda item: -item[1]) if count])


def room_review_summaries(reviews):
    grouped = {}
    for review in reviews:
        if review.get('kind', 'room') == 'room' and valid_room_id(review.get('room_id')):
            grouped.setdefault(review['room_id'], []).append(review)
    return {key: summarize_reviews(values) for key, values in grouped.items()}

valid_review_id = valid_room_id  # 같은 UUID hex(32자리) 형식


def parse_review(form, reviewer_id):
    """후기 폼을 검사한다. 작성자는 폼이 아니라 로그인 세션에서 받는다."""
    room_id = (form.get('room_id') or '').strip()
    if not valid_room_id(room_id):
        raise ValidationError('후기를 남길 방을 선택해 주세요.')
    title = text_field(form.get('title'), '제목', 60, required=True)
    pros = text_field(form.get('pros'), '좋았던 점', 1000, required=True)
    cons = text_field(form.get('cons'), '아쉬웠던 점', 1000)
    period = form.get('period') or ''
    if period not in PERIODS:
        raise ValidationError('거주 기간을 선택해 주세요.')
    rating = integer(form.get('rating'), '전체 별점', 1, 5)
    ratings = {key: integer(form.get(key), label, 1, 5) for key, label in RATING_ITEMS.items()}
    return {'kind': 'room', 'room_id': room_id, 'reviewer_id': reviewer_id, 'title': title, 'pros': pros,
            'cons': cons, 'period': period, 'rating': rating, 'ratings': ratings, 'tags': review_tags(form)}


def parse_handover_review(form, reviewer_id):
    """물려주기 후기 폼을 검사한다. 거주 기간·항목별 별점은 없다."""
    handover_id = (form.get('handover_id') or '').strip()
    if not valid_room_id(handover_id):
        raise ValidationError('후기를 남길 물건을 찾을 수 없어요.')
    return {'kind': 'handover', 'handover_id': handover_id, 'reviewer_id': reviewer_id,
            'title': text_field(form.get('title'), '제목', 60, required=True),
            'pros': text_field(form.get('pros'), '좋았던 점', 1000, required=True),
            'cons': text_field(form.get('cons'), '아쉬웠던 점', 1000),
            'rating': integer(form.get('rating'), '전체 별점', 1, 5)}


def normalize_review(review_id, data):
    """Firebase에서 빠질 수 있는 값(빈 리스트, 빈 문자열)을 채워 템플릿이 깨지지 않게 한다."""
    review = dict(data)
    review['review_id'] = review_id
    images = review.get('images') or []
    if isinstance(images, dict):
        images = list(images.values())
    review['images'] = [v for v in images if isinstance(v, str)] if isinstance(images, list) else []
    ratings = review.get('ratings') if isinstance(review.get('ratings'), dict) else {}
    review['ratings'] = {key: ratings.get(key) for key in RATING_ITEMS}
    review.setdefault('cons', '')
    tags = review.get('tags') or []
    if isinstance(tags, dict): tags = list(tags.values())
    review['tags'] = list(dict.fromkeys(tag for tag in tags if isinstance(tag, str) and tag in REVIEW_TAGS)) if isinstance(tags, list) else []
    review['tag_labels'] = [REVIEW_TAGS[tag] for tag in review['tags']]
    review['period_label'] = PERIODS.get(review.get('period'), '')
    review['kind'] = review.get('kind') if review.get('kind') in KINDS else 'room'   # 예전 후기는 입주 후기
    review['kind_label'] = KINDS[review['kind']]
    review.setdefault('room_id', '')
    review.setdefault('handover_id', '')
    helpful = review.get('helpful') if isinstance(review.get('helpful'), dict) else {}
    review['helpful'] = sorted(user for user, on in helpful.items() if on)
    review['helpful_count'] = len(review['helpful'])
    return review


def paginate(items, page, per_page=PER_PAGE):
    page_count = max(1, math.ceil(len(items) / per_page))
    page = min(max(page, 1), page_count)
    start = (page - 1) * per_page
    return items[start:start + per_page], page, page_count


class ReviewService:
    """Firebase의 reviews 노드를 읽고 쓰는 객체. 테스트에서는 가짜 DB를 넣는다."""

    def __init__(self, db):
        self.db = db

    def insert_review(self, data, images):
        review_id = uuid.uuid4().hex
        record = dict(data, images=list(images), created_at=datetime.now(timezone.utc).isoformat())
        self.db.child('reviews').child(review_id).set(record)
        return review_id

    def get_review(self, review_id):
        if not valid_review_id(review_id):
            return None
        data = self.db.child('reviews').child(review_id).get().val()
        return normalize_review(review_id, data) if isinstance(data, dict) else None

    def _raw(self, review_id):
        # 수정할 때는 normalize 전의 저장 값 그대로를 쓴다. (화면용 값이 DB에 섞이지 않게)
        if not valid_review_id(review_id):
            return None
        data = self.db.child('reviews').child(review_id).get().val()
        return data if isinstance(data, dict) else None

    def update_review(self, review_id, data, images):
        """후기 내용을 고친다. 작성자·방·작성일·도움돼요 기록은 그대로 둔다."""
        record = self._raw(review_id)
        if record is None:
            raise LookupError(review_id)
        editable = ('title', 'pros', 'cons', 'period', 'rating', 'ratings', 'tags')
        record.update({key: data[key] for key in editable if key in data})   # 물려주기 후기엔 기간·항목 별점 없음
        record['images'] = list(images)
        record['updated_at'] = datetime.now(timezone.utc).isoformat()
        # pyrebase는 child()로 만든 경로를 set() 뒤에 초기화하므로, 한 번에 전체 기록을 저장한다.
        self.db.child('reviews').child(review_id).set(record)

    def delete_review(self, review_id):
        """후기를 지우고, 지워진 후기의 사진 파일 이름을 돌려준다. (파일 삭제는 route가 한다)"""
        record = self._raw(review_id)
        if record is None:
            raise LookupError(review_id)
        self.db.child('reviews').child(review_id).set(None)
        return normalize_review(review_id, record)['images']

    def toggle_helpful(self, review_id, user_id):
        """'도움이 됐어요'를 누르거나 취소한다. (지금 눌린 상태, 전체 개수)를 돌려준다."""
        record = self._raw(review_id)
        if record is None:
            raise LookupError(review_id)
        helpful = record.get('helpful') if isinstance(record.get('helpful'), dict) else {}
        helpful = {user: True for user, on in helpful.items() if on}
        if user_id in helpful:
            del helpful[user_id]
        else:
            helpful[user_id] = True
        record['helpful'] = helpful
        self.db.child('reviews').child(review_id).set(record)
        return user_id in helpful, len(helpful)

    def list_reviews(self, room_id=None, sort='new', kind=None):
        """후기 목록. room_id를 주면 그 방의 입주 후기만, kind로 종류 거르기, sort로 정렬."""
        raw = self.db.child('reviews').get().val() or {}
        if not isinstance(raw, dict):
            return []
        reviews = [normalize_review(key, data) for key, data in raw.items()
                   if valid_review_id(key) and isinstance(data, dict)]
        if room_id:
            reviews = [r for r in reviews if r['kind'] == 'room' and r.get('room_id') == room_id]
        if kind in KINDS:
            reviews = [r for r in reviews if r['kind'] == kind]
        reviews.sort(key=lambda r: r.get('created_at', ''), reverse=True)   # 기본: 최신순
        if sort == 'score':
            reviews.sort(key=lambda r: r.get('rating', 0), reverse=True)    # 같은 별점끼리는 최신순 유지
        elif sort == 'helpful':
            reviews.sort(key=lambda r: r['helpful_count'], reverse=True)
        return reviews

    def has_reviewed(self, room_id, reviewer_id):
        return any(r.get('reviewer_id') == reviewer_id for r in self.list_reviews(room_id))

    def find_handover_review(self, handover_id, reviewer_id):
        """이 물건에 내가 쓴 물려주기 후기 (없으면 None)."""
        for review in self.list_reviews(kind='handover'):
            if review['handover_id'] == handover_id and review.get('reviewer_id') == reviewer_id:
                return review
        return None
