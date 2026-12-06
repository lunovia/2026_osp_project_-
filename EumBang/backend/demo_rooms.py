"""Local UI preview with temporary images and an in-memory DB; never uses Firebase."""
import argparse
import copy
import os
import re
import shutil
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

from werkzeug.datastructures import MultiDict

from app import create_app
from services.email_verification import EmailVerificationService, make_sender, make_text_sender
from services.handover_service import HandoverService, parse_handover
from services.handover_delivery import HandoverDeliveryService
from services.review_service import ReviewService, parse_review
from services.room_service import RoomService, parse_room
from services.user_service import UserService
from services.favorite_service import FavoriteService
from services.inquiry_service import InquiryService, parse_inquiry, TIME_SLOTS, seoul_today
from services.visit_service import VisitService


class MemoryDatabase:
    def __init__(self, store=None, path=()):
        self.store = {} if store is None else store
        self.path = path

    def child(self, key):
        return MemoryDatabase(self.store, self.path + (key,))

    def set(self, value):
        node = self.store
        for key in self.path[:-1]:
            node = node.setdefault(key, {})
        node[self.path[-1]] = copy.deepcopy(value)

    def get(self):
        node = self.store
        for key in self.path:
            node = node.get(key) if isinstance(node, dict) else None
        return MemorySnapshot(copy.deepcopy(node))


class MemorySnapshot:
    def __init__(self, value):
        self.value = value

    def val(self):
        return self.value


def demo_map_key():
    """Reuse the team's browser key for local preview; explicit env wins."""
    if 'KAKAO_MAP_JS_KEY' in os.environ:
        return os.environ['KAKAO_MAP_JS_KEY']
    config = Path(__file__).resolve().parents[1] / 'frontend' / 'ieumbang' / 'kakao-config.js'
    if not config.is_file():
        return ''
    # Read a literal assignment only. Never execute the JavaScript config.
    match = re.search(r"window\.KAKAO_MAP_KEY\s*=\s*(['\"])([a-fA-F0-9]{32})\1", config.read_text(encoding='utf-8'))
    return match[2] if match else ''


def create_demo_app(upload_folder, showcase=False):
    db = MemoryDatabase()
    rooms, users = RoomService(db), UserService(db)
    app = create_app(lambda: rooms, lambda: users,
                     lambda: ReviewService(db), lambda: HandoverService(db),
                     lambda: EmailVerificationService(db), make_sender(dev_only=True),
                     text_sender=make_text_sender(dev_only=True))
    app.config.update(ROOM_UPLOAD_FOLDER=str(upload_folder), SECRET_KEY='local-demo-only',
                      SESSION_COOKIE_NAME='eumbang_demo_session')
    app.config['KAKAO_MAP_JS_KEY'] = demo_map_key()
    for user_id, nickname in [('demo_owner', '소개하는 이화인'), ('demo_student', '방 찾는 이화인')]:
        users.create_user(dict(id=user_id, pw='DemoRoom123!', nickname=nickname,
                               email=user_id + '@ewha.ac.kr', purpose='both'))
    source = Path(__file__).resolve().parents[1] / 'frontend' / 'ieumbang' / 'img'
    titles = ['채광 좋은 남향 원룸', '분리형 원룸, 조용한 골목', '학교와 가까운 오피스텔',
              '넓은 책상이 있는 방', '베란다 있는 원룸', '역 근처 아늑한 방']
    identifiers = []
    Path(upload_folder).mkdir(parents=True, exist_ok=True)
    for i, title in enumerate(titles):
        name = f'demo-room-{i + 1}.jpg'
        shutil.copy2(source / f'room{i % 4 + 1}.jpg', Path(upload_folder) / name)
        form = MultiDict(dict(title=title, address='서울 서대문구 대현동 (데모)',
            monthly_rent=str(45 + i * 3), deposit='500', maintenance_fee='5', size='6.5', floor='2',
            room_type='오피스텔' if i == 2 else '원룸', available_date='2027-01-01',
            facilities=['세탁기', '냉장고', '에어컨'], tenant_comment='데모용 소개예요. 등록 기능을 직접 확인해 보세요.',
            latitude=str(37.556 + i * .0008), longitude=str(126.944 + i * .0006),
            walk_minutes=str(5 + i * 2)))
        identifiers.append(rooms.insert_room(parse_room(form, 'demo_owner'), [name]))
    if showcase:
        for user_id in ('demo_student', 'demo_owner'):
            for identifier in identifiers[:3]: FavoriteService(db).set_saved(user_id, identifier, True)
        closed=rooms.get_room(identifiers[4])
        rooms.update_owned(closed['room_id'],'demo_owner',closed['revision'],status='closed')
        service=InquiryService(db)
        for index in (0,1):
            day=(seoul_today()+timedelta(days=2+index)).isoformat()
            form=MultiDict(dict(type='visit',date=day,time=TIME_SLOTS[1],msg='시연용 방문 요청이에요.'))
            iid=service.create(parse_inquiry(form,rooms.get_room(identifiers[index]),'demo_student'),uuid.uuid4().hex)
            if index == 0:
                VisitService(db).transition(iid,'demo_owner','propose',day,'14:00','30')
        form=MultiDict(dict(type='ask',questions=['관리비는 실제로 얼마나 나오나요?'],
            msg='안녕하세요! 관리비에 인터넷 요금이 포함되어 있나요?'))
        iid=service.create(parse_inquiry(form,rooms.get_room(identifiers[0]),'demo_student'),uuid.uuid4().hex)
        service.reply(iid,'demo_owner','네, 월 5만 원에 인터넷이 포함돼요. 전기·가스 요금은 사용량에 따라 별도예요.')
        for index in range(3):
            form=MultiDict(dict(room_id=identifiers[index],title=['햇빛이 잘 들어요','조용하게 공부했어요','통학이 편리해요'][index],
                pros='실제 등록 흐름을 보여 주기 위한 데모 후기예요.',cons='계약 전 직접 확인해 주세요.',
                period='6m_1y',rating=str(5-index),light='5',noise=str(4-index),safety='4',accuracy='5'))
            form.setlist('tags',[['sunny','convenient'],['quiet','uphill'],['convenient','spacious']][index])
            ReviewService(db).insert_review(parse_review(form,'demo_student'),[])
        handovers=HandoverService(db)
        for index,item in enumerate(['공부용 책상','독서 스탠드','작은 수납장','책상 의자']):
            picture = f'demo-item-{index+1}.svg'
            artwork = Path(__file__).parent / 'static' / 'demo' / f'sample-item-{index+1}.svg'
            images = []
            if artwork.is_file():
                shutil.copy2(artwork, Path(upload_folder) / picture)
                images = [picture]
            hid=handovers.insert_handover(parse_handover(dict(room_id=identifiers[0],item=item,
                condition='good',price=str(index*5000),description='전달 흐름을 확인하는 데모 물건이에요.',
                available_until=(seoul_today()+timedelta(days=10)).isoformat()),'demo_owner'),images)
            if index == 1:
                claimed=handovers.claim(hid,'demo_student')
                HandoverDeliveryService(db).transition(hid,'demo_owner','propose',claimed['revision'],
                    (seoul_today()+timedelta(days=2)).isoformat(),'14:00','데모 · 학교 정문에서 만나요')
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=5052)
    parser.add_argument('--showcase', action='store_true', help='Seed favorites and visit requests for the presentation')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='eumbang-room-demo-') as folder:
        demo = create_demo_app(folder, showcase=args.showcase)
        print(f'Local preview: http://127.0.0.1:{args.port}/rooms/')
        print('Accounts: demo_owner or demo_student / Password: DemoRoom123!')
        print('Demo data and uploaded photos are temporary and disappear on exit.')
        demo.run(host='127.0.0.1', port=args.port, debug=False)
