# How We Rate-Limit NID Requests

**Focus: External eKYC flows** · Service: `rvl-one-id-backend` · Branch `main` @ `51ed3d43` (v1.10.7) · 21 Aug 2026

> **This replaces the earlier version.** The NID limits were tightened in release v1.10.7 and a new distinct-NID lock was added. Old numbers (3/min, 10/hour) are no longer correct.

---

## The one-line answer

A user in **external eKYC gets 2 NID calls per minute, 5 per 24 hours, and can verify at most 2 different National IDs** — all counted per OTP session. Upstream, OTP is capped at 10 sends/hour and now sits behind a bot check (Turnstile) and disposable-email blocking.

---

## What changed in v1.10.7

| | Before | **Now** |
|---|---|---|
| Per-minute | 3 | **2** |
| Longer window | 10 per hour | **5 per 24 hours** |
| Distinct NIDs | *(no limit)* | **Max 2 per 24 hours** ← new |
| Blocked-request logging | none | **Structured JSON audit** ← new |
| Bot protection on OTP | none | **Turnstile v1/v2** ← new |
| Disposable emails | allowed | **Blocked at register** ← new |

Delivered by `ROW-875` (NID server protection), `ROW-873` (blocked-request logging), and the disposable-email/suspension work.

---

## The flow, and where each limit sits

```
   Partner system
        │
        │  ① POST /ekyc/create_session          ← OAuth2 client token
        │     LIMIT: default only (~50/min)              [WEAK]
        ▼
   User lands on eKYC page
        │
        │  ② POST /otp/send-otp
        │     GATE:  Turnstile bot check                 [NEW]
        │     GATE:  disposable email blocked            [NEW]
        │     LIMIT: 1 per minute, 10 per hour           [STRONG]
        │            per (channel + contact + purpose)
        ▼
        │  ③ POST /otp/verify-otp
        │     LIMIT: 4 wrong tries → 10 min block        [STRONG]
        │     → on success, issues a session_id
        ▼
        │  ④ POST /nid/verify-nid  (session_id)
        │     LIMIT: 2 per minute                        [STRONG]
        │     LIMIT: 5 per 24 hours                      [STRONG]
        │     LIMIT: max 2 distinct NIDs / 24h           [NEW]
        ▼
   External RVL NID provider  ← the call that costs us money
```

---

## The new distinct-NID lock (the headline change)

Previously someone could sit on one session and try many different National IDs, using it as a lookup oracle. That's now closed.

**How it works:**
- Every **successfully verified** NID is hashed (SHA-256, normalized to 13 digits so `17-digit` and `13-digit` forms collapse to the same hash) and added to a Redis set: `rate_limit:nid_distinct:{user|session}:{id}`, TTL 24 hours.
- Before each request, the incoming NID's hash is checked against that set.
  - **Already in the set** → allowed through (retrying the *same* NID is fine).
  - **New NID and the set already holds 2** → **429**.

**Also improved:** the check now runs in **two phases** — all gates are evaluated read-only first, and counters are only incremented once everything passes. So a blocked request no longer burns the caller's remaining budget.

> ⚠️ Naming note: the code calls this the "3-Successor Lock", but it enforces a maximum of **2** distinct NIDs (`distinct_count >= 2` → block). The name is misleading; the tests confirm 2 is the real limit.

---

## The two limiters, plainly

Two separate rate limiters run at the same time. They behave differently — this is the usual source of confusion.

| | **Global limiter** | **NID limiter** |
|---|---|---|
| Covers | Every endpoint | Only `/nid/verify-nid` |
| Limit | ~50/min (per environment) | **2/min + 5/24h + 2 distinct NIDs** |
| Counts by | Logged-in user's token | **OTP `session_id`**, or user token if logged in |
| If no login token | **Does nothing at all** | Still works (uses `session_id`) |
| Error message | "Rate limit exceeded" | "Maximum 2 requests per minute..." |

**Why this matters for external eKYC:** eKYC users are *not logged in* — they're registering. The global limiter counts by login token, so for them it has no key and is effectively **switched off**. The NID limiter carries the entire load.

---

## What's solid ✅

- **Tighter limits + distinct-NID lock** close the "use it as a lookup oracle" pattern.
- **Two-phase check** means blocked requests don't consume budget.
- **Blocked requests are now logged** (`NID_VERIFY_BLOCKED`) with IP, identifier, and count — previously the heaviest callers were invisible because blocked requests never reached the handler.
- **Rich hit logging** (`NID_VERIFY_HIT`) captures IP, user-agent, OTP purpose, and resolves the contact behind unauthenticated sessions.
- **Turnstile + disposable-email blocking** raise the cost of farming fresh contacts.
- **Result caching** (12h) serves repeat NID+DOB+name lookups without touching the provider.

---

## What's still weak ⚠️

**1. Fail-open on Redis — still the biggest gap.**
If the limiter can't reach Redis it logs the error and lets the request through. A Redis outage means **all** NID rate limiting is off, including the new distinct-NID lock, with requests flowing straight to the paid provider.
→ *Alert on Redis health; consider failing closed on this endpoint specifically.*

**2. The 24-hour window resets with every new OTP session.**
For the eKYC flow, all counters are keyed by `session_id` — and a `session_id` is new on every OTP verification. So "5 per 24 hours" and "2 distinct NIDs" reset each time the user gets a fresh OTP. With OTP allowing 10 sends/hour on one contact, the practical ceiling is closer to **~50 NID calls and ~20 distinct NIDs per hour per contact**, not 5 per day.
The 24-hour window only truly holds for the **JWT flow**, where the key is the stable user ID.
→ *Consider keying the 24h window and distinct-NID set to the contact (phone/email) rather than the ephemeral session.* This is the highest-value hardening left.

**3. Still no IP-based limiting anywhere.**
Everything counts by identity. Turnstile now raises the bar, but nothing throttles by origin.
→ *An IP-based backstop would directly blunt gap #2.*

**4. `create_session` has no partner-specific limit.**
The external partner entry point only gets the generic app-wide default — no per-client cap in `limits.yaml`.

**5. Stale API docs.** The OpenAPI 429 example on the endpoint still advertises *"Maximum 3 requests per minute"*. Cosmetic, but partners read it.

---

## If someone asks "why did I get a 429?"

The message text identifies which gate fired:

- **"Maximum 2 requests per minute per session..."** → NID per-minute limit. Retrying too fast.
- **"Maximum 2 distinct National IDs can be verified per 24 hours..."** → distinct-NID lock. Usually a genuine third person on one session — or abuse.
- **"Maximum 5 requests per 24 hours per session..."** → NID daily cap.
- **"Rate limit exceeded"** (generic) → global limiter. Logged-in users only, not eKYC registrants.
- **429 with `retry_after_seconds` / `hourly_limit_exceeded`** → OTP throttle, before NID is reached.

**Redis keys to inspect:**
```
rate_limit:nid:session:{session_id}:minute
rate_limit:nid:session:{session_id}:24 hours
rate_limit:nid_distinct:session:{session_id}      # Redis SET of NID hashes
throttle:{channel}:{contact}:{purpose}
```

**Log events to search:** `NID_VERIFY_HIT`, `NID_VERIFY_BLOCKED` (both structured JSON).

---

## Where this lives in code

| File | What it does |
|---|---|
| `app/modules/nid/controller.py` | All NID limits: 2/min, 5/24h, distinct-NID lock, audit logging |
| `app/utils/limiter.py` | Global limiter + how it picks its counting key |
| `limits.yaml` | Per-endpoint overrides and exemptions |
| `app/modules/otp/service.py` | OTP send throttle + attempt lockout |
| `app/utils/turnstile.py` | Bot-protection gate on send-otp |
| `app/utils/disposable_email.py` | Disposable-domain blocking at register |
| `app/modules/ekyc/controller.py` | `create_session` — partner entry point |
