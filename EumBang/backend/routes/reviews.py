"""A 담당자: 후기(입주 후기·물려주기 후기) 등록·목록·상세·수정·삭제·'도움이 됐어요' Blueprint.

물려주기 후기는 '받을게요'로 물건을 받기로 한 학생만, 물건 하나에 한 번 쓸 수 있다.
(물려주기 상세 화면 → '물려받은 후기 쓰기' → /reviews/register?handover_id=…)

B 담당자의 방 기능과 같은 방식(service_factory 주입, 로그인 확인, CSRF,
?format=json, 사용자용 오류 페이지)을 따른다. 사진 검증·저장은 B 담당자의
_save_images를 재사용해 같은 보안 규칙(실제 이미지 확인, UUID 파일명)을 적용한다.
화면은 프론트엔드 디자인(frontend/ieumbang-Mary'sPart)을 옮긴 templates/reviews/*.html.
"""
import secrets

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

from routes.rooms import _delete_images, _save_images
from services.review_service import (KINDS, MAX_REVIEW_IMAGES, PERIODS, RATING_ITEMS, REVIEW_TAGS, SORTS, paginate, summarize_reviews,
                                     parse_handover_review, parse_review)
from services.room_service import ValidationError
from services.handover_delivery import visible_handover


def create_review_blueprint(review_factory, room_factory, handover_factory=None):
    bp = Blueprint('reviews', __name__, url_prefix='/reviews')

    def get_handovers():
        # 물건 정보는 카드 설명 줄에만 쓰므로, 못 불러와도 후기 목록은 보여 준다.
        if not handover_factory:
            return {}
        try:
            return {h['handover_id']: visible_handover(h, session.get('id')) for h in handover_factory().list_handovers()}
        except Exception:
            current_app.logger.warning('Handover lookup for reviews failed', exc_info=True)
            return {}

    def get_handover(handover_id):
        item = handover_factory().get_handover(handover_id) if handover_factory else None
        return visible_handover(item, session.get('id')) if item else None

    def json_requested():
        return request.args.get('format') == 'json'

    def error_page(message, status):
        if json_requested() or request.accept_mimetypes.best == 'application/json':
            return jsonify(error=message), status
        return render_template('rooms/error.html', message=message), status

    def csrf_token():
        return session.setdefault('review_csrf', secrets.token_urlsafe(32))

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
        if json_requested():
            return jsonify(error='업로드 용량 제한을 초과했어요.'), 413
        return render_template('rooms/error.html', message='업로드 용량 제한을 초과했어요.'), 413

    def writable_rooms(user_id):
        # 내가 내놓은 방에는 후기를 쓸 수 없으므로 선택지에서 뺀다.
        return [r for r in room_factory().get_rooms() if r.get('owner_id') != user_id]

    def form_page(status=200, review=None, handover=None, **values):
        rooms = [] if (review or handover) else writable_rooms(session['id'])
        if handover is not None:
            values.setdefault('handover_room', room_factory().get_room(handover['room_id']))
        form = values.get('form')
        selected_tags = (form.getlist('tags') if hasattr(form, 'getlist') else form.get('tags', [])) if form else (review or {}).get('tags', [])
        return render_template('reviews/register.html', csrf_token=csrf_token(), periods=PERIODS,
                               review_tags=REVIEW_TAGS, selected_tags=selected_tags,
                               rating_items=RATING_ITEMS, max_images=MAX_REVIEW_IMAGES,
                               rooms=rooms, review=review, handover=handover, **values), status

    def reviewable_handover(handover_id, user_id):
        """내가 받기로 한 물건만 돌려준다. 아니면 ValidationError."""
        handover = get_handover(handover_id)
        if handover is None:
            raise ValidationError('등록된 물건이 없어요.')
        if handover.get('receiver_id') != user_id:
            raise ValidationError('내가 받은 물건에만 물려주기 후기를 남길 수 있어요.')
        return handover

    def new_files():
        return [f for f in request.files.getlist('pictures') if f.filename]

    # ---------------- 후기 쓰기 ----------------
    @bp.route('/register', methods=['GET', 'POST'])
    def register_review():
        user_id = session['id']
        handover_id = request.values.get('handover_id', '')
        handover = None
        try:
            if handover_id:
                # 물려주기 후기: 받은 물건이 맞는지, 이미 썼는지 먼저 확인
                handover = reviewable_handover(handover_id, user_id)
                written = review_factory().find_handover_review(handover_id, user_id)
                if written:
                    return redirect(url_for('reviews.review_detail', review_id=written['review_id'],
                                            message='이미 이 물건에 후기를 남겼어요.'))
            if request.method == 'GET':
                return form_page(handover=handover, selected_room=request.args.get('room_id', ''))
        except ValidationError as exc:
            return error_page(str(exc), 403)
        except Exception:
            current_app.logger.exception('Review form failed')
            return error_page('정보를 불러오지 못했어요.', 503)

        images = []
        try:
            check_csrf()
            reviews = review_factory()
            if handover is not None:
                data = parse_handover_review(request.form, user_id)
            else:
                data = parse_review(request.form, user_id)
                room = room_factory().get_room(data['room_id'])
                if room is None:
                    raise ValidationError('등록된 방이 없어요.')
                if room.get('owner_id') == user_id:
                    raise ValidationError('내가 내놓은 방에는 후기를 남길 수 없어요.')
                if reviews.has_reviewed(data['room_id'], user_id):
                    raise ValidationError('이 방에는 이미 후기를 남겼어요.')
            files = new_files()
            if len(files) > MAX_REVIEW_IMAGES:
                raise ValidationError(f'사진은 최대 {MAX_REVIEW_IMAGES}장까지 올릴 수 있어요.')
            images = _save_images(files) if files else []
            review_id = reviews.insert_review(data, images)
        except ValidationError as exc:
            _delete_images(images)
            if json_requested():
                return jsonify(error=str(exc)), 400
            try:
                return form_page(400, handover=handover, error=str(exc), form=request.form,
                                 selected_room=request.form.get('room_id', ''))
            except Exception:
                return error_page(str(exc), 400)
        except Exception:
            _delete_images(images)
            current_app.logger.exception('Review registration failed')
            return error_page('후기 저장에 실패했어요. 후기 목록을 확인한 후 다시 시도해 주세요.', 503)
        if json_requested():
            return jsonify(review_id=review_id), 201
        return redirect(url_for('reviews.review_detail', review_id=review_id), code=303)

    # ---------------- 목록 ----------------
    @bp.get('')
    @bp.get('/')
    def review_list():
        room_id = request.args.get('room_id', '')
        kind = request.args.get('kind', '')
        if kind not in KINDS:
            kind = ''
        sort = request.args.get('sort', 'new')
        if sort not in SORTS:
            sort = 'new'
        page = request.args.get('page', 1, type=int)
        try:
            rooms = {r['room_id']: r for r in room_factory().get_rooms()}
            handovers = get_handovers()
            matched = review_factory().list_reviews(room_id or None, sort, kind or None)
        except Exception:
            current_app.logger.exception('Review list failed')
            return error_page('후기 목록을 불러오지 못했어요.', 503)
        items, page, page_count = paginate(matched, page)
        for review in items:
            review['handover'] = handovers.get(review['handover_id'])
            room_id_of = review['room_id'] or (review['handover'] or {}).get('room_id')
            review['room'] = rooms.get(room_id_of)
            review['room_title'] = (review['room'] or {}).get('title', '삭제된 방')
        average = round(sum(r['rating'] for r in matched) / len(matched), 1) if matched else None
        payload = dict(reviews=items, page=page, page_count=page_count, total=len(matched),
                       room=rooms.get(room_id), average=average, sort=sort, kind=kind,
                       summary=summarize_reviews(matched))
        if json_requested():
            return jsonify(payload)

        def page_url(number):
            args = request.args.to_dict()
            args['page'] = number
            return url_for('reviews.review_list', **args)
        return render_template('reviews/list.html', page_url=page_url, rating_items=RATING_ITEMS,
                               sorts=SORTS, kinds=KINDS, **payload)

    # ---------------- 상세 ----------------
    @bp.get('/<review_id>')
    def review_detail(review_id):
        try:
            review = review_factory().get_review(review_id)
            handover = get_handover(review['handover_id']) if review and review['handover_id'] else None
            room_id_of = review and (review['room_id'] or (handover or {}).get('room_id'))
            room = room_factory().get_room(room_id_of) if room_id_of else None
        except Exception:
            current_app.logger.exception('Review detail failed')
            return error_page('후기를 불러오지 못했어요.', 503)
        if review is None:
            return error_page('등록된 후기가 없어요.', 404)
        if json_requested():
            return jsonify(review=review, room=room, handover=handover)
        return render_template('reviews/detail.html', review=review, room=room, handover=handover,
                               rating_items=RATING_ITEMS,
                               is_writer=review.get('reviewer_id') == session['id'],
                               helped=session['id'] in review['helpful'], csrf_token=csrf_token(),
                               message=request.args.get('message', ''))

    def own_review(review_id):
        """내가 쓴 후기만 돌려준다. 없으면 404, 남의 후기면 403 응답을 돌려준다."""
        review = review_factory().get_review(review_id)
        if review is None:
            return None, error_page('등록된 후기가 없어요.', 404)
        if review.get('reviewer_id') != session['id']:
            return None, error_page('내가 쓴 후기만 고치거나 지울 수 있어요.', 403)
        return review, None

    # ---------------- 수정 ----------------
    @bp.route('/<review_id>/edit', methods=['GET', 'POST'])
    def edit_review(review_id):
        try:
            review, failed = own_review(review_id)
            if failed:
                return failed
            handover = get_handover(review['handover_id']) if review['kind'] == 'handover' else None
            room = room_factory().get_room(review['room_id']) if review['room_id'] else None
        except Exception:
            current_app.logger.exception('Review edit failed')
            return error_page('후기를 불러오지 못했어요.', 503)
        if request.method == 'GET':
            return form_page(review=review, room=room, edit_handover=handover)

        added = []
        try:
            check_csrf()
            # 방·물건은 바꿀 수 없으므로 원래 id로 검사한다.
            form = request.form.copy()
            if review['kind'] == 'handover':
                form['handover_id'] = review['handover_id']
                data = parse_handover_review(form, session['id'])
            else:
                form['room_id'] = review['room_id']
                data = parse_review(form, session['id'])
            removed = [name for name in request.form.getlist('remove_image') if name in review['images']]
            kept = [name for name in review['images'] if name not in removed]
            files = new_files()
            if len(kept) + len(files) > MAX_REVIEW_IMAGES:
                raise ValidationError(f'사진은 최대 {MAX_REVIEW_IMAGES}장까지 올릴 수 있어요.')
            added = _save_images(files) if files else []
            review_factory().update_review(review_id, data, kept + added)
        except ValidationError as exc:
            _delete_images(added)
            return form_page(400, review=review, room=room, edit_handover=handover, error=str(exc),
                             form=request.form)
        except Exception:
            _delete_images(added)
            current_app.logger.exception('Review update failed')
            return error_page('후기 수정에 실패했어요. 잠시 후 다시 시도해 주세요.', 503)
        _delete_images(removed)   # DB 저장이 끝난 뒤에 뺀 사진 파일을 지운다.
        return redirect(url_for('reviews.review_detail', review_id=review_id,
                                message='후기를 수정했어요.'), code=303)

    # ---------------- 삭제 ----------------
    @bp.post('/<review_id>/delete')
    def delete_review(review_id):
        try:
            check_csrf()
            review, failed = own_review(review_id)
            if failed:
                return failed
            images = review_factory().delete_review(review_id)
        except ValidationError as exc:
            return error_page(str(exc), 400)
        except Exception:
            current_app.logger.exception('Review delete failed')
            return error_page('후기 삭제에 실패했어요. 잠시 후 다시 시도해 주세요.', 503)
        _delete_images(images)
        return redirect(url_for('reviews.review_list'), code=303)

    # ---------------- 도움이 됐어요 ----------------
    @bp.post('/<review_id>/helpful')
    def toggle_helpful(review_id):
        """화면의 JS가 fetch로 부른다. 내가 쓴 후기에는 누를 수 없다."""
        try:
            check_csrf()
            review = review_factory().get_review(review_id)
            if review is None:
                return jsonify(error='등록된 후기가 없어요.'), 404
            if review.get('reviewer_id') == session['id']:
                return jsonify(error='내가 쓴 후기에는 누를 수 없어요.'), 403
            on, count = review_factory().toggle_helpful(review_id, session['id'])
        except ValidationError as exc:
            return jsonify(error=str(exc)), 400
        except Exception:
            current_app.logger.exception('Helpful toggle failed')
            return jsonify(error='잠시 후 다시 시도해 주세요.'), 503
        return jsonify(ok=True, on=on, count=count)

    return bp
