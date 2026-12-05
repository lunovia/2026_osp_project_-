"""Serve the team's actual frontend, with a data/transport adapter only.

No copied layout or replacement stylesheet: HTML is read from frontend on every
request, styles/common.js are served byte-for-byte. Demo scripts are replaced at
the HTTP boundary; source files are never written by this module.
"""
import json
import re
import secrets
from html import escape
from pathlib import Path
from urllib.parse import quote

from flask import Blueprint, Response, abort, current_app, redirect, render_template, request, send_from_directory, session
from werkzeug.datastructures import MultiDict
from werkzeug.exceptions import HTTPException

from services.room_service import ROOM_TYPES, parse_filters
from services.email_verification import CODE_TTL
from services.review_service import room_review_summaries, summarize_reviews
from services.favorite_service import FavoriteService
from services.handover_delivery import visible_handover

FRONTEND = Path(__file__).resolve().parents[2] / 'frontend'
PAGES = {
    'home': 'files/index.html', 'post': 'files/post.html', 'detail': 'files/detail.html',
    'map': 'ieumbang/map.html', 'drafts': 'files/drafts.html',
    'login': 'ieumbang/login.html', 'signup': 'ieumbang/signup.html',
    'reviews': "ieumbang-Mary'sPart/ReviewList.html",
    'review-post': "ieumbang-Mary'sPart/ReviewWritingpg.html",
    'review-detail': "ieumbang-Mary'sPart/Reviewdetails.html",
    'inquiry': 'files/inquiry.html', 'inbox': 'files/inbox.html',
}
INLINE = re.compile(r'<script(?![^>]*\bsrc=)[^>]*>.*?</script>', re.S | re.I)


def render_original(page, payload=None, status=200):
    relative = PAGES[page]
    source = (FRONTEND / relative).read_text(encoding='utf-8')
    # Keep presentation scripts. Only scripts that contain demo records, fake
    # submission/OTP or browser-only messages are replaced by server bindings.
    if page in {'post', 'detail', 'reviews', 'review-post', 'review-detail', 'inquiry', 'inbox'}:
        source = INLINE.sub('', source)
    elif page == 'signup':
        source = INLINE.sub(lambda m: '' if 'DEV_BYPASS' in m[0] else m[0], source)
    elif page == 'drafts':
        source = source.replace("'ieumbang_drafts'", json.dumps('eumbang_room_drafts:' + session.get('id', '')))
        source = source.replace("return JSON.parse(localStorage.getItem(K)||'[]')", "return JSON.parse(localStorage.getItem(K)||'[]').map(window.originalDraft)")
    # Share A's current server-rendered navigation without modifying source files.
    source = source.replace('<div id="ieum-header"></div>', '')
    source = re.sub(r'<script src="(?:../)?ieumbang/common\.js"></script>|<script src="common\.js"></script>',
                    '<script src="/static/js/common.js"></script>', source)
    source = re.sub(r'href="(?:../ieumbang/)?common\.css"',
                    'href="/static/css/common.css"', source)
    header = render_template('_header.html')
    source = re.sub(r'<body\b[^>]*>', lambda match: match[0] + header, source, count=1)
    data = dict(page=page, user={'id': session.get('id'), 'nick': session.get('nickname')},
                auth_csrf=session.setdefault('auth_csrf', secrets.token_urlsafe(32)),
                kakao_key=current_app.config.get('KAKAO_MAP_JS_KEY', ''), **(payload or {}))
    encoded = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    base = '/frontend/' + relative.rsplit('/', 1)[0] + '/'
    source = source.replace('<head>', '<head><base href="' + base + '"><script id="original-backend-data" type="application/json">' + encoded + '</script>', 1)
    csrf = data.get('csrf_token', data['auth_csrf'])
    source = source.replace('</body>', '<input type="hidden" name="csrf_token" value="' + escape(csrf, quote=True) + '"></body>')
    source = source.replace('</body>', '<script src="/static/original-bridge.js" defer></script></body>')
    if page == 'inbox':
        source = source.replace('class="ieum-page"', 'class="ieum-scroll"')
        source = source.replace('</head>', '<link rel="stylesheet" href="/static/css/room-dashboard.css"></head>')
        source = source.replace('<script src="/static/original-bridge.js"', '<script src="/static/visit-controls.js" defer></script><script src="/static/original-bridge.js"')
    if page in {'map', 'detail'}:
        source = source.replace('</head>', '<link rel="stylesheet" href="/static/css/room-insights.css"><script src="/static/room-insights.js"></script></head>')
    response = Response(source, status=status, mimetype='text/html')
    response.headers['Cache-Control'] = 'no-store'
    return response


def register_original_frontend(app, room_factory, user_factory, review_factory, handover_factory):
    bp = Blueprint('original_frontend', __name__)

    def token(key):
        return session.setdefault(key, secrets.token_urlsafe(32))

    @bp.post('/frontend-api/auth/<action>')
    def auth_action(action):
        if action not in {'login', 'signup', 'logout'}:
            abort(404)
        # Use A's handlers, including CSRF, consent, email-code/session matching,
        # phone normalization and password hashing. No independent signup logic.
        return current_app.view_functions[action]()

    def page_data(page, identifier=None):
        data = {}
        if page == 'signup':
            data.update(verified_email=session.get('verified_email', ''), code_ttl=CODE_TTL)
        if page in {'map', 'home', 'post', 'reviews', 'review-post'}:
            data['rooms'] = room_factory().search_rooms(parse_filters(MultiDict()))
        if page in {'map', 'home'}:
            counts = {}
            for item in handover_factory().list_handovers(status='available'):
                counts[item.get('room_id')] = counts.get(item.get('room_id'), 0) + 1
            data['handover_counts'] = counts
        if page == 'map':
            data['favorite_ids'] = FavoriteService(room_factory().db).ids(session['id'])
            data['review_summaries'] = room_review_summaries(review_factory().list_reviews(kind='room'))
        if page == 'post':
            data.update(csrf_token=token('room_csrf'), form=request.form.to_dict(flat=False), room_types=ROOM_TYPES)
        if page in {'detail', 'inquiry'}:
            data['room'] = room_factory().get_room(identifier or request.args.get('id'))
            if not data['room']:
                abort(404)
            if page == 'detail':
                data['is_favorite'] = data['room']['room_id'] in FavoriteService(room_factory().db).ids(session['id'])
                data['dashboard_csrf'] = token('dashboard_csrf')
                data['reviews'] = review_factory().list_reviews(data['room']['room_id'])
                data['review_summary'] = summarize_reviews(data['reviews'])
                data['handovers'] = [visible_handover(item, session['id']) for item in handover_factory().list_handovers(room_id=data['room']['room_id'])]
                rid = data['room']['room_id']
                data['review_list_url'] = '/reviews/?room_id=' + rid
                if data['room']['owner_id'] == session.get('id'):
                    data['handover_register_url'] = '/handover/register?room_id=' + rid
                else:
                    data['review_register_url'] = '/reviews/register?room_id=' + rid
        if page == 'reviews':
            data['reviews'] = review_factory().list_reviews(request.args.get('room_id') or None)
        if page == 'review-post':
            data['rooms'] = [r for r in data['rooms'] if r['owner_id'] != session.get('id')]
            data.update(csrf_token=token('review_csrf'), selected_room=request.args.get('room_id', ''))
        if page == 'review-detail':
            data['review'] = review_factory().get_review(identifier or request.args.get('id'))
            if not data['review']:
                abort(404)
            data['room'] = room_factory().get_room(data['review']['room_id'])
        return data

    def page_response(page, identifier=None):
        if page not in {'login', 'signup'} and not session.get('id'):
            from routes.auth import _safe_next
            return redirect('/login?next=' + quote(_safe_next(request.full_path.rstrip('?'))))
        try:
            return render_original(page, page_data(page, identifier))
        except HTTPException:
            raise
        except Exception:
            current_app.logger.exception('Original frontend data unavailable')
            return render_original(page, dict(rooms=[], reviews=[], handovers=[], handover_counts={},
                                   error='정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.'), 503)

    @bp.get('/frontend/<path:filename>')
    def frontend_file(filename):
        page = next((key for key, value in PAGES.items() if value == filename), None)
        if page == 'inquiry':
            from urllib.parse import urlencode
            return redirect('/inquiries/new?' + urlencode(dict(
                room_id=request.args.get('id', ''), mode=request.args.get('mode', 'ask'))))
        if page == 'inbox':
            return redirect('/inquiries/' + ('?tab=recv' if request.args.get('tab') == 'recv' else ''))
        canonical = {'login': '/login', 'signup': '/signup', 'reviews': '/reviews/',
                     'review-post': '/reviews/register', 'review-detail': '/reviews/'}
        if page in canonical:
            target = canonical[page]
            if page == 'review-detail':
                target += quote(request.args.get('id', ''), safe='')
            query = request.query_string.decode('utf-8', errors='replace')
            return redirect(target + ('?' + query if query else ''))
        if page:
            return page_response(page)
        if filename in {'index.html', 'files/find.html'}:
            return redirect('/frontend/' + PAGES['login' if filename == 'index.html' else 'map'])
        # These are server adapters, not edits to the original JS files.
        if filename == 'files/app.js':
            original = (FRONTEND / filename).read_text(encoding='utf-8')
            # The team's actual chip/star/range/counter code, without demo room
            # records, fake uploads or numeric sample-ID gallery behavior.
            widgets = original[original.index('/* 클릭 처리'):original.index('/* 사진 추가')]
            return Response('const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];\n' + widgets,
                            mimetype='application/javascript')
        replacements = {'ieumbang/auth.js': 'original-auth.js',
                        'ieumbang/map.js': 'original-map.js', 'ieumbang/kakao-map.js': 'original-kakao.js'}
        if filename in replacements:
            return send_from_directory(Path(app.root_path) / 'static', replacements[filename])
        if filename == 'ieumbang/kakao-config.js':
            return Response('window.KAKAO_MAP_KEY=' + json.dumps(app.config.get('KAKAO_MAP_JS_KEY', '')) + ';', mimetype='application/javascript')
        if Path(filename).suffix.lower() not in {'.css', '.js', '.png', '.jpg', '.jpeg', '.webp', '.svg', '.woff', '.woff2'}:
            abort(404)
        return send_from_directory(FRONTEND, filename)

    @app.before_request
    def original_pages():
        if request.method != 'GET' or request.args.get('format') == 'json':
            return None
        page = {'rooms.home': 'home', 'rooms.room_list': 'map',
                'rooms.register_room': 'post', 'rooms.room_detail': 'detail',
                'rooms.drafts': 'drafts'}.get(request.endpoint)
        if page:
            if page in {'login', 'signup'} and session.get('id'):
                return redirect('/rooms/home')
            return page_response(page, (request.view_args or {}).get('room_id') or (request.view_args or {}).get('review_id'))

    app.register_blueprint(bp)
