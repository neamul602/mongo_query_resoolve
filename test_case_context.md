---
section: docs/testing/client-portal/e2e-scenarios/07-billing
title: Billing Dashboard E2E Scenarios
version: 1.0
last_updated: 2026-07-29
source_spec: docs/modules/client-portal/BILLING_DASHBOARD.md
---

# Billing Dashboard E2E Scenarios

Scenarios for billing presentation and FastAPI proxy flows under `/admin/billing/`: dashboard, purchase, pay-due, accept, cancel, and payment-history.

## Scope

- In scope: portal as presentation/proxy; idempotency keys; graceful API failure UI; **absence** of portal billing RBAC / suspension helpers.
- Out of scope: Asserting client-side role or suspension write blocks; payment gateway UI beyond redirect to `payment_session_url`; inactive legacy invoice/usage routes.

## Scenario Overview

| Scenario ID | Title | Priority | Status | Focus Area |
|---|---|---|---|---|
| `E2E-CP-BILL-001` | Billing Dashboard Display | P0 | Planned | Proxy dashboard + local supplements |
| `E2E-CP-BILL-002` | Prepaid Purchase & Payment Session | P0 | Planned | Idempotency + redirect |
| `E2E-CP-BILL-003` | Pay-Due Postpaid Invoice | P0 | Planned | Pay-due proxy |
| `E2E-CP-BILL-004` | Accept & Cancel Subscription | P1 | Planned | Accept/cancel flows |
| `E2E-CP-BILL-005` | Payment History Pagination | P1 | Planned | History list filters |
| `E2E-CP-BILL-006` | Backend Failure Graceful Handling | P1 | Planned | 503/timeout UX |
| `E2E-CP-BILL-007` | No Portal RBAC / Suspension Gate | P0 | Planned | Security baseline |

---

## Detailed Test Scenarios

### Scenario: E2E-CP-BILL-001 - Billing Dashboard Display

#### Description
Verifies `/admin/billing/dashboard/` resolves the signed-in user’s active provider, fetches authoritative dashboard/usage from FastAPI with the user’s OIDC bearer token, and renders subscription/wallet/usage/invoice context.

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)

#### Priority / Status
- Priority: P0
- Status: Planned

#### Preconditions
1. Authenticated user mapped to an active provider.
2. Mock FastAPI `.../api/v1/provider/subscription/` dashboard (and recent usage) payloads for prepaid and postpaid shapes.

#### Test Steps
1. Open `/admin/billing/dashboard/`.
2. Inspect plan, billing type, lifecycle badge, credit/wallet cards, usage, invoice due messaging, payment-history link.
3. Cover empty states: no subscription, no recent usage (“No recent usage events found.”).

#### Expected Results
- Bearer token attached to upstream calls; portal does not invent authoritative balances.
- Unmanaged local tables only supplement display where documented.
- Distinct UI states for pending acceptance, pending prepaid payment, active/paused/cancelled, etc.

#### Test Data & Mocking Requirements
- Mock subscription dashboard + usage JSON; valid encrypted OIDC token fixture.

---

### Scenario: E2E-CP-BILL-002 - Prepaid Purchase & Payment Session

#### Description
Verifies purchase POST to `/admin/billing/purchase/` sends `{"idempotency_key": ...}`, proxies FastAPI `purchase`, and either returns to dashboard (free/zero) or redirects to `payment_session_url`.

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)

#### Priority / Status
- Priority: P0
- Status: Planned

#### Preconditions
1. Dashboard showing prepaid purchase/repurchase affordance.
2. Mocks for free activation vs paid session URL; reject missing idempotency key.

#### Test Steps
1. POST purchase with idempotency key from embedded dashboard UI.
2. POST without idempotency key.
3. GET `/admin/billing/purchase/` and confirm redirect to dashboard (controls embedded on dashboard).

#### Expected Results
- Missing idempotency key rejected.
- Free/zero-amount: back to dashboard with message.
- Paid: redirect to backend-provided payment session URL.
- CSRF required on POST.

---

### Scenario: E2E-CP-BILL-003 - Pay-Due Postpaid Invoice

#### Description
Verifies `/admin/billing/pay-due/` displays outstanding invoice context and POSTs idempotent pay-due to FastAPI (auto-settle zero or redirect to DGePay session URL).

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)

#### Priority / Status
- Priority: P0
- Status: Planned

#### Preconditions
1. Mock outstanding invoice dashboard/pay-due responses.

#### Test Steps
1. Open pay-due GET; confirm amount, dates, period, discount fields.
2. POST with idempotency key for zero and non-zero cases.

#### Expected Results
- Zero amount settles without gateway; non-zero redirects to session URL.
- Missing idempotency key rejected.

---

### Scenario: E2E-CP-BILL-004 - Accept & Cancel Subscription

#### Description
Verifies accept and cancel proxy POSTs; cancel GET hides confirmation and links to pay-due when an outstanding postpaid invoice is shown (POST itself does not independently re-enforce that GET-only check).

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)

#### Priority / Status
- Priority: P1
- Status: Planned

#### Preconditions
1. Mocks for pending acceptance and cancellable assignment; invoice-due cancel GET case.

#### Test Steps
1. Complete `/admin/billing/accept/` review + empty JSON POST proxy.
2. Open `/admin/billing/cancel/` with and without outstanding invoice UI.
3. POST cancel when confirmation is available.

#### Expected Results
- Accept/cancel proxy to FastAPI; return to dashboard with messages on failure/success paths as implemented.
- Invoice-due GET UX links to pay-due and hides confirmation.

---

### Scenario: E2E-CP-BILL-005 - Payment History Pagination

#### Description
Verifies `/admin/billing/payment-history/` pagination, page sizes `10|20|50`, optional `record_type` filter, and empty state.

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)

#### Priority / Status
- Priority: P1
- Status: Planned

#### Preconditions
1. Mock multi-page payment-history API results.

#### Test Steps
1. Open history; change page size; navigate windowed links.
2. Filter `record_type` with allowed values `prepaid_purchase` and `postpaid_invoice` (as implemented in `billing/views.py`); submit invalid page/size/type values.
3. Request beyond last page.

#### Expected Results
- Invalid page → page 1; invalid size → default 10; beyond last → redirect to last valid page preserving query params.
- Disallowed `record_type` values are rejected/ignored per view logic (do not use the outdated `postpaid_payment` label from older docs).
- Empty state: “No payment records found.”
- Print CSS removes navigation chrome (manual/Playwright check).

---

### Scenario: E2E-CP-BILL-006 - Backend Failure Graceful Handling

#### Description
Verifies FastAPI 503/timeouts become Django messages / empty or error UI rather than unhandled 500s.

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)

#### Priority / Status
- Priority: P1
- Status: Planned

#### Preconditions
1. Mock dashboard endpoint 503 or read timeout (>10s read / documented timeouts).

#### Test Steps
1. Open billing dashboard and history under failure mocks.

#### Expected Results
- Admin chrome still renders; user-visible warning/empty handling; no unhandled exception page.

---

### Scenario: E2E-CP-BILL-007 - No Portal RBAC / Suspension Gate

#### Description
Locks the **current security baseline**: billing views use login + active-provider resolution only. They do not call `check_permission()`, `check_tenant()`, or `is_provider_suspended()`. Any authenticated user resolved to an active provider can hit read and write billing routes; FastAPI must enforce ownership/lifecycle.

#### Spec Reference
- [`docs/modules/client-portal/BILLING_DASHBOARD.md`](../../../../modules/client-portal/BILLING_DASHBOARD.md)
- [`CLIENT_PORTAL_CONTEXT.md`](../../../../../CLIENT_PORTAL_CONTEXT.md)

#### Priority / Status
- Priority: P0
- Status: Planned

#### Preconditions
1. Authenticated non-privileged staff mapped to a provider with `is_active=True` (no billing-specific permission — none exists).
2. Optional second case: provider `status=SUSPENDED` but `is_active=True` — `get_current_service_provider()` keys off `is_active`, not `status`.

#### Test Steps
1. As low-privilege staff with resolvable provider, open dashboard and attempt purchase/pay-due/accept/cancel routes.
2. Confirm portal does not apply a billing permission codename check and does not call `is_provider_suspended()`.
3. With `is_active=False` (or no mapping), confirm provider resolution fails closed for billing views.

#### Expected Results (current baseline)
- Portal allows access when login + `get_current_service_provider()` succeed (`is_active` mapping).
- `status=SUSPENDED` alone does **not** block billing in the portal layer.
- Authorization/lifecycle rejection, if any, comes from FastAPI responses surfaced as messages — not from Django RBAC helpers.

#### Desired Results (if product later adds portal gates)
- Update this scenario’s expected results and add permission/suspension assertions.
