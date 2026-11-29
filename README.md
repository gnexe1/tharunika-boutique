# Tharunika — Women's Boutique

A small storefront and REST API built with Python, SQLite for local development, PostgreSQL for hosted deployments, and Razorpay for production payments.

## Local development

1. Copy `.env.example` to `.env` and set a unique `ADMIN_EMAIL` and `ADMIN_PASSWORD` (at least 12 characters for local use). Keep `.env` private.
2. Leave `APP_ENV=development` and the database URL blank to use local SQLite and the local payment simulator.
3. Run `python3 server.py` and open `http://localhost:8000`.

The payment simulator is available only in development and test environments. It is disabled on Render, Vercel, Railway, and whenever `APP_ENV=production`.

## Production configuration

Configure these values in the hosting provider's secret settings; do not commit them:

- `APP_ENV=production`
- `ADMIN_EMAIL` and a unique `ADMIN_PASSWORD` of at least 16 characters
- `DATABASE_URL` for PostgreSQL, with TLS enabled (`sslmode=require` or stronger)
- `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` for the live account

Production startup fails when a required value is missing. Order tracking uses the order ID and private tracking code shown on the receipt. The tracking code is stored as a hash and the tracking response omits address and contact details.

### Render

Create the service from `render.yaml`, then set the secret values above in Render. The database URL must point to persistent PostgreSQL; local SQLite storage is not persistent hosting storage.

### Docker

The image copies only the application, backend, public assets, and dependency manifest. `.dockerignore` excludes local data, credentials, Git metadata, and generated files. Provide production secrets at runtime.

### Vercel

Configure the same production environment values in Vercel. Use a persistent PostgreSQL database; serverless local storage is ephemeral.

## Account and order security

- Admin access uses the unified sign-in flow. There is no shared passcode endpoint.
- Session tokens are stored in the browser session and hashed in the database. Sessions expire after 12 hours; legacy sessions are revoked during migration.
- Public forms, authentication, payment creation, and order tracking have request limits. Configure an edge or proxy rate limit as well for deployments with multiple instances.
- Order lookups accept an order ID and high-entropy tracking code in a POST body. Account pages do not list orders; customers use the receipt code to track them.
