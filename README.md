# The Style Muse

A small storefront and REST API built with Python, SQLite for local development, PostgreSQL for hosted deployments, and Google Pay / UPI QR payments.

## Local development

1. Copy `.env.example` to `.env` and set a unique `ADMIN_EMAIL` and `ADMIN_PASSWORD` (at least 12 characters for local use). Keep `.env` private.
2. Leave `APP_ENV=development` and the database URL blank to use local SQLite.
3. Run `python3 server.py` and open `http://localhost:8000`.

Customers scan an order-specific UPI QR that pre-fills the exact total. They submit their transaction reference, then an admin separately confirms the order and verifies payment against the merchant account. A submitted reference alone never marks an order as paid.

## Production configuration

Configure these values in the hosting provider's secret settings; do not commit them:

- `APP_ENV=production`
- `ADMIN_EMAIL` and a unique `ADMIN_PASSWORD` of at least 16 characters
- `DATABASE_URL` for PostgreSQL, with TLS enabled (`sslmode=require` or stronger)
- `UPI_VPA` for the merchant's UPI ID (defaults to the configured store account)

Production startup fails when a required value is missing. Order tracking uses the order ID and private tracking code shown on the receipt. The tracking code is stored as a hash and the tracking response omits address and contact details.

### Render

Create the service from `render.yaml`, then set the secret values above in Render. The database URL must point to persistent PostgreSQL; local SQLite storage is not persistent hosting storage. The UPI VPA is included as a non-secret environment setting in the Render blueprint.

### Docker

The image copies only the application, backend, public assets, and dependency manifest. `.dockerignore` excludes local data, credentials, Git metadata, and generated files. Provide production secrets at runtime.

### Vercel

Configure the same production environment values in Vercel. Use a persistent PostgreSQL database; serverless local storage is ephemeral.

## Account and order security

- Admin access uses the unified sign-in flow. There is no shared passcode endpoint.
- Session tokens are stored in the browser session and hashed in the database. Sessions expire after 12 hours; legacy sessions are revoked during migration.
- Public forms, authentication, payment creation, and order tracking have request limits. Configure an edge or proxy rate limit as well for deployments with multiple instances.
- Order lookups accept an order ID and high-entropy tracking code in a POST body. Account pages do not list orders; customers use the receipt code to track them.
