"""Authenticated inquiry transport for the team's original inquiry/inbox screens."""
import secrets
import uuid
from datetime import timedelta
from urllib.parse import quote

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session

from routes.original_frontend import render_original
from services.inquiry_service import QUESTIONS, TIME_SLOTS, InquiryConflict, parse_inquiry, seoul_today
from services.room_service import ValidationError
from services.atomic_store import RecordConflict
from services.visit_service import VisitService


def create_inquiry_blueprint(inquiry_factory, room_factory):
    bp = Blueprint('inquiries', __name__, url_prefix='/inquiries')

    def csrf():
        return session.setdefault('inquiry_csrf', secrets.token_urlsafe(32))

    def check_csrf():
        if not secrets.compare_digest(request.form.get('csrf_token', '').encode(), csrf().encode()):
            raise ValidationError('요청이 만료되었어요. 화면을 새로 열어 주세요.')

    @bp.after_request
    def private_response(response):
        response.headers['Cache-Control'] = 'no-store'
        return response

    @bp.before_request
    def require_login():
        if not session.get('id'):
            if request.method == 'GET' and request.args.get('format') != 'json':
                return redirect('/login?next=' + quote(request.full_path.rstrip('?'), safe=''))
            return jsonify(error='로그인이 필요해요.'), 401

    @bp.errorhandler(Exception)
    def failure(error):
        from werkzeug.exceptions import HTTPException
        if isinstance(error, HTTPException):
            return error
        if isinstance(error, LookupError):
            message, status = '문의 또는 방을 찾을 수 없어요.', 404
        elif isinstance(error, PermissionError):
            message, status = str(error), 403
        elif isinstance(error, (InquiryConflict, RecordConflict)):
            message, status = str(error), 409
        elif isinstance(error, ValidationError):
            message, status = str(error), 400
        else:
            current_app.logger.exception('Inquiry request failed')
            message, status = '문의 정보를 처리하지 못했어요. 잠시 후 다시 시도해 주세요.', 503
        if request.method == 'GET' and request.args.get('format') != 'json':
            return render_template('rooms/error.html', message=message), status
        return jsonify(error=message), status

    @bp.get('/new')
    def new_inquiry():
        room = room_factory().get_room(request.args.get('room_id', ''))
        if not room:
            raise LookupError()
        if room['owner_id'] == session['id']:
            raise PermissionError('내가 등록한 방에는 문의할 수 없어요.')
        if room.get('status') != 'available':
            raise ValidationError('모집이 마감된 방이에요.')
        today = seoul_today()
        return render_original('inquiry', dict(room=room, csrf_token=csrf(), request_id=uuid.uuid4().hex,
            questions=QUESTIONS, time_slots=TIME_SLOTS, min_date=(today+timedelta(days=1)).isoformat(),
            max_date=(today+timedelta(days=365)).isoformat()))

    @bp.get('')
    @bp.get('/')
    def inbox():
        records = inquiry_factory().list_for_user(session['id'])
        data = dict(inquiries=records, csrf_token=csrf())
        if request.args.get('format') == 'json':
            return jsonify(data)
        return render_original('inbox', data)

    @bp.post('')
    @bp.post('/')
    def send_inquiry():
        check_csrf()
        room = room_factory().get_room(request.form.get('room_id', ''))
        if not room:
            raise LookupError()
        data = parse_inquiry(request.form, room, session['id'])
        identifier = inquiry_factory().create(data, request.form.get('request_id', ''))
        return jsonify(inquiry_id=identifier, redirect='/inquiries/'), 201

    @bp.get('/<identifier>')
    def detail(identifier):
        record = inquiry_factory().get_for_user(identifier, session['id'])
        if not record:
            raise LookupError()
        return jsonify(inquiry=record, csrf_token=csrf())

    @bp.post('/<identifier>/reply')
    def reply(identifier):
        check_csrf()
        inquiry_factory().reply(identifier, session['id'], request.form.get('reply', ''))
        return jsonify(ok=True)

    @bp.post('/<identifier>/visit')
    def visit_action(identifier):
        check_csrf()
        plan = VisitService(inquiry_factory().db).transition(identifier, session['id'],
            request.form.get('action', ''), request.form.get('date', ''),
            request.form.get('start_time', ''), request.form.get('duration_minutes', '30'),
            request.form.get('revision', ''))
        return jsonify(ok=True, visit=plan)

    return bp
