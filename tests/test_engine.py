import unittest
from datetime import date

from marketmate import engine

BUN = {"id": 1, "name": "Bun", "category": "Bakery", "price": 6.5, "cost": 1.8, "differentiator": "Baked fresh"}
BOX = {"id": 2, "name": "Box", "category": "Gifts", "price": 32.0, "cost": 12.0}
THIN = {"id": 3, "name": "Thin", "category": "Misc", "price": 10.0, "cost": 9.5}
BIZ = {"name": "Bloom & Bean", "category": "Cafe & bakery", "location": "Portland, OR", "voice": "Warm and playful", "channels": "Instagram, Facebook"}


class PricingTests(unittest.TestCase):
    def test_margin_and_safe_discount_respect_floor(self):
        self.assertAlmostEqual(engine.unit_margin(BUN), 4.7)
        pct = engine.max_safe_discount_pct(BUN)
        self.assertEqual(pct % 5, 0)
        self.assertLessEqual(pct, engine.MAX_DISCOUNT_PCT)
        kept = engine.discount_outcome(BUN, pct)["margin_after"]
        self.assertGreaterEqual(kept, 4.7 * engine.MIN_MARGIN_RETAINED - 0.01)

    def test_thin_margin_gets_no_discount(self):
        self.assertEqual(engine.max_safe_discount_pct(THIN), 0)
        offers = engine.offer_options(THIN, "Drive in-store visits", "locals", [THIN, BUN])
        self.assertFalse([o for o in offers if o["discount_pct"] > 0 and o["kind"] in ("intro", "loyalty")])
        self.assertIn("hold", {o["kind"] for o in offers})

    def test_missing_cost_asks_for_data(self):
        offers = engine.offer_options({"name": "X", "price": 5, "cost": 0}, "Build awareness", "a", [])
        self.assertEqual(offers[0]["kind"], "info")

    def test_goal_changes_recommendation(self):
        repeat = engine.offer_options(BOX, "Grow repeat purchases", "regulars", [BOX, BUN])
        intro = engine.offer_options(BOX, "Promote a new product", "locals", [BOX, BUN])
        self.assertEqual(repeat[0]["kind"], "loyalty")
        self.assertEqual(intro[0]["kind"], "intro")
        self.assertTrue(repeat[0]["recommended"])

    def test_recommended_offer_is_never_high_risk_when_safer_exists(self):
        offers = engine.offer_options(BUN, "Drive in-store visits", "locals", [BUN, BOX])
        self.assertNotEqual(offers[0]["risk"], "high")


class ContentTests(unittest.TestCase):
    def test_channel_limits_and_hashtags(self):
        wa = engine.make_content(BIZ, BUN, "Drive in-store visits", "WhatsApp", "locals", "", date(2026, 12, 8))
        self.assertTrue(all(len(v) <= engine.CHANNEL_LIMITS["WhatsApp"] for v in wa["variants"]))
        self.assertEqual(wa["hashtags"], [])
        ig = engine.make_content(BIZ, BUN, "Drive in-store visits", "Instagram", "locals", "", date(2026, 12, 8))
        self.assertIn("#Portland", ig["hashtags"])
        self.assertLessEqual(len(ig["hashtags"]), 5)

    def test_email_has_subject_and_offer_is_included(self):
        email = engine.make_content(BIZ, BUN, "Promote a new product", "Email", "locals", "10% off", date(2026, 12, 8))
        self.assertIn("subject", email)
        self.assertIn("10% off", email["text"])

    def test_voice_changes_wording(self):
        bold = engine.make_content({**BIZ, "voice": "Bold and direct"}, BUN, "Build awareness", "Instagram", "locals", "")
        warm = engine.make_content(BIZ, BUN, "Build awareness", "Instagram", "locals", "")
        self.assertNotEqual(bold["text"], warm["text"])


class SegmentTests(unittest.TestCase):
    def test_goal_drives_ranking(self):
        repeat = engine.score_segments(BIZ, BUN, "Grow repeat purchases", [])
        self.assertEqual(repeat[0]["key"], "regulars")
        gift = engine.score_segments(BIZ, BOX, "Increase online orders", [])
        self.assertIn("gifters", [s["key"] for s in gift[:2]])

    def test_scores_bounded_and_labelled_hypothesis(self):
        for seg in engine.score_segments(BIZ, BUN, "Drive in-store visits", []):
            self.assertTrue(0 <= seg["score"] <= 100)
            self.assertEqual(seg["confidence"], "Hypothesis")

    def test_past_results_boost_a_matching_segment(self):
        history = [{"name": "Office push", "audience": "Nearby office workers", "reach": 2000, "clicks": 200},
                   {"name": "Generic", "audience": "everyone", "reach": 2000, "clicks": 20}]
        base = {s["key"]: s["score"] for s in engine.score_segments(BIZ, BUN, "Build awareness", [], limit=5)}
        boosted = {s["key"]: s["score"] for s in engine.score_segments(BIZ, BUN, "Build awareness", history, limit=5)}
        self.assertGreater(boosted["office"], base["office"])


class CampaignTests(unittest.TestCase):
    def test_visit_campaigns_start_on_a_thursday(self):
        result = engine.suggest_campaign(BIZ, BUN, "Drive in-store visits", "Instagram", "nearby customers", "", [BUN, BOX], [], date(2026, 12, 8))
        self.assertEqual(date.fromisoformat(result["suggestedStart"]).weekday(), 3)
        self.assertTrue(result["reasoning"])
        self.assertGreater(result["suggestedEnd"], result["suggestedStart"])


class AnalyticsTests(unittest.TestCase):
    def camp(self, **kw):
        base = {"id": 1, "name": "A", "channel": "Instagram", "status": "completed", "reach": 1000, "clicks": 100, "orders": 20, "spend": 40, "budget": 50}
        return {**base, **kw}

    def test_needs_two_measured_campaigns(self):
        result = engine.analyze([self.camp()], {"monthly_goal": 5000})
        self.assertEqual(result["headline"], "More data needed")
        self.assertIn("at least two", result["findings"][0]["detail"])

    def test_zero_division_is_safe(self):
        result = engine.analyze([self.camp(reach=0, clicks=0, orders=0, spend=0, status="planned")], {})
        self.assertEqual(result["totals"]["ctr"], 0.0)
        self.assertIsNone(result["totals"]["cpo"])

    def test_detects_overspend_and_weak_funnel(self):
        rows = [self.camp(id=1, name="Good"), self.camp(id=2, name="Leaky", clicks=100, orders=3, spend=90, channel="Facebook")]
        titles = " | ".join(f["title"] for f in engine.analyze(rows, {})["findings"])
        self.assertIn("overspent", titles)
        self.assertIn("not turning into orders", titles)

    def test_flags_finished_campaign_without_results(self):
        rows = [self.camp(id=1), self.camp(id=2, name="Empty", reach=0, clicks=0, orders=0, spend=0)]
        self.assertTrue(any("Record results" in f["title"] for f in engine.analyze(rows, {})["findings"]))


if __name__ == "__main__":
    unittest.main()
