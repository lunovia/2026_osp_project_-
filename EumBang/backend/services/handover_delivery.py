"""Extend A's reservation with pickup agreement and two-sided delivery receipt."""
from datetime import datetime, timezone

from services.atomic_store import atomic_update, RecordConflict
from services.handover_service import normalize_handover, valid_handover_id
from services.room_service import ValidationError, room_revision, text_field
from services.visit_service import slot_values


def visible_handover(item, user_id=None):
    """Pickup notes and reservation history must not leak through list/room JSON."""
    result = dict(item)
    result.pop('reservation_history', None)
    if user_id not in (item.get('owner_id'), item.get('receiver_id')):
        for key in ('pickup', 'delivery_confirmations', 'revision'):
            result.pop(key, None)
    return result


class HandoverDeliveryService:
    def __init__(self, db):
        self.db = db

    def transition(self, identifier, user_id, action, revision, date='', start='', note=''):
        if not valid_handover_id(identifier):
            raise LookupError(identifier)

        def change(record):
            if not isinstance(record, dict): raise LookupError(identifier)
            participants = (record.get('owner_id'), record.get('receiver_id'))
            if user_id not in participants:
                raise PermissionError('예약한 두 학생만 전달 일정을 관리할 수 있어요.')
            confirmations = record.get('delivery_confirmations') or {}
            if action == 'complete' and user_id in confirmations: return record
            if record.get('status') != 'reserved':
                raise RecordConflict('예약 중인 물건만 처리할 수 있어요.')
            if revision != room_revision(record):
                raise RecordConflict('다른 변경이 먼저 저장됐어요. 최신 내용을 다시 확인해 주세요.')
            pickup = record.get('pickup') or {}
            now = datetime.now(timezone.utc).isoformat()
            if action == 'propose':
                if confirmations: raise RecordConflict('전달 확인을 시작한 뒤에는 일정을 변경할 수 없어요.')
                chosen = slot_values(date, start, 30)
                if record.get('available_until') and chosen['date'] > record['available_until']:
                    raise ValidationError('전달 가능 기한 안에서 일정을 선택해 주세요.')
                record['pickup'] = dict(chosen, status='proposed', proposed_by=user_id,
                    note=text_field(note, '전달 메모', 200), updated_at=now)
            elif action == 'accept':
                if pickup.get('status') != 'proposed': raise RecordConflict('수락할 새 일정이 없어요.')
                if pickup.get('proposed_by') == user_id:
                    raise PermissionError('상대 학생이 제안 일정을 수락해야 해요.')
                slot_values(pickup['date'], pickup['start_time'], 30)
                record['pickup'] = dict(pickup, status='confirmed', accepted_by=user_id, updated_at=now)
            elif action == 'complete':
                if pickup.get('status') != 'confirmed': raise ValidationError('전달 일정을 먼저 합의해 주세요.')
                confirmations[user_id] = now
                record['delivery_confirmations'] = confirmations
                if all(uid in confirmations for uid in participants):
                    record.update(status='completed', completed_at=now)
            elif action == 'cancel':
                if confirmations: raise RecordConflict('전달 확인을 시작한 뒤에는 예약을 취소할 수 없어요.')
                history = record.get('reservation_history') or []
                if isinstance(history, dict): history = list(history.values())
                history.append(dict(receiver_id=record['receiver_id'], pickup=pickup,
                    cancelled_by=user_id, cancelled_at=now))
                record['reservation_history'] = history
                for key in ('receiver_id', 'pickup', 'delivery_confirmations', 'claimed_at'):
                    record.pop(key, None)
                record['status'] = 'available'
            else:
                raise ValidationError('전달 처리 방법을 확인해 주세요.')
            record['updated_at'] = now
            return record

        return normalize_handover(identifier, atomic_update(self.db, ('handovers', identifier), change))
