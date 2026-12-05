"""Standalone Flask entry point for the 이음방 room backend."""

import os
from pathlib import Path

from flask import Flask, render_template, request, send_from_directory

from database import RoomDBhandler
from routes.auth import register_auth_routes
from routes.handover import create_handover_blueprint
from routes.reviews import create_review_blueprint
from routes.rooms import create_room_blueprint
from routes.inquiries import create_inquiry_blueprint
from routes.room_dashboard import create_dashboard_blueprint
from routes.original_frontend import register_original_frontend
from routes.account_recovery import register_recovery_routes
from services.email_verification import EmailVerificationService, make_sender, make_text_sender
from services.handover_service import HandoverService
from services.review_service import ReviewService
from services.room_service import RoomService
from services.inquiry_service import InquiryService
from services.user_service import UserService


def _firebase_service():
    """Create a request-scoped room service backed by the existing Firebase."""
    return RoomService(RoomDBhandler().db)


def _firebase_user_service():
    """A 담당자: 회원 기능도 같은 Firebase 연결을 사용한다."""
    return UserService(RoomDBhandler().db)


def _firebase_review_service():
    """A 담당자: 거주 후기도 같은 Firebase 연결을 사용한다."""
    return ReviewService(RoomDBhandler().db)


def _firebase_handover_service():
    """A 담당자: 물려주기도 같은 Firebase 연결을 사용한다."""
    return HandoverService(RoomDBhandler().db)


def _firebase_verification_service():
    """A 담당자: 학교 이메일 인증번호 기록도 같은 Firebase에 둔다."""
    return EmailVerificationService(RoomDBhandler().db)


def create_app(service_factory=None, user_service_factory=None, review_service_factory=None,
               handover_service_factory=None, verification_service_factory=None, email_sender=None,
               text_sender=None, inquiry_service_factory=None):
    """Build the room backend, allowing tests to inject an in-memory service."""
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).with_name("templates")),
    )
    app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32)
    app.config["ROOM_UPLOAD_FOLDER"] = os.environ.get("ROOM_UPLOAD_FOLDER") or str(
        Path(app.root_path) / "static" / "room_uploads"
    )
    app.config["KAKAO_MAP_JS_KEY"] = os.environ.get("KAKAO_MAP_JS_KEY", "")
    app.config["MAX_CONTENT_LENGTH"] = 52 * 1024 * 1024

    @app.get('/static/room_uploads/<path:filename>')
    def uploaded_photo(filename):
        # Preserve A's existing image URLs when using an external persistent folder.
        return send_from_directory(app.config['ROOM_UPLOAD_FOLDER'], filename)

    room_factory = service_factory or _firebase_service
    review_factory = review_service_factory or (lambda: ReviewService(room_factory().db))
    handover_factory = handover_service_factory or (lambda: HandoverService(room_factory().db))
    app.register_blueprint(create_room_blueprint(room_factory, review_factory, handover_factory))
    register_auth_routes(app, user_service_factory or _firebase_user_service,
                         verification_service_factory or _firebase_verification_service,
                         email_sender or make_sender(logger=app.logger))

    def reset_codes():
        # 비밀번호 재설정 인증번호는 회원가입 인증번호와 다른 위치(password_codes)에 둔다.
        verifier = (verification_service_factory or _firebase_verification_service)()
        verifier.node = 'password_codes'
        return verifier
    @app.errorhandler(404)
    def not_found(_error):
        # 없는 주소로 들어오면 Flask 기본 영어 화면 대신 이음방 화면으로 안내한다.
        if request.args.get('format') == 'json' or request.path.startswith('/static/'):
            return {'error': '찾는 페이지가 없어요.'}, 404
        return render_template('rooms/error.html', message='찾는 페이지가 없어요. 주소를 다시 확인해 주세요.'), 404

    register_recovery_routes(app, user_service_factory or _firebase_user_service, reset_codes,
                             text_sender or make_text_sender(logger=app.logger))
    app.register_blueprint(create_review_blueprint(review_factory, room_factory, handover_factory))
    app.register_blueprint(create_handover_blueprint(handover_factory, room_factory))
    app.register_blueprint(create_inquiry_blueprint(
        inquiry_service_factory or (lambda: InquiryService(room_factory().db)), room_factory))
    app.register_blueprint(create_dashboard_blueprint(room_factory))
    register_original_frontend(app, room_factory, user_service_factory or _firebase_user_service,
                               review_factory, handover_factory)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
