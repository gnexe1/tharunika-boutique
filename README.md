# Tharunika — Exclusive Women's Boutique

A complete, zero-dependency full-stack e-commerce website exclusively for women's dresses (Sarees, Lehengas, Kurtis & Sets, Evening Gowns, and Western Dresses), built with Python 3, SQLite, Razorpay Payment Gateway integration, and a responsive storefront + Admin Studio.

## Features Included

- **Women's Exclusive Storefront**: Search, category filter, size filter (`XS`–`XXL`, `Free Size`), price sorting, wishlist, and interactive Women's Size Guide.
- **Shopping Bag & Coupons**: Persistent shopping bag with quantity controls, automatic free shipping above ₹2,999, 5% GST calculation, and coupon codes (`THARUNIKA10`, `WELCOME15`, `FESTIVE500`).
- **Razorpay Payment Gateway + COD**:
  - Server-side Razorpay order creation (`POST /api/payments/create-order`) and HMAC-SHA256 payment signature verification (`POST /api/payments/verify`).
  - Runs out-of-the-box in **Interactive Razorpay Test Mode** when `.env` keys are blank, and switches automatically to **Live Razorpay Checkout** (UPI, Cards, Net Banking) as soon as you add your keys.
  - Supports **Cash on Delivery (COD)** with automatic inventory updates.
- **Order Confirmation & Tracking**: Printable order receipt and self-service **Track Your Order** lookup by Order ID, email, or phone number.
- **Admin Studio** (default passcode: `tharunika2026`): Add new dresses, swap product images/prices/stock, remove items, and update customer order statuses (`PLACED` → `CONFIRMED` → `PACKED` → `SHIPPED` → `DELIVERED`).

---

## 1. Run Locally (Zero Installs Required)

```bash
cd /Users/gnexe/Projects/tharunika
python3 server.py
```

Open **http://localhost:8000** in your browser.

---

## 2. Connect Live Razorpay Payment Gateway

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Sign in to the [Razorpay Dashboard](https://dashboard.razorpay.com/app/keys), generate your **Key ID** and **Key Secret** (Test or Live mode), and paste them into `.env`:
   ```env
   ADMIN_PASSCODE=choose-a-strong-passcode
   RAZORPAY_KEY_ID=rzp_live_xxxxxxxxxxxx
   RAZORPAY_KEY_SECRET=xxxxxxxxxxxxxxxxxxxx
   ```
3. Restart `python3 server.py`. The checkout will automatically launch the official Razorpay popup for UPI, Cards, and Net Banking.

---

## 3. Customize Brand Name, Products & Images Later

- **Change Products & Photos (No Code)**: Click **Admin** in the top navigation bar, unlock with your passcode, and add/edit dresses or paste any image URL (or drop `.jpg`/`.png` files into `public/assets/` and reference them as `/assets/your-photo.jpg`).
- **Change Store Name & Tagline**: Update `THARUNIKA` in `public/index.html`, `backend/app.py`, and `public/app.js`.

---

## 4. Hosting & Going Live

### Option A: Render (Recommended — Keeps SQLite Database Persistent)
1. Push this folder to a GitHub repository.
2. In [Render](https://render.com), click **New + → Blueprint** and select your repo (it reads `render.yaml` automatically).
3. Add `ADMIN_PASSCODE`, `RAZORPAY_KEY_ID`, and `RAZORPAY_KEY_SECRET` in Environment Variables.
4. Connect your custom domain under **Settings → Custom Domains**.

### Option B: Railway / Fly.io
- Push to GitHub and deploy directly using the included `Procfile` or `Dockerfile`.

### Option C: Vercel
- Run `vercel` in this folder or import the GitHub repo in [Vercel](https://vercel.com) (`vercel.json` + `api/index.py` are preconfigured). Note: Vercel serverless storage in `/tmp` is ephemeral; for permanent production order storage on Vercel, connect a managed database (such as Turso/PostgreSQL) or use Render/Railway.
# tharunika-boutique
# tharunika-boutique
