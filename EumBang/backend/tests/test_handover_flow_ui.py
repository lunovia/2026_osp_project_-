"""Recipient-facing transaction screens and simultaneous reservation safety."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from services.handover_service import HandoverService
from services.room_service import ValidationError
from tests import test_room_insights_delivery as fixtures


class HandoverFlowTests(unittest.TestCase):
    setUp = fixtures.RoomInsightsDeliveryTests.setUp
    new_item = fixtures.RoomInsightsDeliveryTests.new_item
    reserved = fixtures.RoomInsightsDeliveryTests.reserved
    action = fixtures.RoomInsightsDeliveryTests.action
    agree = fixtures.RoomInsightsDeliveryTests.agree

    def test_available_screen_explains_full_process_to_recipient(self):
        response = self.clients['student'].get('/handover/' + self.hid)
        self.assertEqual(response.status_code, 200)
        for text in ('받을게요 예약', '수령 일정 합의', '각자 전달·수령 확인', '전달 완료'):
            self.assertIn(text, response.text)
        self.assertNotIn('전달 메모', response.text)

    def test_personal_lists_filter_before_pagination_and_preserve_status(self):
        self.reserved()
        second = self.new_item()
        self.handovers.claim(second, 'other')
        client = self.clients['student']
        response = client.get('/handover/?scope=receiving&status=reserved&format=json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['total'], 1)
        self.assertEqual(response.json['handovers'][0]['handover_id'], self.hid)
        self.assertEqual(self.clients['owner'].get('/handover/?scope=giving&format=json').json['total'], 2)
        self.assertEqual(client.get('/handover/?scope=giving&format=json').json['total'], 0)
        self.assertEqual(client.get('/handover/?scope=invalid').status_code, 400)
        page = client.get('/handover/?scope=receiving').text
        self.assertIn('scope=receiving', page)
        self.assertIn('전달 일정 정하기', page)

    def test_completed_screen_keeps_agreement_and_two_receipts_without_actions(self):
        self.agree()
        self.action('student', 'complete')
        waiting = self.clients['student'].get('/handover/' + self.hid)
        self.assertIn('수령 확인 완료', waiting.text)
        self.assertIn('확인 대기', waiting.text)
        self.assertIn('class="next" aria-current="step"><span>3</span>각자 전달·수령 확인', waiting.text)
        self.action('owner', 'complete')
        response = self.clients['student'].get('/handover/' + self.hid)
        self.assertEqual(response.status_code, 200)
        for text in ('두 학생 모두 확인했어요', '전달 확인 완료', '수령 확인 완료', self.day):
            self.assertIn(text, response.text)
        self.assertNotIn('name="action"', response.text)
        outsider = self.clients['other'].get('/handover/' + self.hid)
        self.assertNotIn('학교 정문에서 만나요', outsider.text)
        self.assertNotIn('전달 확인 현황', outsider.text)

    def test_simultaneous_memory_claims_have_one_winner(self):
        barrier = Barrier(2)
        def claim(uid):
            barrier.wait(timeout=5)
            try:
                return HandoverService(self.db).claim(self.hid, uid)['receiver_id']
            except ValidationError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(claim, ('student', 'other')))
        winners = [uid for uid in outcomes if uid]
        self.assertEqual(len(winners), 1)
        self.assertEqual(self.handovers.get_handover(self.hid)['receiver_id'], winners[0])

    def test_late_json_claim_returns_an_error_not_a_detail_page(self):
        self.reserved()
        client = self.clients['other']
        client.get('/handover/' + self.hid)
        with client.session_transaction() as session:
            token = session['handover_csrf']
        response = client.post('/handover/' + self.hid + '/claim?format=json',
                               data={'csrf_token': token})
        self.assertEqual(response.status_code, 400)
        self.assertIn('이미 다른 학생', response.json['error'])
        self.assertEqual(self.handovers.get_handover(self.hid)['receiver_id'], 'student')
