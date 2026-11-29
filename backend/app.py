"""Core REST API router for The Style Muse."""

from __future__ import annotations

import os
import re
import secrets
import threading
import time
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs

from backend import db
from backend.payments import (
    calculate_cart_totals,
    compute_signature,
    create_razorpay_order,
    create_upi_payment_details,
    get_razorpay_config,
    verify_payment_signature,
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[6-9]\d{9}$")
PINCODE_RE = re.compile(r"^\d{6}$")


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
    return bool(user and user.get("role") == "admin")


def _generate_order_number() -> str:
    year = datetime.now().year
    token = secrets.token_hex(16).upper()
    return f"THK-{year}-{token}"


_RATE_LOCK = threading.Lock()
_RATE_EVENTS: dict[tuple[str, str], list[float]] = {}
_RATE_POLICIES = {
    "/api/auth/login": (10, 60),
    "/api/auth/register": (5, 60),
    "/api/contact": (5, 60),
    "/api/newsletter": (5, 60),
    "/api/orders/track": (20, 60),
    "/api/payments/create-order": (10, 60),
    "/api/payments/verify": (20, 60),
    "/api/payments/upi/reference": (10, 60),
    "/api/cart/quote": (30, 60),
}


def _rate_limited(path: str, headers: dict[str, str]) -> bool:
    policy = _RATE_POLICIES.get(path)
    if not policy and path.startswith("/api/products/") and path.endswith("/reviews"):
        policy = (10, 60)
    if not policy:
        return False
    limit, window = policy
    client = headers.get("x-client-ip", "unknown")[:64]
    key = (path, client)
    now = time.monotonic()
    with _RATE_LOCK:
        events = [event for event in _RATE_EVENTS.get(key, []) if now - event < window]
        if len(events) >= limit:
            _RATE_EVENTS[key] = events
            return True
        events.append(now)
        _RATE_EVENTS[key] = events
        if len(_RATE_EVENTS) > 4096:
            expired = [k for k, values in _RATE_EVENTS.items() if not values or now - values[-1] >= window]
            for old_key in expired:
                _RATE_EVENTS.pop(old_key, None)
        return False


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

    if len(name) < 2 or len(name) > 120:
        raise ValueError("Please enter your full name.")
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address.")
    if not PHONE_RE.match(phone):
        raise ValueError("Please enter a valid 10-digit Indian mobile number.")
    if len(address_line) < 5 or len(address_line) > 300:
        raise ValueError("Please enter a complete delivery address.")
    if len(city) < 2 or len(city) > 100:
        raise ValueError("Please enter your city.")
    if len(state) < 2 or len(state) > 100:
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
    method = method.upper()
    body = body or {}
    norm_headers = {k.lower(): v for k, v in (headers or {}).items()}
    qs = {k: v[0] for k, v in parse_qs(query_string).items() if v}

    if _rate_limited(path, norm_headers):
        return 429, {"error": "Too many requests. Please try again shortly."}

    try:
        db.init_db()
        # Health & Store Config
        if method == "GET" and path == "/api/health":
            return 200, {
                "status": "ok",
                "store": "The Style Muse",
                "payment_mode": "upi_qr",
            }

        if method == "GET" and path == "/api/config":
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
                "payment_mode": "upi_qr",
                "upi_vpa": os.environ.get("UPI_VPA", "gokkulnath9102@okaxis").strip(),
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
                    return 401, {"error": "Admin sign-in required."}
                updated = db.update_product(product_id, body)
                if not updated:
                    return 404, {"error": "Product not found."}
                return 200, {"product": updated}

            if method == "DELETE":
                if not _is_admin(norm_headers):
                    return 401, {"error": "Admin sign-in required."}
                deleted = db.delete_product(product_id)
                if not deleted:
                    return 404, {"error": "Product not found."}
                return 200, {"deleted": True, "id": product_id}

        if method == "POST" and path == "/api/products":
            if not _is_admin(norm_headers):
                return 401, {"error": "Admin sign-in required."}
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
            payment_method = str(body.get("payment_method", "UPI_QR")).upper()
            if payment_method not in {"UPI_QR", "RAZORPAY", "COD"}:
                raise ValueError("Unsupported payment method.")

            order_number = _generate_order_number()
            tracking_token = secrets.token_urlsafe(32)

            if payment_method == "COD":
                order = db.create_order_record(
                    {
                        "order_number": order_number,
                        "tracking_token": tracking_token,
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
                order["tracking_token"] = tracking_token
                return 201, {"order": order, "payment_required": False}

            if payment_method == "UPI_QR":
                upi_details = create_upi_payment_details(quote["total_amount"], order_number)
                order = db.create_order_record(
                    {
                        "order_number": order_number,
                        "tracking_token": tracking_token,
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
                        "payment_method": "UPI_QR",
                        "payment_status": "AWAITING_PAYMENT",
                        "order_status": "PENDING_APPROVAL",
                    }
                )
                order["tracking_token"] = tracking_token
                return 201, {
                    "order": order,
                    "payment_required": True,
                    "upi": upi_details,
                }

            rp_order = create_razorpay_order(quote["total_amount"], order_number)
            order = db.create_order_record(
                {
                    "order_number": order_number,
                    "tracking_token": tracking_token,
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
            order["tracking_token"] = tracking_token
            return 201, {
                "order": order,
                "payment_required": True,
                "razorpay": rp_order,
            }

        if method == "POST" and path == "/api/payments/upi/reference":
            order_number = str(body.get("order_number", "")).strip()
            tracking_token = str(body.get("tracking_token", "")).strip()
            payment_reference = re.sub(r"\s+", "", str(body.get("payment_reference", "")))
            if not order_number or len(order_number) > 64:
                return 400, {"error": "Invalid order number."}
            if len(tracking_token) < 32 or len(tracking_token) > 128:
                return 400, {"error": "Invalid tracking credentials."}
            if not re.fullmatch(r"[A-Za-z0-9-]{6,64}", payment_reference):
                return 400, {"error": "Enter the UPI transaction reference shown in your payment app."}
            order = db.submit_upi_payment_reference(order_number, tracking_token, payment_reference)
            if not order:
                return 404, {"error": "Order not found."}
            order["tracking_token"] = tracking_token
            return 200, {"submitted": True, "order": order}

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
            if order["order_status"] == "CANCELLED":
                return 409, {"error": "This order is no longer active."}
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

            if order["payment_method"] != "RAZORPAY":
                return 400, {"error": "This order does not use Razorpay."}

            updated = db.mark_order_paid(order_number, rp_order_id, rp_payment_id)
            return 200, {"verified": True, "order": updated}

        # Customer Order Tracking
        if method == "POST" and path == "/api/orders/track":
            query = str(body.get("order_number", "")).strip()
            tracking_token = str(body.get("tracking_token", "")).strip()
            if not query:
                return 400, {"error": "Enter your Order ID."}
            if len(query) > 64 or len(tracking_token) < 32 or len(tracking_token) > 128:
                return 400, {"error": "Invalid tracking credentials."}
            orders = db.track_orders(query, tracking_token)
            public_orders = [
                {
                    "order_number": order["order_number"],
                    "order_status": order["order_status"],
                    "payment_method": order["payment_method"],
                    "payment_status": order["payment_status"],
                    "total_amount": order["total_amount"],
                    "items": [
                        {"name": item["name"], "size": item["size"], "quantity": item["quantity"]}
                        for item in order["items"]
                    ],
                }
                for order in orders
            ]
            return 200, {"orders": public_orders, "count": len(public_orders)}

        # Unified Auth (Both Customer & Admin log in via the exact same endpoint)
        if method == "POST" and path == "/api/auth/register":
            name = str(body.get("name", "")).strip()
            email = str(body.get("email", "")).strip().lower()
            phone = str(body.get("phone", "")).strip()
            password = str(body.get("password", ""))
            if len(name) < 2 or len(name) > 120:
                raise ValueError("Please enter your full name.")
            if len(email) > 254 or not EMAIL_RE.match(email):
                raise ValueError("Please enter a valid email address.")
            if len(password) < 12 or len(password) > 1024:
                raise ValueError("Password must be at least 12 characters.")
            if len(phone) > 20:
                raise ValueError("Please enter a valid phone number.")
            user = db.register_user(name, email, password, phone)
            token = db.create_session(user)
            return 201, {"token": token, "user": user}

        if method == "POST" and path == "/api/auth/login":
            email = str(body.get("email", "")).strip().lower()
            password = str(body.get("password", ""))
            if not email or not password:
                return 400, {"error": "Please enter both email and password."}
            if len(email) > 254 or len(password) > 1024:
                return 400, {"error": "Email or password is too long."}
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
            return 410, {"error": "Order history is available using the tracking code on your receipt."}

        if method == "GET" and path == "/api/admin/orders":
            if not _is_admin(norm_headers):
                return 401, {"error": "Admin sign-in required."}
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
            admin_user = _get_current_user(norm_headers)
            if not admin_user or admin_user.get("role") != "admin":
                return 401, {"error": "Admin sign-in required."}
            order_number = order_status_match.group(1)
            new_status = str(body.get("order_status", "")).strip()
            updated = db.update_order_status(order_number, new_status, admin_user["email"])
            if not updated:
                return 404, {"error": "Order not found."}
            return 200, {"order": updated}

        order_payment_match = re.fullmatch(r"/api/admin/orders/([A-Za-z0-9\-]+)/payment/confirm", path)
        if method == "POST" and order_payment_match:
            admin_user = _get_current_user(norm_headers)
            if not admin_user or admin_user.get("role") != "admin":
                return 401, {"error": "Admin sign-in required."}
            updated = db.confirm_upi_payment(order_payment_match.group(1), admin_user["email"])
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
                if len(cname) < 2 or len(cname) > 120:
                    raise ValueError("Please enter your name.")
                if rating < 1 or rating > 5:
                    raise ValueError("Rating must be between 1 and 5 stars.")
                if len(comment) < 5 or len(comment) > 2000:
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
            if len(name) < 2 or len(name) > 120:
                raise ValueError("Please enter your name.")
            if len(email) > 254 or not EMAIL_RE.match(email):
                raise ValueError("Please enter a valid email address.")
            if len(message) < 8 or len(message) > 5000:
                raise ValueError("Please include a brief message (at least 8 characters).")
            if len(phone) > 20 or len(topic) > 120:
                raise ValueError("Contact information is too long.")
            saved = db.create_inquiry(name, email, phone, topic, message)
            return 201, {"inquiry": saved}

        if method == "POST" and path == "/api/newsletter":
            email = str(body.get("email", "")).strip().lower()
            if len(email) > 254 or not EMAIL_RE.match(email):
                raise ValueError("Please enter a valid email address.")
            created = db.add_subscriber(email)
            return 201, {"subscribed": True, "already_subscribed": not created}

        # Admin: Live Store Settings, Inquiries & Image Upload
        if method == "PUT" and path == "/api/admin/settings":
            if not _is_admin(norm_headers):
                return 401, {"error": "Admin sign-in required."}
            updated_settings = db.update_settings(body)
            return 200, {"settings": updated_settings}

        if method == "GET" and path == "/api/admin/inquiries":
            if not _is_admin(norm_headers):
                return 401, {"error": "Admin sign-in required."}
            return 200, {
                "inquiries": db.list_inquiries(),
                "subscribers": db.list_subscribers(),
            }

        if method == "POST" and path == "/api/admin/upload":
            if not _is_admin(norm_headers):
                return 401, {"error": "Admin sign-in required."}
            image_url = db.save_uploaded_image(
                str(body.get("filename", "dress.png")),
                str(body.get("data_url", "")),
            )
            return 201, {"image_url": image_url}

        return 404, {"error": f"Route not found: {method} {path}"}

    except ValueError as exc:
        return 400, {"error": str(exc)}
    except RuntimeError as exc:
        return 502, {"error": "A required upstream service is unavailable."}
    except Exception:  # pragma: no cover
        return 500, {"error": "An unexpected server error occurred."}
