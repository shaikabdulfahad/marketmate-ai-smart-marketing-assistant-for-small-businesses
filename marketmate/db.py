"""SQLite persistence. One short-lived connection per operation; all SQL is parameterised."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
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
CREATE INDEX IF NOT EXISTS idx_campaigns_start ON campaigns(start_date);
"""

BUSINESS_COLUMNS = ("name", "category", "location", "description", "goal", "channels", "voice", "monthly_goal", "currency")
PRODUCT_COLUMNS = ("name", "category", "description", "price", "cost", "differentiator")
CAMPAIGN_COLUMNS = ("name", "product_id", "product_name", "goal", "channel", "start_date", "end_date",
                    "audience", "offer", "budget", "status", "content", "notes")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:  # commit on success, roll back on error
                yield db
        finally:
            db.close()

    # ---- setup -------------------------------------------------------
    def initialize(self) -> None:
        with self.connection() as db:
            db.executescript(SCHEMA)
            if db.execute("SELECT 1 FROM business WHERE id=1").fetchone() is None:
                self._seed(db)

    @staticmethod
    def _seed(db: sqlite3.Connection) -> None:
        db.execute(
            "INSERT INTO business (id,name,category,location,description,goal,channels,voice,monthly_goal) VALUES (1,?,?,?,?,?,?,?,?)",
            ("Bloom & Bean", "Cafe & bakery", "Portland, OR", "Neighborhood coffee, pastries, and small-batch treats.",
             "Bring in more weekday visits", "Instagram, Facebook", "Warm and playful", 5000))
        products = [
            ("Cardamom morning bun", "Bakery", "Flaky laminated pastry with cardamom sugar.", 6.50, 1.80, "Baked fresh each morning"),
            ("Seasonal toast & soup", "Lunch", "A seasonal toast paired with house-made soup.", 14.00, 5.20, "Locally sourced seasonal ingredients"),
            ("House blend beans", "Coffee", "Small-batch whole bean coffee, 12 oz.", 18.00, 7.00, "Roasted in small weekly batches"),
            ("Pastry gift box", "Gifts", "A curated box of six small-batch pastries.", 32.00, 12.00, "Ready-to-gift neighborhood favorite"),
        ]
        now = _now()
        db.executemany("INSERT INTO products (name,category,description,price,cost,differentiator,created_at) VALUES (?,?,?,?,?,?,?)",
                       [(*p, now) for p in products])
        today = date.today()
        day = lambda n: (today + timedelta(days=n)).isoformat()
        campaigns = [
            ("A little Friday treat", 1, "Cardamom morning bun", "Drive in-store visits", "Instagram", day(-2), day(3),
             "Nearby coffee lovers", "Free espresso shot with any pastry", 80, "active",
             "Fridays call for something flaky. Pick up a cardamom morning bun and we will add an espresso shot on us. In store this Friday.",
             1240, 82, 19, 34, "Morning post reached nearby followers."),
            ("Meet your new lunch ritual", 2, "Seasonal toast & soup", "Promote a new product", "Facebook", day(4), day(10),
             "Nearby office workers", "Lunch combo for $14", 120, "planned",
             "A proper lunch break, sorted. Seasonal toast, a bowl of soup, and a little time to reset.", 0, 0, 0, 0, ""),
            ("The Sunday slow-down", 3, "House blend beans", "Grow repeat purchases", "Instagram", day(-12), day(-7),
             "Existing regulars", "10% off a second bag", 60, "completed",
             "For the slow mornings and the first quiet sip. Take home our house blend and make Sunday yours.",
             2180, 138, 31, 49, "Best response came from returning customers."),
            ("Gift box for the office", 4, "Pastry gift box", "Increase online orders", "Facebook", day(-25), day(-19),
             "Nearby office workers", "Free local delivery over $30", 90, "completed",
             "Bring something warm to the Monday meeting. Our pastry gift box is ready to share.",
             1650, 64, 9, 88, "Delivery cost reduced the margin."),
        ]
        db.executemany(
            """INSERT INTO campaigns (name,product_id,product_name,goal,channel,start_date,end_date,audience,offer,budget,status,content,reach,clicks,orders,spend,notes,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", [(*c, now) for c in campaigns])

    # ---- reads -------------------------------------------------------
    def business(self) -> dict[str, Any]:
        with self.connection() as db:
            return dict(db.execute("SELECT * FROM business WHERE id=1").fetchone())

    def products(self) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM products ORDER BY id DESC")]

    def product(self, product_id: int | None) -> dict[str, Any] | None:
        if product_id is None:
            return None
        with self.connection() as db:
            row = db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        return dict(row) if row else None

    def campaigns(self) -> list[dict[str, Any]]:
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM campaigns ORDER BY start_date DESC, id DESC")]

    def campaign(self, campaign_id: int) -> dict[str, Any] | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        return dict(row) if row else None

    # ---- writes ------------------------------------------------------
    def update_business(self, values: dict[str, Any]) -> dict[str, Any]:
        sets = ",".join(f"{col}=?" for col in BUSINESS_COLUMNS)  # columns come from a fixed tuple
        with self.connection() as db:
            db.execute(f"UPDATE business SET {sets} WHERE id=1", [values[c] for c in BUSINESS_COLUMNS])
        return self.business()

    def create_product(self, values: dict[str, Any]) -> dict[str, Any]:
        with self.connection() as db:
            cur = db.execute("INSERT INTO products (name,category,description,price,cost,differentiator,created_at) VALUES (?,?,?,?,?,?,?)",
                             (*[values[c] for c in PRODUCT_COLUMNS], _now()))
            product_id = cur.lastrowid
        return self.product(product_id)

    def update_product(self, product_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
        sets = ",".join(f"{col}=?" for col in PRODUCT_COLUMNS)
        with self.connection() as db:
            cur = db.execute(f"UPDATE products SET {sets} WHERE id=?", [*[values[c] for c in PRODUCT_COLUMNS], product_id])
        return self.product(product_id) if cur.rowcount else None

    def delete_product(self, product_id: int) -> bool:
        with self.connection() as db:
            return db.execute("DELETE FROM products WHERE id=?", (product_id,)).rowcount > 0

    def _with_product_name(self, values: dict[str, Any]) -> dict[str, Any]:
        product = self.product(values.get("product_id"))
        values = dict(values)
        values["product_id"] = product["id"] if product else None
        values["product_name"] = product["name"] if product else ""
        return values

    def create_campaign(self, values: dict[str, Any]) -> dict[str, Any]:
        values = self._with_product_name(values)
        cols = ",".join(CAMPAIGN_COLUMNS)
        marks = ",".join("?" for _ in CAMPAIGN_COLUMNS)
        with self.connection() as db:
            cur = db.execute(f"INSERT INTO campaigns ({cols},created_at) VALUES ({marks},?)",
                             (*[values[c] for c in CAMPAIGN_COLUMNS], _now()))
            campaign_id = cur.lastrowid
        return self.campaign(campaign_id)

    def update_campaign(self, campaign_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
        values = self._with_product_name(values)
        sets = ",".join(f"{col}=?" for col in CAMPAIGN_COLUMNS)
        with self.connection() as db:
            cur = db.execute(f"UPDATE campaigns SET {sets} WHERE id=?", [*[values[c] for c in CAMPAIGN_COLUMNS], campaign_id])
        return self.campaign(campaign_id) if cur.rowcount else None

    def delete_campaign(self, campaign_id: int) -> bool:
        with self.connection() as db:
            return db.execute("DELETE FROM campaigns WHERE id=?", (campaign_id,)).rowcount > 0

    def save_results(self, campaign_id: int, values: dict[str, Any]) -> bool:
        with self.connection() as db:
            return db.execute("UPDATE campaigns SET reach=?,clicks=?,orders=?,spend=? WHERE id=?",
                              (values["reach"], values["clicks"], values["orders"], values["spend"], campaign_id)).rowcount > 0
