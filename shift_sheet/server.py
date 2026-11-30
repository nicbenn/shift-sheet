"""Local HTTP server for the shift sheet editor."""

from __future__ import annotations

import os
import sys

from flask import Flask, jsonify, request, send_from_directory

from shift_sheet.model import SheetError, compute
from shift_sheet.pdf import render_pdf


def rasterize(pdf: bytes) -> bytes:
    import pymupdf

    document = pymupdf.open(stream=pdf, filetype="pdf")
    try:
        page = document[0]
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.7, 1.7), alpha=False)
        return pixmap.tobytes("png")
    finally:
        document.close()


def static_dir() -> str:
    """Editor files live in public/ so Vercel can serve them and the local app can too."""
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "public")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")


def create_app() -> Flask:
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

    def _payload():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise SheetError("The sheet data could not be read.")
        return payload

    @app.post("/api/compute")
    def api_compute():
        try:
            result = compute(_payload())
        except SheetError as error:
            return jsonify({"error": str(error)}), 400
        return jsonify(result.as_dict())

    @app.post("/api/preview")
    def api_preview():
        try:
            pdf, warning = render_pdf(_payload())
            as_png = request.args.get("format") == "png"
            body = rasterize(pdf) if as_png else pdf
        except SheetError as error:
            return jsonify({"error": str(error)}), 400
        except Exception as error:  # noqa: BLE001 - surface a readable local error
            return jsonify({"error": f"Could not draw the sheet: {error}"}), 400
        mime = "image/png" if request.args.get("format") == "png" else "application/pdf"
        response = app.response_class(body, mimetype=mime)
        if warning:
            response.headers["X-Fit-Warning"] = warning
        return response

    return app


app = create_app()
