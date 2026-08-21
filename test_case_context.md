# How We Rate-Limit NID Requests

**Focus: External eKYC flows** · Service: `rvl-one-id-backend` · 21 Aug 2026

---

## The one-line answer

A user going through **external eKYC can call NID verification at most 3 times per minute and 10 times per hour**. To get a fresh set of those 10, they need a new OTP session — and OTP itself is capped at **10 sends per hour**. So the practical ceiling per person is roughly **100 NID calls/hour**, and in reality far lower.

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
        │     LIMIT: 1 per minute, 10 per hour           [STRONG]
        │            per (channel + contact + purpose)
        ▼
        │  ③ POST /otp/verify-otp
        │     LIMIT: 4 wrong tries → 10 min block        [STRONG]
        │     → on success, issues a session_id
        ▼
        │  ④ POST /nid/verify-nid  (session_id)
        │     LIMIT: 3 per minute, 10 per hour           [STRONG]
        │            per session_id
        ▼
   External RVL NID provider  ← the call that costs us money
```

**The important bit:** step ④ is counted **per `session_id`**, and a `session_id` only comes from step ③. So step ② (10 OTPs/hour) is what actually caps how many NID budgets one person can obtain.

---

## The two limiters, plainly

We have **two separate rate limiters** running at the same time. They were built differently and behave differently — this is the main source of confusion.

| | **Global limiter** | **NID limiter** |
|---|---|---|
| Covers | Every endpoint | Only `/nid/verify-nid` |
| Limit | ~50/min (set per environment) | **3/min + 10/hour** |
| Counts by | Logged-in user's token | **OTP `session_id`**, or user token if logged in |
| If no login token | **Does nothing at all** | Still works (uses `session_id`) |
| Error message | "Rate limit exceeded" | "Max 3 requests per minute... try again in 45 seconds" |

**Why this matters for external eKYC:** eKYC users are *not logged in* — they're registering. So the global limiter is effectively **switched off** for them, and the NID limiter is doing 100% of the work. Everything that protects the provider-facing call rests on that one limiter plus the OTP throttle upstream.

---

## What's solid ✅

- **The provider-facing call is well protected.** 3/min + 10/hour per session is tight, and it sits directly in front of the expensive external call.
- **OTP is throttled hard upstream** (1/min, 10/hour), which caps how fast anyone can farm new sessions.
- **Wrong-OTP lockout** (4 tries → 10-minute block) prevents brute-forcing into a session.
- **Result caching** means repeat lookups of the same NID+DOB+name are served from cache for 12 hours instead of hitting the provider again.

---

## What's weak ⚠️

**1. If Redis goes down, NID rate limiting silently switches off.**
The limiter is written to "fail open" — if it can't reach Redis, it logs an error and lets the request through. A Redis outage means unlimited NID calls to the provider. This is the highest-impact gap.
→ *Recommend: alert on Redis health; consider failing closed on this specific endpoint.*

**2. No IP-based limiting anywhere in the chain.**
Everything counts by identity (session / user / client). Someone with many phone numbers or email addresses can open many sessions in parallel from a single machine and multiply their budget. Nothing looks at where the traffic is coming from.
→ *Recommend: add an IP-based limit as a backstop layer.*

**3. `create_session` has no partner-specific limit.**
The external partner entry point only gets the generic app-wide default. A misbehaving or compromised partner integration can open sessions at high volume; each session then carries its own NID budget.
→ *Recommend: add a per-client limit for this endpoint in `limits.yaml`.*

**4. A request with no `session_id` skips the NID limiter entirely.**
The check exits early when `session_id` is missing. It's rejected a moment later by input validation, so it's not exploitable today — but the limiter is not the thing stopping it. This is already noted in our own docs as a known gap.

---

## If someone asks "why did I get a 429?"

Read the message text — it tells you which limiter fired:

- **"Max 3 requests per minute per session. Try again in N seconds."** → NID limiter. Expected behaviour, user is retrying too fast.
- **"Rate limit exceeded"** (generic) → global limiter. Only possible for logged-in users, not eKYC registrants.
- **429 with `retry_after_seconds` / `hourly_limit_exceeded`** → OTP throttle, before NID is even reached.

To inspect live counters in Redis:
```
rate_limit:nid:session:{session_id}:minute
rate_limit:nid:session:{session_id}:hour
throttle:{channel}:{contact}:{purpose}
```

---

## Where this lives in code

| File | What it does |
|---|---|
| `app/modules/nid/controller.py` | The 3/min + 10/hour NID limiter |
| `app/utils/limiter.py` | Global limiter + how it picks its counting key |
| `limits.yaml` | Per-endpoint overrides and exemptions |
| `app/modules/otp/service.py` | OTP send throttle + attempt lockout |
| `app/modules/ekyc/controller.py` | `create_session` — partner entry point |
