"""Flask application: one implementation of the API, used locally and on Vercel."""
from __future__ import annotations

import csv
import io
import logging
import time
from collections import deque
from dataclasses import replace
from threading import Lock

from flask import Flask, Response, g, jsonify, request, send_from_directory

from . import __version__, ai, engine, validation
from .config import ROOT, STATIC_FILES, Config
from .db import Database
from .supabase import SupabaseDatabase, SupabaseError, verify_access_token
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
    local_db = None
    if not cfg.supabase_enabled and not cfg.vercel:
        local_db = Database(cfg.db_path)
        local_db.initialize()
    demo_db = local_db
    if demo_db is None:
        demo_db = Database(cfg.db_path.with_name("marketmate-demo.sqlite3"))
        demo_db.initialize()
    limiter = RateLimiter()

    def database():
        if cfg.supabase_enabled:
            return SupabaseDatabase(
                cfg.supabase_url, cfg.supabase_anon_key, g.access_token, g.user_id,
            )
        if cfg.vercel:
            raise SupabaseError(503, "Supabase is not configured for this deployment.")
        return local_db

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
        bucket, limit = ("ai", cfg.ai_rate_limit) if request.path in ("/api/generate", "/api/demo/generate") else ("write", cfg.rate_limit)
        if not limiter.allow(f"{client_ip()}:{bucket}", limit):
            return jsonify(error="Too many requests. Please wait a minute and try again."), 429
        return None

    @app.before_request
    def authenticate():
        public_routes = {"/api/health", "/api/public-config", "/api/demo/board", "/api/demo/export.csv", "/api/demo/generate"}
        if not request.path.startswith("/api/") or request.path in public_routes:
            return None
        if not cfg.supabase_enabled:
            if cfg.vercel:
                return jsonify(error="Supabase is not configured for this deployment."), 503
            return None
        authorization = request.headers.get("Authorization", "")
        scheme, _, access_token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not access_token.strip():
            return jsonify(error="Please sign in to continue."), 401
        try:
            user = verify_access_token(cfg.supabase_url, cfg.supabase_anon_key, access_token.strip())
        except SupabaseError as exc:
            return jsonify(error=str(exc)), exc.status
        if not user:
            return jsonify(error="Your session is invalid or expired. Please sign in again."), 401
        g.access_token = access_token.strip()
        g.user_id = user["id"]
        return None

    @app.after_request
    def secure(response: Response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        csp = CSP
        if cfg.supabase_enabled:
            csp = csp.replace("connect-src 'self';", "connect-src 'self' https://*.supabase.co;")
        response.headers["Content-Security-Policy"] = csp
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Cache-Control"] = "no-store" if request.path.startswith("/api/") else "no-cache"
        return response

    @app.errorhandler(ValidationError)
    def bad_input(exc):
        return jsonify(error=str(exc)), 400

    @app.errorhandler(SupabaseError)
    def data_service_error(exc):
        return jsonify(error=str(exc)), exc.status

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
    def build_context(params: dict, db=None) -> dict:
        source = db if db is not None else database()
        business, catalog, campaigns = source.business(), source.products(), source.campaigns()
        if not business:
            raise ValidationError("Create your business profile before generating suggestions.")
        product = source.product(params.get("product_id")) or (catalog[0] if catalog else {})
        return {"business": business, "catalog": catalog, "campaigns": campaigns, "product": product,
                "goal": params["goal"], "channel": params["channel"], "audience": params["audience"], "offer": params["offer"]}

    def board_payload(db, demo: bool = False) -> dict:
        business, products, campaigns = db.business(), db.products(), db.campaigns()
        if not business:
            return {"business": None, "products": [], "campaigns": [], "insights": engine.analyze([], {}),
                    "defaults": {}, "aiConfigured": cfg.ai_enabled and not demo, "demoMode": demo}
        goal = ai.goal_from_text(business.get("goal", ""))
        defaults = {}
        if products:
            params = {"goal": goal, "channel": "Instagram", "audience": "nearby customers", "offer": ""}
            ctx = {"business": business, "catalog": products, "campaigns": campaigns, "product": products[0], **params}
            defaults = {"goal": goal, "productId": products[0]["id"], **{k: ai.baseline(k, ctx) for k in ("audiences", "offers")}}
        return {"business": business, "products": products, "campaigns": campaigns,
                "insights": engine.analyze(campaigns, business), "defaults": defaults,
                "aiConfigured": cfg.ai_enabled and not demo, "demoMode": demo or not cfg.ai_enabled}

    def export_response(db) -> Response:
        headers = ["Campaign", "Product", "Goal", "Channel", "Start", "End", "Status", "Audience", "Offer",
                   "Budget", "Reach", "Clicks", "Orders", "Spend"]
        keys = ["name", "product_name", "goal", "channel", "start_date", "end_date", "status", "audience", "offer",
                "budget", "reach", "clicks", "orders", "spend"]
        out = io.StringIO()
        writer = csv.writer(out, quoting=csv.QUOTE_ALL)
        writer.writerow(headers)
        for campaign in db.campaigns():
            writer.writerow([_csv_cell(campaign[key]) for key in keys])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=marketmate-campaigns.csv"})

    @app.get("/api/health")
    def health():
        return jsonify(ok=True, version=__version__, aiConfigured=cfg.ai_enabled,
                       supabaseConfigured=cfg.supabase_enabled)

    @app.get("/api/public-config")
    def public_config():
        if cfg.supabase_enabled:
            return jsonify(mode="supabase", supabaseUrl=cfg.supabase_url,
                           supabaseAnonKey=cfg.supabase_anon_key)
        if cfg.vercel:
            return jsonify(mode="unconfigured")
        return jsonify(mode="local")

    @app.get("/api/board")
    def board():
        return jsonify(board_payload(database()))

    @app.get("/api/demo/board")
    def demo_board():
        return jsonify(board_payload(demo_db, demo=True))

    @app.get("/api/export.csv")
    def export():
        return export_response(database())

    @app.get("/api/demo/export.csv")
    def demo_export():
        return export_response(demo_db)

    # ---- business ------------------------------------------------------
    @app.post("/api/business")
    def save_business():
        return jsonify(database().update_business(validation.business(body())))

    # ---- products ------------------------------------------------------
    @app.post("/api/products")
    def create_product():
        return jsonify(database().create_product(validation.product(body()))), 201

    @app.put("/api/products/<int:product_id>")
    def update_product(product_id: int):
        row = database().update_product(product_id, validation.product(body()))
        return jsonify(row) if row else not_found("Product")

    @app.delete("/api/products/<int:product_id>")
    def delete_product(product_id: int):
        return jsonify(ok=True) if database().delete_product(product_id) else not_found("Product")

    # ---- campaigns -----------------------------------------------------
    @app.post("/api/campaigns")
    def create_campaign():
        return jsonify(database().create_campaign(validation.campaign(body()))), 201

    @app.put("/api/campaigns/<int:campaign_id>")
    def update_campaign(campaign_id: int):
        row = database().update_campaign(campaign_id, validation.campaign(body()))
        return jsonify(row) if row else not_found("Campaign")

    @app.delete("/api/campaigns/<int:campaign_id>")
    def delete_campaign(campaign_id: int):
        return jsonify(ok=True) if database().delete_campaign(campaign_id) else not_found("Campaign")

    @app.post("/api/results/<int:campaign_id>")
    def save_results(campaign_id: int):
        return jsonify(ok=True) if database().save_results(campaign_id, validation.results(body())) else not_found("Campaign")

    # ---- generation ----------------------------------------------------
    @app.post("/api/generate")
    def generate():
        params = validation.generate_request(body())
        mode = params.pop("mode")
        return jsonify(ai.generate(mode, build_context(params), cfg))

    @app.post("/api/demo/generate")
    def demo_generate():
        params = validation.generate_request(body())
        mode = params.pop("mode")
        return jsonify(ai.generate(mode, build_context(params, demo_db), replace(cfg, gemini_key="")))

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
