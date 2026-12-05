"""Cross-feature acceptance without real Firebase, mail or external services."""
import re
import tempfile
import unittest
from datetime import timedelta

from werkzeug.datastructures import MultiDict
from app import create_app
from services.atomic_store import RecordConflict
from services.favorite_service import FavoriteService
from services.handover_delivery import HandoverDeliveryService
from services.handover_service import HandoverService, parse_handover
from services.inquiry_service import seoul_today
from services.review_service import ReviewService, parse_review, normalize_review, summarize_reviews
from services.room_service import RoomService, parse_room, ValidationError
from services.user_service import UserService
from tests.original_helpers import frontend_data
from tests.test_room_backend import FakeFirebase, room_form
from tests.test_handover_backend import EtagFirebase, handover_form
from tests.test_review_backend import review_form


class RoomInsightsDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.db=FakeFirebase(); self.rooms=RoomService(self.db); self.reviews=ReviewService(self.db)
        self.handovers=HandoverService(self.db); self.delivery=HandoverDeliveryService(self.db)
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.app=create_app(lambda:self.rooms,lambda:UserService(self.db),lambda:self.reviews,lambda:self.handovers)
        self.app.config.update(TESTING=True,SECRET_KEY='insights-test',ROOM_UPLOAD_FOLDER=self.folder.name)
        self.clients={}
        for uid in ('owner','student','other'):
            client=self.app.test_client()
            with client.session_transaction() as session:session['id']=uid
            self.clients[uid]=client
        self.rid=self.rooms.insert_room(parse_room(room_form(),'owner'),['room.png'])
        self.day=(seoul_today()+timedelta(days=2)).isoformat()
        self.hid=self.new_item()

    def new_item(self):
        return self.handovers.insert_handover(parse_handover(handover_form(self.rid,
            available_until=(seoul_today()+timedelta(days=10)).isoformat()),'owner'),['desk.png'])

    def reserved(self):
        self.handovers.claim(self.hid,'student')
        return self.handovers.get_handover(self.hid)

    def action(self,uid,action,**values):
        client=self.clients[uid]
        client.get('/handover/'+self.hid)
        with client.session_transaction() as session:token=session['handover_csrf']
        form=dict(action=action,csrf_token=token,revision=self.handovers.get_handover(self.hid)['revision'])|values
        return client.post('/handover/'+self.hid+'/delivery?format=json',data=form)

    def agree(self):
        self.reserved()
        proposed=self.action('owner','propose',date=self.day,start_time='14:00',note='학교 정문에서 만나요')
        self.assertEqual(proposed.status_code,200,proposed.text)
        accepted=self.action('student','accept');self.assertEqual(accepted.status_code,200,accepted.text)

    def test_tags_round_trip_edit_and_existing_helpful_metadata(self):
        form=MultiDict(review_form(self.rid));form.setlist('tags',['quiet','sunny'])
        parsed=parse_review(form,'student');rid=self.reviews.insert_review(parsed,['old.png'])
        self.reviews.toggle_helpful(rid,'other')
        client=self.clients['student'];page=client.get('/reviews/'+rid+'/edit')
        self.assertIn('value="sunny" checked',page.text)
        token=re.search(r'name="csrf_token" value="([^"]+)"',page.text)[1]
        form.setlist('tags',['uphill','convenient']);form['csrf_token']=token
        self.assertEqual(client.post('/reviews/'+rid+'/edit',data=form).status_code,303)
        record=self.reviews.get_review(rid)
        self.assertEqual(record['tags'],['uphill','convenient']);self.assertEqual(record['helpful'],['other'])
        self.assertEqual(record['images'],['old.png']);self.assertEqual(record['room_id'],self.rid)

    def test_unknown_and_excessive_tags_are_rejected(self):
        for tags in [['invented'],['quiet','sunny','convenient','spacious','uphill','cold']]:
            form=MultiDict(review_form(self.rid));form.setlist('tags',tags)
            with self.assertRaises(ValidationError):parse_review(form,'student')

    def test_summary_excludes_handover_and_missing_scores(self):
        one=normalize_review('1'*32,dict(kind='room',room_id=self.rid,rating=4,ratings={'light':5},tags=['quiet','quiet']))
        two=normalize_review('2'*32,dict(kind='room',room_id=self.rid,rating=2,ratings={'noise':3},tags={'0':'sunny'}))
        summary=summarize_reviews([one,two,dict(kind='handover',rating=1,ratings={'light':1})])
        self.assertEqual((summary['count'],summary['average']),(2,3.0))
        self.assertEqual(summary['ratings']['light'],dict(average=5.0,count=1))
        self.assertEqual(summary['ratings']['safety'],dict(average=None,count=0))
        self.assertEqual({t['id']:t['count'] for t in summary['tags']},{'quiet':1,'sunny':1})

    def test_summary_is_for_all_reviews_not_current_page(self):
        for i in range(8):self.reviews.insert_review(parse_review(review_form(self.rid,rating='4'),'student'+str(i)),[])
        data=self.clients['student'].get('/reviews/?room_id='+self.rid+'&format=json').json
        self.assertEqual(len(data['reviews']),6);self.assertEqual(data['summary']['count'],8)
        self.assertEqual(data['summary']['average'],4.0)

    def test_map_payload_has_account_favorites_and_only_room_review_scores(self):
        FavoriteService(self.db).set_saved('student',self.rid,True)
        self.reviews.insert_review(parse_review(review_form(self.rid),'student'),[])
        self.reviews.insert_review(dict(kind='handover',handover_id=self.hid,rating=1,reviewer_id='student'),[])
        data=frontend_data(self.clients['student'].get('/rooms/'))
        self.assertEqual(data['favorite_ids'],[self.rid]);self.assertEqual(data['review_summaries'][self.rid]['count'],1)
        self.assertEqual(frontend_data(self.clients['other'].get('/rooms/'))['favorite_ids'],[])
        self.assertEqual(frontend_data(self.clients['student'].get('/rooms/'+self.rid))['review_summary']['average'],4.0)

    def test_both_participants_must_confirm_and_cannot_reclaim_completed_item(self):
        self.agree()
        one=self.action('owner','complete');self.assertEqual(one.json['handover']['status'],'reserved')
        self.assertEqual(self.action('owner','complete').status_code,200)
        self.assertEqual(self.action('student','cancel').status_code,409)
        two=self.action('student','complete');self.assertEqual(two.json['handover']['status'],'completed')
        self.assertEqual(self.action('student','complete').status_code,200)
        self.assertIn('전달이 완료된 물건',self.clients['other'].get('/handover/'+self.hid).text)
        with self.assertRaises(ValidationError):self.handovers.claim(self.hid,'other')
        self.assertEqual(self.handovers.list_handovers(status='completed')[0]['handover_id'],self.hid)
        self.assertEqual(self.clients['student'].get('/reviews/register?handover_id='+self.hid).status_code,200)

    def test_cancel_reopens_and_keeps_private_reservation_history(self):
        self.reserved();self.action('owner','propose',date=self.day,start_time='14:00',note='private memo')
        response=self.action('student','cancel');self.assertEqual(response.status_code,200,response.text)
        item=self.handovers.get_handover(self.hid)
        self.assertEqual((item['status'],item['receiver_id'],item['pickup']),('available','',{}))
        self.assertEqual(self.db.store['handovers'][self.hid]['reservation_history'][0]['receiver_id'],'student')
        self.handovers.claim(self.hid,'other')
        self.assertEqual(self.action('student','propose',date=self.day,start_time='14:00').status_code,403)
        self.assertEqual(self.clients['student'].get('/reviews/register?handover_id='+self.hid).status_code,403)
        self.assertNotIn('private memo',self.clients['other'].get('/handover/'+self.hid+'?format=json').text)

    def test_stale_proposal_self_acceptance_and_csrf(self):
        self.reserved();self.action('owner','propose',date=self.day,start_time='14:00')
        old=self.handovers.get_handover(self.hid)['revision']
        self.action('owner','propose',date=self.day,start_time='16:00')
        self.assertEqual(self.action('student','accept',revision=old).status_code,409)
        self.assertEqual(self.action('owner','accept').status_code,403)
        self.assertEqual(self.action('other','cancel').status_code,403)
        self.assertEqual(self.action('student','accept',csrf_token='bad').status_code,400)
        self.assertEqual(self.handovers.get_handover(self.hid)['pickup']['status'],'proposed')

    def test_invalid_pickup_and_completion_before_agreement(self):
        self.reserved()
        for values in [dict(start_time='14:15'),dict(date='2000-01-01'),dict(note='x'*201),
                       dict(date=(seoul_today()+timedelta(days=20)).isoformat())]:
            self.assertEqual(self.action('owner','propose',**(dict(date=self.day,start_time='14:00')|values)).status_code,400)
        self.assertEqual(self.action('student','complete').status_code,400)

    def test_private_pickup_never_leaks_in_room_review_or_listing_payload(self):
        self.agree()
        self.reviews.insert_review(dict(kind='handover',handover_id=self.hid,reviewer_id='student',
            rating=4,title='좋아요',pros='감사합니다'),[])
        for url in ['/handover/'+self.hid+'?format=json','/handover/?format=json','/reviews/?format=json','/rooms/'+self.rid]:
            response=self.clients['other'].get(url)
            self.assertEqual(response.status_code,200,response.text)
            self.assertNotIn('학교 정문에서 만나요',response.text);self.assertNotIn('reservation_history',response.text)
        participant=self.clients['student'].get('/handover/'+self.hid+'?format=json')
        self.assertEqual(participant.json['handover']['pickup']['note'],'학교 정문에서 만나요')

    def test_atomic_retry_rejects_changed_reservation(self):
        db=EtagFirebase();service=HandoverService(db);delivery=HandoverDeliveryService(db)
        hid=service.insert_handover(parse_handover(handover_form(self.rid),'owner'),[])
        item=service.claim(hid,'student');old=item['revision']
        db.before_save=lambda:delivery.transition(hid,'student','cancel',old)
        with self.assertRaises(RecordConflict):delivery.transition(hid,'owner','propose',old,self.day,'14:00')
        self.assertEqual(service.get_handover(hid)['status'],'available')
        self.assertEqual(set(db.store),{'handovers'})
