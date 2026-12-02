"""A 담당자: 거주 후기(Review) 입력 검증과 Firebase 저장.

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
RATING_ITEMS = {'light': '채광', 'noise': '방음', 'safety': '보안 · 밤길', 'accuracy': '설명과 일치'}
PER_PAGE = 4  # 방 목록과 같은 2×2 규칙
MAX_REVIEW_IMAGES = 5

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
    return {'room_id': room_id, 'reviewer_id': reviewer_id, 'title': title, 'pros': pros,
            'cons': cons, 'period': period, 'rating': rating, 'ratings': ratings}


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
    review['period_label'] = PERIODS.get(review.get('period'), '')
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

    def list_reviews(self, room_id=None):
        """최신순 후기 목록. room_id를 주면 그 방의 후기만 돌려준다."""
        raw = self.db.child('reviews').get().val() or {}
        if not isinstance(raw, dict):
            return []
        reviews = [normalize_review(key, data) for key, data in raw.items()
                   if valid_review_id(key) and isinstance(data, dict)]
        if room_id:
            reviews = [r for r in reviews if r.get('room_id') == room_id]
        reviews.sort(key=lambda r: r.get('created_at', ''), reverse=True)
        return reviews

    def has_reviewed(self, room_id, reviewer_id):
        return any(r.get('reviewer_id') == reviewer_id for r in self.list_reviews(room_id))
