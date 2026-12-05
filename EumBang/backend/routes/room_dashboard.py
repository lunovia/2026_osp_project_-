"""Owner management and account favorites using the existing server session."""
import secrets

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from routes.rooms import _save_images, _delete_images, MAX_IMAGES
from services.atomic_store import RecordConflict
from services.favorite_service import FavoriteService
from services.room_service import (FACILITIES, RECOMMENDATIONS, ROOM_TYPES, ValidationError, parse_room)


def create_dashboard_blueprint(room_factory):
    bp = Blueprint('dashboard', __name__)
    def favorites(): return FavoriteService(room_factory().db)
    def csrf(): return session.setdefault('dashboard_csrf', secrets.token_urlsafe(32))
    def wants_json(): return request.args.get('format') == 'json'
    def check_csrf():
        if not secrets.compare_digest(request.form.get('csrf_token', '').encode(), csrf().encode()):
            raise ValidationError('요청이 만료되었어요. 화면을 새로 열어 주세요.')
    def own_room(identifier):
        room = room_factory().get_room(identifier)
        if room is None: raise LookupError(identifier)
        if room['owner_id'] != session['id']: raise PermissionError('내가 등록한 방만 변경할 수 있어요.')
        return room
    @bp.before_request
    def login():
        if not session.get('id'):
            if wants_json() or request.method != 'GET': return jsonify(error='로그인이 필요해요.'), 401
            return redirect(url_for('login', next=request.full_path.rstrip('?')))
    @bp.after_request
    def private(response):
        response.headers['Cache-Control'] = 'no-store'
        return response
    @bp.errorhandler(Exception)
    def failure(error):
        if isinstance(error, HTTPException): return error
        if isinstance(error, LookupError): message, status = '방을 찾을 수 없어요.', 404
        elif isinstance(error, PermissionError): message, status = str(error), 403
        elif isinstance(error, RecordConflict): message, status = str(error), 409
        elif isinstance(error, ValidationError): message, status = str(error), 400
        else:
            current_app.logger.exception('Room dashboard failed')
            message, status = '변경을 처리하지 못했어요. 최신 정보를 확인한 후 다시 시도해 주세요.', 503
        if wants_json() or request.method != 'GET': return jsonify(error=message), status
        return render_template('rooms/error.html', message=message), status

    @bp.get('/rooms/mine')
    def mine():
        rooms = [r for r in room_factory().get_rooms() if r['owner_id'] == session['id']]
        rooms.sort(key=lambda r: r.get('created_at', ''), reverse=True)
        counts = {state: sum(r.get('status') == state for r in rooms) for state in ('available', 'closed')}
        state = request.args.get('status', '')
        if state not in ('', 'available', 'closed'): raise ValidationError('모집 상태를 확인해 주세요.')
        visible = [r for r in rooms if not state or r.get('status') == state]
        if wants_json(): return jsonify(rooms=visible, counts=counts, csrf_token=csrf())
        return render_template('dashboard/mine.html', rooms=visible, counts=counts, total=len(rooms),
                               status=state, csrf_token=csrf())

    @bp.route('/rooms/<identifier>/edit', methods=['GET', 'POST'])
    def edit(identifier):
        room = own_room(identifier)
        if request.method == 'GET':
            return render_template('dashboard/edit.html', room=room, csrf_token=csrf(),
                                   room_types=ROOM_TYPES, facilities=FACILITIES, recommendations=RECOMMENDATIONS)
        check_csrf()
        parsed = parse_room(request.form, session['id'])
        removed = set(request.form.getlist('remove_image'))
        if not removed.issubset(set(room['images'])): raise ValidationError('기존 사진을 다시 확인해 주세요.')
        kept = [name for name in room['images'] if name not in removed]
        files = [f for f in request.files.getlist('pictures') if f.filename]
        if not 1 <= len(kept)+len(files) <= MAX_IMAGES: raise ValidationError('사진은 1~10장으로 저장해 주세요.')
        added = _save_images(files) if files else []
        try:
            updated = room_factory().update_owned(identifier, session['id'], request.form.get('revision'),
                                                  changes=parsed, images=kept+added)
        except (ValidationError, PermissionError, LookupError):
            _delete_images(added)  # Only this rejected request's new files; never old photos.
            raise
        # Removed old image files are retained for existing backups and links.
        if wants_json(): return jsonify(room=updated, redirect=url_for('rooms.room_detail', room_id=identifier))
        return redirect(url_for('rooms.room_detail', room_id=identifier), code=303)

    @bp.post('/rooms/<identifier>/status')
    def change_status(identifier):
        own_room(identifier); check_csrf()
        room = room_factory().update_owned(identifier, session['id'], request.form.get('revision'),
                                          status=request.form.get('status', ''))
        if wants_json(): return jsonify(room=room)
        return redirect(url_for('dashboard.mine'), code=303)

    @bp.get('/favorites/')
    def favorite_list():
        rooms = favorites().rooms(session['id'], room_factory())
        if wants_json(): return jsonify(rooms=rooms, csrf_token=csrf())
        return render_template('dashboard/favorites.html', rooms=rooms, csrf_token=csrf())

    @bp.post('/favorites/import')
    def import_favorites():
        check_csrf(); identifiers = list(dict.fromkeys(request.form.getlist('room_id')))
        if len(identifiers) > 100: raise ValidationError('한 번에 최대 100개까지 가져올 수 있어요.')
        imported = 0
        for identifier in identifiers:
            if room_factory().get_room(identifier):
                favorites().set_saved(session['id'], identifier, True); imported += 1
        return jsonify(imported=imported)

    @bp.post('/favorites/<identifier>')
    def favorite_action(identifier):
        check_csrf()
        saved = request.form.get('saved')
        if saved not in ('0', '1'): raise ValidationError('찜 상태를 확인해 주세요.')
        if saved == '1' and room_factory().get_room(identifier) is None: raise LookupError(identifier)
        favorites().set_saved(session['id'], identifier, saved == '1')
        if wants_json(): return jsonify(saved=saved == '1')
        return redirect(url_for('dashboard.favorite_list'), code=303)

    @bp.get('/rooms/compare')
    def compare():
        rooms = favorites().compare(session['id'], request.args.getlist('id'), room_factory())
        if wants_json(): return jsonify(rooms=rooms)
        return render_template('dashboard/compare.html', rooms=rooms)

    return bp
