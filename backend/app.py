import os
import secrets
from pathlib import Path

from flask import Flask

from backend.db import close_db, init_db
from backend.routes import bp

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def create_app(test_config=None):
    app = Flask(
        __name__,
        template_folder=str(PROJECT_ROOT / "frontend" / "templates"),
        static_folder=str(PROJECT_ROOT / "frontend" / "static"),
    )
    instance_dir = PROJECT_ROOT / "instance"
    instance_dir.mkdir(parents=True, exist_ok=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SEATING_SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("SEATING_DATABASE", str(instance_dir / "seating.db")),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        LOGIN_RATE_LIMIT=5,
        LOGIN_RATE_WINDOW=900,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SEATING_COOKIE_SECURE") == "1",
    )
    if test_config:
        app.config.update(test_config)
    init_db(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(bp)
    return app


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")
