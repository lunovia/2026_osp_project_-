"""Account-scoped favorites; independent leaf writes avoid lost list updates."""
from datetime import datetime, timezone
from services.room_service import ValidationError, valid_room_id


class FavoriteService:
    def __init__(self, db):
        self.db = db

    def ids(self, user_id):
        raw = self.db.child('favorites').child(user_id).get().val() or {}
        return [key for key, value in raw.items() if valid_room_id(key) and value] if isinstance(raw, dict) else []

    def set_saved(self, user_id, room_id, saved):
        if not valid_room_id(room_id):
            raise ValidationError('방을 확인해 주세요.')
        if saved:
            old = self.db.child('favorites').child(user_id).child(room_id).get().val()
            if not old:
                self.db.child('favorites').child(user_id).child(room_id).set(
                    dict(saved_at=datetime.now(timezone.utc).isoformat()))
        else:
            self.db.child('favorites').child(user_id).child(room_id).set(None)
        return saved

    def rooms(self, user_id, room_service):
        result = []
        for identifier in self.ids(user_id):
            room = room_service.get_room(identifier)
            if room:
                result.append(room)
        return result

    def compare(self, user_id, identifiers, room_service):
        identifiers = list(dict.fromkeys(identifiers))
        if not 2 <= len(identifiers) <= 3 or any(not valid_room_id(key) for key in identifiers):
            raise ValidationError('비교할 방을 2~3개 선택해 주세요.')
        saved = set(self.ids(user_id))
        if any(key not in saved for key in identifiers):
            raise ValidationError('찜한 방에서 비교할 방을 선택해 주세요.')
        rooms = [room_service.get_room(key) for key in identifiers]
        if any(room is None for room in rooms):
            raise ValidationError('더 이상 확인할 수 없는 방이 있어요. 찜 목록을 다시 열어 주세요.')
        return rooms
