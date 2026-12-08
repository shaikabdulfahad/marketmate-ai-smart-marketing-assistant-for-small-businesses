import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from flask import Flask, jsonify, request, send_from_directory

import server

app = Flask(__name__)
server.initialize()


@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "aiConfigured": bool(server.GEMINI_KEY)})


@app.get("/api/board")
def board():
    return jsonify(server.get_board())


@app.post("/api/business")
def update_business():
    data = request.get_json(silent=True) or {}
    allowed = {"name", "category", "location", "description", "goal", "channels", "voice", "monthly_goal", "currency"}
    values = {key: data[key] for key in allowed if key in data}
    if not str(values.get("name", "")).strip():
        return jsonify({"error": "Business name is required."}), 400
    with server.connect() as db:
        db.execute(f"UPDATE business SET {','.join(f'{key}=?' for key in values)} WHERE id=1", [values[key] for key in values])
    return jsonify(server.get_board()["business"])


@app.post("/api/products")
def create_product():
    data = request.get_json(silent=True) or {}
    if not str(data.get("name", "")).strip():
        return jsonify({"error": "Product name is required."}), 400
    with server.connect() as db:
        cursor = db.execute("INSERT INTO products (name,category,description,price,cost,differentiator,created_at) VALUES (?,?,?,?,?,?,?)", (
            data["name"].strip(), data.get("category", ""), data.get("description", ""),
            max(0, float(data.get("price") or 0)), max(0, float(data.get("cost") or 0)),
            data.get("differentiator", ""), server.datetime.now(server.timezone.utc).isoformat()))
        product = server.row_dict(db.execute("SELECT * FROM products WHERE id=?", (cursor.lastrowid,)).fetchone())
    return jsonify(product), 201


@app.put("/api/products/<int:product_id>")
def update_product(product_id):
    data = request.get_json(silent=True) or {}
    if not str(data.get("name", "")).strip():
        return jsonify({"error": "Product name is required."}), 400
    with server.connect() as db:
        cursor = db.execute("UPDATE products SET name=?,category=?,description=?,price=?,cost=?,differentiator=? WHERE id=?", (
            data["name"].strip(), data.get("category", ""), data.get("description", ""),
            max(0, float(data.get("price") or 0)), max(0, float(data.get("cost") or 0)),
            data.get("differentiator", ""), product_id))
        if cursor.rowcount == 0:
            return jsonify({"error": "Product not found."}), 404
        product = server.row_dict(db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone())
    return jsonify(product)


@app.delete("/api/products/<int:product_id>")
def delete_product(product_id):
    with server.connect() as db:
        cursor = db.execute("DELETE FROM products WHERE id=?", (product_id,))
    if cursor.rowcount == 0:
        return jsonify({"error": "Item not found."}), 404
    return jsonify({"ok": True})


@app.post("/api/campaigns")
def create_campaign():
    data = request.get_json(silent=True) or {}
    try:
        start = server.date.fromisoformat(data["start_date"])
        end = server.date.fromisoformat(data["end_date"])
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "Valid campaign name and dates are required."}), 400
    if not str(data.get("name", "")).strip() or end < start:
        return jsonify({"error": "Valid campaign name and dates are required."}), 400
    product_id = data.get("product_id") or None
    product_name = data.get("product_name", "")
    with server.connect() as db:
        if product_id:
            product = db.execute("SELECT name FROM products WHERE id=?", (product_id,)).fetchone()
            if product:
                product_name = product["name"]
        cursor = db.execute("INSERT INTO campaigns (name,product_id,product_name,goal,channel,start_date,end_date,audience,offer,budget,status,content,notes,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            data["name"].strip(), product_id, product_name, data.get("goal", ""), data.get("channel", "Instagram"),
            start.isoformat(), end.isoformat(), data.get("audience", ""), data.get("offer", ""),
            max(0, float(data.get("budget") or 0)), data.get("status", "planned"), data.get("content", ""),
            data.get("notes", ""), server.datetime.now(server.timezone.utc).isoformat()))
        campaign = server.row_dict(db.execute("SELECT * FROM campaigns WHERE id=?", (cursor.lastrowid,)).fetchone())
    return jsonify(campaign), 201


@app.put("/api/campaigns/<int:campaign_id>")
def update_campaign(campaign_id):
    data = request.get_json(silent=True) or {}
    try:
        start = server.date.fromisoformat(data["start_date"])
        end = server.date.fromisoformat(data["end_date"])
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "Valid campaign name and dates are required."}), 400
    if not str(data.get("name", "")).strip() or end < start:
        return jsonify({"error": "Valid campaign name and dates are required."}), 400
    with server.connect() as db:
        cursor = db.execute("UPDATE campaigns SET name=?,goal=?,channel=?,start_date=?,end_date=?,audience=?,offer=?,budget=?,status=?,content=?,notes=? WHERE id=?", (
            data["name"].strip(), data.get("goal", ""), data.get("channel", "Instagram"), start.isoformat(), end.isoformat(),
            data.get("audience", ""), data.get("offer", ""), max(0, float(data.get("budget") or 0)),
            data.get("status", "planned"), data.get("content", ""), data.get("notes", ""), campaign_id))
        if cursor.rowcount == 0:
            return jsonify({"error": "Campaign not found."}), 404
        campaign = server.row_dict(db.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone())
    return jsonify(campaign)


@app.delete("/api/campaigns/<int:campaign_id>")
def delete_campaign(campaign_id):
    with server.connect() as db:
        cursor = db.execute("DELETE FROM campaigns WHERE id=?", (campaign_id,))
    if cursor.rowcount == 0:
        return jsonify({"error": "Item not found."}), 404
    return jsonify({"ok": True})


@app.post("/api/results/<int:campaign_id>")
def update_results(campaign_id):
    data = request.get_json(silent=True) or {}
    with server.connect() as db:
        cursor = db.execute("UPDATE campaigns SET reach=?,clicks=?,orders=?,spend=? WHERE id=?", (
            max(0, float(data.get("reach") or 0)), max(0, float(data.get("clicks") or 0)),
            max(0, float(data.get("orders") or 0)), max(0, float(data.get("spend") or 0)), campaign_id))
        if cursor.rowcount == 0:
            return jsonify({"error": "Campaign not found."}), 404
    return jsonify({"ok": True})


@app.post("/api/generate")
def generate():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "content")
    if mode not in {"content", "campaign", "audiences", "offers", "insights"}:
        return jsonify({"error": "Unknown generation mode."}), 400
    return jsonify(server.generate_with_gemini(mode, data))


@app.get("/")
def index():
    return send_from_directory(str(PROJECT_ROOT), "index.html")


@app.get("/<path:path>")
def static_files(path):
    if path in {"app.js", "styles.css"}:
        return send_from_directory(str(PROJECT_ROOT), path)
    return jsonify({"error": "Not found"}), 404
