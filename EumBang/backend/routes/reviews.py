"""A 담당자: 거주 후기 등록·목록·상세 Blueprint.

B 담당자의 방 기능과 같은 방식(service_factory 주입, 로그인 확인, CSRF,
?format=json, 사용자용 오류 페이지)을 따른다. 사진 검증·저장은 B 담당자의
_save_images를 재사용해 같은 보안 규칙(실제 이미지 확인, UUID 파일명)을 적용한다.
"""
import secrets

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

from routes.rooms import _delete_images, _save_images
from services.review_service import MAX_REVIEW_IMAGES, PERIODS, RATING_ITEMS, paginate, parse_review
from services.room_service import ValidationError


def create_review_blueprint(review_factory, room_factory):
    bp = Blueprint('reviews', __name__, url_prefix='/reviews')

    def json_requested():
        return request.args.get('format') == 'json'

    def error_page(message, status):
        if json_requested():
            return jsonify(error=message), status
        return render_template('rooms/error.html', message=message), status

    def csrf_token():
        return session.setdefault('review_csrf', secrets.token_urlsafe(32))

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
        if json_requested():
            return jsonify(error='업로드 용량 제한을 초과했어요.'), 413
        return render_template('rooms/error.html', message='업로드 용량 제한을 초과했어요.'), 413

    def writable_rooms(user_id):
        # 내가 내놓은 방에는 후기를 쓸 수 없으므로 선택지에서 뺀다.
        return [r for r in room_factory().get_rooms() if r.get('owner_id') != user_id]

    def form_page(status=200, **values):
        return render_template('reviews/register.html', csrf_token=csrf_token(), periods=PERIODS,
                               rating_items=RATING_ITEMS, max_images=MAX_REVIEW_IMAGES,
                               rooms=writable_rooms(session['id']), **values), status

    @bp.route('/register', methods=['GET', 'POST'])
    def register_review():
        user_id = session['id']
        try:
            if request.method == 'GET':
                return form_page(selected_room=request.args.get('room_id', ''))
        except Exception:
            current_app.logger.exception('Review form failed')
            return error_page('방 정보를 불러오지 못했어요.', 503)

        images = []
        try:
            submitted = request.form.get('csrf_token', '')
            if not secrets.compare_digest(submitted.encode(), csrf_token().encode()):
                raise ValidationError('요청이 만료되었어요. 다시 시도해 주세요.')
            data = parse_review(request.form, user_id)
            room = room_factory().get_room(data['room_id'])
            if room is None:
                raise ValidationError('등록된 방이 없어요.')
            if room.get('owner_id') == user_id:
                raise ValidationError('내가 내놓은 방에는 후기를 남길 수 없어요.')
            reviews = review_factory()
            if reviews.has_reviewed(data['room_id'], user_id):
                raise ValidationError('이 방에는 이미 후기를 남겼어요.')
            files = [f for f in request.files.getlist('pictures') if f.filename]
            if len(files) > MAX_REVIEW_IMAGES:
                raise ValidationError(f'사진은 최대 {MAX_REVIEW_IMAGES}장까지 올릴 수 있어요.')
            images = _save_images(files) if files else []
            review_id = reviews.insert_review(data, images)
        except ValidationError as exc:
            _delete_images(images)
            if json_requested():
                return jsonify(error=str(exc)), 400
            try:
                return form_page(400, error=str(exc), form=request.form,
                                 selected_room=request.form.get('room_id', ''))
            except Exception:
                return error_page(str(exc), 400)
        except Exception:
            current_app.logger.exception('Review registration failed')
            return error_page('후기 저장에 실패했어요. 후기 목록을 확인한 후 다시 시도해 주세요.', 503)
        if json_requested():
            return jsonify(review_id=review_id), 201
        return redirect(url_for('reviews.review_detail', review_id=review_id), code=303)

    @bp.get('')
    @bp.get('/')
    def review_list():
        room_id = request.args.get('room_id', '')
        page = request.args.get('page', 1, type=int)
        try:
            rooms = {r['room_id']: r for r in room_factory().get_rooms()}
            matched = review_factory().list_reviews(room_id or None)
        except Exception:
            current_app.logger.exception('Review list failed')
            return error_page('후기 목록을 불러오지 못했어요.', 503)
        items, page, page_count = paginate(matched, page)
        for review in items:
            review['room_title'] = rooms.get(review.get('room_id'), {}).get('title', '삭제된 방')
        average = round(sum(r['rating'] for r in matched) / len(matched), 1) if matched else None
        payload = dict(reviews=items, page=page, page_count=page_count, total=len(matched),
                       room=rooms.get(room_id), average=average)
        if json_requested():
            return jsonify(payload)

        def page_url(number):
            args = request.args.to_dict()
            args['page'] = number
            return url_for('reviews.review_list', **args)
        return render_template('reviews/list.html', page_url=page_url, rating_items=RATING_ITEMS, **payload)

    @bp.get('/<review_id>')
    def review_detail(review_id):
        try:
            review = review_factory().get_review(review_id)
            room = room_factory().get_room(review['room_id']) if review else None
        except Exception:
            current_app.logger.exception('Review detail failed')
            return error_page('후기를 불러오지 못했어요.', 503)
        if review is None:
            return error_page('등록된 후기가 없어요.', 404)
        if json_requested():
            return jsonify(review=review, room=room)
        return render_template('reviews/detail.html', review=review, room=room, rating_items=RATING_ITEMS)

    return bp
