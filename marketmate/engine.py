"""Rule-based decision engine.

Everything here is deterministic and works offline: offers are priced from real unit margins,
audiences are scored from the business context, and insights are computed from recorded results.
The Gemini layer (ai.py) can refine this output, but never replaces the facts computed here.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

# Keep at least this share of the unit margin on any discounted sale.
MIN_MARGIN_RETAINED = 0.5
MAX_DISCOUNT_PCT = 30
# Below this reach a campaign's rates are too noisy to rank confidently.
MIN_RELIABLE_REACH = 500

CHANNEL_LIMITS = {"Instagram": 2200, "Facebook": 600, "WhatsApp": 320, "Email": 900, "In store": 240}


def _f(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value.title())


# --------------------------------------------------------------------------- pricing
def unit_margin(product: dict) -> float:
    return max(0.0, _f(product.get("price")) - _f(product.get("cost")))


def max_safe_discount_pct(product: dict) -> int:
    """Largest whole-percent discount (multiple of 5) that keeps MIN_MARGIN_RETAINED of the unit margin."""
    price, margin = _f(product.get("price")), unit_margin(product)
    if price <= 0 or margin <= 0:
        return 0
    allowed = margin * (1 - MIN_MARGIN_RETAINED) / price * 100
    return int(min(MAX_DISCOUNT_PCT, allowed) // 5 * 5)


def discount_outcome(product: dict, pct: float) -> dict[str, float]:
    price, cost = _f(product.get("price")), _f(product.get("cost"))
    new_price = round(price * (1 - pct / 100), 2)
    margin = round(new_price - cost, 2)
    return {"price_after": new_price, "margin_after": margin,
            "margin_pct_after": round(100 * margin / new_price, 1) if new_price > 0 else 0.0}


def _risk(margin_after: float, original_margin: float) -> str:
    if original_margin <= 0 or margin_after <= 0:
        return "high"
    return "low" if margin_after >= original_margin * 0.7 else "medium" if margin_after >= original_margin * MIN_MARGIN_RETAINED else "high"


def _complement(product: dict, catalog: list[dict]) -> dict | None:
    """Cheapest-to-make other item, so a bundle add-on costs the least."""
    others = [p for p in catalog if p.get("id") != product.get("id") and _f(p.get("price")) > 0]
    return min(others, key=lambda p: _f(p.get("cost")) or _f(p.get("price")) * 0.4) if others else None


def offer_options(product: dict, goal: str, audience: str, catalog: list[dict]) -> list[dict]:
    name = product.get("name") or "this product"
    price, cost = _f(product.get("price")), _f(product.get("cost"))
    margin = unit_margin(product)
    if price <= 0 or cost <= 0:
        return [{"kind": "info", "name": "Add price and cost first",
                 "details": f"Enter a selling price and unit cost for {name} so offers can be checked against your margin.",
                 "marginNote": "No discount is suggested without cost data.", "risk": "unknown", "discount_pct": 0}]
    cap = max_safe_discount_pct(product)
    offers: list[dict] = []

    def add(kind: str, title: str, details: str, pct: float = 0, margin_after: float | None = None, note: str = "", price_after: float | None = None):
        m_after = margin_after if margin_after is not None else margin
        offers.append({"kind": kind, "name": title, "details": details, "discount_pct": pct,
                       "price_after": price_after if price_after is not None else price, "margin_after": round(m_after, 2),
                       "risk": _risk(m_after, margin), "marginNote": note})

    comp = _complement(product, catalog)
    if comp and margin - _f(comp.get("cost")) >= margin * MIN_MARGIN_RETAINED:
        add_on_cost = _f(comp.get("cost"))
        m_after = margin - add_on_cost
        add("bundle", "Value-add bundle",
            f"Offer a {comp['name']} with {name} instead of cutting the price.",
            margin_after=m_after,
            note=f"Add-on costs about ${add_on_cost:.2f}, leaving ${m_after:.2f} margin per sale (was ${margin:.2f}).")
    else:
        add("bundle", "Sample or add-on bundle",
            f"Pair {name} with a low-cost extra (a small sample, a sticker, a refill card) instead of cutting the price.",
            note=f"Keep the extra under ${margin * (1 - MIN_MARGIN_RETAINED):.2f} so at least half of the ${margin:.2f} margin remains.")
    if cap >= 5:
        pct = min(cap, 15 if "new" in goal.lower() or "awareness" in goal.lower() else 10)
        out = discount_outcome(product, pct)
        add("intro", f"{pct}% limited-time introduction",
            f"Give {audience} {pct}% off {name} for a short, dated window.", pct, out["margin_after"],
            f"Sells at ${out['price_after']:.2f}, keeping ${out['margin_after']:.2f} margin ({out['margin_pct_after']}%). Safe up to {cap}%.",
            out["price_after"])
        loyalty = min(cap, 10)
        pair_discount = round(loyalty / 2, 1)
        out2 = discount_outcome(product, pair_discount)
        add("loyalty", "Return-visit reward",
            f"{loyalty}% off the second {name} within 14 days, to bring customers back.", pair_discount, out2["margin_after"],
            f"Averages a {pair_discount}% discount across two sales; margin stays at about ${out2['margin_after']:.2f} each.", out2["price_after"])
    else:
        add("hold", "Hold the price, add value",
            f"The margin on {name} is too thin for a discount. Use a bundle, a free sample, or a loyalty stamp instead.",
            note=f"Margin is ${margin:.2f} per sale; even 5% off would drop it below the safety floor.")
    priority = {"Grow repeat purchases": "loyalty", "Promote a new product": "intro", "Build awareness": "intro",
                "Drive in-store visits": "bundle", "Increase online orders": "bundle"}.get(goal, "bundle")
    offers.sort(key=lambda o: (o["risk"] == "high", o["kind"] != priority, {"low": 0, "medium": 1, "high": 2}.get(o["risk"], 3)))
    offers[0]["recommended"] = True
    return offers


# --------------------------------------------------------------------------- content
def _voice(business: dict) -> str:
    v = (business.get("voice") or "").lower()
    if any(w in v for w in ("playful", "warm", "friendly", "fun")):
        return "warm"
    if any(w in v for w in ("professional", "formal", "premium", "luxury")):
        return "professional"
    if any(w in v for w in ("bold", "energetic", "direct")):
        return "bold"
    return "warm"


SEASONS = {12: "the holiday season", 1: "a fresh start to the year", 2: "a little winter warmth", 3: "the first signs of spring",
           4: "spring", 5: "spring", 6: "early summer", 7: "peak summer", 8: "late summer", 9: "back-to-routine season",
           10: "autumn", 11: "the start of gift season"}


def hashtags(business: dict, product: dict, channel: str) -> list[str]:
    if channel in ("WhatsApp", "Email", "In store"):
        return []
    tags = []
    city = (business.get("location") or "").split(",")[0].strip()
    if city:
        tags.append(f"#{_slug(city)}")
    category = (business.get("category") or "").split("&")[0].strip()
    if category:
        tags.append(f"#{_slug(category)}")
    if product.get("category"):
        tags.append(f"#{_slug(product['category'])}")
    tags += ["#ShopLocal", "#SmallBusiness"]
    seen, out = set(), []
    for t in tags:
        if len(t) > 1 and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    return out[:5]


def make_content(business: dict, product: dict, goal: str, channel: str, audience: str, offer: str, today: date | None = None) -> dict:
    today = today or date.today()
    shop = business.get("name") or "our shop"
    name = product.get("name") or "our latest product"
    detail = product.get("differentiator") or product.get("description") or ""
    season = SEASONS[today.month]
    offer_line = f" {offer.rstrip('.')}." if offer else ""
    cta = {"Drive in-store visits": f"Come by {shop} this week.", "Increase online orders": "Order today; message us to reserve yours.",
           "Grow repeat purchases": "Come back and make it a habit.", "Promote a new product": f"Be one of the first to try it at {shop}.",
           "Collect inquiries": "Send us a message to ask or book.", "Build awareness": f"Say hello at {shop}."}.get(goal, f"Visit {shop}.")
    tone = _voice(business)
    openers = {"warm": [f"A little something for {season}.", f"{name}, made for {audience}.", f"Your next favorite is here."],
               "professional": [f"Introducing {name}.", f"Quality you can rely on, for {audience}.", f"New at {shop}: {name}."],
               "bold": [f"{name}. Try it.", f"Stop scrolling: {name} is here.", f"{shop} just raised the bar."]}[tone]
    facts = f" {detail.rstrip('.')}." if detail else ""
    variants = [f"{openers[0]}{facts}{offer_line} {cta}",
                f"{openers[1]}{offer_line} {cta}",
                f"{openers[2]} {name}.{facts}{offer_line} {cta}"]
    limit = CHANNEL_LIMITS.get(channel, 600)
    variants = [re.sub(r"\s+", " ", v).strip()[:limit] for v in variants]
    result = {"text": variants[0], "variants": variants, "hashtags": hashtags(business, product, channel),
              "bestTime": best_time(business, channel)}
    if channel == "Email":
        result["subject"] = f"{name} is here" if goal == "Promote a new product" else f"{name} at {shop}"
    return result


def best_time(business: dict, channel: str) -> str:
    cat = (business.get("category") or "").lower()
    if channel == "In store":
        return "Display it at the counter during your busiest hours."
    if any(w in cat for w in ("cafe", "coffee", "bakery")):
        return "Post 7:00-9:00 am so it lands before the morning commute (a common-sense heuristic; check your own insights)."
    if any(w in cat for w in ("restaurant", "food", "kitchen")):
        return "Post around 11:00 am for lunch or 4:30 pm for dinner (heuristic)."
    return "Post when your customers are most likely to be browsing, usually 6:00-8:00 pm (heuristic; test and compare)."


# --------------------------------------------------------------------------- audiences
SEGMENTS = [
    {"key": "nearby", "name": "Nearby first-timers", "words": ("nearby", "local", "neighbour", "neighbor", "walk"),
     "goals": {"Drive in-store visits", "Build awareness", "Promote a new product"}, "channels": ("Instagram", "Facebook", "In store"),
     "offer": "intro", "message": "Give one easy reason to try you this week.",
     "validate": "Ask five new customers how they found you and count the answers."},
    {"key": "regulars", "name": "Returning regulars", "words": ("regular", "loyal", "existing", "returning", "repeat"),
     "goals": {"Grow repeat purchases", "Promote a new product"}, "channels": ("WhatsApp", "Email", "Instagram"),
     "offer": "loyalty", "message": "Thank them and reward the next visit.",
     "validate": "Track how many redeem a return-visit offer within 14 days."},
    {"key": "office", "name": "Nearby office workers", "words": ("office", "worker", "lunch", "commut", "work"),
     "goals": {"Drive in-store visits", "Increase online orders", "Promote a new product"}, "channels": ("Facebook", "WhatsApp", "Email"),
     "offer": "bundle", "message": "Make the weekday break or team treat effortless.",
     "validate": "Offer a team order to one nearby office and note whether they reorder."},
    {"key": "gifters", "name": "Occasion and gift shoppers", "words": ("gift", "occasion", "party", "event", "holiday"),
     "goals": {"Increase online orders", "Build awareness"}, "channels": ("Instagram", "Facebook", "Email"),
     "offer": "bundle", "message": "Show the product ready to give, with price and ordering lead time.",
     "validate": "Count gift-box orders in the two weeks around a holiday versus a normal fortnight."},
    {"key": "enthusiasts", "name": "Enthusiasts and foodies", "words": ("enthusiast", "foodie", "craft", "specialty", "coffee lover"),
     "goals": {"Build awareness", "Promote a new product"}, "channels": ("Instagram",),
     "offer": "intro", "message": "Lead with the craft: what makes it different and how it is made.",
     "validate": "Compare saves and shares on craft-focused posts versus offer posts."},
]


def _ctr(c: dict) -> float:
    return 100 * _f(c.get("clicks")) / _f(c.get("reach")) if _f(c.get("reach")) > 0 else 0.0


def score_segments(business: dict, product: dict, goal: str, campaigns: list[dict], limit: int = 3) -> list[dict]:
    category = f"{business.get('category', '')} {product.get('category', '')} {product.get('name', '')}".lower()
    price = _f(product.get("price"))
    results = []
    measured = [c for c in campaigns if _f(c.get("reach")) >= MIN_RELIABLE_REACH]
    avg_ctr = sum(_ctr(c) for c in measured) / len(measured) if measured else 0
    for seg in SEGMENTS:
        score, why = 40, []
        if goal in seg["goals"]:
            score += 25; why.append(f"Matches your goal: {goal.lower()}.")
        if seg["key"] == "gifters" and (price >= 25 or "gift" in category):
            score += 20; why.append("The price point and category suit gifting.")
        if seg["key"] == "office" and (price <= 20 or any(w in category for w in ("lunch", "coffee", "bakery", "food"))):
            score += 15; why.append("Affordable, quick purchases suit weekday office routines.")
        if seg["key"] == "nearby" and (business.get("location") or "").strip():
            score += 10; why.append(f"You have a physical location ({business['location']}).")
        if seg["key"] == "enthusiasts" and any(w in category for w in ("coffee", "craft", "bean", "roast")):
            score += 15; why.append("Craft products attract people who care about origin and method.")
        if seg["key"] == "regulars" and any(c.get("status") == "completed" for c in campaigns):
            score += 5; why.append("You already have campaign history to build loyalty on.")
        if (business.get("channels") or "") and any(ch.lower() in business["channels"].lower() for ch in seg["channels"]):
            score += 5; why.append("They can be reached on channels you already use.")
        matched = [c for c in measured if any(w in (c.get("audience") or "").lower() for w in seg["words"])]
        for c in matched[:1]:
            if _ctr(c) > avg_ctr > 0:
                score += 10; why.append(f"Past campaign '{c['name']}' reached a similar group with a {_ctr(c):.1f}% click rate (above your {avg_ctr:.1f}% average).")
        results.append({"name": seg["name"], "key": seg["key"], "score": min(100, score), "why": why or ["A general fit for local businesses."],
                        "channel": next((ch for ch in seg["channels"] if ch in (business.get("channels") or "")), seg["channels"][0]),
                        "offerKind": seg["offer"], "message": seg["message"], "validate": seg["validate"],
                        "description": f"{seg['name']} could be a good fit for {product.get('name') or 'your product'}.",
                        "confidence": "Hypothesis"})
    results.sort(key=lambda s: -s["score"])
    return results[:limit]


# --------------------------------------------------------------------------- campaign
def suggest_campaign(business: dict, product: dict, goal: str, channel: str, audience: str, offer: str,
                     catalog: list[dict], campaigns: list[dict], today: date | None = None) -> dict:
    today = today or date.today()
    segments = score_segments(business, product, goal, campaigns)
    if audience in ("", "nearby customers"):
        audience = segments[0]["name"].lower()
    offers = offer_options(product, goal, audience, catalog)
    chosen = offers[0]
    offer_text = offer or (chosen["name"] if chosen["kind"] not in ("info", "hold") else "")
    days = {"Drive in-store visits": 5, "Promote a new product": 7, "Increase online orders": 7,
            "Grow repeat purchases": 14, "Build awareness": 14, "Collect inquiries": 10}.get(goal, 7)
    start = today + timedelta(days=(3 - today.weekday()) % 7 or 7) if goal == "Drive in-store visits" else today + timedelta(days=1)
    name = product.get("name") or "your product"
    content = make_content(business, product, goal, channel, audience, offer_text, today)
    reasoning = [f"'{goal}' campaigns usually need about {days} days to build a signal.",
                 f"{segments[0]['name']} scored highest ({segments[0]['score']}/100): {segments[0]['why'][0]}",
                 f"Recommended offer: {chosen['name']}. {chosen['marginNote']}".strip()]
    if goal == "Drive in-store visits":
        reasoning.append("Starting on Thursday gives people time to plan a weekend visit.")
    return {"idea": f"{name}: {goal.lower()} campaign for {audience}", "audience": audience, "offer": offer_text,
            "content": content["text"], "objective": goal, "reasoning": reasoning,
            "suggestedStart": start.isoformat(), "suggestedEnd": (start + timedelta(days=days - 1)).isoformat(),
            "bestTime": content["bestTime"], "hashtags": content["hashtags"]}


# --------------------------------------------------------------------------- analytics
def metrics(c: dict) -> dict[str, Any]:
    reach, clicks, orders, spend = _f(c.get("reach")), _f(c.get("clicks")), _f(c.get("orders")), _f(c.get("spend"))
    return {"id": c.get("id"), "name": c.get("name"), "channel": c.get("channel"), "status": c.get("status"),
            "reach": int(reach), "clicks": int(clicks), "orders": int(orders), "spend": round(spend, 2),
            "budget": _f(c.get("budget")),
            "ctr": round(100 * clicks / reach, 2) if reach else 0.0,
            "conversion": round(100 * orders / clicks, 2) if clicks else 0.0,
            "cpo": round(spend / orders, 2) if orders else None,
            "reliable": reach >= MIN_RELIABLE_REACH}


def analyze(campaigns: list[dict], business: dict) -> dict[str, Any]:
    rows = [metrics(c) for c in campaigns]
    measured = [r for r in rows if r["reach"] > 0]
    totals = {k: sum(r[k] for r in measured) for k in ("reach", "clicks", "orders", "spend")}
    totals["spend"] = round(totals["spend"], 2)
    totals["ctr"] = round(100 * totals["clicks"] / totals["reach"], 2) if totals["reach"] else 0.0
    totals["conversion"] = round(100 * totals["orders"] / totals["clicks"], 2) if totals["clicks"] else 0.0
    totals["cpo"] = round(totals["spend"] / totals["orders"], 2) if totals["orders"] else None

    channels: dict[str, dict] = {}
    for r in measured:
        ch = channels.setdefault(r["channel"], {"channel": r["channel"], "reach": 0, "clicks": 0, "orders": 0, "spend": 0.0, "campaigns": 0})
        for k in ("reach", "clicks", "orders", "spend"):
            ch[k] += r[k]
        ch["campaigns"] += 1
    for ch in channels.values():
        ch["ctr"] = round(100 * ch["clicks"] / ch["reach"], 2) if ch["reach"] else 0.0
        ch["cpo"] = round(ch["spend"] / ch["orders"], 2) if ch["orders"] else None
        ch["spend"] = round(ch["spend"], 2)

    findings: list[dict] = []
    stale = [c for c in campaigns if c.get("status") == "completed" and _f(c.get("reach")) == 0]
    if stale:
        findings.append({"level": "action", "title": "Record results for finished campaigns",
                         "detail": f"{stale[0]['name']} has ended but has no results yet.", "action": "Enter reach, clicks, orders and spend so comparisons are possible."})
    if len(measured) < 2:
        headline = "Record results for at least two campaigns to compare performance."
        findings.append({"level": "info", "title": "More data needed", "detail": headline,
                         "action": "Treat early patterns as directional, not proof of cause."})
    else:
        reliable = [r for r in measured if r["reliable"]] or measured
        best_ctr = max(reliable, key=lambda r: r["ctr"])
        low_ctr = min(reliable, key=lambda r: r["ctr"])
        if best_ctr is not low_ctr:
            findings.append({"level": "insight", "title": f"{best_ctr['name']} earned the best click rate",
                             "detail": f"{best_ctr['ctr']:.1f}% versus {low_ctr['ctr']:.1f}% for {low_ctr['name']}.",
                             "action": "Reuse its call to action in one new campaign and change only one other element, so you can tell what worked."})
        with_orders = [r for r in measured if r["cpo"] is not None]
        if len(with_orders) >= 2:
            cheap, dear = min(with_orders, key=lambda r: r["cpo"]), max(with_orders, key=lambda r: r["cpo"])
            if cheap is not dear:
                findings.append({"level": "insight", "title": f"{cheap['name']} was the cheapest way to win an order",
                                 "detail": f"${cheap['cpo']:.2f} per order versus ${dear['cpo']:.2f} for {dear['name']}.",
                                 "action": f"Shift budget toward the approach used in {cheap['name']}, and review the offer and delivery costs of {dear['name']}."})
        funnel = [r for r in measured if r["clicks"] >= 30 and r["conversion"] < 15]
        if funnel:
            f0 = min(funnel, key=lambda r: r["conversion"])
            findings.append({"level": "warning", "title": f"Clicks are not turning into orders for {f0['name']}",
                             "detail": f"Only {f0['conversion']:.1f}% of {f0['clicks']} clicks became orders.",
                             "action": "Check the offer, price and how easy it is to order, not just the post itself."})
        if len(channels) >= 2:
            top = max(channels.values(), key=lambda c: c["ctr"])
            findings.append({"level": "insight", "title": f"{top['channel']} is your strongest channel so far",
                             "detail": f"{top['ctr']:.1f}% click rate across {top['campaigns']} campaign(s).",
                             "action": "Keep testing on a second channel before shifting all your effort."})
    for r in measured:
        if r["budget"] > 0 and r["spend"] > r["budget"] * 1.1:
            findings.append({"level": "warning", "title": f"{r['name']} overspent its budget",
                             "detail": f"${r['spend']:.2f} spent against a ${r['budget']:.2f} budget.", "action": "Set a spend cap on the channel before repeating it."})
    small = [r for r in measured if not r["reliable"]]
    if small:
        findings.append({"level": "info", "title": "Small samples", "detail": f"{len(small)} campaign(s) reached fewer than {MIN_RELIABLE_REACH} people.",
                         "action": "Rates from small audiences swing a lot; avoid big decisions from them."})
    goal = int(_f(business.get("monthly_goal")) or 5000)
    progress = min(100, round(100 * totals["reach"] / goal)) if goal else 0
    order = {"warning": 0, "action": 1, "insight": 2, "info": 3}
    findings.sort(key=lambda f: order[f["level"]])
    headline = findings[0]["title"] if findings else "Plan your first campaign."
    summary = " ".join(f"{f['title']}. {f['action']}" for f in findings[:2])
    return {"campaigns": rows, "totals": totals, "channels": list(channels.values()), "findings": findings,
            "headline": headline, "text": summary or headline, "reachProgress": progress, "monthlyGoal": goal,
            "note": "Computed from manually entered results; comparisons are directional, not proof of cause."}
