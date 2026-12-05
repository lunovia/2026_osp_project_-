"""Small ETag transaction helper; never reuse Pyrebase's mutable child paths."""
from copy import deepcopy
from threading import RLock

from services.room_service import ValidationError

_lock = RLock()


class RecordConflict(ValidationError):
    pass


def ref(db, path):
    result = db
    for part in path:
        result = result.child(part)
    return result


def atomic_update(db, path, change):
    if not path:
        raise ValueError('A record path is required')
    with _lock:  # Also makes the in-memory preview safe for simultaneous requests.
        for _ in range(3):
            tagged = callable(getattr(db, 'get_etag', None))
            etag = None
            if tagged:
                version = ref(db, path).get_etag()
                if isinstance(version, dict):
                    old, etag = version['value'], version['ETag']
                else:
                    old, etag = ref(db, path).get().val(), version
            else:
                old = ref(db, path).get().val()
            new = change(deepcopy(old))
            if new == old:
                return new
            if tagged:
                result = ref(db, path).conditional_set(new, etag)
                if isinstance(result, dict) and set(result) == {'ETag', 'value'}:
                    continue
            else:
                ref(db, path).set(new)
            return new
    raise RecordConflict('다른 변경이 먼저 저장됐어요. 새로고침 후 다시 시도해 주세요.')
