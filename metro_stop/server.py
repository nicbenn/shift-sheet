"""Local page for looking up a stop code."""

from __future__ import annotations

import os
import sys
import threading

from flask import Flask, jsonify, request, send_from_directory

from metro_stop.feed import FeedError, connect, ensure_database
from metro_stop.lookup import LookupError, format_date, lookup
from metro_stop.lookup import _parse_date


def static_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "metro_stop", "static")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class FeedStore:
    """One timetable index, shared by the page. Rebuilt when the feed is updated."""

    def __init__(self, echo=None):
        self._state = threading.Lock()
        self._build = threading.Lock()
        self._conn = None
        self.echo = echo
        self.ready = False
        self.message = "Starting"
        self.error = None
        self.feed = None

    def _set_message(self, message: str) -> None:
        with self._state:
            changed = message != self.message
            self.message = message
        if changed and self.echo:
            self.echo(message)

    def status(self) -> dict:
        with self._state:
            body = {"ready": self.ready, "message": self.message, "error": self.error}
            if self.feed:
                body["version"] = self.feed["version"]
                body["start"] = self.feed["start"]
                body["end"] = self.feed["end"]
            return body

    def _remember(self) -> None:
        meta = {row["key"]: row["value"] for row in self._conn.execute("SELECT key, value FROM meta")}
        start = _parse_date(meta.get("feed_start", ""))
        end = _parse_date(meta.get("feed_end", ""))
        self.feed = {
            "version": meta.get("feed_version") or "",
            "start": format_date(start) if start else "",
            "end": format_date(end) if end else "",
        }

    def ensure(self, force: bool = False) -> None:
        with self._build:
            with self._state:
                self.ready = False
                self.error = None
                if self._conn is not None:
                    self._conn.close()
                    self._conn = None
            try:
                path = ensure_database(force=force, progress=self._set_message)
                connection = connect(path)
            except (FeedError, OSError) as error:
                with self._state:
                    self.error = str(error)
                    self.message = str(error)
                    self.ready = False
                return
            with self._state:
                self._conn = connection
                self._remember()
                self.ready = True
                self.message = "Timetable is ready."

    def open_ready(self, db_path) -> None:
        """Point the page at an index that is already built. Used by tests."""
        connection = connect(db_path)
        with self._state:
            self._conn = connection
            self._remember()
            self.ready = True
            self.error = None
            self.message = "Timetable is ready."

    def close(self) -> None:
        with self._state:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
            self.ready = False

    def lookup_code(self, code: str, stop_id: str | None):
        with self._state:
            if not self.ready or self._conn is None:
                raise LookupError(self.error or "The timetable is still loading.", 503)
            return lookup(self._conn, code, stop_id or None)


def create_app(store: FeedStore) -> Flask:
    app = Flask(__name__)

    @app.after_request
    def no_cache(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return send_from_directory(static_dir(), "index.html")

    @app.get("/static/<path:name>")
    def assets(name):
        return send_from_directory(static_dir(), name)

    @app.get("/api/status")
    def api_status():
        return jsonify(store.status())

    @app.post("/api/refresh")
    def api_refresh():
        store.ensure(force=True)
        body = store.status()
        if body.get("error"):
            return jsonify(body), 502
        return jsonify(body)

    @app.get("/api/stops/<code>")
    def api_stop(code):
        try:
            result = store.lookup_code(code, request.args.get("stopId"))
        except LookupError as error:
            return jsonify({"error": str(error)}), error.status
        return jsonify(result)

    return app
