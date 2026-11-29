"""Core REST API router for Tharunika Women's Dress Shop."""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs

from backend import db
from backend.payments import (
    calculate_cart_totals,
    compute_signature,
    create_razorpay_order,
    get_razorpay_config,
    verify_payment_signature,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
PINCODE_RE = re.compile(r"^\d{6}$")


def get_admin_passcode() -> str:
    return os.environ.get("ADMIN_PASSWORD", os.environ.get("ADMIN_PASSCODE", "tharunika2026")).strip() or "tharunika2026"


def _extract_bearer_token(headers: dict[str, str]) -> str:
    auth = headers.get("authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _get_current_user(headers: dict[str, str]) -> dict[str, Any] | None:
    token = _extract_bearer_token(headers)
    return db.get_user_by_token(token) if token else None


def _is_admin(headers: dict[str, str]) -> bool:
    user = _get_current_user(headers)
    if user and user.get("role") == "admin":
        return True
    provided = headers.get("x-admin-passcode", "").strip()
    return bool(provided) and secrets.compare_digest(provided, get_admin_passcode())


def _generate_order_number() -> str:
    year = datetime.now().year
    token = secrets.token_hex(3).upper()
    return f"THK-{year}-{token}"


def _validate_customer(customer: dict[str, Any]) -> dict[str, str]:
    name = str(customer.get("name", "")).strip()
    email = str(customer.get("email", "")).strip()
    phone = re.sub(r"[\s\-+]", "", str(customer.get("phone", "")).strip())
    if phone.startswith("91") and len(phone) == 12:
        phone = phone[2:]
    address_line = str(customer.get("address_line", "")).strip()
    city = str(customer.get("city", "")).strip()
    state = str(customer.get("state", "")).strip()
    pincode = str(customer.get("pincode", "")).strip()

    if len(name) < 2:
        raise ValueError("Please enter your full name.")
    if not EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address.")
    if not PHONE_RE.match(phone):
        raise ValueError("Please enter a valid 10-digit Indian mobile number.")
    if len(address_line) < 5:
        raise ValueError("Please enter a complete delivery address.")
    if len(city) < 2:
        raise ValueError("Please enter your city.")
    if len(state) < 2:
        raise ValueError("Please select your state.")
    if not PINCODE_RE.match(pincode):
        raise ValueError("Please enter a valid 6-digit PIN code.")

    return {
        "name": name,
        "email": email,
        "phone": phone,
        "address_line": address_line,
        "city": city,
        "state": state,
        "pincode": pincode,
    }


def handle_api_request(
    method: str,
    path: str,
    query_string: str = "",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Route an /api/* HTTP request and return (status_code, json_dict)."""
    db.init_db()
    method = method.upper()
    body = body or {}
    norm_headers = {k.lower(): v for k, v in (headers or {}).items()}
    qs = {k: v[0] for k, v in parse_qs(query_string).items() if v}

    try:
        # Health & Store Config
        if method == "GET" and path == "/api/health":
            cfg = get_razorpay_config()
            return 200, {
                "status": "ok",
                "store": "Tharunika Women's Atelier",
                "payment_mode": cfg["mode"],
            }

        if method == "GET" and path == "/api/config":
            cfg = get_razorpay_config()
            settings = db.get_settings()
            return 200, {
                "store_name": settings["store_name"],
                "store_subtitle": settings["store_subtitle"],
                "tagline": settings["tagline"],
                "announcement": settings["announcement"],
                "whatsapp_phone": settings["whatsapp_phone"],
                "support_email": settings["support_email"],
                "boutique_address": settings["boutique_address"],
                "currency": "INR",
                "currency_symbol": "₹",
                "free_shipping_threshold": 2999,
                "shipping_fee": 149,
                "gst_rate": 5,
                "payment_mode": cfg["mode"],
                "razorpay_key_id": cfg["key_id"],
                "coupons": list(db.COUPONS.values()),
            }

        # Catalog: List & Detail
        if method == "GET" and path == "/api/products":
            products = db.list_products(
                category=qs.get("category"),
                search=qs.get("search"),
                size=qs.get("size"),
                sort=qs.get("sort"),
            )
            return 200, {"products": products, "count": len(products)}

        product_match = re.fullmatch(r"/api/products/(\d+)", path)
        if product_match:
            product_id = int(product_match.group(1))
            if method == "GET":
                product = db.get_product(product_id)
                if not product:
                    return 404, {"error": "Product not found."}
                return 200, {"product": product}

            if method == "PUT":
                if not _is_admin(norm_headers):
                    return 401, {"error": "Invalid admin passcode."}
                updated = db.update_product(product_id, body)
                if not updated:
                    return 404, {"error": "Product not found."}
                return 200, {"product": updated}

            if method == "DELETE":
                if not _is_admin(norm_headers):
                    return 401, {"error": "Invalid admin passcode."}
                deleted = db.delete_product(product_id)
                if not deleted:
                    return 404, {"error": "Product not found."}
                return 200, {"deleted": True, "id": product_id}

        if method == "POST" and path == "/api/products":
            if not _is_admin(norm_headers):
                return 401, {"error": "Invalid admin passcode."}
            if not str(body.get("name", "")).strip():
                return 400, {"error": "Product name is required."}
            if int(body.get("price", 0)) <= 0:
                return 400, {"error": "Product price must be greater than zero."}
            created = db.create_product(body)
            return 201, {"product": created}

        # Cart Pricing Preview / Coupon Validation
        if method == "POST" and path == "/api/cart/quote":
            quote = calculate_cart_totals(
                body.get("items") or [],
                str(body.get("coupon_code", "")),
            )
            return 200, quote

        # Checkout: Create Order + Razorpay Order (or COD)
        if method == "POST" and path == "/api/payments/create-order":
            customer = _validate_customer(body.get("customer") or {})
            quote = calculate_cart_totals(
                body.get("items") or [],
                str(body.get("coupon_code", "")),
            )
            payment_method = str(body.get("payment_method", "RAZORPAY")).upper()
            if payment_method not in {"RAZORPAY", "COD"}:
                raise ValueError("Unsupported payment method.")

            order_number = _generate_order_number()

            if payment_method == "COD":
                order = db.create_order_record(
                    {
                        "order_number": order_number,
                        "customer_name": customer["name"],
                        "customer_email": customer["email"],
                        "customer_phone": customer["phone"],
                        "address_line": customer["address_line"],
                        "city": customer["city"],
                        "state": customer["state"],
                        "pincode": customer["pincode"],
                        "items": quote["items"],
                        "subtotal": quote["subtotal"],
                        "discount": quote["discount"],
                        "coupon_code": quote["coupon_code"],
                        "shipping_fee": quote["shipping_fee"],
                        "tax_amount": quote["tax_amount"],
                        "total_amount": quote["total_amount"],
                        "payment_method": "COD",
                        "payment_status": "COD_PENDING",
                        "order_status": "PENDING_APPROVAL",
                    }
                )
                db.decrement_stock(quote["items"])
                return 201, {"order": order, "payment_required": False}

            rp_order = create_razorpay_order(quote["total_amount"], order_number)
            order = db.create_order_record(
                {
                    "order_number": order_number,
                    "customer_name": customer["name"],
                    "customer_email": customer["email"],
                    "customer_phone": customer["phone"],
                    "address_line": customer["address_line"],
                    "city": customer["city"],
                    "state": customer["state"],
                    "pincode": customer["pincode"],
                    "items": quote["items"],
                    "subtotal": quote["subtotal"],
                    "discount": quote["discount"],
                    "coupon_code": quote["coupon_code"],
                    "shipping_fee": quote["shipping_fee"],
                    "tax_amount": quote["tax_amount"],
                    "total_amount": quote["total_amount"],
                    "payment_method": "RAZORPAY",
                    "payment_status": "PENDING",
                    "order_status": "PENDING_APPROVAL",
                    "razorpay_order_id": rp_order["id"],
                }
            )
            return 201, {
                "order": order,
                "payment_required": True,
                "razorpay": rp_order,
            }

        # Payment Verification (works for both live Razorpay and built-in Demo Simulator)
        if method == "POST" and path == "/api/payments/verify":
            order_number = str(body.get("order_number", "")).strip()
            rp_order_id = str(body.get("razorpay_order_id", "")).strip()
            rp_payment_id = str(body.get("razorpay_payment_id", "")).strip()
            rp_signature = str(body.get("razorpay_signature", "")).strip()
            demo_approve = bool(body.get("demo_approve", False))

            order = db.find_order_by_number(order_number)
            if not order:
                return 404, {"error": "Order not found."}
            if order["razorpay_order_id"] != rp_order_id:
                return 400, {"error": "Razorpay order ID mismatch."}

            cfg = get_razorpay_config()
            if cfg["mode"] == "demo" and demo_approve:
                if not rp_payment_id:
                    rp_payment_id = f"pay_demo_{secrets.token_hex(6)}"
                rp_signature = compute_signature(rp_order_id, rp_payment_id)

            if not rp_payment_id or not rp_signature:
                return 400, {"error": "Missing payment verification fields."}

            if not verify_payment_signature(rp_order_id, rp_payment_id, rp_signature):
                return 400, {"error": "Payment signature verification failed."}

            updated = db.mark_order_paid(order_number, rp_order_id, rp_payment_id)
            return 200, {"verified": True, "order": updated}

        # Customer Order Tracking
        if method == "GET" and path == "/api/orders/track":
            query = qs.get("q", "").strip()
            if not query:
                return 400, {"error": "Enter your Order ID, email, or 10-digit phone number."}
            orders = db.track_orders(query)
            return 200, {"orders": orders, "count": len(orders)}

        # Unified Auth (Both Customer & Admin log in via the exact same endpoint)
        if method == "POST" and path == "/api/auth/register":
            name = str(body.get("name", "")).strip()
            email = str(body.get("email", "")).strip().lower()
            phone = str(body.get("phone", "")).strip()
            password = str(body.get("password", ""))
            if len(name) < 2:
                raise ValueError("Please enter your full name.")
            if not EMAIL_RE.match(email):
                raise ValueError("Please enter a valid email address.")
            if len(password) < 6:
                raise ValueError("Password must be at least 6 characters.")
            user = db.register_user(name, email, password, phone)
            token = db.create_session(user)
            return 201, {"token": token, "user": user}

        if method == "POST" and path == "/api/auth/login":
            email = str(body.get("email", "")).strip().lower()
            password = str(body.get("password", ""))
            if not email or not password:
                return 400, {"error": "Please enter both email and password."}
            user = db.authenticate_user(email, password)
            if not user:
                return 401, {"error": "Invalid email or password."}
            token = db.create_session(user)
            return 200, {"token": token, "user": user}

        if method == "GET" and path == "/api/auth/me":
            user = _get_current_user(norm_headers)
            if not user:
                return 401, {"error": "Not signed in."}
            return 200, {"user": user}

        if method == "POST" and path == "/api/auth/logout":
            token = _extract_bearer_token(norm_headers)
            if token:
                db.delete_session(token)
            return 200, {"logged_out": True}

        if method == "GET" and path == "/api/orders/my":
            user = _get_current_user(norm_headers)
            if not user:
                return 401, {"error": "Please sign in to view your orders."}
            orders = db.list_orders_for_user(user["email"], user.get("phone", ""))
            return 200, {"orders": orders, "count": len(orders)}

        # Legacy Admin Passcode Check (kept for compatibility)
        if method == "POST" and path == "/api/admin/login":
            passcode = str(body.get("passcode", "")).strip()
            if not secrets.compare_digest(passcode, get_admin_passcode()):
                return 401, {"error": "Incorrect admin passcode."}
            return 200, {"authenticated": True}

        if method == "GET" and path == "/api/admin/orders":
            if not _is_admin(norm_headers):
                return 401, {"error": "Invalid admin passcode."}
            orders = db.list_all_orders()
            products = db.list_products()
            total_revenue = sum(
                o["total_amount"]
                for o in orders
                if o["payment_status"] == "PAID" or o["order_status"] == "DELIVERED"
            )
            low_stock = [p for p in products if p["stock"] <= 5]
            pending_approval = [o for o in orders if o["order_status"] in {"PENDING_APPROVAL", "PLACED"}]
            return 200, {
                "orders": orders,
                "stats": {
                    "total_revenue": total_revenue,
                    "total_orders": len(orders),
                    "pending_approval_count": len(pending_approval),
                    "total_products": len(products),
                    "low_stock_count": len(low_stock),
                },
            }

        order_status_match = re.fullmatch(r"/api/admin/orders/([A-Za-z0-9\-]+)/status", path)
        if method == "PATCH" and order_status_match:
            if not _is_admin(norm_headers):
                return 401, {"error": "Invalid admin passcode."}
            order_number = order_status_match.group(1)
            new_status = str(body.get("order_status", "")).strip()
            updated = db.update_order_status(order_number, new_status)
            if not updated:
                return 404, {"error": "Order not found."}
            return 200, {"order": updated}

        # Product Reviews
        review_match = re.fullmatch(r"/api/products/(\d+)/reviews", path)
        if review_match:
            product_id = int(review_match.group(1))
            if method == "GET":
                reviews = db.list_reviews(product_id)
                avg = round(sum(r["rating"] for r in reviews) / len(reviews), 1) if reviews else 0.0
                return 200, {"reviews": reviews, "count": len(reviews), "average_rating": avg}
            if method == "POST":
                if not db.get_product(product_id):
                    return 404, {"error": "Product not found."}
                cname = str(body.get("customer_name", "")).strip()
                rating = int(body.get("rating", 5))
                comment = str(body.get("comment", "")).strip()
                if len(cname) < 2:
                    raise ValueError("Please enter your name.")
                if rating < 1 or rating > 5:
                    raise ValueError("Rating must be between 1 and 5 stars.")
                if len(comment) < 5:
                    raise ValueError("Please write a short review (at least 5 characters).")
                created = db.add_review(product_id, cname, rating, comment)
                return 201, {"review": created}

        # Public Contact Inquiry & Newsletter
        if method == "POST" and path == "/api/contact":
            name = str(body.get("name", "")).strip()
            email = str(body.get("email", "")).strip()
            phone = str(body.get("phone", "")).strip()
            topic = str(body.get("topic", "Custom Tailoring / Styling")).strip()
            message = str(body.get("message", "")).strip()
            if len(name) < 2:
                raise ValueError("Please enter your name.")
            if not EMAIL_RE.match(email):
                raise ValueError("Please enter a valid email address.")
            if len(message) < 8:
                raise ValueError("Please include a brief message (at least 8 characters).")
            saved = db.create_inquiry(name, email, phone, topic, message)
            return 201, {"inquiry": saved}

        if method == "POST" and path == "/api/newsletter":
            email = str(body.get("email", "")).strip().lower()
            if not EMAIL_RE.match(email):
                raise ValueError("Please enter a valid email address.")
            created = db.add_subscriber(email)
            return 201, {"subscribed": True, "already_subscribed": not created}

        # Admin: Live Store Settings, Inquiries & Image Upload
        if method == "PUT" and path == "/api/admin/settings":
            if not _is_admin(norm_headers):
                return 401, {"error": "Invalid admin passcode."}
            updated_settings = db.update_settings(body)
            return 200, {"settings": updated_settings}

        if method == "GET" and path == "/api/admin/inquiries":
            if not _is_admin(norm_headers):
                return 401, {"error": "Invalid admin passcode."}
            return 200, {
                "inquiries": db.list_inquiries(),
                "subscribers": db.list_subscribers(),
            }

        if method == "POST" and path == "/api/admin/upload":
            if not _is_admin(norm_headers):
                return 401, {"error": "Invalid admin passcode."}
            image_url = db.save_uploaded_image(
                str(body.get("filename", "dress.png")),
                str(body.get("data_url", "")),
            )
            return 201, {"image_url": image_url}

        return 404, {"error": f"Route not found: {method} {path}"}

    except ValueError as exc:
        return 400, {"error": str(exc)}
    except RuntimeError as exc:
        return 502, {"error": str(exc)}
    except Exception as exc:  # pragma: no cover
        return 500, {"error": f"Internal server error: {exc}"}
