"""Flask application: one implementation of the API, used locally and on Vercel."""
from __future__ import annotations

import csv
import io
import logging
import time
from collections import deque
from threading import Lock

from flask import Flask, Response, jsonify, request, send_from_directory

from . import __version__, ai, engine, validation
from .config import ROOT, STATIC_FILES, Config
from .db import Database
from .validation import ValidationError

log = logging.getLogger(__name__)

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; "
       "font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")


class RateLimiter:
    """Sliding-window limiter, per client and bucket. In-memory: protects one process, not a fleet."""

    def __init__(self, window: int = 60):
        self.window, self._hits, self._lock = window, {}, Lock()

    def allow(self, key: str, limit: int) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 5000:  # bound memory
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < self.window}
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True


def _csv_cell(value) -> str:
    """Neutralise spreadsheet formula injection (=, +, -, @ at the start of a cell)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def create_app(config: Config | None = None) -> Flask:
    cfg = config or Config()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_body_bytes
    app.json.ensure_ascii = False
    db = Database(cfg.db_path)
    db.initialize()
    limiter = RateLimiter()

    def client_ip() -> str:
        if cfg.behind_proxy:
            forwarded = request.headers.get("X-Forwarded-For", "")
            if forwarded:
                return forwarded.split(",")[0].strip()[:64]
        return request.remote_addr or "unknown"

    def body() -> dict:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValidationError("Send a JSON object with Content-Type: application/json.")
        return data

    def not_found(what: str):
        return jsonify(error=f"{what} not found."), 404

    # ---- cross-cutting ------------------------------------------------
    @app.before_request
    def throttle():
        if not request.path.startswith("/api/") or request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        bucket, limit = ("ai", cfg.ai_rate_limit) if request.path == "/api/generate" else ("write", cfg.rate_limit)
        if not limiter.allow(f"{client_ip()}:{bucket}", limit):
            return jsonify(error="Too many requests. Please wait a minute and try again."), 429
        return None

    @app.after_request
    def secure(response: Response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Cache-Control"] = "no-store" if request.path.startswith("/api/") else "no-cache"
        return response

    @app.errorhandler(ValidationError)
    def bad_input(exc):
        return jsonify(error=str(exc)), 400

    @app.errorhandler(404)
    def missing(_):
        return jsonify(error="Not found."), 404

    @app.errorhandler(405)
    def wrong_method(_):
        return jsonify(error="Method not allowed."), 405

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="That request is too large."), 413

    @app.errorhandler(Exception)
    def unexpected(exc):
        log.exception("Unhandled error: %s", exc)
        return jsonify(error="Something went wrong on our side. Please try again."), 500

    # ---- read endpoints -----------------------------------------------
    def build_context(params: dict) -> dict:
        business, catalog, campaigns = db.business(), db.products(), db.campaigns()
        product = db.product(params.get("product_id")) or (catalog[0] if catalog else {})
        return {"business": business, "catalog": catalog, "campaigns": campaigns, "product": product,
                "goal": params["goal"], "channel": params["channel"], "audience": params["audience"], "offer": params["offer"]}

    @app.get("/api/health")
    def health():
        return jsonify(ok=True, version=__version__, aiConfigured=cfg.ai_enabled)

    @app.get("/api/board")
    def board():
        business, products, campaigns = db.business(), db.products(), db.campaigns()
        goal = ai.goal_from_text(business.get("goal", ""))
        defaults = {}
        if products:
            params = {"goal": goal, "channel": "Instagram", "audience": "nearby customers", "offer": ""}
            ctx = {"business": business, "catalog": products, "campaigns": campaigns, "product": products[0], **params}
            defaults = {"goal": goal, "productId": products[0]["id"], **{k: ai.baseline(k, ctx) for k in ("audiences", "offers")}}
        return jsonify(business=business, products=products, campaigns=campaigns, insights=engine.analyze(campaigns, business),
                       defaults=defaults, aiConfigured=cfg.ai_enabled, demoMode=not cfg.ai_enabled)

    @app.get("/api/export.csv")
    def export():
        headers = ["Campaign", "Product", "Goal", "Channel", "Start", "End", "Status", "Audience", "Offer",
                   "Budget", "Reach", "Clicks", "Orders", "Spend"]
        keys = ["name", "product_name", "goal", "channel", "start_date", "end_date", "status", "audience", "offer",
                "budget", "reach", "clicks", "orders", "spend"]
        out = io.StringIO()
        writer = csv.writer(out, quoting=csv.QUOTE_ALL)
        writer.writerow(headers)
        for c in db.campaigns():
            writer.writerow([_csv_cell(c[k]) for k in keys])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=marketmate-campaigns.csv"})

    # ---- business ------------------------------------------------------
    @app.post("/api/business")
    def save_business():
        return jsonify(db.update_business(validation.business(body())))

    # ---- products ------------------------------------------------------
    @app.post("/api/products")
    def create_product():
        return jsonify(db.create_product(validation.product(body()))), 201

    @app.put("/api/products/<int:product_id>")
    def update_product(product_id: int):
        row = db.update_product(product_id, validation.product(body()))
        return jsonify(row) if row else not_found("Product")

    @app.delete("/api/products/<int:product_id>")
    def delete_product(product_id: int):
        return jsonify(ok=True) if db.delete_product(product_id) else not_found("Product")

    # ---- campaigns -----------------------------------------------------
    @app.post("/api/campaigns")
    def create_campaign():
        return jsonify(db.create_campaign(validation.campaign(body()))), 201

    @app.put("/api/campaigns/<int:campaign_id>")
    def update_campaign(campaign_id: int):
        row = db.update_campaign(campaign_id, validation.campaign(body()))
        return jsonify(row) if row else not_found("Campaign")

    @app.delete("/api/campaigns/<int:campaign_id>")
    def delete_campaign(campaign_id: int):
        return jsonify(ok=True) if db.delete_campaign(campaign_id) else not_found("Campaign")

    @app.post("/api/results/<int:campaign_id>")
    def save_results(campaign_id: int):
        return jsonify(ok=True) if db.save_results(campaign_id, validation.results(body())) else not_found("Campaign")

    # ---- generation ----------------------------------------------------
    @app.post("/api/generate")
    def generate():
        params = validation.generate_request(body())
        mode = params.pop("mode")
        return jsonify(ai.generate(mode, build_context(params), cfg))

    # ---- static front end (explicit allow-list only) ------------------
    @app.get("/")
    def index():
        return send_from_directory(ROOT, "index.html")

    @app.get("/<path:name>")
    def static_file(name: str):
        if name in STATIC_FILES:
            return send_from_directory(ROOT, name)
        return jsonify(error="Not found."), 404

    return app
