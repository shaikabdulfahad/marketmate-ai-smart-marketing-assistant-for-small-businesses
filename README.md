# MarketMate AI

A complete hackathon prototype for the MarketMate AI brief: an affordable marketing workspace for small businesses. It covers business profiles, products/services, content generation, campaign planning, audience hypotheses, offer suggestions, result tracking, analytics, and result-informed recommendations. The Business plan view explains target customers, revenue, competitor categories, customer benefits, and an expansion path.

## Run locally

Requires Python 3.10 or later. No third-party Python packages are needed.

```bash
cd /path/to/MarketMate
python3 server.py
```

Open <http://127.0.0.1:8000>. The first run creates `marketmate.sqlite3` and seeds a demo cafe, sample products, and sample campaigns. The seeded campaign metrics are clearly presented as demo/manual data.

## Run tests

The test suite uses only Python's standard library and an isolated temporary SQLite database:

```bash
python3 test_marketmate.py
```

It covers health and board reads, product CRUD, campaign validation and results, all local AI fallback modes, security headers, and health probes.

## Enable Gemini

The app works without an API key using local starter templates. To enable Gemini-backed campaign, audience, offer, content, and insight generation, set a key in the server environment and restart:

```bash
export GEMINI_API_KEY="your-key"
python3 server.py
```

The key stays on the server and is not sent to the browser or written into the database. You can optionally set `GEMINI_MODEL` (default `gemini-2.5-flash`) and `PORT` (default `8000`). Never commit a real key.

## What is included

- **Business profile:** business type, location, description, goal, channels, brand voice, monthly reach target.
- **Product/service catalog:** description, price, cost, differentiator, and a basic unit-margin estimate.
- **Content studio:** channel-specific caption drafts, variants, hashtags, and editable copy.
- **Campaign planner:** campaign concepts, goals, audience, offers, dates, budget, status, content, and planning notes.
- **Audience ideas:** customer-group hypotheses with suggested message angles. These are not verified customer data.
- **Offer ideas:** bundles, introductory promotions, and return-visit ideas with margin cautions.
- **Analytics:** manual results entry, reach, clicks, orders, spend, click-through rate, conversion rate, cost per order, and a cautious next-step suggestion.
- **Business plan:** target customer segments, value proposition, revenue options, competitor-category comparison, and growth path.
- **Persistence/export:** SQLite storage and campaign CSV export.

## API overview

- `GET /api/health`
- `GET /api/board`
- `POST /api/business`
- `POST /api/products`, `DELETE /api/products/{id}`
- `POST /api/campaigns`, `PUT /api/campaigns/{id}`, `DELETE /api/campaigns/{id}`
- `POST /api/results/{campaign_id}`
- `POST /api/generate` with mode `content`, `campaign`, `audiences`, `offers`, or `insights`

## Prototype boundaries

This is a local hackathon prototype, not a production multi-tenant SaaS service. It has no user authentication, social-account publishing, customer-list import, or third-party analytics connection. Metrics are manually entered; demo data is seeded for presentation. Audience recommendations are hypotheses, and AI output should be reviewed before use.

Before public deployment, add authentication and authorization, user-scoped records, a hosted database, stronger input validation, AI usage controls, privacy controls, and production monitoring. The server currently includes local rate limiting and browser security headers; these protect one process but are not substitutes for application authentication or an edge/WAF policy.
