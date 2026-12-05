import io
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from PIL import Image
from werkzeug.datastructures import MultiDict

from app import create_app
from services.atomic_store import RecordConflict
from services.atomic_store import atomic_update
from services.favorite_service import FavoriteService
from services.inquiry_service import InquiryService, parse_inquiry, TIME_SLOTS, seoul_today
from services.room_service import RoomService, parse_room
from services.user_service import UserService
from services.visit_service import VisitService
from tests.original_helpers import frontend_data
from tests.test_room_backend import FakeFirebase, room_form
from tests.test_handover_backend import PyrebaseLikeFirebase


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        self.db = FakeFirebase(); self.rooms = RoomService(self.db); self.users = UserService(self.db)
        self.app = self.build_app()
        for uid in ('owner', 'student', 'other'):
            self.users.create_user(dict(id=uid, pw='Password123!', nickname=uid, email=uid+'@ewha.ac.kr', purpose='both'))
        self.clients = {uid:self.login(uid) for uid in ('owner','student','other')}
        image = Image.new('RGB', (12,12), 'green'); image.save(Path(self.folder.name)/'old.png')
        self.rid = self.new_room()

    def build_app(self):
        app = create_app(lambda:self.rooms, lambda:self.users)
        app.config.update(TESTING=True,SECRET_KEY='dashboard-test',ROOM_UPLOAD_FOLDER=self.folder.name)
        return app

    def login(self, uid, app=None):
        client=(app or self.app).test_client()
        page=client.get('/login')
        token=re.search(rb'name="csrf_token" value="([^"]+)"',page.data)[1].decode()
        self.assertEqual(client.post('/login',data=dict(id=uid,pw='Password123!',csrf_token=token)).status_code,302)
        return client

    def new_room(self, owner='owner', **changes):
        return self.rooms.insert_room(parse_room(room_form(**changes),owner),['old.png'])

    def token(self, uid='owner'):
        return self.clients[uid].get('/rooms/mine?format=json').json['csrf_token']

    def edit_data(self, **changes):
        return dict(room_form(),revision=self.rooms.get_room(self.rid)['revision'],csrf_token=self.token()) | changes

    def set_status(self, status, uid='owner', revision=None):
        return self.clients[uid].post('/rooms/'+self.rid+'/status?format=json',data=dict(
            status=status,csrf_token=self.token(uid),revision=revision or self.rooms.get_room(self.rid)['revision']))

    def favorite(self, rid=None, uid='student', saved='1'):
        return self.clients[uid].post('/favorites/'+(rid or self.rid)+'?format=json',data=dict(
            saved=saved,csrf_token=self.token(uid)))

    def visit(self, sender='student', rid=None, days=2):
        rid=rid or self.rid; client=self.clients[sender]
        page=frontend_data(client.get('/inquiries/new?room_id='+rid))
        form=dict(type='visit',date=(seoul_today()+timedelta(days=days)).isoformat(),time=TIME_SLOTS[1],
                  room_id=rid,csrf_token=page['csrf_token'],request_id=page['request_id'])
        result=client.post('/inquiries/',data=form)
        self.assertEqual(result.status_code,201,result.text)
        return result.json['inquiry_id'],form['date']

    def action(self,iid,uid,action,**values):
        client=self.clients[uid]; token=client.get('/inquiries/?format=json').json['csrf_token']
        if action == 'accept' and 'revision' not in values:
            record=client.get('/inquiries/'+iid).json.get('inquiry', {})
            values['revision']=record.get('visit', {}).get('revision', '')
        return client.post('/inquiries/'+iid+'/visit?format=json',data=dict(action=action,csrf_token=token)|values)

    def test_dashboard_templates_and_owner_isolation(self):
        foreign=self.new_room('other',title='남의 방')
        payload=self.clients['owner'].get('/rooms/mine?format=json').json
        self.assertEqual([r['room_id'] for r in payload['rooms']],[self.rid])
        for url in ['/rooms/mine','/rooms/'+self.rid+'/edit','/favorites/']:
            response=self.clients['owner'].get(url); self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.clients['student'].get('/rooms/'+self.rid+'/edit').status_code,403)
        self.assertEqual(self.clients['owner'].get('/rooms/'+foreign+'/edit').status_code,403)
        self.assertEqual(self.app.test_client().get('/rooms/mine?format=json').status_code,401)

    def test_edit_retains_identity_unknown_metadata_and_existing_photos(self):
        raw=self.db.store['rooms'][self.rid]; created=raw['created_at']; raw['legacy_metadata']='preserve'
        response=self.clients['owner'].post('/rooms/'+self.rid+'/edit?format=json',data=self.edit_data(
            title='수정한 방',owner_id='other',latitude='',longitude='',maintenance_fee='7'))
        self.assertEqual(response.status_code,200,response.text)
        room=self.rooms.get_room(self.rid)
        self.assertEqual((room['title'],room['owner_id'],room['created_at']),('수정한 방','owner',created))
        self.assertEqual(room['legacy_metadata'],'preserve'); self.assertEqual(room['images'],['old.png'])
        self.assertIsNone(room['latitude']); self.assertEqual(room['maintenance_fee'],70000)

    def test_photo_replacement_keeps_old_file_and_serves_new_file(self):
        image=io.BytesIO();Image.new('RGB',(12,12),'blue').save(image,'PNG');image.seek(0)
        response=self.clients['owner'].post('/rooms/'+self.rid+'/edit?format=json',data=self.edit_data(
            remove_image=['old.png'],pictures=(image,'new.png')))
        self.assertEqual(response.status_code,200,response.text)
        names=self.rooms.get_room(self.rid)['images'];self.assertEqual(len(names),1);self.assertNotEqual(names[0],'old.png')
        self.assertTrue((Path(self.folder.name)/'old.png').is_file())
        with self.clients['student'].get('/rooms/photos/'+names[0]) as response:self.assertEqual(response.status_code,200)

    def test_stale_revision_and_csrf_cannot_overwrite_room(self):
        old=self.rooms.get_room(self.rid)['revision']
        self.assertEqual(self.set_status('closed').status_code,200)
        result=self.clients['owner'].post('/rooms/'+self.rid+'/edit?format=json',data=self.edit_data(revision=old,title='stale'))
        self.assertEqual(result.status_code,409)
        self.assertNotEqual(self.rooms.get_room(self.rid)['title'],'stale')
        self.assertEqual(self.clients['owner'].post('/rooms/'+self.rid+'/status?format=json',data=dict(status='available',revision=old,csrf_token='bad')).status_code,400)
        self.assertEqual(self.set_status('available','student').status_code,403)

    def test_closure_hides_search_preserves_links_and_can_reopen(self):
        self.favorite()
        self.assertEqual(self.set_status('closed').status_code,200)
        self.assertEqual(self.clients['student'].get('/rooms/?format=json').json['total'],0)
        self.assertEqual(self.clients['student'].get('/rooms/'+self.rid).status_code,200)
        self.assertEqual(self.clients['student'].get('/favorites/?format=json').json['rooms'][0]['status'],'closed')
        self.assertEqual(self.clients['student'].get('/inquiries/new?room_id='+self.rid).status_code,400)
        self.assertEqual(self.set_status('available').status_code,200)
        self.assertEqual(self.clients['student'].get('/rooms/?format=json').json['total'],1)

    def test_validation_does_not_change_room_or_delete_photo(self):
        for changes in [dict(monthly_rent='-1'),dict(remove_image=['../someone.png']),dict(remove_image=['old.png'])]:
            with self.subTest(changes=changes):
                response=self.clients['owner'].post('/rooms/'+self.rid+'/edit?format=json',data=self.edit_data(**changes))
                self.assertEqual(response.status_code,400)
                self.assertEqual(self.rooms.get_room(self.rid)['images'],['old.png'])
                self.assertTrue((Path(self.folder.name)/'old.png').exists())

    def test_favorites_sync_between_sessions_and_are_private(self):
        self.assertEqual(self.favorite().status_code,200);self.favorite()
        another_device=self.login('student',self.build_app())
        self.assertEqual(another_device.get('/favorites/?format=json').json['rooms'][0]['room_id'],self.rid)
        self.assertEqual(self.clients['other'].get('/favorites/?format=json').json['rooms'],[])
        detail=frontend_data(another_device.get('/rooms/'+self.rid));self.assertTrue(detail['is_favorite'])
        self.favorite(saved='0');self.assertEqual(another_device.get('/favorites/?format=json').json['rooms'],[])

    def test_compare_two_or_three_favorites_including_closed_rooms(self):
        second=self.new_room(title='두 번째 방',monthly_rent='55');third=self.new_room(title='세 번째 방')
        for rid in [self.rid,second,third]:self.favorite(rid)
        self.set_status('closed')
        query='&'.join('id='+rid for rid in [self.rid,second,third])
        result=self.clients['student'].get('/rooms/compare?'+query)
        self.assertEqual(result.status_code,200,result.text);self.assertIn('월 예상 비용',result.text);self.assertIn('모집 마감',result.text)
        self.assertEqual(len(self.clients['student'].get('/rooms/compare?format=json&'+query).json['rooms']),3)
        self.assertEqual(self.clients['other'].get('/rooms/compare?format=json&'+query).status_code,400)
        self.assertEqual(self.clients['student'].get('/rooms/compare?format=json&id='+self.rid).status_code,400)

    def test_legacy_favorites_import_is_idempotent_and_account_scoped(self):
        form=dict(room_id=[self.rid,'0'*32],csrf_token=self.token('student'))
        for _ in range(2):self.assertEqual(self.clients['student'].post('/favorites/import?format=json',data=form).status_code,200)
        self.assertEqual(FavoriteService(self.db).ids('student'),[self.rid])
        self.assertEqual(FavoriteService(self.db).ids('owner'),[])
        self.assertEqual(self.clients['student'].post('/favorites/'+self.rid+'?format=json',data=dict(saved='1',csrf_token='bad')).status_code,400)

    def test_confirm_reject_cancel_and_participant_permissions(self):
        iid,day=self.visit()
        self.assertEqual(self.action(iid,'student','confirm',date=day,start_time='14:00').status_code,403)
        self.assertEqual(self.action(iid,'other','confirm',date=day,start_time='14:00').status_code,404)
        response=self.action(iid,'owner','confirm',date=day,start_time='14:00',duration_minutes='30')
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json['visit']['status'],'confirmed')
        self.assertEqual(self.action(iid,'owner','confirm').status_code,200)
        self.assertEqual(self.action(iid,'student','cancel').json['visit']['status'],'cancelled')
        iid,day=self.visit();self.assertEqual(self.action(iid,'owner','reject').json['visit']['status'],'rejected')
        self.assertEqual(self.action(iid,'student','accept').status_code,409)

    def test_owner_proposal_requires_student_acceptance(self):
        iid,day=self.visit();new_day=(seoul_today()+timedelta(days=3)).isoformat()
        response=self.action(iid,'owner','propose',date=new_day,start_time='18:00',duration_minutes='60')
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json['visit']['status'],'proposed')
        self.assertEqual(self.action(iid,'owner','accept').status_code,403)
        response=self.action(iid,'student','accept');self.assertEqual(response.status_code,200,response.text)
        self.assertEqual((response.json['visit']['status'],response.json['visit']['date']),('confirmed',new_day))
        record=self.clients['student'].get('/inquiries/'+iid).json['inquiry']
        self.assertEqual(record['date'],day);self.assertEqual(record['visit']['start_time'],'18:00')

    def test_confirmed_intervals_overlap_across_owner_rooms_and_cancel_frees_slot(self):
        one,day=self.visit();two,_=self.visit('other',self.new_room())
        self.assertEqual(self.action(one,'owner','confirm',date=day,start_time='14:00',duration_minutes='60').status_code,200)
        self.assertEqual(self.action(two,'owner','confirm',date=day,start_time='14:30',duration_minutes='30').status_code,409)
        self.assertEqual(self.action(one,'student','cancel').status_code,200)
        self.assertEqual(self.action(two,'owner','confirm',date=day,start_time='14:30',duration_minutes='30').status_code,200)

    def test_stale_proposal_cannot_be_accepted_as_a_different_time(self):
        iid,day=self.visit()
        old=self.action(iid,'owner','propose',date=day,start_time='14:00').json['visit']['revision']
        self.action(iid,'owner','propose',date=day,start_time='16:00')
        self.assertEqual(self.action(iid,'student','accept',revision=old).status_code,409)
        current=self.clients['student'].get('/inquiries/'+iid).json['inquiry']['visit']
        self.assertEqual((current['status'],current['start_time']),('proposed','16:00'))
        self.assertEqual(self.action(iid,'student','accept').json['visit']['status'],'confirmed')

    def test_adjacent_appointments_are_allowed(self):
        one,day=self.visit();two,_=self.visit('other')
        for iid,start in [(one,'14:00'),(two,'14:30')]:
            self.assertEqual(self.action(iid,'owner','confirm',date=day,start_time=start,duration_minutes='30').status_code,200)

    def test_invalid_times_csrf_closed_room_and_question_requests(self):
        iid,day=self.visit()
        for values in [dict(start_time='14:15'),dict(start_time='23:00'),dict(duration_minutes='45'),dict(date='2001-01-01')]:
            with self.subTest(values=values):
                self.assertEqual(self.action(iid,'owner','confirm',**(dict(date=day,start_time='14:00')|values)).status_code,400)
        self.assertEqual(self.action(iid,'owner','confirm',date=day,start_time='18:00').status_code,400)
        self.assertEqual(self.clients['owner'].post('/inquiries/'+iid+'/visit',data=dict(action='confirm',csrf_token='bad')).status_code,400)
        self.set_status('closed')
        self.assertEqual(self.action(iid,'owner','confirm',date=day,start_time='14:00').status_code,409)
        self.assertEqual(self.action(iid,'student','cancel').status_code,200)

    def test_simultaneous_confirmations_only_reserve_one(self):
        one,day=self.visit();two,_=self.visit('other')
        def confirm(iid):
            try:return VisitService(self.db).transition(iid,'owner','confirm',day,'15:00','60')['status']
            except RecordConflict:return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(confirm,[one,two]))
        self.assertEqual(sorted(results),['confirmed','conflict'])

    def test_room_mutation_and_favorites_preserve_pyrebase_paths(self):
        db=PyrebaseLikeFirebase();rooms=RoomService(db);rid=rooms.insert_room(parse_room(room_form(),'owner'),['photo.png'])
        room=rooms.get_room(rid);rooms.update_owned(rid,'owner',room['revision'],status='closed')
        FavoriteService(db).set_saved('student',rid,True)
        self.assertEqual(set(db.store),{'rooms','favorites'});self.assertEqual(rooms.get_room(rid)['status'],'closed')


class AtomicRetryTests(unittest.TestCase):
    def test_etag_conflict_reloads_and_preserves_concurrent_changes(self):
        class Database(FakeFirebase):
            def __init__(self, store=None, path=(), control=None):
                super().__init__(store,path);self.control={} if control is None else control
            def child(self,key):return Database(self.store,(*self.path,key),self.control)
            def get_etag(self):return {'ETag':str(self.control.get('version',0)),'value':self.get().val()}
            def conditional_set(self,data,etag):
                if not self.control.get('raced'):
                    self.control.update(raced=True,version=1)
                    self.set({'other':{'status':'confirmed'}})
                    return {'ETag':'1','value':self.get().val()}
                self.set(data);return data
        db=Database()
        def add(old):return dict(old or {},mine={'status':'confirmed'})
        result=atomic_update(db,('visit_calendars','owner'),add)
        self.assertEqual(set(result),{'other','mine'})
        self.assertEqual(set(db.store),{'visit_calendars'})

    def test_persistent_etag_conflict_never_overwrites(self):
        class Database(FakeFirebase):
            def child(self,key):return Database(self.store,(*self.path,key))
            def get_etag(self):return {'ETag':'old','value':self.get().val()}
            def conditional_set(self,data,etag):return {'ETag':'new','value':self.get().val()}
        db=Database({'visit_calendars':{'owner':{'preserved':True}}})
        with self.assertRaises(RecordConflict):atomic_update(db,('visit_calendars','owner'),lambda old:dict(old,new=True))
        self.assertEqual(db.store['visit_calendars']['owner'],{'preserved':True})
