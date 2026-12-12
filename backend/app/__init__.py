"""Think Positive Always API — application factory."""

from __future__ import annotations

import logging
import re
import secrets

from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .config import INSTANCE_DIR, get_config
from .extensions import cors, db, jwt, limiter, migrate
from .storage.uploads import UploadRequest
from .utils.errors import register_error_handlers


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_connection, _record):
    # Enforce foreign keys on SQLite (PostgreSQL always does).
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(
    config_name: str | None = None, overrides: dict | None = None, *, validate: bool = True
) -> Flask:
    """``validate=False`` is only for ``flask deploy check`` (app/preflight.py), which
    reports the same problems as errors instead of refusing to start."""
    config = get_config(config_name)
    if validate and hasattr(config, "validate"):
        config.validate()

    app = Flask(__name__, instance_path=str(INSTANCE_DIR))
    app.request_class = UploadRequest
    app.config.from_object(config)
    if overrides:
        app.config.update(overrides)
    app.json.sort_keys = False
    app.config["ENV_NAME"] = config.__name__.removesuffix("Config").lower()
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    if app.config.get("TRUST_PROXY"):
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # No db.create_all() here: the schema is managed only by explicit migrations.
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    limiter.init_app(app)
    # Public API only, approved origins only, no credentials. The admin API is
    # served same-origin (Vite proxy / Nginx), so it needs no CORS at all.
    cors.init_app(
        app,
        resources={r"/api/v1/(?!admin).*": {"origins": app.config["CORS_ORIGINS"]}},
        methods=["GET", "OPTIONS"],
        supports_credentials=False,
        max_age=600,
    )

    from . import models  # noqa: F401  (register models for Flask-Migrate)
    from .api import api_v1
    from .auth.session import init_jwt_callbacks
    from .cli import register_cli

    init_jwt_callbacks(app)
    app.register_blueprint(api_v1)
    register_error_handlers(app)
    register_cli(app)

    if app.config.get("MEDIA_SERVE_FROM_FLASK"):
        _register_media_route(app)
    _register_redirect_fallback(app)

    @app.before_request
    def request_id():
        # One id per request, in the response header and in error logs, so a visitor's
        # report ("it failed at 10:42") can be matched to the server log. Nginx may pass its
        # own ($request_id); anything else is replaced.
        from flask import g, request

        incoming = request.headers.get("X-Request-ID", "")
        g.request_id = incoming if _REQUEST_ID.fullmatch(incoming) else secrets.token_hex(8)

    @app.after_request
    def deliver_certificate_emails(response):
        # Certificates issued during this request are emailed only after it committed
        # successfully; a delivery problem never changes the response or the completion.
        # Requests that issued no certificate (nearly all) return at once, without touching
        # the database session.
        from .services.courses import certificates

        if not (db.session.registry.has() and certificates.has_queued()):
            return response
        try:
            if response.status_code < 400:
                certificates.send_queued()
            else:
                certificates.discard_queued()
        except Exception:  # noqa: BLE001 - never affects the response
            app.logger.exception("certificate email delivery hook failed")
        return response

    @app.after_request
    def security_headers(response):
        from flask import g

        if "request_id" in g:
            response.headers["X-Request-ID"] = g.request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    if not app.debug and not app.testing:
        logging.basicConfig(level=logging.INFO)

    return app


_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


def _register_media_route(app: Flask) -> None:
    """Development/test only: serve public media derivatives (Nginx does this in production)."""
    from flask import abort, send_file

    from .storage import StorageError, get_storage

    prefix = app.config["MEDIA_PUBLIC_BASE_URL"]
    if not prefix.startswith("/"):
        return

    @app.get(f"{prefix.rstrip('/')}/<path:key>")
    def media_file(key: str):
        try:
            path = get_storage().public_file(key)
        except (StorageError, AttributeError):
            abort(404)
        if not path.is_file():
            abort(404)
        response = send_file(path, conditional=True, max_age=31536000)
        # Variant paths are versioned, so they never change once written.
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def _register_redirect_fallback(app: Flask) -> None:
    """Nginx asks this endpoint about paths that have no static file (see deploy/nginx).

    It answers with the CMS redirect (real 301/302/307/308) or 404, so redirects
    take effect immediately without regenerating or reloading the Nginx config.
    """
    from flask import abort, redirect, request

    @app.route("/_redirect/<path:path>", methods=["GET", "HEAD"])
    def redirect_fallback(path: str):
        from .services.redirect_service import resolve, with_query

        found = resolve("/" + path)
        if found is None:
            abort(404)
        destination = with_query(found["destination"], request.query_string.decode("latin-1"))
        response = redirect(destination, code=found["status_code"])
        response.headers["Cache-Control"] = "public, max-age=300"
        return response
