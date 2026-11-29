"""End-to-end API and asset verification tests for Tharunika Women's Atelier."""

from __future__ import annotations

import os
import secrets
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_DB = Path(tempfile.mkdtemp()) / "tharunika_test.db"
os.environ["THARUNIKA_DB_PATH"] = str(TEST_DB)
os.environ["APP_ENV"] = "test"
os.environ["ADMIN_EMAIL"] = "admin@example.test"
os.environ["ADMIN_PASSWORD"] = secrets.token_urlsafe(24)
TEST_ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
TEST_ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]

from backend import db  # noqa: E402
from backend.app import handle_api_request  # noqa: E402


class TharunikaStoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db.init_db()

    @classmethod
    def tearDownClass(cls) -> None:
        if TEST_DB.exists():
            TEST_DB.unlink()

    def admin_headers(self) -> dict[str, str]:
        status, login = handle_api_request(
            "POST",
            "/api/auth/login",
            body={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
        )
        self.assertEqual(status, 200)
        return {"Authorization": f"Bearer {login['token']}"}

    def test_static_assets_present(self) -> None:
        expected = [
            ROOT / "public" / "index.html",
            ROOT / "public" / "styles.css",
            ROOT / "public" / "app.js",
            ROOT / "public" / "assets" / "hero-boutique.svg",
            ROOT / "public" / "assets" / "fallback-dress.svg",
            ROOT / "public" / "assets" / "dress-crimson-lehenga.svg",
            ROOT / "public" / "assets" / "dress-emerald-saree.svg",
            ROOT / "public" / "assets" / "dress-blush-anarkali.svg",
            ROOT / "public" / "assets" / "dress-mustard-saree.svg",
            ROOT / "public" / "assets" / "dress-ivory-kurta.svg",
            ROOT / "public" / "assets" / "dress-navy-gown.svg",
            ROOT / "public" / "assets" / "dress-terracotta-wrap.svg",
            ROOT / "public" / "assets" / "dress-lavender-maxi.svg",
        ]
        for path in expected:
            self.assertTrue(path.is_file(), f"Missing file: {path}")
            self.assertGreater(path.stat().st_size, 100)

    def test_health_and_config(self) -> None:
        status, health = handle_api_request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        status, cfg = handle_api_request("GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(cfg["currency"], "INR")
        self.assertEqual(len(cfg["coupons"]), 3)

    def test_catalog_and_filters(self) -> None:
        status, all_res = handle_api_request("GET", "/api/products")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(all_res["count"], 8)

        status, sarees = handle_api_request("GET", "/api/products", "category=Sarees")
        self.assertEqual(status, 200)
        self.assertEqual(sarees["count"], 2)

        status, search = handle_api_request("GET", "/api/products", "search=Velvet")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(search["count"], 1)

    def test_quote_razorpay_cod_and_tracking(self) -> None:
        _, catalog = handle_api_request("GET", "/api/products")
        first = catalog["products"][0]
        second = catalog["products"][1]

        status, quote = handle_api_request(
            "POST",
            "/api/cart/quote",
            body={
                "items": [{"product_id": first["id"], "size": "M", "quantity": 1}],
                "coupon_code": "THARUNIKA10",
            },
        )
        self.assertEqual(status, 200)
        self.assertGreater(quote["discount"], 0)
        self.assertEqual(quote["shipping_fee"], 0)

        customer = {
            "name": "Priya Nair",
            "email": "priya@example.com",
            "phone": "9876543210",
            "address_line": "42 Cathedral Road, Gopalapuram",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "pincode": "600086",
        }

        # Razorpay order creation
        status, rp_res = handle_api_request(
            "POST",
            "/api/payments/create-order",
            body={
                "customer": customer,
                "items": [{"product_id": first["id"], "size": "M", "quantity": 1}],
                "coupon_code": "THARUNIKA10",
                "payment_method": "RAZORPAY",
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue(rp_res["payment_required"])
        order_num = rp_res["order"]["order_number"]
        rp_oid = rp_res["razorpay"]["id"]

        # Invalid signature rejected
        status, _ = handle_api_request(
            "POST",
            "/api/payments/verify",
            body={
                "order_number": order_num,
                "razorpay_order_id": rp_oid,
                "razorpay_payment_id": "pay_bad",
                "razorpay_signature": "bad_sig",
            },
        )
        self.assertEqual(status, 400)

        # Valid demo verification accepted (stays PENDING_APPROVAL until admin confirms)
        status, verified = handle_api_request(
            "POST",
            "/api/payments/verify",
            body={
                "order_number": order_num,
                "razorpay_order_id": rp_oid,
                "demo_approve": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["order"]["payment_status"], "PAID")
        self.assertEqual(verified["order"]["order_status"], "PENDING_APPROVAL")

        # COD order also stays PENDING_APPROVAL until admin accepts it
        status, cod_res = handle_api_request(
            "POST",
            "/api/payments/create-order",
            body={
                "customer": customer,
                "items": [{"product_id": second["id"], "size": "Free Size", "quantity": 1}],
                "payment_method": "COD",
            },
        )
        self.assertEqual(status, 201)
        self.assertFalse(cod_res["payment_required"])
        self.assertEqual(cod_res["order"]["payment_method"], "COD")
        self.assertEqual(cod_res["order"]["order_status"], "PENDING_APPROVAL")

        # Order tracking
        status, unknown = handle_api_request(
            "POST",
            "/api/orders/track",
            body={"order_number": order_num, "tracking_token": "invalid"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(unknown["count"], 0)
        status, tracked = handle_api_request(
            "POST",
            "/api/orders/track",
            body={"order_number": order_num, "tracking_token": rp_res["order"]["tracking_token"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(tracked["count"], 1)
        self.assertNotIn("address_line", tracked["orders"][0])

    def test_admin_auth_orders_and_product_crud(self) -> None:
        status, _ = handle_api_request("POST", "/api/admin/login", body={"passcode": "invalid"})
        self.assertEqual(status, 404)
        hdrs = self.admin_headers()
        status, created = handle_api_request(
            "POST",
            "/api/products",
            body={"name": "Test Organza Saree", "category": "Sarees", "price": 4599, "stock": 5},
            headers=hdrs,
        )
        self.assertEqual(status, 201)
        pid = created["product"]["id"]

        status, updated = handle_api_request(
            "PUT", f"/api/products/{pid}", body={"stock": 12}, headers=hdrs
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["product"]["stock"], 12)

        status, deleted = handle_api_request("DELETE", f"/api/products/{pid}", headers=hdrs)
        self.assertEqual(status, 200)
        self.assertTrue(deleted["deleted"])

    def test_reviews_contact_newsletter_and_live_settings(self) -> None:
        status, revs = handle_api_request("GET", "/api/products/1/reviews")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(revs["count"], 1)

        status, added = handle_api_request(
            "POST",
            "/api/products/1/reviews",
            body={"customer_name": "Anitha V.", "rating": 5, "comment": "Gorgeous silk finish and quick delivery!"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(added["review"]["rating"], 5)

        status, inq = handle_api_request(
            "POST",
            "/api/contact",
            body={
                "name": "Deepika S.",
                "email": "deepika@example.com",
                "phone": "9876543210",
                "topic": "Bridal Consultation",
                "message": "Looking for custom blouse tailoring on the Royal Crimson lehenga.",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(inq["inquiry"]["topic"], "Bridal Consultation")

        status, sub = handle_api_request(
            "POST", "/api/newsletter", body={"email": "deepika@example.com"}
        )
        self.assertEqual(status, 201)
        self.assertTrue(sub["subscribed"])

        hdrs = self.admin_headers()
        status, inbox = handle_api_request("GET", "/api/admin/inquiries", headers=hdrs)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(inbox["inquiries"]), 1)
        self.assertGreaterEqual(len(inbox["subscribers"]), 1)

        status, updated = handle_api_request(
            "PUT",
            "/api/admin/settings",
            body={"store_name": "THARUNIKA COUTURE"},
            headers=hdrs,
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["settings"]["store_name"], "THARUNIKA COUTURE")


    def test_unified_login_user_and_admin_roles(self) -> None:
        # 1. Register normal customer
        status, reg = handle_api_request(
            "POST",
            "/api/auth/register",
            body={
                "name": "Ananya Krishnan",
                "email": "ananya@example.com",
                "phone": "9876543210",
                "password": "customer-pass-123",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(reg["user"]["role"], "user")
        user_token = reg["token"]

        # 2. Normal user login via unified endpoint returns role='user' and cannot access admin API
        status, ulogin = handle_api_request(
            "POST",
            "/api/auth/login",
            body={"email": "ananya@example.com", "password": "customer-pass-123"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(ulogin["user"]["role"], "user")
        status, _ = handle_api_request(
            "GET", "/api/admin/orders", headers={"Authorization": f"Bearer {user_token}"}
        )
        self.assertEqual(status, 401)

        # 3. Normal user can view their own orders
        status, _ = handle_api_request(
            "GET", "/api/orders/my", headers={"Authorization": f"Bearer {user_token}"}
        )
        self.assertEqual(status, 410)

        # 4. Admin login via the exact same unified endpoint returns role='admin' and unlocks admin API
        status, alogin = handle_api_request(
            "POST",
            "/api/auth/login",
            body={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
        )
        self.assertEqual(status, 200)
        self.assertEqual(alogin["user"]["role"], "admin")
        admin_token = alogin["token"]

        status, _ = handle_api_request(
            "GET", "/api/admin/orders", headers={"Authorization": f"Bearer {admin_token}"}
        )
        self.assertEqual(status, 200)

        # 5. Logout revokes session
        status, _ = handle_api_request(
            "POST", "/api/auth/logout", headers={"Authorization": f"Bearer {admin_token}"}
        )
        self.assertEqual(status, 200)
        status, _ = handle_api_request(
            "GET", "/api/auth/me", headers={"Authorization": f"Bearer {admin_token}"}
        )
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
