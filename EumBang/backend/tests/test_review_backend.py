"""실제 Firebase 없이 A 담당자의 거주 후기 로직을 검증한다."""
import io
import re
import unittest

from services.review_service import ReviewService, parse_review
from services.room_service import RoomService, ValidationError, parse_room
from tests.test_room_backend import FakeFirebase, room_form


def review_form(rid, **changes):
    return {'room_id': rid, 'title': '남향이라 따뜻해요', 'pros': '햇빛이 잘 들어요.',
            'cons': '주말에 조금 시끄러워요.', 'period': '1y_2y', 'rating': '4',
            'light': '5', 'noise': '3', 'safety': '4', 'accuracy': '5'} | changes


class ReviewServiceTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeFirebase()
        self.rooms = RoomService(self.db)
        self.reviews = ReviewService(self.db)
        self.room_id = self.rooms.insert_room(parse_room(room_form(), 'owner_a'), ['a.png'])

    def test_parse_and_save(self):
        data = parse_review(review_form(self.room_id), 'student_b')
        self.assertEqual(data['reviewer_id'], 'student_b')
        self.assertEqual(data['ratings'], {'light': 5, 'noise': 3, 'safety': 4, 'accuracy': 5})
        review_id = self.reviews.insert_review(data, [])
        saved = self.reviews.get_review(review_id)
        self.assertEqual(saved['room_id'], self.room_id)
        self.assertEqual(saved['images'], [])          # Firebase가 빈 리스트를 버려도 채워진다
        self.assertEqual(saved['period_label'], '1년 ~ 2년')
        self.assertNotIn('review', self.db.store)      # EwhaMarket의 review 노드는 그대로

    def test_invalid_input(self):
        bad = [dict(room_id='../user'), dict(title=''), dict(pros=''), dict(period='forever'),
               dict(rating='6'), dict(rating='0'), dict(light='abc'), dict(noise='')]
        for change in bad:
            with self.assertRaises(ValidationError, msg=change):
                parse_review(review_form(self.room_id, **change), 'student_b')

    def test_list_by_room_and_newest_first(self):
        other = self.rooms.insert_room(parse_room(room_form(title='다른 방'), 'owner_a'), ['b.png'])
        first = self.reviews.insert_review(parse_review(review_form(self.room_id), 'b1'), [])
        second = self.reviews.insert_review(parse_review(review_form(self.room_id), 'b2'), [])
        self.reviews.insert_review(parse_review(review_form(other), 'b3'), [])
        listed = self.reviews.list_reviews(self.room_id)
        self.assertEqual([r['review_id'] for r in listed], [second, first])
        self.assertEqual(len(self.reviews.list_reviews()), 3)
        self.assertTrue(self.reviews.has_reviewed(self.room_id, 'b1'))
        self.assertFalse(self.reviews.has_reviewed(other, 'b1'))

    def test_not_found(self):
        self.assertIsNone(self.reviews.get_review('0' * 32))
        self.assertIsNone(self.reviews.get_review('bad/id'))


try:
    from app import create_app
except ImportError:  # Flask/Pillow 미설치 환경
    create_app = None


@unittest.skipIf(create_app is None, 'Flask/Pillow not installed')
class ReviewRouteTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.db = FakeFirebase()
        self.room_id = RoomService(self.db).insert_room(parse_room(room_form(), 'owner_a'), ['a.png'])
        app = create_app(service_factory=lambda: RoomService(self.db),
                         review_service_factory=lambda: ReviewService(self.db))
        app.config.update(TESTING=True, ROOM_UPLOAD_FOLDER=tempfile.mkdtemp())
        self.client = app.test_client()

    def login(self, user_id):
        with self.client.session_transaction() as session:
            session['id'] = user_id

    def token(self, room_id=''):
        response = self.client.get('/reviews/register?room_id=' + room_id)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()

    @staticmethod
    def png():
        from PIL import Image
        data = io.BytesIO()
        Image.new('RGB', (8, 8), 'white').save(data, 'PNG')
        data.seek(0)
        return data, 'review.png'

    def test_login_required(self):
        response = self.client.get('/reviews/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response.location)

    def test_full_flow_with_photo(self):
        self.login('student_b')
        # 방 상세 페이지에 후기 쓰기 링크가 있고, 방이 미리 선택된 폼이 열린다.
        from tests.original_helpers import frontend_data
        detail = frontend_data(self.client.get(f'/rooms/{self.room_id}'))
        self.assertEqual(detail['review_register_url'], f'/reviews/register?room_id={self.room_id}')
        token = self.token(self.room_id)
        response = self.client.post('/reviews/register', data=dict(
            review_form(self.room_id), csrf_token=token, pictures=[self.png()]),
            content_type='multipart/form-data')
        self.assertEqual(response.status_code, 303)
        review_id = response.location.rsplit('/', 1)[-1]
        saved = self.db.store['reviews'][review_id]
        self.assertEqual(saved['reviewer_id'], 'student_b')
        self.assertEqual(len(saved['images']), 1)
        page = frontend_data(self.client.get(f'/reviews/{review_id}'))
        self.assertEqual(page['review']['title'], '남향이라 따뜻해요')
        self.assertEqual(page['review']['ratings']['light'], 5)
        listing = self.client.get(f'/reviews/?room_id={self.room_id}&format=json').json
        self.assertEqual(listing['average'], 4.0)
        self.assertEqual(self.client.get(f'/reviews/{review_id}?format=json').json['review']['rating'], 4)

    def test_owner_cannot_review_own_room(self):
        self.login('owner_a')
        self.assertNotIn('/reviews/register?room_id', self.client.get(f'/rooms/{self.room_id}').data.decode())
        # 내 방만 있으면 폼 대신 안내 문구가 나온다.
        from tests.original_helpers import frontend_data
        self.assertEqual(frontend_data(self.client.get('/reviews/register'))['rooms'], [])
        RoomService(self.db).insert_room(parse_room(room_form(title='남의 방'), 'owner_c'), ['c.png'])
        self.assertNotIn(f'value="{self.room_id}"', self.client.get('/reviews/register').data.decode())
        response = self.client.post('/reviews/register', data=dict(review_form(self.room_id),
                                                                     csrf_token=self.token()))
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('reviews', self.db.store)

    def test_one_review_per_room_and_csrf(self):
        self.login('student_b')
        token = self.token()
        self.assertEqual(self.client.post('/reviews/register', data=dict(review_form(self.room_id), csrf_token='bad')).status_code, 400)
        self.assertEqual(self.client.post('/reviews/register', data=dict(review_form(self.room_id), csrf_token=token)).status_code, 303)
        again = self.client.post('/reviews/register', data=dict(review_form(self.room_id), csrf_token=token))
        self.assertEqual(again.status_code, 400)
        self.assertIn('이미 후기를', again.data.decode())

    def test_pagination_and_missing(self):
        self.login('viewer')
        reviews = ReviewService(self.db)
        for n in range(5):
            reviews.insert_review(parse_review(review_form(self.room_id), f'user{n}'), [])
        self.assertEqual(self.client.get('/reviews/?format=json').json['page_count'], 2)
        self.assertEqual(len(self.client.get('/reviews/?page=2&format=json').json['reviews']), 1)
        self.assertEqual(self.client.get('/reviews/' + '0' * 32).status_code, 404)
        self.assertEqual(self.client.get('/reviews/not-an-id').status_code, 404)


if __name__ == '__main__':
    unittest.main()
