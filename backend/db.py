"""Dual SQLite (local) + PostgreSQL (production DATABASE_URL) database layer for The Style Muse."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlsplit

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_INIT_LOCK = threading.Lock()
_DB_READY = False


def _resolve_db_path() -> Path:
    custom = os.environ.get("THARUNIKA_DB_PATH")
    if custom:
        path = Path(custom)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    if os.environ.get("VERCEL"):
        path = Path(tempfile.gettempdir()) / "tharunika" / "tharunika.db"
    else:
        path = PROJECT_ROOT / "data" / "tharunika.db"

    path.parent.mkdir(parents=True, exist_ok=True)
    return path


DB_PATH = _resolve_db_path()


def _get_database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    deployed = (
        os.environ.get("APP_ENV", "").strip().lower() == "production"
        or any(os.environ.get(key) for key in ("VERCEL", "RENDER", "RAILWAY_ENVIRONMENT"))
    )
    if deployed and url.startswith("postgresql://"):
        parts = urlsplit(url)
        options = dict(parse_qsl(parts.query, keep_blank_values=True))
        if options.get("sslmode", "").lower() not in {"require", "verify-ca", "verify-full"}:
            raise RuntimeError("Production DATABASE_URL must require TLS with sslmode=require or stronger.")
    return url


def validate_production_config() -> None:
    is_production = (
        os.environ.get("APP_ENV", "").strip().lower() == "production"
        or any(os.environ.get(key) for key in ("VERCEL", "RENDER", "RAILWAY_ENVIRONMENT"))
    )
    if not is_production:
        return
    required = ("ADMIN_EMAIL", "ADMIN_PASSWORD", "DATABASE_URL")
    missing = [key for key in required if not os.environ.get(key, "").strip()]
    if missing:
        raise RuntimeError("Missing required production configuration: " + ", ".join(missing))
    if len(os.environ["ADMIN_PASSWORD"].strip()) < 16:
        raise RuntimeError("Production ADMIN_PASSWORD must be at least 16 characters.")
    if not _get_database_url().startswith("postgresql://"):
        raise RuntimeError("Production DATABASE_URL must use PostgreSQL.")


def is_postgres() -> bool:
    return _get_database_url().startswith("postgresql://")


class _DBSession:
    """Thin unified wrapper over sqlite3 and psycopg connections."""

    def __init__(self, conn: Any, pg: bool) -> None:
        self._conn = conn
        self.pg = pg

    def _adapt(self, sql: str) -> str:
        if not self.pg:
            return sql
        return sql.replace("?", "%s")

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
        return self._conn.execute(self._adapt(sql), params)

    def fetchone(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
        cur = self.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def commit(self) -> None:
        self._conn.commit()


@contextmanager
def get_db() -> Iterator[_DBSession]:
    db_url = _get_database_url()
    if db_url.startswith("postgresql://"):
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(db_url, row_factory=dict_row)
        try:
            yield _DBSession(conn, pg=True)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield _DBSession(conn, pg=False)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


DEFAULT_SETTINGS: dict[str, str] = {
    "store_name": "The Style Muse",
    "store_subtitle": "WOMEN'S ATELIER",
    "tagline": "Exclusive Women's Couture & Everyday Elegance",
    "announcement": "Exclusive Women's Boutique • Complimentary Pan-India Shipping above ₹2,999 • Use code FIRSTORDER for 10% off",
    "whatsapp_phone": "919876543210",
    "support_email": "concierge@tharunika.in",
    "boutique_address": "Nungambakkam High Road, Chennai, Tamil Nadu",
}

SEED_PRODUCTS: list[dict[str, Any]] = [
    {
        "slug": "royal-crimson-bridal-lehenga",
        "name": "Royal Crimson Zari Bridal Lehenga",
        "category": "Lehengas",
        "price": 14999,
        "mrp": 18500,
        "fabric": "Pure Raw Silk & Handcrafted Zari",
        "color": "Deep Crimson",
        "care": "Dry clean only. Store in breathable muslin garment bag.",
        "sizes": ["XS", "S", "M", "L", "XL"],
        "stock": 8,
        "featured": 1,
        "badge": "Bridal Edit",
        "image_url": "/assets/dress-crimson-lehenga.svg",
        "description": (
            "An heirloom-worthy crimson silk lehenga adorned with antique gold zari motifs, "
            "paired with a tailored blouse and scalloped sheer dupatta for weddings and grand receptions."
        ),
    },
    {
        "slug": "banarasi-saffron-silk-saree",
        "name": "Emerald & Gold Banarasi Silk Saree",
        "category": "Sarees",
        "price": 7499,
        "mrp": 9200,
        "fabric": "Handloom Banarasi Katan Silk",
        "color": "Emerald Green",
        "care": "Dry clean recommended. Steam iron on low heat.",
        "sizes": ["Free Size"],
        "stock": 14,
        "featured": 1,
        "badge": "Bestseller",
        "image_url": "/assets/dress-emerald-saree.svg",
        "description": (
            "Luminous festive silk saree woven with traditional gold zari borders and an intricate pallu. "
            "Includes an unstitched matching silk blouse piece (0.8m)."
        ),
    },
    {
        "slug": "blush-rose-anarkali-set",
        "name": "Blush Rose Embroidered Anarkali Set",
        "category": "Kurtis & Sets",
        "price": 6299,
        "mrp": 7999,
        "fabric": "Chanderi Silk & Scalloped Organza Dupatta",
        "color": "Blush Rose",
        "care": "Dry clean only.",
        "sizes": ["XS", "S", "M", "L", "XL", "XXL"],
        "stock": 11,
        "featured": 1,
        "badge": "Festive Pick",
        "image_url": "/assets/dress-blush-anarkali.svg",
        "description": (
            "Flowing floor-length blush Anarkali kurta set with delicate floral threadwork and a sheer "
            "organza scalloped dupatta, tailored for weddings and festive evenings."
        ),
    },
    {
        "slug": "mustard-kanjeevaram-silk-saree",
        "name": "Mustard Gold Kanjeevaram Silk Saree",
        "category": "Sarees",
        "price": 9499,
        "mrp": 11900,
        "fabric": "Pure Handloom Mulberry Silk",
        "color": "Mustard & Maroon",
        "care": "Dry clean only.",
        "sizes": ["Free Size"],
        "stock": 7,
        "featured": 1,
        "badge": "Heritage Weave",
        "image_url": "/assets/dress-mustard-saree.svg",
        "description": (
            "Sunlit mustard-gold Kanjeevaram silk saree finished with a rich maroon temple border and "
            "woven antique zari pallu."
        ),
    },
    {
        "slug": "ivory-chanderi-kurta-set",
        "name": "Ivory Chanderi Gotta Patti Kurta Set",
        "category": "Kurtis & Sets",
        "price": 3499,
        "mrp": 4499,
        "fabric": "Handwoven Chanderi Silk-Cotton",
        "color": "Warm Ivory",
        "care": "Gentle dry clean or cold hand wash.",
        "sizes": ["XS", "S", "M", "L", "XL", "XXL"],
        "stock": 22,
        "featured": 1,
        "badge": "Everyday Chic",
        "image_url": "/assets/dress-ivory-kurta.svg",
        "description": (
            "Effortless ivory straight kurta paired with tailored trousers and a gold-trimmed woven dupatta "
            "for daytime celebrations and refined festive wear."
        ),
    },
    {
        "slug": "midnight-velvet-evening-gown",
        "name": "Midnight Navy Velvet Evening Gown",
        "category": "Evening Gowns",
        "price": 6899,
        "mrp": 8499,
        "fabric": "Luxe Silk-Blend Micro Velvet",
        "color": "Midnight Navy",
        "care": "Dry clean only. Steam from inside.",
        "sizes": ["XS", "S", "M", "L", "XL"],
        "stock": 9,
        "featured": 1,
        "badge": "New Arrival",
        "image_url": "/assets/dress-navy-gown.svg",
        "description": (
            "Sculpted floor-length velvet evening gown in deep midnight navy with a contoured bodice and "
            "fluid draped skirt for black-tie dinners and receptions."
        ),
    },
    {
        "slug": "terracotta-satin-wrap-dress",
        "name": "Terracotta Silk-Satin Midi Wrap Dress",
        "category": "Western Dresses",
        "price": 3899,
        "mrp": 4899,
        "fabric": "Heavyweight Matte Silk Satin",
        "color": "Terracotta Rust",
        "care": "Delicate cold wash or dry clean.",
        "sizes": ["XS", "S", "M", "L", "XL"],
        "stock": 16,
        "featured": 0,
        "badge": "Modern Edit",
        "image_url": "/assets/dress-terracotta-wrap.svg",
        "description": (
            "Flattering wrap midi silhouette in warm terracotta satin with soft puff sleeves and an "
            "adjustable waist tie that moves effortlessly from brunch to evening."
        ),
    },
    {
        "slug": "lavender-chiffon-maxi-dress",
        "name": "Dusty Lavender Pleated Chiffon Maxi",
        "category": "Western Dresses",
        "price": 4199,
        "mrp": 5299,
        "fabric": "Airy Georgette Chiffon with Cotton Lining",
        "color": "Dusty Lavender",
        "care": "Gentle cold wash in garment bag.",
        "sizes": ["XS", "S", "M", "L", "XL"],
        "stock": 15,
        "featured": 0,
        "badge": "Resort Ready",
        "image_url": "/assets/dress-lavender-maxi.svg",
        "description": (
            "Breezy tiered pleated maxi dress in soft dusty lavender with flutter sleeves and a cinched "
            "waist ribbon for garden parties and destination celebrations."
        ),
    },
]

COUPONS: dict[str, dict[str, Any]] = {
    "FIRSTORDER": {
        "code": "FIRSTORDER",
        "type": "percent",
        "value": 10,
        "min_order": 1500,
        "label": "10% off on orders above ₹1,500",
    },
    "WELCOME15": {
        "code": "WELCOME15",
        "type": "percent",
        "value": 15,
        "min_order": 3500,
        "label": "15% off on orders above ₹3,500",
    },
    "FESTIVE500": {
        "code": "FESTIVE500",
        "type": "flat",
        "value": 500,
        "min_order": 5000,
        "label": "Flat ₹500 off on orders above ₹5,000",
    },
}


def _initialize_db() -> None:
    validate_production_config()

    pk = "SERIAL PRIMARY KEY" if is_postgres() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    statements = [
        f"""
        CREATE TABLE IF NOT EXISTS products (
            id {pk},
            slug TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price INTEGER NOT NULL,
            mrp INTEGER NOT NULL,
            fabric TEXT NOT NULL DEFAULT '',
            color TEXT NOT NULL DEFAULT '',
            care TEXT NOT NULL DEFAULT '',
            sizes_json TEXT NOT NULL DEFAULT '["S","M","L"]',
            stock INTEGER NOT NULL DEFAULT 10,
            featured INTEGER NOT NULL DEFAULT 0,
            badge TEXT NOT NULL DEFAULT '',
            image_url TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS orders (
            id {pk},
            order_number TEXT UNIQUE NOT NULL,
            customer_name TEXT NOT NULL,
            customer_email TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            address_line TEXT NOT NULL,
            city TEXT NOT NULL,
            state TEXT NOT NULL,
            pincode TEXT NOT NULL,
            items_json TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            discount INTEGER NOT NULL DEFAULT 0,
            coupon_code TEXT NOT NULL DEFAULT '',
            shipping_fee INTEGER NOT NULL DEFAULT 0,
            tax_amount INTEGER NOT NULL DEFAULT 0,
            total_amount INTEGER NOT NULL,
            payment_method TEXT NOT NULL,
            payment_status TEXT NOT NULL DEFAULT 'PENDING',
            order_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            stock_deducted INTEGER NOT NULL DEFAULT 0,
            razorpay_order_id TEXT NOT NULL DEFAULT '',
            razorpay_payment_id TEXT NOT NULL DEFAULT '',
            payment_reference TEXT NOT NULL DEFAULT '',
            payment_reference_submitted_at TEXT NOT NULL DEFAULT '',
            order_confirmed_at TEXT NOT NULL DEFAULT '',
            order_confirmed_by TEXT NOT NULL DEFAULT '',
            payment_confirmed_at TEXT NOT NULL DEFAULT '',
            payment_confirmed_by TEXT NOT NULL DEFAULT '',
            tracking_token_hash TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS reviews (
            id {pk},
            product_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS inquiries (
            id {pk},
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL DEFAULT '',
            topic TEXT NOT NULL DEFAULT 'General Inquiry',
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS subscribers (
            id {pk},
            email TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS users (
            id {pk},
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """,
    ]

    with get_db() as conn:
        for stmt in statements:
            conn.execute(stmt)

        order_columns = {column[0] for column in conn.execute("SELECT * FROM orders LIMIT 0").description}
        if "stock_deducted" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN stock_deducted INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "UPDATE orders SET stock_deducted = 1 WHERE payment_method = 'COD' OR payment_status = 'PAID'"
            )
            order_columns.add("stock_deducted")
        if "tracking_token_hash" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN tracking_token_hash TEXT NOT NULL DEFAULT ''")
        if "payment_reference" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN payment_reference TEXT NOT NULL DEFAULT ''")
        if "payment_reference_submitted_at" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN payment_reference_submitted_at TEXT NOT NULL DEFAULT ''")
        if "order_confirmed_at" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN order_confirmed_at TEXT NOT NULL DEFAULT ''")
        if "order_confirmed_by" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN order_confirmed_by TEXT NOT NULL DEFAULT ''")
        if "payment_confirmed_at" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN payment_confirmed_at TEXT NOT NULL DEFAULT ''")
        if "payment_confirmed_by" not in order_columns:
            conn.execute("ALTER TABLE orders ADD COLUMN payment_confirmed_by TEXT NOT NULL DEFAULT ''")

        session_columns = {column[0] for column in conn.execute("SELECT * FROM sessions LIMIT 0").description}
        if "token_hash" not in session_columns or "expires_at" not in session_columns:
            # Invalidate legacy plaintext sessions during the one-time schema migration.
            conn.execute("DROP TABLE sessions")
            conn.execute(
                """
                CREATE TABLE sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
                """
            )

        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
                (k, v),
            )

        conn.execute(
            "UPDATE settings SET value = ? WHERE key = 'store_name' AND UPPER(value) = 'THARUNIKA'",
            ("The Style Muse",),
        )
        conn.execute(
            "UPDATE settings SET value = REPLACE(value, 'THARUNIKA10', 'FIRSTORDER') "
            "WHERE key = 'announcement' AND value LIKE ?",
            ("%THARUNIKA10%",),
        )

        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        explicit_admin_pw = os.environ.get("ADMIN_PASSWORD", "").strip()
        if not admin_email or not explicit_admin_pw:
            raise RuntimeError("Set ADMIN_EMAIL and ADMIN_PASSWORD before starting the application.")
        if "@" not in admin_email or len(explicit_admin_pw) < 12:
            raise RuntimeError("ADMIN_EMAIL must be valid and ADMIN_PASSWORD must be at least 12 characters.")
        conn.execute(
            "UPDATE users SET role = 'user' WHERE role = 'admin' AND LOWER(email) <> LOWER(?)",
            (admin_email,),
        )
        existing_admin = conn.fetchone(
            "SELECT id, role, password_hash FROM users WHERE LOWER(email) = LOWER(?)",
            (admin_email,),
        )
        if not existing_admin:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO users (name, email, phone, password_hash, role, created_at) VALUES (?, ?, ?, ?, 'admin', ?)",
                ("The Style Muse Admin", admin_email, "", hash_password(explicit_admin_pw), now),
            )
        else:
            conn.execute(
                "UPDATE users SET name = 'The Style Muse Admin' WHERE id = ? AND name = 'Tharunika Admin'",
                (existing_admin["id"],),
            )
            if existing_admin["role"] != "admin":
                conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (existing_admin["id"],))
            if explicit_admin_pw and not verify_password(explicit_admin_pw, existing_admin["password_hash"]):
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (existing_admin["id"],))
                conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (hash_password(explicit_admin_pw), existing_admin["id"]),
                )

        prod_row = conn.fetchone("SELECT COUNT(*) AS cnt FROM products")
        if prod_row and int(prod_row["cnt"]) == 0:
            now = datetime.now(timezone.utc).isoformat()
            for item in SEED_PRODUCTS:
                conn.execute(
                    """
                    INSERT INTO products (
                        slug, name, category, price, mrp, fabric, color, care,
                        sizes_json, stock, featured, badge, image_url, description, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["slug"],
                        item["name"],
                        item["category"],
                        item["price"],
                        item["mrp"],
                        item["fabric"],
                        item["color"],
                        item["care"],
                        json.dumps(item["sizes"]),
                        item["stock"],
                        item["featured"],
                        item["badge"],
                        item["image_url"],
                        item["description"],
                        now,
                    ),
                )

        rev_row = conn.fetchone("SELECT COUNT(*) AS cnt FROM reviews")
        if rev_row and int(rev_row["cnt"]) == 0:
            now = datetime.now(timezone.utc).isoformat()
            seed_reviews = [
                (1, "Meenakshi R.", 5, "The crimson zari work is breathtaking in person and the blouse fit was spot-on."),
                (2, "Divya Sundaram", 5, "Lightweight silk that drapes effortlessly. Received so many compliments at my cousin's wedding."),
                (3, "Kavya Menon", 5, "Soft blush tone with gorgeous organza dupatta—super comfortable for an entire evening."),
                (6, "Sneha Krishnan", 5, "Rich midnight velvet with a flattering structured bodice. Arrived neatly packed in 3 days."),
            ]
            for pid, cname, rating, comment in seed_reviews:
                if conn.fetchone("SELECT 1 AS ok FROM products WHERE id = ?", (pid,)):
                    conn.execute(
                        "INSERT INTO reviews (product_id, customer_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                        (pid, cname, rating, comment, now),
                    )


def init_db() -> None:
    global _DB_READY
    if _DB_READY:
        return
    with _INIT_LOCK:
        if not _DB_READY:
            _initialize_db()
            _DB_READY = True


def _serialize_product(row: dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    try:
        data["sizes"] = json.loads(data.pop("sizes_json", "[]"))
    except json.JSONDecodeError:
        data["sizes"] = ["S", "M", "L"]
    data["featured"] = bool(data.get("featured", 0))
    return data


def _serialize_order(row: dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    data.pop("tracking_token_hash", None)
    data.pop("stock_deducted", None)
    try:
        data["items"] = json.loads(data.pop("items_json", "[]"))
    except json.JSONDecodeError:
        data["items"] = []
    return data


def get_settings() -> dict[str, str]:
    result = dict(DEFAULT_SETTINGS)
    with get_db() as conn:
        for row in conn.fetchall("SELECT key, value FROM settings"):
            result[row["key"]] = row["value"]
    return result


def update_settings(payload: dict[str, Any]) -> dict[str, str]:
    allowed_keys = set(DEFAULT_SETTINGS.keys())
    with get_db() as conn:
        for key, value in payload.items():
            if key in allowed_keys and value is not None:
                cleaned = str(value).strip()
                if cleaned:
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                        (key, cleaned),
                    )
    return get_settings()


def list_products(
    category: str | None = None,
    search: str | None = None,
    size: str | None = None,
    sort: str | None = None,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM products WHERE 1=1"
    params: list[Any] = []

    if category and category.lower() != "all":
        query += " AND LOWER(category) = LOWER(?)"
        params.append(category.strip())

    if search:
        term = f"%{search.strip().lower()}%"
        query += (
            " AND (LOWER(name) LIKE ? OR LOWER(description) LIKE ? "
            "OR LOWER(fabric) LIKE ? OR LOWER(color) LIKE ? OR LOWER(category) LIKE ?)"
        )
        params.extend([term, term, term, term, term])

    order_by = "featured DESC, id ASC"
    if sort == "price_asc":
        order_by = "price ASC, id ASC"
    elif sort == "price_desc":
        order_by = "price DESC, id ASC"
    elif sort == "newest":
        order_by = "id DESC"

    query += f" ORDER BY {order_by}"

    with get_db() as conn:
        rows = conn.fetchall(query, params)

    products = [_serialize_product(row) for row in rows]
    if size and size.lower() != "all":
        size_upper = size.strip().upper()
        products = [
            p for p in products if any(s.upper() == size_upper for s in p.get("sizes", []))
        ]
    return products


def get_product(product_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.fetchone("SELECT * FROM products WHERE id = ?", (product_id,))
    return _serialize_product(row) if row else None


def create_product(payload: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    base_slug = payload.get("name", "dress").lower().strip().replace("&", "and")
    clean_slug = "".join(ch if ch.isalnum() else "-" for ch in base_slug).strip("-")
    slug = f"{clean_slug or 'dress'}-{int(datetime.now().timestamp())}"

    sizes = payload.get("sizes") or ["S", "M", "L", "XL"]
    if isinstance(sizes, str):
        sizes = [s.strip() for s in sizes.split(",") if s.strip()]

    price = max(1, int(payload["price"]))
    mrp = max(price, int(payload.get("mrp") or price))
    stock = max(0, int(payload.get("stock", 10)))

    with get_db() as conn:
        row = conn.fetchone(
            """
            INSERT INTO products (
                slug, name, category, price, mrp, fabric, color, care,
                sizes_json, stock, featured, badge, image_url, description, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING *
            """,
            (
                slug,
                str(payload["name"]).strip(),
                str(payload.get("category", "Western Dresses")).strip(),
                price,
                mrp,
                str(payload.get("fabric", "Premium Boutique Fabric")).strip(),
                str(payload.get("color", "Signature Tone")).strip(),
                str(payload.get("care", "Dry clean recommended.")).strip(),
                json.dumps(sizes),
                stock,
                1 if payload.get("featured") else 0,
                str(payload.get("badge", "New Arrival")).strip(),
                str(payload.get("image_url", "/assets/fallback-dress.svg")).strip()
                or "/assets/fallback-dress.svg",
                str(payload.get("description", "")).strip(),
                now,
            ),
        )
    assert row is not None
    return _serialize_product(row)


def update_product(product_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    existing = get_product(product_id)
    if not existing:
        return None

    sizes = payload.get("sizes", existing["sizes"])
    if isinstance(sizes, str):
        sizes = [s.strip() for s in sizes.split(",") if s.strip()]

    price = max(1, int(payload.get("price", existing["price"])))
    mrp = max(price, int(payload.get("mrp", existing["mrp"])))
    stock = max(0, int(payload.get("stock", existing["stock"])))

    with get_db() as conn:
        conn.execute(
            """
            UPDATE products
            SET name = ?, category = ?, price = ?, mrp = ?, fabric = ?, color = ?,
                care = ?, sizes_json = ?, stock = ?, featured = ?, badge = ?,
                image_url = ?, description = ?
            WHERE id = ?
            """,
            (
                str(payload.get("name", existing["name"])).strip(),
                str(payload.get("category", existing["category"])).strip(),
                price,
                mrp,
                str(payload.get("fabric", existing["fabric"])).strip(),
                str(payload.get("color", existing["color"])).strip(),
                str(payload.get("care", existing["care"])).strip(),
                json.dumps(sizes),
                stock,
                1 if payload.get("featured", existing["featured"]) else 0,
                str(payload.get("badge", existing["badge"])).strip(),
                str(payload.get("image_url", existing["image_url"])).strip()
                or "/assets/fallback-dress.svg",
                str(payload.get("description", existing["description"])).strip(),
                product_id,
            ),
        )

    return get_product(product_id)


def delete_product(product_id: int) -> bool:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        return cur.rowcount > 0


def create_order_record(order_data: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.fetchone(
            """
            INSERT INTO orders (
                order_number, customer_name, customer_email, customer_phone,
                address_line, city, state, pincode, items_json,
                subtotal, discount, coupon_code, shipping_fee, tax_amount, total_amount,
                payment_method, payment_status, order_status, stock_deducted,
                razorpay_order_id, razorpay_payment_id, payment_reference,
                payment_reference_submitted_at, tracking_token_hash, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING *
            """,
            (
                order_data["order_number"],
                order_data["customer_name"],
                order_data["customer_email"],
                order_data["customer_phone"],
                order_data["address_line"],
                order_data["city"],
                order_data["state"],
                order_data["pincode"],
                json.dumps(order_data["items"]),
                order_data["subtotal"],
                order_data["discount"],
                order_data["coupon_code"],
                order_data["shipping_fee"],
                order_data["tax_amount"],
                order_data["total_amount"],
                order_data["payment_method"],
                order_data["payment_status"],
                order_data["order_status"],
                1 if order_data["payment_method"] in {"COD", "UPI_QR"} else 0,
                order_data.get("razorpay_order_id", ""),
                order_data.get("razorpay_payment_id", ""),
                order_data.get("payment_reference", ""),
                order_data.get("payment_reference_submitted_at", ""),
                hashlib.sha256(order_data["tracking_token"].encode("utf-8")).hexdigest(),
                now,
            ),
        )
        if order_data["payment_method"] in {"COD", "UPI_QR"}:
            _decrement_stock_in_transaction(conn, order_data["items"])
    assert row is not None
    return _serialize_order(row)


def _decrement_stock_in_transaction(conn: _DBSession, items: list[dict[str, Any]]) -> None:
    for item in items:
        qty = int(item["quantity"])
        cur = conn.execute(
            "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
            (qty, int(item["product_id"]), qty),
        )
        if cur.rowcount == 0:
            raise ValueError("Stock changed during checkout. Please refresh your bag and try again.")


def mark_order_paid(
    order_number: str,
    razorpay_order_id: str,
    razorpay_payment_id: str,
) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.fetchone("SELECT * FROM orders WHERE order_number = ?", (order_number,))
        if not row:
            return None

        order = _serialize_order(row)
        stock_already_deducted = bool(row["stock_deducted"])
        if order["payment_status"] == "PAID":
            return order

        updated = conn.execute(
            """
            UPDATE orders
            SET payment_status = 'PAID',
                order_status = 'PENDING_APPROVAL',
                razorpay_order_id = ?,
                razorpay_payment_id = ?,
                stock_deducted = 1
            WHERE order_number = ? AND payment_status <> 'PAID'
            """,
            (razorpay_order_id, razorpay_payment_id, order_number),
        )
        if updated.rowcount > 0 and not stock_already_deducted:
            _decrement_stock_in_transaction(conn, order["items"])

    return find_order_by_number(order_number)


def submit_upi_payment_reference(
    order_number: str,
    tracking_token: str,
    payment_reference: str,
) -> dict[str, Any] | None:
    token_hash = hashlib.sha256(tracking_token.encode("utf-8")).hexdigest()
    submitted_at = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.fetchone(
            "SELECT * FROM orders WHERE UPPER(order_number) = UPPER(?) AND tracking_token_hash = ?",
            (order_number.strip(), token_hash),
        )
        if not row:
            return None
        order = _serialize_order(row)
        stock_already_deducted = bool(row["stock_deducted"])
        if order["payment_method"] != "UPI_QR":
            raise ValueError("This order does not use UPI QR payment.")
        if order["order_status"] == "CANCELLED":
            raise ValueError("This order is cancelled and cannot accept a payment reference.")
        if order["payment_status"] == "PAID":
            return order
        conn.execute(
            "UPDATE orders SET payment_status = 'PAYMENT_REPORTED', payment_reference = ?, "
            "payment_reference_submitted_at = ? WHERE id = ?",
            (payment_reference, submitted_at, row["id"]),
        )
    return find_order_by_number(order_number)


def confirm_upi_payment(order_number: str, confirmed_by: str) -> dict[str, Any] | None:
    confirmed_at = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.fetchone(
            "SELECT * FROM orders WHERE UPPER(order_number) = UPPER(?)",
            (order_number.strip(),),
        )
        if not row:
            return None
        order = _serialize_order(row)
        if order["payment_method"] != "UPI_QR":
            raise ValueError("This order does not use UPI QR payment.")
        if order["order_status"] == "CANCELLED":
            raise ValueError("A cancelled order cannot be marked paid.")
        if order["payment_status"] == "PAID":
            return order
        if order["payment_status"] != "PAYMENT_REPORTED" or not order["payment_reference"]:
            raise ValueError("The customer must submit a UPI transaction reference first.")

        updated = conn.execute(
            "UPDATE orders SET payment_status = 'PAID', stock_deducted = 1, "
            "payment_confirmed_at = ?, payment_confirmed_by = ? "
            "WHERE id = ? AND payment_status = 'PAYMENT_REPORTED'",
            (confirmed_at, confirmed_by.strip().lower(), row["id"]),
        )
        if updated.rowcount and not stock_already_deducted:
            _decrement_stock_in_transaction(conn, order["items"])
    return find_order_by_number(order_number)


def find_order_by_number(order_number: str) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.fetchone(
            "SELECT * FROM orders WHERE UPPER(order_number) = UPPER(?)",
            (order_number.strip(),),
        )
    return _serialize_order(row) if row else None


def track_orders(query: str, tracking_token: str) -> list[dict[str, Any]]:
    cleaned = query.strip()
    if not cleaned or not tracking_token:
        return []
    token_hash = hashlib.sha256(tracking_token.encode("utf-8")).hexdigest()
    with get_db() as conn:
        rows = conn.fetchall(
            """
            SELECT * FROM orders
            WHERE UPPER(order_number) = UPPER(?) AND tracking_token_hash = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (cleaned, token_hash),
        )
    return [_serialize_order(r) for r in rows]


def list_all_orders() -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = conn.fetchall("SELECT * FROM orders ORDER BY id DESC")
    return [_serialize_order(r) for r in rows]


def update_order_status(order_number: str, new_status: str, confirmed_by: str = "") -> dict[str, Any] | None:
    allowed = {"PENDING_APPROVAL", "PLACED", "CONFIRMED", "PACKED", "SHIPPED", "DELIVERED", "CANCELLED"}
    status_upper = new_status.strip().upper()
    if status_upper not in allowed:
        raise ValueError(f"Invalid status. Allowed: {', '.join(sorted(allowed))}")

    with get_db() as conn:
        existing_row = conn.fetchone(
            "SELECT * FROM orders WHERE UPPER(order_number) = UPPER(?)",
            (order_number.strip(),),
        )
        if not existing_row:
            return None
        existing = _serialize_order(existing_row)
        if (
            status_upper in {"PACKED", "SHIPPED", "DELIVERED"}
            and existing["payment_method"] == "UPI_QR"
            and existing["payment_status"] != "PAID"
        ):
            raise ValueError("Confirm the UPI payment before packing or shipping this order.")
        stock_was_deducted = bool(existing_row["stock_deducted"])
        confirmation_fields = ""
        confirmation_values: tuple[Any, ...] = ()
        if status_upper == "CONFIRMED" and existing["order_status"] != "CONFIRMED":
            confirmation_fields = ", order_confirmed_at = ?, order_confirmed_by = ?"
            confirmation_values = (datetime.now(timezone.utc).isoformat(), confirmed_by.strip().lower())
        updated = conn.execute(
            "UPDATE orders SET order_status = ?, stock_deducted = CASE WHEN ? = 'CANCELLED' THEN 0 ELSE stock_deducted END"
            + confirmation_fields
            + " WHERE UPPER(order_number) = UPPER(?) AND order_status <> ?",
            (status_upper, status_upper, *confirmation_values, order_number.strip(), status_upper),
        )
        if updated.rowcount and status_upper == "CANCELLED" and existing["order_status"] != "CANCELLED" and stock_was_deducted:
            for item in existing["items"]:
                conn.execute(
                    "UPDATE products SET stock = stock + ? WHERE id = ?",
                    (int(item["quantity"]), int(item["product_id"])),
                )

    return find_order_by_number(order_number)


def list_reviews(product_id: int) -> list[dict[str, Any]]:
    with get_db() as conn:
        return conn.fetchall(
            "SELECT * FROM reviews WHERE product_id = ? ORDER BY id DESC",
            (product_id,),
        )


def add_review(product_id: int, customer_name: str, rating: int, comment: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.fetchone(
            "INSERT INTO reviews (product_id, customer_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?) RETURNING *",
            (product_id, customer_name, rating, comment, now),
        )
    assert row is not None
    return row


def create_inquiry(name: str, email: str, phone: str, topic: str, message: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.fetchone(
            "INSERT INTO inquiries (name, email, phone, topic, message, created_at) VALUES (?, ?, ?, ?, ?, ?) RETURNING *",
            (name, email, phone, topic, message, now),
        )
    assert row is not None
    return row


def list_inquiries() -> list[dict[str, Any]]:
    with get_db() as conn:
        return conn.fetchall("SELECT * FROM inquiries ORDER BY id DESC LIMIT 100")


def add_subscriber(email: str) -> bool:
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO subscribers (email, created_at) VALUES (?, ?) ON CONFLICT (email) DO NOTHING",
            (email.lower().strip(), now),
        )
        return cur.rowcount > 0


def list_subscribers() -> list[dict[str, Any]]:
    with get_db() as conn:
        return conn.fetchall("SELECT * FROM subscribers ORDER BY id DESC LIMIT 200")


def save_uploaded_image(filename: str, data_url: str) -> str:
    match = re.match(r"^data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=]+)$", data_url.strip(), re.DOTALL)
    if not match:
        raise ValueError("Please upload a valid PNG, JPG, or WEBP image.")

    mime_ext = match.group(1)
    ext = "jpg" if mime_ext in {"jpeg", "jpg"} else mime_ext
    try:
        raw_bytes = base64.b64decode(match.group(2), validate=True)
    except ValueError as exc:
        raise ValueError("Image data is not valid base64.") from exc
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise ValueError("Image must be smaller than 5 MB.")

    uploads_dir = PROJECT_ROOT / "public" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "", Path(filename).stem)[:24] or "dress"
    out_name = f"{safe_stem}-{secrets.token_hex(4)}.{ext}"
    (uploads_dir / out_name).write_bytes(raw_bytes)
    return f"/uploads/{out_name}"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(actual, expected)


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "phone": row["phone"],
        "role": row["role"],
    }


def register_user(name: str, email: str, password: str, phone: str = "") -> dict[str, Any]:
    norm_email = email.strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        if conn.fetchone("SELECT 1 AS ok FROM users WHERE LOWER(email) = LOWER(?)", (norm_email,)):
            raise ValueError("An account with this email already exists. Please sign in instead.")
        row = conn.fetchone(
            "INSERT INTO users (name, email, phone, password_hash, role, created_at) VALUES (?, ?, ?, ?, 'user', ?) RETURNING *",
            (name.strip(), norm_email, phone.strip(), hash_password(password), now),
        )
    assert row is not None
    return _public_user(row)


def authenticate_user(email: str, password: str) -> dict[str, Any] | None:
    norm_email = email.strip().lower()
    with get_db() as conn:
        row = conn.fetchone("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (norm_email,))
    if not row or not verify_password(password, row["password_hash"]):
        return None
    return _public_user(row)


def create_session(user: dict[str, Any]) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).isoformat()
    expires = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, int(user["id"]), now, expires),
        )
    return token


def get_user_by_token(token: str) -> dict[str, Any] | None:
    cleaned = token.strip()
    if not cleaned:
        return None
    token_hash = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.fetchone(
            """
            SELECT u.* FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ?
            """,
            (token_hash, now),
        )
    return _public_user(row) if row else None


def delete_session(token: str) -> None:
    with get_db() as conn:
        token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
