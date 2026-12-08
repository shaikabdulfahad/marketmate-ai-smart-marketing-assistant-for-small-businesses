#!/usr/bin/env python3
"""MarketMate prototype API and static-file server. Uses only Python's standard library."""
from __future__ import annotations

import json
import mimetypes
import os
import sqlite3
import urllib.error
import urllib.request
from collections import deque
from threading import Lock
from datetime import date, timedelta, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
if os.environ.get("VERCEL"):
    DEFAULT_DB_PATH = Path("/tmp/marketmate.sqlite3")
else:
    DEFAULT_DB_PATH = ROOT / "marketmate.sqlite3"
DB_PATH = Path(os.environ.get("MARKETMATE_DB", DEFAULT_DB_PATH))
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
HOST = os.environ.get("MARKETMATE_HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
RATE_LIMIT = int(os.environ.get("MARKETMATE_RATE_LIMIT", "120"))
RATE_WINDOW_SECONDS = 60
request_times = {}
request_times_lock = Lock()


def within_rate_limit(client_address):
    now = datetime.now(timezone.utc).timestamp()
    with request_times_lock:
        timestamps = request_times.setdefault(client_address, deque())
        while timestamps and now - timestamps[0] > RATE_WINDOW_SECONDS:
            timestamps.popleft()
        if len(timestamps) >= RATE_LIMIT:
            return False
        timestamps.append(now)
        return True


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def row_dict(row):
    return dict(row) if row is not None else None


def initialize():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS business (
                id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '', goal TEXT NOT NULL DEFAULT '',
                channels TEXT NOT NULL DEFAULT '', voice TEXT NOT NULL DEFAULT '',
                monthly_goal INTEGER NOT NULL DEFAULT 5000, currency TEXT NOT NULL DEFAULT 'USD'
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL DEFAULT 0, cost REAL NOT NULL DEFAULT 0,
                differentiator TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                product_name TEXT NOT NULL DEFAULT '', goal TEXT NOT NULL DEFAULT '',
                channel TEXT NOT NULL DEFAULT 'Instagram', start_date TEXT NOT NULL,
                end_date TEXT NOT NULL, audience TEXT NOT NULL DEFAULT '',
                offer TEXT NOT NULL DEFAULT '', budget REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'draft', content TEXT NOT NULL DEFAULT '',
                reach INTEGER NOT NULL DEFAULT 0, clicks INTEGER NOT NULL DEFAULT 0,
                orders INTEGER NOT NULL DEFAULT 0, spend REAL NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            );
        """)
        if db.execute("SELECT 1 FROM business WHERE id=1").fetchone() is None:
            db.execute("INSERT INTO business (id,name,category,location,description,goal,channels,voice,monthly_goal) VALUES (1,?,?,?,?,?,?,?,?)", (
                "Bloom & Bean", "Cafe & bakery", "Portland, OR",
                "Neighborhood coffee, pastries, and small-batch treats.",
                "Bring in more weekday visits", "Instagram, Facebook", "Warm and playful", 5000))
            products = [
                ("Cardamom morning bun", "Bakery", "Flaky laminated pastry with cardamom sugar.", 6.50, 1.80, "Baked fresh each morning"),
                ("Seasonal toast & soup", "Lunch", "A seasonal toast paired with house-made soup.", 14.00, 5.20, "Locally sourced seasonal ingredients"),
                ("House blend beans", "Coffee", "Small-batch whole bean coffee, 12 oz.", 18.00, 7.00, "Roasted in small weekly batches"),
                ("Pastry gift box", "Gifts", "A curated box of six small-batch pastries.", 32.00, 12.00, "Ready-to-gift neighborhood favorite"),
            ]
            now = datetime.now(timezone.utc).isoformat()
            db.executemany("INSERT INTO products (name,category,description,price,cost,differentiator,created_at) VALUES (?,?,?,?,?,?,?)", [(*p, now) for p in products])
            today = date.today()
            campaigns = [
                ("A little Friday treat", 1, "Cardamom morning bun", "Drive in-store visits", "Instagram", today - timedelta(days=2), today + timedelta(days=3), "Nearby coffee lovers", "Free espresso shot with any pastry", 80, "active", "Fridays call for something flaky. Pick up a cardamom morning bun and we will add an espresso shot on us. In store this Friday.", 1240, 82, 19, 34, "Morning post reached nearby followers."),
                ("Meet your new lunch ritual", 2, "Seasonal toast & soup", "Promote a new product", "Facebook", today + timedelta(days=4), today + timedelta(days=10), "Nearby office workers", "Lunch combo for $14", 120, "planned", "A proper lunch break, sorted. Seasonal toast, a bowl of soup, and a little time to reset. Your new lunch ritual starts here.", 0, 0, 0, 0, ""),
                ("The Sunday slow-down", 3, "House blend beans", "Grow repeat purchases", "Instagram", today - timedelta(days=12), today - timedelta(days=7), "Existing regulars", "10% off a second bag", 60, "completed", "For the slow mornings and the first quiet sip. Take home our house blend and make Sunday yours.", 2180, 138, 31, 49, "Best response came from returning customers."),
            ]
            db.executemany("""INSERT INTO campaigns (name,product_id,product_name,goal,channel,start_date,end_date,audience,offer,budget,status,content,reach,clicks,orders,spend,notes,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", [(*c[:5], c[5].isoformat(), c[6].isoformat(), *c[7:], now) for c in campaigns])


def get_board():
    with connect() as db:
        business = row_dict(db.execute("SELECT * FROM business WHERE id=1").fetchone())
        products = [row_dict(r) for r in db.execute("SELECT * FROM products ORDER BY id DESC")]
        campaigns = [row_dict(r) for r in db.execute("SELECT * FROM campaigns ORDER BY start_date DESC, id DESC")]
    return {"business": business, "products": products, "campaigns": campaigns,
            "aiConfigured": bool(GEMINI_KEY), "demoMode": not bool(GEMINI_KEY)}


def fallback(mode, payload):
    business = payload.get("business") or {}
    product = payload.get("product") or {}
    name = product.get("name") or payload.get("productName") or "your product"
    audience = payload.get("audience") or "nearby customers"
    offer = payload.get("offer") or ""
    goal = payload.get("goal") or "Build awareness"
    voice = business.get("voice") or "friendly"
    if mode == "content":
        opening = "A little something to look forward to." if "warm" in voice.lower() or "playful" in voice.lower() else "Made for your next good moment."
        text = f"{opening} {offer + '. ' if offer else ''}{name} is ready for {audience}. {goal}: come by {business.get('name') or 'our shop'} or send us a message."
        return {"text": text, "variants": [text, f"Meet {name}. Made nearby, made with care. Find us at {business.get('name') or 'our shop'}.", f"Your next favorite: {name}. {offer}".strip()], "hashtags": ["#ShopLocal", "#SmallBusiness", "#SupportLocal"], "source": "local-template"}
    if mode == "campaign":
        return {"idea": f"A focused {goal.lower()} campaign featuring {name}.", "audience": audience,
                "offer": offer or "Use a value-add bundle; confirm margin before discounting.",
                "content": fallback("content", payload)["text"], "objective": goal,
                "reasoning": "This is a starting hypothesis based on the product and audience details provided.", "source": "local-template"}
    if mode == "audiences":
        category = business.get("category") or "local business"
        return {"segments": [
            {"name": "Nearby first-timers", "description": f"People near {business.get('location') or 'your business'} who may be looking for a convenient {category.lower()} option.", "message": f"Introduce {name} with a simple reason to visit.", "confidence": "Hypothesis"},
            {"name": "Returning regulars", "description": "Existing customers who may respond to a new item, seasonal reminder, or loyalty reward.", "message": "Thank customers and give them a reason to return.", "confidence": "Hypothesis"},
            {"name": "Occasion-led shoppers", "description": "People planning a treat, gift, gathering, or seasonal purchase.", "message": "Show the product, price, ordering details, and timing.", "confidence": "Hypothesis"}], "source": "local-template"}
    if mode == "offers":
        price = float(product.get("price") or 0)
        cost = float(product.get("cost") or 0)
        margin = max(0, price - cost)
        return {"offers": [
            {"name": "Value-add bundle", "details": f"Pair {name} with a complementary item instead of discounting it.", "marginNote": "Usually preserves more margin; check the combined costs."},
            {"name": "Limited-time introduction", "details": f"Offer a small introductory benefit for {audience}.", "marginNote": f"Current unit margin is about ${margin:.2f} before overhead. Confirm the final offer remains profitable." if price else "Enter price and cost to estimate a safe discount."},
            {"name": "Return-visit reward", "details": "Give customers a reason to come back within a defined period.", "marginNote": "Set a minimum spend or exclude low-margin items if needed."}], "source": "local-template"}
    if mode == "insights":
        campaigns = payload.get("campaigns") or []
        measured = [c for c in campaigns if int(c.get("reach") or 0) > 0]
        if len(measured) < 2:
            return {"text": "Record results for at least two campaigns to compare performance. Treat early patterns as directional, not proof of cause.", "source": "local-template"}
        ranked = sorted(measured, key=lambda c: int(c.get("clicks") or 0) / max(1, int(c.get("reach") or 0)), reverse=True)
        best, low = ranked[0], ranked[-1]
        rate = lambda c: 100 * int(c.get("clicks") or 0) / max(1, int(c.get("reach") or 0))
        return {"text": f"{best.get('name')} has the higher recorded click-through rate ({rate(best):.1f}%) than {low.get('name')} ({rate(low):.1f}%). Test a similar call to action in one new campaign, changing only one major element. This comparison does not establish cause.", "source": "local-template"}
    return {"text": "Add campaign details to get a useful suggestion.", "source": "local-template"}


def generate_with_gemini(mode, payload):
    fallback_result = fallback(mode, payload)
    if not GEMINI_KEY:
        return fallback_result
    instructions = {
        "content": "Write three distinct, concise, editable marketing captions for the requested channel. Return JSON with keys text (best caption), variants (array of 3 strings), hashtags (array of 3 strings).",
        "campaign": "Create a small-business campaign concept. Return JSON keys idea, audience, offer, content, objective, reasoning. Explain assumptions and never promise results.",
        "audiences": "Suggest exactly three potential audience hypotheses, not actual identified people. Return JSON with segments array; each has name, description, message, confidence. Explain why each may fit.",
        "offers": "Suggest three promotional offer concepts with margin cautions. Return JSON with offers array; each has name, details, marginNote. Do not invent cost data.",
        "insights": "Interpret only the supplied aggregated campaign metrics. Return JSON with one text field. State a cautious, testable next step and do not claim causation."
    }
    prompt = ("You are MarketMate, a careful marketing assistant for small businesses. Use only supplied facts. "
              "Do not invent customer data, performance, or product claims. Keep the writing practical and plain. "
              + instructions.get(mode, "Return JSON with a text field.")
              + "\nINPUT DATA:\n" + json.dumps(payload, ensure_ascii=False))
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": 0.65}}).encode()
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
        data=body, headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_KEY}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            response_data = json.loads(response.read().decode())
        text = response_data["candidates"][0]["content"]["parts"][0]["text"]
        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError("Unexpected model response")
        result["source"] = "gemini"
        return result
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError, json.JSONDecodeError):
        fallback_result["warning"] = "AI service unavailable; showing a local starter suggestion instead."
        return fallback_result


class Handler(BaseHTTPRequestHandler):
    server_version = "MarketMate/1.0"

    def send_json(self, data, status=200):
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def read_json(self):
        length = min(int(self.headers.get("Content-Length", "0")), 1_000_000)
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8") or "{}")

    def do_HEAD(self):
        path = unquote(urlparse(self.path).path)
        relative = "index.html" if path == "/" else path.lstrip("/")
        candidate = (ROOT / relative).resolve()
        if candidate.parent != ROOT or candidate.name not in {"index.html", "app.js", "styles.css"}:
            self.send_error(404)
            return
        if not candidate.is_file():
            self.send_error(404)
            return
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(candidate.stat().st_size))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'")
        self.end_headers()

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/health":
            return self.send_json({"ok": True, "aiConfigured": bool(GEMINI_KEY)})
        if path == "/api/board":
            return self.send_json(get_board())
        self.serve_static(path)

    def serve_static(self, path):
        relative = "index.html" if path == "/" else path.lstrip("/")
        candidate = (ROOT / relative).resolve()
        if candidate.parent != ROOT or candidate.name not in {"index.html", "app.js", "styles.css"}:
            return self.send_json({"error": "Not found"}, 404)
        if not candidate.is_file():
            return self.send_json({"error": "Not found"}, 404)
        content = candidate.read_bytes()
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        if not within_rate_limit(self.client_address[0]):
            return self.send_json({"error": "Too many requests. Please wait before trying again."}, 429)
        try:
            data = self.read_json()
            if path == "/api/business":
                allowed = {"name", "category", "location", "description", "goal", "channels", "voice", "monthly_goal", "currency"}
                values = {k: data[k] for k in allowed if k in data}
                if not str(values.get("name", "")).strip():
                    return self.send_json({"error": "Business name is required."}, 400)
                fields = list(values)
                with connect() as db:
                    db.execute(f"UPDATE business SET {','.join(f'{key}=?' for key in fields)} WHERE id=1", [values[k] for k in fields])
                return self.send_json(get_board()["business"])
            if path == "/api/products":
                if not str(data.get("name", "")).strip():
                    return self.send_json({"error": "Product name is required."}, 400)
                with connect() as db:
                    cur = db.execute("INSERT INTO products (name,category,description,price,cost,differentiator,created_at) VALUES (?,?,?,?,?,?,?)", (
                        data["name"].strip(), data.get("category", ""), data.get("description", ""),
                        max(0, float(data.get("price") or 0)), max(0, float(data.get("cost") or 0)),
                        data.get("differentiator", ""), datetime.now(timezone.utc).isoformat()))
                    product_id = cur.lastrowid
                with connect() as db:
                    return self.send_json(row_dict(db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()), 201)
            if path == "/api/campaigns":
                return self.save_campaign(data)
            if path.startswith("/api/results/"):
                campaign_id = int(path.rsplit("/", 1)[-1])
                fields = {k: max(0, float(data.get(k) or 0)) for k in ("reach", "clicks", "orders", "spend")}
                with connect() as db:
                    cur = db.execute("UPDATE campaigns SET reach=?,clicks=?,orders=?,spend=? WHERE id=?", (*fields.values(), campaign_id))
                    if cur.rowcount == 0:
                        return self.send_json({"error": "Campaign not found."}, 404)
                return self.send_json({"ok": True})
            if path == "/api/generate":
                mode = data.get("mode", "content")
                if mode not in {"content", "campaign", "audiences", "offers", "insights"}:
                    return self.send_json({"error": "Unknown generation mode."}, 400)
                return self.send_json(generate_with_gemini(mode, data))
            return self.send_json({"error": "Not found"}, 404)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self.send_json({"error": f"Invalid request: {exc}"}, 400)
        except sqlite3.Error:
            return self.send_json({"error": "The database could not complete that request."}, 500)

    def save_campaign(self, data, campaign_id=None):
        required = ("name", "start_date", "end_date")
        if any(not str(data.get(k, "")).strip() for k in required):
            return self.send_json({"error": "Campaign name and dates are required."}, 400)
        start = date.fromisoformat(data["start_date"])
        end = date.fromisoformat(data["end_date"])
        if end < start:
            return self.send_json({"error": "End date must be on or after start date."}, 400)
        product_id = data.get("product_id") or None
        product_name = data.get("product_name", "")
        if product_id:
            with connect() as db:
                product = db.execute("SELECT name FROM products WHERE id=?", (product_id,)).fetchone()
            if product:
                product_name = product["name"]
        values = (data["name"].strip(), product_id, product_name, data.get("goal", ""), data.get("channel", "Instagram"),
                  start.isoformat(), end.isoformat(), data.get("audience", ""), data.get("offer", ""),
                  max(0, float(data.get("budget") or 0)), data.get("status", "planned"), data.get("content", ""), data.get("notes", ""))
        with connect() as db:
            if campaign_id:
                db.execute("""UPDATE campaigns SET name=?,product_id=?,product_name=?,goal=?,channel=?,start_date=?,end_date=?,audience=?,offer=?,budget=?,status=?,content=?,notes=? WHERE id=?""", (*values, campaign_id))
                row = db.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
            else:
                cur = db.execute("""INSERT INTO campaigns (name,product_id,product_name,goal,channel,start_date,end_date,audience,offer,budget,status,content,notes,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*values, datetime.now(timezone.utc).isoformat()))
                row = db.execute("SELECT * FROM campaigns WHERE id=?", (cur.lastrowid,)).fetchone()
        if row is None:
            return self.send_json({"error": "Campaign not found."}, 404)
        return self.send_json(row_dict(row), 201 if campaign_id is None else 200)

    def do_PUT(self):
        path = unquote(urlparse(self.path).path)
        if not within_rate_limit(self.client_address[0]):
            return self.send_json({"error": "Too many requests. Please wait before trying again."}, 429)
        try:
            data = self.read_json()
            if path.startswith("/api/products/"):
                product_id = int(path.rsplit("/", 1)[-1])
                if not str(data.get("name", "")).strip():
                    return self.send_json({"error": "Product name is required."}, 400)
                with connect() as db:
                    cur = db.execute("""UPDATE products SET name=?,category=?,description=?,price=?,cost=?,differentiator=? WHERE id=?""", (
                        data["name"].strip(), data.get("category", ""), data.get("description", ""),
                        max(0, float(data.get("price") or 0)), max(0, float(data.get("cost") or 0)),
                        data.get("differentiator", ""), product_id))
                    if cur.rowcount == 0:
                        return self.send_json({"error": "Product not found."}, 404)
                    row = db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
                return self.send_json(row_dict(row))
            if path.startswith("/api/campaigns/"):
                campaign_id = int(path.rsplit("/", 1)[-1])
                return self.save_campaign(data, campaign_id)
            return self.send_json({"error": "Not found"}, 404)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self.send_json({"error": f"Invalid request: {exc}"}, 400)

    def do_DELETE(self):
        path = unquote(urlparse(self.path).path)
        if not within_rate_limit(self.client_address[0]):
            return self.send_json({"error": "Too many requests. Please wait before trying again."}, 429)
        try:
            if path.startswith("/api/products/"):
                table = "products"
            elif path.startswith("/api/campaigns/"):
                table = "campaigns"
            else:
                return self.send_json({"error": "Not found"}, 404)
            item_id = int(path.rsplit("/", 1)[-1])
            with connect() as db:
                cur = db.execute(f"DELETE FROM {table} WHERE id=?", (item_id,))
            if cur.rowcount == 0:
                return self.send_json({"error": "Item not found."}, 404)
            return self.send_json({"ok": True})
        except (ValueError, sqlite3.Error):
            return self.send_json({"error": "Could not delete that item."}, 400)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def app(environ, start_response):
    """Small WSGI adapter for hosted serverless Python runtimes."""
    initialize()
    path = environ.get("PATH_INFO", "/")
    method = environ.get("REQUEST_METHOD", "GET")

    def respond(status, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        status_text = "200 OK" if status == 200 else "201 Created" if status == 201 else "400 Bad Request" if status == 400 else "404 Not Found" if status == 404 else "429 Too Many Requests" if status == 429 else "500 Internal Server Error"
        headers = [
            ("Content-Type", content_type),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store" if content_type.startswith("application/json") else "no-cache"),
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
            ("Referrer-Policy", "strict-origin-when-cross-origin"),
        ]
        start_response(status_text, headers)
        return [body]

    if method == "HEAD":
        candidate = ROOT / ("index.html" if path == "/" else path.lstrip("/"))
        if candidate.is_file() and candidate.parent == ROOT:
            start_response("200 OK", [("Content-Length", str(candidate.stat().st_size)), ("X-Content-Type-Options", "nosniff")])
            return [b""]
        return respond(404, {"error": "Not found"})

    if method == "GET":
        if path == "/api/health":
            return respond(200, {"ok": True, "aiConfigured": bool(GEMINI_KEY)})
        if path == "/api/board":
            return respond(200, get_board())
        relative = "index.html" if path == "/" else path.lstrip("/")
        candidate = (ROOT / relative).resolve()
        if candidate.parent == ROOT and candidate.name in {"index.html", "app.js", "styles.css"} and candidate.is_file():
            content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
            return respond(200, candidate.read_bytes(), content_type)
        return respond(404, {"error": "Not found"})

    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
        raw = environ["wsgi.input"].read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")

        if method == "POST" and path == "/api/business":
            allowed = {"name", "category", "location", "description", "goal", "channels", "voice", "monthly_goal", "currency"}
            values = {key: data[key] for key in allowed if key in data}
            if not str(values.get("name", "")).strip():
                return respond(400, {"error": "Business name is required."})
            with connect() as db:
                db.execute(f"UPDATE business SET {','.join(f'{key}=?' for key in values)} WHERE id=1", [values[key] for key in values])
            return respond(200, get_board()["business"])

        if method == "POST" and path == "/api/products":
            if not str(data.get("name", "")).strip():
                return respond(400, {"error": "Product name is required."})
            with connect() as db:
                cursor = db.execute("INSERT INTO products (name,category,description,price,cost,differentiator,created_at) VALUES (?,?,?,?,?,?,?)", (
                    data["name"].strip(), data.get("category", ""), data.get("description", ""),
                    max(0, float(data.get("price") or 0)), max(0, float(data.get("cost") or 0)),
                    data.get("differentiator", ""), datetime.now(timezone.utc).isoformat()))
                product = row_dict(db.execute("SELECT * FROM products WHERE id=?", (cursor.lastrowid,)).fetchone())
            return respond(201, product)

        if method == "PUT" and path.startswith("/api/products/"):
            product_id = int(path.rsplit("/", 1)[-1])
            if not str(data.get("name", "")).strip():
                return respond(400, {"error": "Product name is required."})
            with connect() as db:
                cursor = db.execute("UPDATE products SET name=?,category=?,description=?,price=?,cost=?,differentiator=? WHERE id=?", (
                    data["name"].strip(), data.get("category", ""), data.get("description", ""),
                    max(0, float(data.get("price") or 0)), max(0, float(data.get("cost") or 0)),
                    data.get("differentiator", ""), product_id))
                if cursor.rowcount == 0:
                    return respond(404, {"error": "Product not found."})
                product = row_dict(db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone())
            return respond(200, product)

        if method == "POST" and path == "/api/campaigns":
            start = date.fromisoformat(data["start_date"])
            end = date.fromisoformat(data["end_date"])
            if not str(data.get("name", "")).strip() or end < start:
                return respond(400, {"error": "Valid campaign name and dates are required."})
            product_id = data.get("product_id") or None
            product_name = data.get("product_name", "")
            with connect() as db:
                if product_id:
                    product = db.execute("SELECT name FROM products WHERE id=?", (product_id,)).fetchone()
                    if product:
                        product_name = product["name"]
                cursor = db.execute("INSERT INTO campaigns (name,product_id,product_name,goal,channel,start_date,end_date,audience,offer,budget,status,content,notes,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    data["name"].strip(), product_id, product_name, data.get("goal", ""), data.get("channel", "Instagram"),
                    start.isoformat(), end.isoformat(), data.get("audience", ""), data.get("offer", ""),
                    max(0, float(data.get("budget") or 0)), data.get("status", "planned"), data.get("content", ""),
                    data.get("notes", ""), datetime.now(timezone.utc).isoformat()))
                campaign = row_dict(db.execute("SELECT * FROM campaigns WHERE id=?", (cursor.lastrowid,)).fetchone())
            return respond(201, campaign)

        if method == "PUT" and path.startswith("/api/campaigns/"):
            campaign_id = int(path.rsplit("/", 1)[-1])
            start = date.fromisoformat(data["start_date"])
            end = date.fromisoformat(data["end_date"])
            if not str(data.get("name", "")).strip() or end < start:
                return respond(400, {"error": "Valid campaign name and dates are required."})
            with connect() as db:
                cursor = db.execute("UPDATE campaigns SET name=?,goal=?,channel=?,start_date=?,end_date=?,audience=?,offer=?,budget=?,status=?,content=?,notes=? WHERE id=?", (
                    data["name"].strip(), data.get("goal", ""), data.get("channel", "Instagram"), start.isoformat(), end.isoformat(),
                    data.get("audience", ""), data.get("offer", ""), max(0, float(data.get("budget") or 0)),
                    data.get("status", "planned"), data.get("content", ""), data.get("notes", ""), campaign_id))
                if cursor.rowcount == 0:
                    return respond(404, {"error": "Campaign not found."})
                campaign = row_dict(db.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone())
            return respond(200, campaign)

        if method == "POST" and path.startswith("/api/results/"):
            campaign_id = int(path.rsplit("/", 1)[-1])
            with connect() as db:
                cursor = db.execute("UPDATE campaigns SET reach=?,clicks=?,orders=?,spend=? WHERE id=?", (
                    max(0, float(data.get("reach") or 0)), max(0, float(data.get("clicks") or 0)),
                    max(0, float(data.get("orders") or 0)), max(0, float(data.get("spend") or 0)), campaign_id))
                if cursor.rowcount == 0:
                    return respond(404, {"error": "Campaign not found."})
            return respond(200, {"ok": True})

        if method == "POST" and path == "/api/generate":
            mode = data.get("mode", "content")
            if mode not in {"content", "campaign", "audiences", "offers", "insights"}:
                return respond(400, {"error": "Unknown generation mode."})
            return respond(200, generate_with_gemini(mode, data))

        if method == "DELETE":
            table = "products" if path.startswith("/api/products/") else "campaigns" if path.startswith("/api/campaigns/") else None
            if table:
                item_id = int(path.rsplit("/", 1)[-1])
                with connect() as db:
                    cursor = db.execute(f"DELETE FROM {table} WHERE id=?", (item_id,))
                if cursor.rowcount == 0:
                    return respond(404, {"error": "Item not found."})
                return respond(200, {"ok": True})

        return respond(404, {"error": "Not found"})
    except (ValueError, TypeError, json.JSONDecodeError, KeyError) as error:
        return respond(400, {"error": f"Invalid request: {error}"})


if __name__ == "__main__":
    initialize()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"MarketMate is ready at http://{HOST}:{PORT}")
    print("AI mode: Gemini" if GEMINI_KEY else "AI mode: local starter templates (set GEMINI_API_KEY to enable Gemini)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nMarketMate stopped.")
    finally:
        server.server_close()
