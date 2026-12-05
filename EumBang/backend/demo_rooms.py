"""Local UI preview with temporary images and an in-memory DB; never uses Firebase."""
import argparse
import copy
import os
import re
import shutil
import tempfile
from pathlib import Path

from werkzeug.datastructures import MultiDict

from app import create_app
from services.email_verification import EmailVerificationService, make_sender, make_text_sender
from services.handover_service import HandoverService
from services.review_service import ReviewService
from services.room_service import RoomService, parse_room
from services.user_service import UserService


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


def create_demo_app(upload_folder):
    db = MemoryDatabase()
    rooms, users = RoomService(db), UserService(db)
    app = create_app(lambda: rooms, lambda: users,
                     lambda: ReviewService(db), lambda: HandoverService(db),
                     lambda: EmailVerificationService(db), make_sender(dev_only=True),
                     text_sender=make_text_sender(dev_only=True))
    app.config.update(ROOM_UPLOAD_FOLDER=str(upload_folder), SECRET_KEY='local-demo-only')
    app.config['KAKAO_MAP_JS_KEY'] = demo_map_key()
    for user_id, nickname in [('demo_owner', '소개하는 이화인'), ('demo_student', '방 찾는 이화인')]:
        users.create_user(dict(id=user_id, pw='DemoRoom123!', nickname=nickname,
                               email=user_id + '@ewha.ac.kr', purpose='both'))
    source = Path(__file__).resolve().parents[1] / 'frontend' / 'ieumbang' / 'img'
    titles = ['채광 좋은 남향 원룸', '분리형 원룸, 조용한 골목', '학교와 가까운 오피스텔',
              '넓은 책상이 있는 방', '베란다 있는 원룸', '역 근처 아늑한 방']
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
        rooms.insert_room(parse_room(form, 'demo_owner'), [name])
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=5052)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='eumbang-room-demo-') as folder:
        demo = create_demo_app(folder)
        print(f'Local preview: http://127.0.0.1:{args.port}/rooms/')
        print('Accounts: demo_owner or demo_student / Password: DemoRoom123!')
        print('Demo data and uploaded photos are temporary and disappear on exit.')
        demo.run(host='127.0.0.1', port=args.port, debug=False)
