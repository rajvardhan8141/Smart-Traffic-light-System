"""Smart Traffic Management System - application entry point.
Run:  python app.py   then open http://127.0.0.1:5000"""
import logging
import os
from flask import Flask, render_template

import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

try:
    from flask_socketio import SocketIO
except ImportError:           # dashboard falls back to HTTP polling
    SocketIO = None

PAGES = {"/": ("dashboard.html", "Dashboard"), "/live": ("live.html", "Live Monitoring"),
         "/signals": ("signals.html", "Signal Management"), "/emergency": ("emergency.html", "Emergency"),
         "/analytics": ("analytics.html", "Analytics"), "/settings": ("settings.html", "Settings")}


def create_app(use_db=True, start_engine=True, db_uri=None):
    app = Flask(__name__, template_folder="frontend/templates", static_folder="frontend/static")
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)

    repo, settings = None, dict(config.DEFAULT_SETTINGS)
    if use_db:
        try:
            from database.init_db import init_db
            from backend.database import repository
            init_db(uri=db_uri)
            repo, settings = repository, repository.load_settings()
        except Exception as e:   # the UI still works in memory-only mode
            log.error("Database unavailable (%s). Running without persistence.", e)

    if repo is not None:
        from database import models as _m

        @app.teardown_appcontext
        def _release_session(exc=None):    # one DB session per request thread
            _m.Session.remove()

    socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading") if SocketIO else None
    from backend.services.engine import TrafficEngine
    engine = TrafficEngine(settings, repo, emit=(lambda s: socketio.emit("state", s)) if socketio else None)
    app.config.update(ENGINE=engine, REPO=repo, SOCKETIO=socketio)

    from backend.routes.api import bp
    app.register_blueprint(bp, url_prefix="/api")

    for path, (tpl, title) in PAGES.items():
        app.add_url_rule(path, tpl, (lambda t=tpl, ti=title: render_template(t, title=ti, realtime=bool(socketio),
                                                                              roads=config.ROADS)))
    if start_engine:
        engine.start()
    return app


if __name__ == "__main__":
    app = create_app()
    sio = app.config["SOCKETIO"]
    log.info("Open http://127.0.0.1:5000  (real-time: %s)", "Socket.IO" if sio else "HTTP polling")
    if sio:
        sio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)
    else:
        app.run(host="0.0.0.0", port=5000, threaded=True)
