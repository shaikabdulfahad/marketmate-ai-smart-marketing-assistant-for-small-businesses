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

The first run creates `marketmate.sqlite3` with a demo café, products and campaigns (clearly labelled as demo data).
Optional Gemini wording: `export GEMINI_API_KEY=...` (server-side only; never sent to the browser or stored). Other settings: `GEMINI_MODEL`, `PORT`, `MARKETMATE_DB`, `MARKETMATE_RATE_LIMIT`, `MARKETMATE_AI_RATE_LIMIT`.

## 5. Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

41 tests, standard library only, run in CI on every push (`.github/workflows/ci.yml`):

- `test_engine.py`: margin floor, thin-margin handling, goal-dependent offers, scoring, channel limits, analytics edge cases (zero division, overspend, weak funnels).
- `test_validation.py`: NaN/Infinity, negatives, enums, dates, control characters, consistency of results.
- `test_api.py`: the deployed Flask app end to end, including a regression test for a campaign-edit bug, rate limits, security headers, static allow-list, CSV formula injection, and the Gemini layer with a mocked model (valid, garbage, and failing output).

## 6. Architecture

```
index.html, app.js, styles.css   Front end (vanilla JS, no build step)
server.py                        Local entry point
api/index.py                     Vercel entry point (same app)
marketmate/
  app.py          Flask routes, security headers, rate limiting
  validation.py   All input checks (types, ranges, enums, lengths)
  db.py           SQLite access, parameterised SQL
  engine.py       Deterministic decision logic
  ai.py           Optional Gemini refinement + safe fallback
  config.py       Environment configuration
tests/
```

There is **one** implementation of the API. Routes are thin; logic lives in small, testable modules.

## 7. Security, efficiency and accessibility

**Security**
- Strict validation on every write; text lengths, numeric ranges and enums are enforced; NaN/Infinity rejected.
- `/api/generate` accepts only whitelisted fields. Business and product context is loaded from the database on the server, so clients cannot inject prompt content. The model is told the data is not instructions, and its output is schema-checked.
- Writes require `Content-Type: application/json` (blocks simple cross-site form posts); request bodies capped at 64 KB.
- Separate rate limits for writes and for AI calls; generic error messages (no stack traces or internals).
- CSP, `nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` and COOP on every response, including static files and the Vercel deployment.
- Static files served from an explicit allow-list; all SQL parameterised; HTML output escaped; CSV export neutralises spreadsheet formulas.
- API key is read from the environment only and never returned by any endpoint (tested).

**Efficiency**
- No front-end build or dependencies; one request loads the dashboard (`/api/board`); analytics are computed once on the server.
- Short-lived SQLite connections that are always closed; indexed date column; debounced search; fonts loaded once.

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
- Single-business prototype: no sign-in. Before public use, add authentication, per-user data, a hosted database, and an edge/WAF rate limit (the in-memory limiter protects one process only). On Vercel, SQLite lives in `/tmp` and resets when an instance recycles.

## 9. Business plan (summary)

*Target customers:* owner-operated food and retail shops with 1-10 staff. *Revenue:* free starter, then a low monthly subscription, then a multi-location growth plan. *Benefit:* one guided workspace instead of an agency. *Competitors:* schedulers, design tools, general AI chat and agencies, each strong at one step; MarketMate connects the steps and learns from results. *Expansion:* prove the loop with one segment, add opt-in social/analytics integrations, then languages, industries and teams. The full version is in the app's Business plan page.
