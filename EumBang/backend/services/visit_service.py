"""Owner-calendar ETag transactions keep confirmed appointments from overlapping."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from services.atomic_store import atomic_update, RecordConflict
from services.inquiry_service import seoul_today, TIME_SLOTS
from services.room_service import RoomService, ValidationError, valid_room_id, room_revision

VISIT_LABELS = {'pending': '답변 대기', 'proposed': '새 일정 제안', 'confirmed': '방문 확정',
                'rejected': '요청 거절', 'cancelled': '방문 취소'}
BANDS = dict(zip(TIME_SLOTS, ((540, 720), (720, 1080), (1080, 1260))))


def slot_values(date, start, duration):
    try:
        day = datetime.strptime(date, '%Y-%m-%d').date()
        time = datetime.strptime(start, '%H:%M').time()
        length = int(duration)
        if day.isoformat() != date or time.strftime('%H:%M') != start:
            raise ValueError()
        minute = time.hour * 60 + time.minute
        if time.minute not in (0, 30) or length not in (30, 60) or not 540 <= minute < minute+length <= 1260:
            raise ValueError()
        instant = datetime.combine(day, time, ZoneInfo('Asia/Seoul'))
        if not seoul_today() <= day <= seoul_today()+timedelta(days=365) or instant <= datetime.now(ZoneInfo('Asia/Seoul')):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValidationError('방문은 앞으로 1년 이내, 09:00~21:00 사이 30분 단위로 선택해 주세요.') from None
    return dict(date=date, start_time=start, duration_minutes=length,
                time=f'{start}–{(minute+length)//60:02d}:{(minute+length)%60:02d}')


def initial_plan(record):
    minute = BANDS.get(record.get('time'), (540, 720))[0]
    return dict(status='pending', date=record.get('date', ''), time=record.get('time', ''),
                start_time=f'{minute//60:02d}:{minute%60:02d}', duration_minutes=30)


def actions_for(plan, record, user_id):
    state = plan['status']; owner = user_id == record['owner_id']
    if state == 'pending': return ['confirm', 'propose', 'reject'] if owner else ['cancel']
    if state == 'proposed': return ['propose', 'reject'] if owner else ['accept', 'cancel']
    if state == 'confirmed': return ['cancel']
    return []


class VisitService:
    def __init__(self, db): self.db = db

    def calendar(self, owner_id):
        raw = self.db.child('visit_calendars').child(owner_id).get().val()
        return raw if isinstance(raw, dict) else {}

    def decorate(self, record, user_id, calendar=None):
        if record.get('type') != 'visit': return record
        ledger = self.calendar(record['owner_id']) if calendar is None else calendar
        plan = ledger.get(record['inquiry_id']) or initial_plan(record)
        return dict(record, visit=dict(plan, revision=room_revision(plan), label=VISIT_LABELS.get(plan['status'], '확인 필요'),
                                       actions=actions_for(plan, record, user_id)))

    def transition(self, identifier, user_id, action, date='', start='', duration='30', revision=''):
        if not valid_room_id(identifier): raise LookupError(identifier)
        record = self.db.child('inquiries').child(identifier).get().val()
        if not isinstance(record, dict) or user_id not in (record.get('owner_id'), record.get('sender_id')):
            raise LookupError(identifier)
        if record.get('type') != 'visit': raise ValidationError('방문 요청에만 일정을 정할 수 있어요.')
        owner = record['owner_id']
        if action not in ('confirm', 'propose', 'reject', 'accept', 'cancel'):
            raise ValidationError('일정 처리 방법을 확인해 주세요.')
        if action in ('confirm', 'propose', 'reject') and user_id != owner:
            raise PermissionError('방을 등록한 학생만 일정을 제안하거나 확정할 수 있어요.')
        if action == 'accept' and user_id != record['sender_id']:
            raise PermissionError('방문을 요청한 학생만 제안을 수락할 수 있어요.')
        def change(raw):
            ledger = raw if isinstance(raw, dict) else {}
            plan = dict(ledger.get(identifier) or initial_plan(record))
            allowed = actions_for(plan, record, user_id)
            if action not in allowed:
                # Network retry after a successful confirmation/cancellation is harmless.
                if ((action == 'confirm' and user_id == owner) or
                    (action == 'accept' and user_id == record['sender_id'])) and plan['status'] == 'confirmed':
                    return raw
                if action == 'cancel' and plan['status'] == 'cancelled': return raw
                raise RecordConflict('현재 상태에서는 처리할 수 없어요. 최신 일정을 확인해 주세요.')
            if action == 'accept' and revision != room_revision(plan):
                raise RecordConflict('제안 일정이 바뀌었어요. 문의함을 새로 열고 시간을 다시 확인해 주세요.')
            if action in ('confirm', 'propose', 'accept'):
                room = RoomService(self.db).get_room(record['room_id'])
                if not room or room.get('status') != 'available' or room.get('owner_id') != owner:
                    raise RecordConflict('모집이 마감된 방이에요. 새 방문 일정을 확정할 수 없어요.')
                if action == 'accept':
                    chosen = slot_values(plan['date'], plan['start_time'], plan['duration_minutes'])
                else:
                    chosen = slot_values(date or record['date'], start or initial_plan(record)['start_time'], duration)
                if action == 'confirm':
                    minute = int(chosen['start_time'][:2])*60 + int(chosen['start_time'][3:])
                    low, high = BANDS.get(record.get('time'), (0, 0))
                    if chosen['date'] != record['date'] or not low <= minute < minute+chosen['duration_minutes'] <= high:
                        raise ValidationError('희망 시간대 밖의 일정은 새 일정 제안으로 보내 주세요.')
                plan.update(chosen, status='proposed' if action == 'propose' else 'confirmed')
                if plan['status'] == 'confirmed':
                    minute = int(plan['start_time'][:2])*60+int(plan['start_time'][3:])
                    for key, other in ledger.items():
                        if key == identifier or other.get('status') != 'confirmed' or other.get('date') != plan['date']:
                            continue
                        other_start = int(other['start_time'][:2])*60+int(other['start_time'][3:])
                        if minute < other_start+other['duration_minutes'] and other_start < minute+plan['duration_minutes']:
                            raise RecordConflict('등록자의 다른 확정 일정과 겹쳐요. 다른 시간을 선택해 주세요.')
            else:
                plan['status'] = 'rejected' if action == 'reject' else 'cancelled'
            plan.update(room_id=record['room_id'], sender_id=record['sender_id'],
                        updated_at=datetime.now(timezone.utc).isoformat(), updated_by=user_id)
            ledger[identifier] = plan
            return ledger
        ledger = atomic_update(self.db, ('visit_calendars', owner), change) or {}
        return self.decorate(dict(record, inquiry_id=identifier), user_id, ledger)['visit']
