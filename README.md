# MarketMate AI

**A smart marketing assistant for small businesses.** It helps an owner with no marketing team and no agency budget decide *what* to promote, *who* to aim at, *which offer is safe*, *what to say*, and *what to try next*, using their own prices, costs and campaign results.

## 1. Chosen vertical and persona

**Vertical: Business + AI / Marketing for owner-operated local food and retail businesses** (cafés, bakeries, home bakers, small shops).
**Persona: "Maya", who runs a neighbourhood café.** She posts on Instagram and Facebook, has 1 to 3 staff, no marketing budget to speak of, and cannot afford to run a discount that eats her margin. The seeded demo business, *Bloom & Bean*, is Maya's café.

## 2. Approach and logic

Most "AI marketing" tools are a text box in front of an LLM. MarketMate is a **decision engine with an optional LLM on top**, so it gives useful, *context-aware* answers even with no API key:

| Decision | How it is made (`marketmate/engine.py`) |
|---|---|
| **Which offer?** | Computes unit margin from price and cost. The largest safe discount keeps at least **50% of the unit margin** (capped at 30%, in steps of 5%). Offers (bundle, intro discount, return-visit reward) are priced and risk-rated (low/medium/high). The recommended offer depends on the **goal** and is never a high-risk option when a safer one exists. Thin-margin products get "hold the price, add value" instead of a discount. |
| **Who to target?** | Five customer-group hypotheses are **scored 0-100** from the goal, product price band and category, business location and channels, and your **past campaign results** (a group that performed above your average is boosted, with the reason shown). Every group shows *why* it scored that way and *how to check it cheaply*. |
| **What to say?** | Caption variants follow your brand voice (warm / professional / bold), the goal's call to action, the channel's length limit (e.g. WhatsApp 320 chars), the season, and location/category hashtags. Email gets a subject line. |
| **What campaign?** | Combines the above: best-fit audience, recommended offer, copy, suggested dates (visit campaigns start Thursday for the weekend), duration by goal, and the reasoning. |
| **What next?** | Analyses recorded results: click rate, conversion, cost per order, channel comparison, overspend, weak funnels, small-sample warnings, and unrecorded finished campaigns. Each finding comes with a concrete next step and an honest "directional, not proof of cause" note. |

**Gemini (optional).** If `GEMINI_API_KEY` is set, the model rewrites *wording only* (captions, campaign copy, audience descriptions, a plain-language summary). Prices, margins, scores and metrics always come from the engine. Model replies are schema-checked field by field; if the call fails or returns something unexpected, the engine's answer is shown with a notice.

## 3. How it maps to the brief

| Brief requirement | Where |
|---|---|
| 1. Business profile | Business profile page, product/service catalog with price, cost and margin |
| 2. Captions and promotional content | Content studio (per channel, 3 variants, hashtags, timing hint) |
| 3. Campaign suggestions | "Suggest campaign idea and copy" in the planner; calendar planner |
| 4. Customer groups | Audiences & offers: scored segmentation with reasons and validation steps |
| 5. Offers and discounts | Margin-checked offers and an interactive discount safety check |
| 6. Performance analytics | Analytics: KPIs, reach chart, campaign and channel tables, CSV export |
| 7. Improvements from results | "What to try next" findings, prioritised |
| Business requirements | Business plan page: target customers, revenue model, benefits, competitor comparison, expansion path |

## 4. Run it

Requires Python 3.10+.

```bash
pip install -r requirements.txt
python3 server.py            # http://127.0.0.1:8000
```

Without Supabase settings, local development uses `marketmate.sqlite3` and clearly labelled Bloom & Bean demo data. For an authenticated Supabase setup:

1. Create a Supabase project.
2. Run [`supabase/migrations/20261208171000_initial_schema.sql`](supabase/migrations/20261208171000_initial_schema.sql) in its SQL Editor.
3. In Supabase Auth, set the Site URL to your deployment URL and add `http://127.0.0.1:8000` as a redirect URL for local use. Configure the email provider and confirmation policy you want.
4. Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in Vercel Environment Variables. `SUPABASE_ANON_KEY` is accepted for older projects. Never set or expose a service-role key in the browser or commit it.
5. Redeploy. The production app deliberately fails closed and displays a setup message if Supabase is not configured.

The Supabase migration creates `businesses`, `products`, and `campaigns`, enables RLS, and grants authenticated users access only to rows owned by their account. New accounts create their own business profile during onboarding. Signed-out visitors can immediately explore a separate, read-only Bloom & Bean sample workspace; it does not expose or modify account data. Sign in to create and save a private workspace. Existing Vercel `/tmp` demo data is not migrated.

Optional Gemini wording uses `GEMINI_API_KEY` (server-side only; never sent to the browser). Other settings: `GEMINI_MODEL`, `PORT`, `MARKETMATE_HOST`, `MARKETMATE_DB`, `MARKETMATE_RATE_LIMIT`, and `MARKETMATE_AI_RATE_LIMIT`. Supabase Auth uses the publishable/anon key in the browser, then the Flask API verifies the user's access token and sends that token with database requests so Postgres RLS is enforced. No service-role key is required.

## 5. Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

48 tests, standard library only, run in CI on every push and pull request (`.github/workflows/ci.yml`):

- `test_engine.py`: margin floor, thin-margin handling, goal-dependent offers, scoring, channel limits, analytics edge cases (zero division, overspend, weak funnels).
- `test_validation.py`: NaN/Infinity, negatives, enums, dates, control characters, consistency of results.
- `test_api.py`: Flask API behavior, campaign-edit regression, rate limits, security headers, static allow-list, CSV formula injection, and Gemini output/fallback behavior.
- `test_supabase.py`: read-only public demo, authenticated request enforcement, production fail-closed configuration, verified user context, and business-scoped data lookup.

## 6. Architecture

```
index.html, app.js, styles.css   Front end (vanilla JS, no build step)
server.py                        Local entry point
api/index.py                     Vercel entry point (same app)
marketmate/
  app.py          Flask routes, security headers, rate limiting
  validation.py   All input checks (types, ranges, enums, lengths)
  db.py           Local SQLite access and demo data
  supabase.py     Supabase Auth verification and user-scoped PostgREST access
  engine.py       Deterministic decision logic
  ai.py           Optional Gemini refinement + safe fallback
  config.py       Environment configuration
supabase/
  migrations/     Postgres schema, grants, and row-level security policies
tests/
```

There is **one** implementation of the API. Local development uses SQLite; configured deployments use Supabase Postgres. Routes are thin; logic lives in small, testable modules.

## 7. Security, efficiency and accessibility

**Security**
- Strict validation on every write; text lengths, numeric ranges and enums are enforced; NaN/Infinity rejected.
- `/api/generate` accepts only whitelisted fields. Business and product context is loaded from the database on the server, so clients cannot inject prompt content. The model is told the data is not instructions, and its output is schema-checked.
- Writes require `Content-Type: application/json` (blocks simple cross-site form posts); request bodies capped at 64 KB.
- Separate rate limits for writes and for AI calls; generic error messages (no stack traces or internals).
- CSP, `nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` and COOP on every response, including static files and the Vercel deployment.
- Static files served from an explicit allow-list; all SQL parameterised; HTML output escaped; CSV export neutralises spreadsheet formulas.
- Supabase access tokens are verified with Supabase Auth; the user's JWT is used for PostgREST calls, and RLS policies scope business, product, and campaign rows to that user.
- Only the Supabase publishable/anon key is exposed to the browser. The Gemini key remains server-side and is never returned by an endpoint (tested).

**Efficiency**
- No front-end build or dependencies; one request loads the dashboard (`/api/board`); analytics are computed once on the server.
- Local SQLite connections are short-lived and closed; Supabase queries are scoped and indexed by business; campaign dates are indexed; search is debounced; fonts load once.

**Accessibility**
- Skip link, landmarks, `aria-current` navigation, focus moved to the page heading after navigation.
- Modals trap focus, make the page behind them inert, return focus on close, and close with Escape.
- Every form control has an associated label; tables use `scope` and captions; the chart has a text alternative (the table beside it); status is never colour-only.
- Text contrast meets WCAG AA; `prefers-reduced-motion` respected; works at mobile widths.

## 8. Assumptions and limits

- Persona: an owner-operator with a physical location and a handful of products.
- The safety floor (keep at least 50% of unit margin, max 30% off) is a sensible default, not financial advice. Owners should confirm against overheads.
- Metrics are **entered manually**; no social accounts are connected, so figures are not platform-verified. Audience groups are **hypotheses**, not customer data.
- Timing hints are common-sense heuristics, labelled as such.
- Local development intentionally remains an editable no-login demo with seeded SQLite. Production requires Supabase configuration for private workspaces; when configured, signed-out visitors get a separate read-only seeded demo. The Supabase RLS migration must be applied before enabling authenticated accounts.
- The prototype allows one business per account and does not provide password resets, social publishing, or platform-connected analytics. Metrics are manual. The in-memory rate limiter protects one process, not a fleet; use an edge/WAF limit before scaling.
- Supabase Auth tokens are held in browser `sessionStorage`; keep the app's output escaping and Content Security Policy intact, and do not enter sensitive customer data into the optional Gemini prompts.

## 9. Business plan (summary)

*Target customers:* owner-operated food and retail shops with 1-10 staff. *Revenue:* free starter, then a low monthly subscription, then a multi-location growth plan. *Benefit:* one guided workspace instead of an agency. *Competitors:* schedulers, design tools, general AI chat and agencies, each strong at one step; MarketMate connects the steps and learns from results. *Expansion:* prove the loop with one segment, add opt-in social/analytics integrations, then languages, industries and teams. The full version is in the app's Business plan page.
