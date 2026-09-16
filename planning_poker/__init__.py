from __future__ import annotations

import logging
from dataclasses import dataclass

from flask import Flask, jsonify, render_template, request

from .api import archive_routes, auth_routes, room_routes
from .config import Config
from .errors import AppError
from .repositories.memory import (InMemoryIdentityRepository,
                                  InMemoryOtpRepository,
                                  InMemoryRoomRepository,
                                  InMemorySessionRepository)
from .services.archive import ArchiveService
from .services.auth import AuthService
from .services.mailer import build_mailer
from .services.rooms import RoomService
from .web import views


@dataclass
class Services:
    """Dependency container — swap any implementation without touching routes."""
    config: Config
    auth: AuthService
    rooms: RoomService
    archive: ArchiveService


def build_services(config: Config) -> Services:
    mailer = build_mailer(config)
    auth = AuthService(config, InMemoryOtpRepository(), InMemorySessionRepository(),
                       InMemoryIdentityRepository(), mailer)
    archive = ArchiveService(config)
    rooms = RoomService(config, InMemoryRoomRepository(), archive, auth)
    return Services(config=config, auth=auth, rooms=rooms, archive=archive)


def create_app(config: Config | None = None) -> Flask:
    config = config or Config()
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")

    app = Flask(__name__)
    app.config.update(SECRET_KEY=config.secret_key, JSON_SORT_KEYS=False)
    app.extensions["planning_poker"] = build_services(config)

    app.register_blueprint(views.bp)
    app.register_blueprint(auth_routes.bp)
    app.register_blueprint(room_routes.bp)
    app.register_blueprint(archive_routes.bp)

    @app.errorhandler(AppError)
    def handle_app_error(error: AppError):
        if request.path.startswith("/api/"):
            return jsonify(error.to_dict()), error.status
        return render_template("home.html", error=error.message), error.status

    @app.errorhandler(404)
    def handle_404(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Unknown endpoint.", "code": "not_found"}), 404
        return render_template("home.html", error="Page not found."), 404

    @app.errorhandler(Exception)
    def handle_unexpected(error: Exception):
        app.logger.exception("unhandled error")
        if request.path.startswith("/api/"):
            return jsonify({"error": "Unexpected server error.",
                            "code": "server_error"}), 500
        return render_template("home.html",
                               error="Unexpected server error."), 500

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok", "env": config.env})

    return app
