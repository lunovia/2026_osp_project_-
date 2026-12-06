"""A 담당자: 물려주기 등록·목록·상세·받을게요 신청 Blueprint.

B 담당자의 방 기능과 같은 방식(service_factory 주입, 로그인 확인, CSRF,
?format=json, 사용자용 오류 페이지)을 따르고, 사진 저장도 B 담당자의
_save_images를 재사용한다.
"""
import secrets

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

from routes.rooms import _delete_images, _save_images
from services.handover_service import (CONDITIONS, MAX_HANDOVER_IMAGES, STATUSES, paginate,
                                       parse_handover)
from services.room_service import ValidationError
from services.atomic_store import RecordConflict
from services.handover_delivery import HandoverDeliveryService, visible_handover


def create_handover_blueprint(handover_factory, room_factory):
    bp = Blueprint('handover', __name__, url_prefix='/handover')

    def json_requested():
        return request.args.get('format') == 'json'

    def error_page(message, status):
        if json_requested():
            return jsonify(error=message), status
        return render_template('rooms/error.html', message=message), status

    def csrf_token():
        return session.setdefault('handover_csrf', secrets.token_urlsafe(32))

    def check_csrf():
        submitted = request.form.get('csrf_token', '')
        if not secrets.compare_digest(submitted.encode(), csrf_token().encode()):
            raise ValidationError('요청이 만료되었어요. 다시 시도해 주세요.')

    @bp.before_request
    def require_login():
        if not session.get('id'):
            if json_requested():
                return jsonify(error='로그인이 필요해요.'), 401
            if request.method == 'GET':
                return redirect(url_for('login', next=request.full_path.rstrip('?')))
            return render_template('rooms/error.html', message='로그인이 필요해요.'), 401

    @bp.errorhandler(413)
    def too_large(_error):
        return render_template('rooms/error.html', message='업로드 용량 제한을 초과했어요.'), 413

    @bp.after_request
    def private_response(response):
        response.headers['Cache-Control'] = 'no-store'
        return response

    def my_rooms(user_id):
        # 물려주기는 내가 내놓은 방에서 쓰던 물건만 등록한다.
        return [r for r in room_factory().get_rooms() if r.get('owner_id') == user_id]

    def form_page(status=200, **values):
        return render_template('handover/register.html', csrf_token=csrf_token(), conditions=CONDITIONS,
                               max_images=MAX_HANDOVER_IMAGES, rooms=my_rooms(session['id']),
                               **values), status

    @bp.route('/register', methods=['GET', 'POST'])
    def register_handover():
        user_id = session['id']
        if request.method == 'GET':
            try:
                return form_page(selected_room=request.args.get('room_id', ''))
            except Exception:
                current_app.logger.exception('Handover form failed')
                return error_page('방 정보를 불러오지 못했어요.', 503)
        images = []
        try:
            check_csrf()
            data = parse_handover(request.form, user_id)
            room = room_factory().get_room(data['room_id'])
            if room is None:
                raise ValidationError('등록된 방이 없어요.')
            if room.get('owner_id') != user_id:
                raise ValidationError('내가 내놓은 방의 물건만 등록할 수 있어요.')
            files = [f for f in request.files.getlist('pictures') if f.filename]
            if len(files) > MAX_HANDOVER_IMAGES:
                raise ValidationError(f'사진은 최대 {MAX_HANDOVER_IMAGES}장까지 올릴 수 있어요.')
            images = _save_images(files) if files else []
            handover_id = handover_factory().insert_handover(data, images)
        except ValidationError as exc:
            _delete_images(images)
            try:
                return form_page(400, error=str(exc), form=request.form,
                                 selected_room=request.form.get('room_id', ''))
            except Exception:
                return error_page(str(exc), 400)
        except Exception:
            current_app.logger.exception('Handover registration failed')
            return error_page('물건 저장에 실패했어요. 물려주기 목록을 확인한 후 다시 시도해 주세요.', 503)
        return redirect(url_for('handover.handover_detail', handover_id=handover_id), code=303)

    @bp.get('')
    @bp.get('/')
    def handover_list():
        room_id = request.args.get('room_id', '')
        status = request.args.get('status', '')
        scope = request.args.get('scope', '')
        if scope not in ('', 'receiving', 'giving'):
            return error_page('거래 목록 조건을 확인해 주세요.', 400)
        if status and status not in STATUSES:
            return error_page('상태 조건을 확인해 주세요.', 400)
        page = request.args.get('page', 1, type=int)
        try:
            rooms = {r['room_id']: r for r in room_factory().get_rooms()}
            matched = [visible_handover(item, session['id']) for item in handover_factory().list_handovers(room_id or None, status or None)]
        except Exception:
            current_app.logger.exception('Handover list failed')
            return error_page('물려주기 목록을 불러오지 못했어요.', 503)
        if scope:
            field = 'receiver_id' if scope == 'receiving' else 'owner_id'
            matched = [item for item in matched if item.get(field) == session['id']]
        items, page, page_count = paginate(matched, page)
        for item in items:
            item['room_title'] = rooms.get(item.get('room_id'), {}).get('title', '삭제된 방')
        payload = dict(handovers=items, page=page, page_count=page_count, total=len(matched),
                       room=rooms.get(room_id), status=status, scope=scope)
        if json_requested():
            return jsonify(payload)

        def page_url(number):
            args = request.args.to_dict()
            args['page'] = number
            return url_for('handover.handover_list', **args)
        return render_template('handover/list.html', page_url=page_url, statuses=STATUSES, **payload)

    @bp.get('/<handover_id>')
    def handover_detail(handover_id):
        try:
            handover = handover_factory().get_handover(handover_id)
            if handover: handover = visible_handover(handover, session['id'])
            room = room_factory().get_room(handover['room_id']) if handover else None
        except Exception:
            current_app.logger.exception('Handover detail failed')
            return error_page('물건 정보를 불러오지 못했어요.', 503)
        if handover is None:
            return error_page('등록된 물건이 없어요.', 404)
        if json_requested():
            return jsonify(handover=handover, room=room)
        return render_template('handover/detail.html', handover=handover, room=room,
                               csrf_token=csrf_token(), message=request.args.get('message', ''))

    @bp.post('/<handover_id>/claim')
    def claim_handover(handover_id):
        try:
            check_csrf()
            handover_factory().claim(handover_id, session['id'])
        except LookupError:
            return error_page('등록된 물건이 없어요.', 404)
        except ValidationError as exc:
            if json_requested():
                return jsonify(error=str(exc)), 400
            # 늦게 누른 학생에게는 오류 페이지 대신 물건 화면에 이유를 보여 준다.
            try:
                handover = handover_factory().get_handover(handover_id)
                if handover: handover = visible_handover(handover, session['id'])
                room = room_factory().get_room(handover['room_id']) if handover else None
                return render_template('handover/detail.html', handover=handover, room=room,
                                       csrf_token=csrf_token(), error=str(exc)), 400
            except Exception:
                return error_page(str(exc), 400)
        except Exception:
            current_app.logger.exception('Handover claim failed')
            return error_page('신청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 503)
        if json_requested():
            return jsonify(ok=True, handover_id=handover_id, status='reserved')
        return redirect(url_for('handover.handover_detail', handover_id=handover_id,
                                message='받을게요 신청이 완료되었어요!'), code=303)

    @bp.post('/<handover_id>/delivery')
    def delivery_action(handover_id):
        try:
            check_csrf()
            item = HandoverDeliveryService(handover_factory().db).transition(handover_id, session['id'],
                request.form.get('action', ''), request.form.get('revision', ''),
                request.form.get('date', ''), request.form.get('start_time', ''), request.form.get('note', ''))
        except LookupError: return error_page('등록된 물건이 없어요.', 404)
        except PermissionError as exc: return error_page(str(exc), 403)
        except RecordConflict as exc: return error_page(str(exc), 409)
        except ValidationError as exc: return error_page(str(exc), 400)
        except Exception:
            current_app.logger.exception('Handover delivery failed')
            return error_page('전달 상태를 저장하지 못했어요. 최신 내용을 확인해 주세요.', 503)
        if json_requested(): return jsonify(ok=True, handover=visible_handover(item, session['id']))
        return redirect(url_for('handover.handover_detail', handover_id=handover_id,
                                message='전달 상태를 저장했어요.'), code=303)

    return bp
