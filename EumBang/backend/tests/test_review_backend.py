"""실제 Firebase 없이 A 담당자의 거주 후기 로직을 검증한다."""
import io
import re
import unittest

from services.handover_service import HandoverService
from services.review_service import ReviewService, parse_review
from services.room_service import RoomService, ValidationError, parse_room
from tests.test_handover_backend import PyrebaseLikeFirebase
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

    def test_update_delete_and_helpful_with_pyrebase_paths(self):
        # 실제 pyrebase처럼 경로가 초기화되는 DB에서도 기록 전체가 제자리에 저장되는지 확인
        db = PyrebaseLikeFirebase()
        reviews = ReviewService(db)
        review_id = reviews.insert_review(parse_review(review_form(self.room_id), 'student_b'), ['x.png'])
        self.assertEqual(reviews.toggle_helpful(review_id, 'viewer'), (True, 1))
        self.assertEqual(reviews.toggle_helpful(review_id, 'other'), (True, 2))
        self.assertEqual(reviews.toggle_helpful(review_id, 'viewer'), (False, 1))
        reviews.update_review(review_id, parse_review(review_form(self.room_id, title='고친 제목', rating='2'),
                                                      'student_b'), ['y.png'])
        saved = db.store['reviews'][review_id]
        self.assertEqual(set(db.store), {'reviews'})          # 루트에 엉뚱한 값이 생기지 않음
        self.assertEqual(saved['title'], '고친 제목')
        self.assertEqual(saved['reviewer_id'], 'student_b')
        self.assertEqual(saved['helpful'], {'other': True})   # 수정해도 도움돼요 기록 유지
        self.assertNotIn('period_label', saved)               # 화면용 값은 저장하지 않음
        self.assertEqual(reviews.delete_review(review_id), ['y.png'])
        self.assertIsNone(reviews.get_review(review_id))

    def test_sort(self):
        low = self.reviews.insert_review(parse_review(review_form(self.room_id, rating='2'), 'a'), [])
        high = self.reviews.insert_review(parse_review(review_form(self.room_id, rating='5'), 'b'), [])
        self.reviews.toggle_helpful(low, 'c')
        self.assertEqual(self.reviews.list_reviews(sort='score')[0]['review_id'], high)
        self.assertEqual(self.reviews.list_reviews(sort='helpful')[0]['review_id'], low)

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
                         review_service_factory=lambda: ReviewService(self.db),
                         handover_service_factory=lambda: HandoverService(self.db))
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
        page = self.client.get(f'/reviews/{review_id}').data.decode()
        self.assertIn('남향이라 따뜻해요', page)
        self.assertIn('<div>채광<br><b>5</b>', page)
        listing = self.client.get(f'/reviews/?room_id={self.room_id}').data.decode()
        self.assertIn('★ 4.0', listing)
        self.assertEqual(self.client.get(f'/reviews/{review_id}?format=json').json['review']['rating'], 4)

    def test_owner_cannot_review_own_room(self):
        self.login('owner_a')
        self.assertNotIn('/reviews/register?room_id', self.client.get(f'/rooms/{self.room_id}').data.decode())
        # 내 방만 있으면 폼 대신 안내 문구가 나온다.
        from tests.original_helpers import frontend_data
        self.assertIn('후기를 남길 수 있는 방이 아직 없어요', self.client.get('/reviews/register').text)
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

    def write(self, user='student_b', **changes):
        self.login(user)
        response = self.client.post('/reviews/register', data=dict(
            review_form(self.room_id, **changes), csrf_token=self.token(self.room_id), pictures=[self.png()]),
            content_type='multipart/form-data')
        self.assertEqual(response.status_code, 303)
        return response.location.rsplit('/', 1)[-1]

    def csrf(self):
        with self.client.session_transaction() as session:
            return session['review_csrf']

    def test_edit_review(self):
        review_id = self.write()
        old_image = self.db.store['reviews'][review_id]['images'][0]
        form = self.client.get(f'/reviews/{review_id}/edit').data.decode()
        self.assertIn('value="남향이라 따뜻해요"', form)
        self.assertIn('수정 완료', form)
        response = self.client.post(f'/reviews/{review_id}/edit', data=dict(
            review_form(self.room_id, title='겨울에도 따뜻해요', room_id='0' * 32), csrf_token=self.csrf(),
            remove_image=[old_image], pictures=[self.png()]), content_type='multipart/form-data')
        self.assertEqual(response.status_code, 303)
        saved = self.db.store['reviews'][review_id]
        self.assertEqual(saved['title'], '겨울에도 따뜻해요')
        self.assertEqual(saved['room_id'], self.room_id)      # 방은 바꿀 수 없음
        self.assertEqual(len(saved['images']), 1)
        self.assertNotEqual(saved['images'][0], old_image)
        self.assertIn('후기를 수정했어요', self.client.get(response.location).data.decode())

    def test_only_writer_can_edit_or_delete(self):
        review_id = self.write()
        self.login('viewer')
        self.assertEqual(self.client.get(f'/reviews/{review_id}/edit').status_code, 403)
        page = self.client.get(f'/reviews/{review_id}').data.decode()
        self.assertNotIn('/edit', page)
        response = self.client.post(f'/reviews/{review_id}/delete', data={'csrf_token': self.csrf()})
        self.assertEqual(response.status_code, 403)
        self.assertIn(review_id, self.db.store['reviews'])

    def test_delete_review(self):
        review_id = self.write()
        self.assertEqual(self.client.post(f'/reviews/{review_id}/delete', data={'csrf_token': 'bad'}).status_code, 400)
        response = self.client.post(f'/reviews/{review_id}/delete', data={'csrf_token': self.csrf()})
        self.assertEqual(response.status_code, 303)
        self.assertIsNone(self.db.store['reviews'][review_id])
        self.assertEqual(self.client.get(f'/reviews/{review_id}').status_code, 404)

    def test_helpful(self):
        review_id = self.write()
        mine = self.client.post(f'/reviews/{review_id}/helpful', data={'csrf_token': self.csrf()})
        self.assertEqual(mine.status_code, 403)                # 내 후기에는 못 누름
        self.login('viewer')
        self.client.get(f'/reviews/{review_id}')
        first = self.client.post(f'/reviews/{review_id}/helpful', data={'csrf_token': self.csrf()})
        self.assertEqual(first.json, {'ok': True, 'on': True, 'count': 1})
        self.assertIn('aria-pressed="true"', self.client.get(f'/reviews/{review_id}').data.decode())
        second = self.client.post(f'/reviews/{review_id}/helpful', data={'csrf_token': self.csrf()})
        self.assertEqual(second.json['count'], 0)

    def test_list_sort_and_empty(self):
        self.login('viewer')
        self.assertIn('아직 후기가 없어요', self.client.get('/reviews/').data.decode())
        self.write(rating='2')
        self.assertEqual(self.client.get('/reviews/?sort=score&format=json').json['sort'], 'score')
        self.assertEqual(self.client.get('/reviews/?sort=bad&format=json').json['sort'], 'new')

    def make_claimed_handover(self, receiver='student_b'):
        from services.handover_service import parse_handover
        handovers = HandoverService(self.db)
        hid = handovers.insert_handover(parse_handover({'room_id': self.room_id, 'item': '1인용 책상',
                                                         'condition': 'good', 'price': '0'}, 'owner_a'), ['d.png'])
        handovers.claim(hid, receiver)
        return hid

    def test_handover_review_flow(self):
        hid = self.make_claimed_handover()
        self.login('student_b')
        detail = self.client.get(f'/handover/{hid}').data.decode()
        self.assertIn(f'/reviews/register?handover_id={hid}', detail)
        form = self.client.get(f'/reviews/register?handover_id={hid}').data.decode()
        self.assertIn('물려주기 후기 쓰기', form)
        self.assertIn('1인용 책상', form)
        self.assertNotIn('name="period"', form)                 # 거주 기간·항목 별점 없음
        response = self.client.post('/reviews/register', data={
            'handover_id': hid, 'title': '공부할 자리가 생겼어요', 'pros': '서랍까지 멀쩡해요.',
            'cons': '', 'rating': '5', 'csrf_token': self.csrf()})
        self.assertEqual(response.status_code, 303)
        review_id = response.location.rsplit('/', 1)[-1]
        saved = self.db.store['reviews'][review_id]
        self.assertEqual((saved['kind'], saved['handover_id']), ('handover', hid))
        page = self.client.get(f'/reviews/{review_id}').data.decode()
        self.assertIn('물려주기 후기', page)
        self.assertIn('물려받은 물건', page)
        self.assertNotIn('항목별 평가', page)
        # 같은 물건에 다시 쓰려고 하면 내가 쓴 후기로 보낸다.
        again = self.client.get(f'/reviews/register?handover_id={hid}')
        self.assertEqual(again.status_code, 302)
        self.assertIn(review_id, again.location)
        # 목록 거르기
        self.write('student_c')
        self.assertEqual(len(self.client.get('/reviews/?kind=handover&format=json').json['reviews']), 1)
        self.assertEqual(len(self.client.get('/reviews/?kind=room&format=json').json['reviews']), 1)
        self.assertEqual(len(self.client.get('/reviews/?format=json').json['reviews']), 2)
        listing = self.client.get('/reviews/?kind=handover').data.decode()
        self.assertIn('class="tg pe">물려주기 후기', listing)
        # 수정도 된다. (물건은 그대로)
        self.login('student_b')
        response = self.client.post(f'/reviews/{review_id}/edit', data={
            'title': '책상 최고', 'pros': '튼튼해요.', 'rating': '4', 'csrf_token': self.csrf()})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.db.store['reviews'][review_id]['title'], '책상 최고')
        self.assertEqual(self.db.store['reviews'][review_id]['handover_id'], hid)

    def test_only_receiver_can_review_handover(self):
        hid = self.make_claimed_handover('student_b')
        self.login('someone_else')
        self.assertEqual(self.client.get(f'/reviews/register?handover_id={hid}').status_code, 403)
        self.login('owner_a')
        self.assertEqual(self.client.get(f'/reviews/register?handover_id={hid}').status_code, 403)
        self.assertNotIn('reviews', self.db.store)

    def test_pagination_and_missing(self):
        self.login('viewer')
        reviews = ReviewService(self.db)
        for n in range(7):   # 한 페이지에 6개(2열 × 3줄)
            reviews.insert_review(parse_review(review_form(self.room_id), f'user{n}'), [])
        self.assertEqual(self.client.get('/reviews/?format=json').json['page_count'], 2)
        self.assertEqual(len(self.client.get('/reviews/?page=2&format=json').json['reviews']), 1)
        self.assertEqual(self.client.get('/reviews/' + '0' * 32).status_code, 404)
        self.assertEqual(self.client.get('/reviews/not-an-id').status_code, 404)
        # 후기 화면의 오류 안내는 '후기 목록으로' 돌려보낸다.
        self.assertIn('후기 목록으로 돌아가기', self.client.get('/reviews/' + '0' * 32).data.decode())
        # 없는 주소는 Flask 기본 영어 화면 대신 이음방 안내 화면
        missing = self.client.get('/no-such-page')
        self.assertEqual(missing.status_code, 404)
        self.assertIn('찾는 페이지가 없어요', missing.data.decode())


if __name__ == '__main__':
    unittest.main()
