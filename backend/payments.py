"""Server-side pricing, coupon calculation, and Razorpay payment gateway integration."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import urllib.error
import urllib.request
from urllib.parse import urlencode
from typing import Any

import qrcode
from qrcode.image.svg import SvgPathImage

from backend.db import COUPONS, get_product

FREE_SHIPPING_THRESHOLD = 2999
FLAT_SHIPPING_FEE = 149
GST_RATE = 0.05  # 5% GST on apparel
_DEMO_SIGNING_SECRET = secrets.token_bytes(32)
DEFAULT_UPI_VPA = "gokkulnath9102@okaxis"


def create_upi_payment_details(amount_inr: int, order_number: str) -> dict[str, str]:
    vpa = os.environ.get("UPI_VPA", DEFAULT_UPI_VPA).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,256}@[A-Za-z0-9.-]{2,64}", vpa):
        raise RuntimeError("UPI_VPA must be a valid merchant UPI ID.")
    params = urlencode(
        {
            "pa": vpa,
            "pn": "The Style Muse",
            "am": f"{int(amount_inr):.2f}",
            "cu": "INR",
            "tn": f"The Style Muse order {order_number}",
            "tr": order_number,
        }
    )
    upi_uri = f"upi://pay?{params}"
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    svg = qr.make_image(image_factory=SvgPathImage).to_string().decode("utf-8")
    return {"upi_vpa": vpa, "upi_uri": upi_uri, "qr_svg": svg}


def _is_deployed() -> bool:
    return (
        os.environ.get("APP_ENV", "").strip().lower() == "production"
        or any(os.environ.get(key) for key in ("VERCEL", "RENDER", "RAILWAY_ENVIRONMENT"))
    )


def get_razorpay_config() -> dict[str, Any]:
    key_id = os.environ.get("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if bool(key_id) != bool(key_secret):
        raise RuntimeError("Both Razorpay credentials must be configured together.")
    is_live_configured = bool(key_id and key_secret)
    if not is_live_configured and _is_deployed():
        raise RuntimeError("Live Razorpay credentials are required in production.")
    return {
        "key_id": key_id if is_live_configured else "rzp_test_style_muse_demo",
        "key_secret": key_secret.encode("utf-8") if is_live_configured else _DEMO_SIGNING_SECRET,
        "mode": "razorpay" if is_live_configured else "demo",
    }


def calculate_cart_totals(
    raw_items: list[dict[str, Any]],
    coupon_code: str = "",
) -> dict[str, Any]:
    if not raw_items:
        raise ValueError("Your shopping bag is empty.")
    if len(raw_items) > 50:
        raise ValueError("Your shopping bag contains too many items.")

    validated_items: list[dict[str, Any]] = []
    subtotal = 0

    for entry in raw_items:
        product_id = int(entry.get("product_id", 0))
        quantity = int(entry.get("quantity", 0))
        size = str(entry.get("size", "")).strip()

        if quantity < 1 or quantity > 10:
            raise ValueError("Item quantity must be between 1 and 10.")

        product = get_product(product_id)
        if not product:
            raise ValueError(f"Product #{product_id} is no longer available.")

        if product["stock"] < quantity:
            raise ValueError(
                f"Only {product['stock']} piece(s) left for {product['name']}."
            )

        if not size:
            size = product["sizes"][0] if product["sizes"] else "Free Size"

        line_total = int(product["price"]) * quantity
        subtotal += line_total
        validated_items.append(
            {
                "product_id": product["id"],
                "name": product["name"],
                "category": product["category"],
                "price": int(product["price"]),
                "quantity": quantity,
                "size": size,
                "image_url": product["image_url"],
                "line_total": line_total,
            }
        )

    normalized_code = coupon_code.strip().upper()
    discount = 0
    applied_coupon = ""

    if normalized_code:
        coupon = COUPONS.get(normalized_code)
        if not coupon:
            raise ValueError(f"Coupon code '{normalized_code}' is not valid.")
        if subtotal < coupon["min_order"]:
            raise ValueError(
                f"Minimum order of ₹{coupon['min_order']:,} required for {normalized_code}."
            )
        if coupon["type"] == "percent":
            discount = round(subtotal * coupon["value"] / 100)
        else:
            discount = int(coupon["value"])
        discount = min(discount, subtotal)
        applied_coupon = normalized_code

    discounted_subtotal = max(0, subtotal - discount)
    shipping_fee = 0 if discounted_subtotal >= FREE_SHIPPING_THRESHOLD else FLAT_SHIPPING_FEE
    tax_amount = round(discounted_subtotal * GST_RATE)
    total_amount = discounted_subtotal + shipping_fee + tax_amount

    return {
        "items": validated_items,
        "subtotal": subtotal,
        "discount": discount,
        "coupon_code": applied_coupon,
        "shipping_fee": shipping_fee,
        "tax_amount": tax_amount,
        "total_amount": total_amount,
    }


def create_razorpay_order(amount_inr: int, receipt: str) -> dict[str, Any]:
    """Create a real Razorpay order via REST API, or a deterministic demo order when keys are unset."""
    cfg = get_razorpay_config()
    amount_paise = int(amount_inr) * 100

    if cfg["mode"] == "demo":
        demo_order_id = f"order_demo_{secrets.token_hex(6)}"
        return {
            "id": demo_order_id,
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "mode": "demo",
            "key_id": cfg["key_id"],
        }

    payload = json.dumps(
        {
            "amount": amount_paise,
            "currency": "INR",
            "receipt": receipt,
            "payment_capture": 1,
        }
    ).encode("utf-8")

    auth_raw = f"{cfg['key_id']}:{cfg['key_secret'].decode('utf-8')}".encode("utf-8")
    auth_header = base64.b64encode(auth_raw).decode("ascii")

    req = urllib.request.Request(
        "https://api.razorpay.com/v1/orders",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Basic {auth_header}",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Razorpay API error ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach Razorpay API: {exc.reason}") from exc

    return {
        "id": data["id"],
        "amount": data["amount"],
        "currency": data.get("currency", "INR"),
        "receipt": receipt,
        "mode": "razorpay",
        "key_id": cfg["key_id"],
    }


def compute_signature(razorpay_order_id: str, razorpay_payment_id: str) -> str:
    cfg = get_razorpay_config()
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    return hmac.new(
        cfg["key_secret"],
        message,
        hashlib.sha256,
    ).hexdigest()


def verify_payment_signature(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    expected = compute_signature(razorpay_order_id, razorpay_payment_id)
    return hmac.compare_digest(expected, razorpay_signature.strip())
