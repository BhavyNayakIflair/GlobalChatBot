# Stripe Billing Setup (`BILLING_ENABLED`)

Stripe billing is **disabled by default** (`BILLING_ENABLED=false`). When disabled, all `/api/billing/*` mutation/webhook endpoints return `404`, the **Billing** tab is hidden in **Settings**, and existing tenant quotas remain unchanged.

## 1. Plans & Limits

| Plan | Messages / month | Chatbots | Knowledge (MB) | Team seats | Monthly token quota | Daily message quota |
|---|---|---|---|---|---|---|
| `free` | 500 | 1 | 5 | 1 | 200,000 | 100 |
| `pro` | 10,000 | 5 | 100 | 5 | 1,000,000 | 1,000 |
| `business` | 100,000 | 25 | 1,000 | 25 | 10,000,000 | 10,000 |

## 2. Test-Mode Configuration

Create recurring test-mode Prices in the Stripe Dashboard (`Pro` and `Business`), then set:

```dotenv
BILLING_ENABLED=true
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
STRIPE_PRICE_PRO=price_...
STRIPE_PRICE_BUSINESS=price_...
```

## 3. Local Webhook Forwarding (Stripe CLI)

```bash
stripe login
stripe listen --forward-to http://127.0.0.1:8000/api/billing/webhook
```

Copy the printed `whsec_...` signing secret into `STRIPE_WEBHOOK_SECRET` and trigger test events:

```bash
stripe trigger checkout.session.completed
stripe trigger customer.subscription.deleted
```

## 4. Going-Live Checklist

1. Switch Stripe Dashboard from **Test mode** to **Live mode** and recreate `Pro` / `Business` prices.
2. Register the live webhook endpoint `https://<DOMAIN>/api/billing/webhook` subscribing to:
   - `checkout.session.completed`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
   - `invoice.payment_failed`
3. Update `STRIPE_SECRET_KEY` (`sk_live_...`), `STRIPE_WEBHOOK_SECRET` (`whsec_...`), `STRIPE_PRICE_PRO`, and `STRIPE_PRICE_BUSINESS` in `.env.production` (never in Git).
4. Recreate `api` and `worker` containers and verify `/readyz` returns `200`.
