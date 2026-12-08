import unittest

from marketmate import validation as v


class ValidationTests(unittest.TestCase):
    def test_required_and_length(self):
        with self.assertRaises(v.ValidationError):
            v.product({"name": "   "})
        with self.assertRaises(v.ValidationError):
            v.product({"name": "x" * 81})

    def test_numbers_reject_nan_inf_and_negative(self):
        for bad in (float("nan"), float("inf"), -1, "abc", True, 10**12):
            with self.assertRaises(v.ValidationError, msg=str(bad)):
                v.product({"name": "ok", "price": bad})

    def test_currency_and_status_enums(self):
        with self.assertRaises(v.ValidationError):
            v.business({"name": "Shop", "currency": "XXXX"})
        with self.assertRaises(v.ValidationError):
            v.campaign({"name": "c", "start_date": "2026-01-01", "end_date": "2026-01-02", "status": "hacked"})

    def test_campaign_dates(self):
        with self.assertRaises(v.ValidationError):
            v.campaign({"name": "c", "start_date": "2026-01-05", "end_date": "2026-01-01"})
        with self.assertRaises(v.ValidationError):
            v.campaign({"name": "c", "start_date": "nonsense", "end_date": "2026-01-01"})

    def test_results_must_be_consistent(self):
        with self.assertRaises(v.ValidationError):
            v.results({"reach": 10, "clicks": 20, "orders": 0, "spend": 1})
        with self.assertRaises(v.ValidationError):
            v.results({"reach": 100, "clicks": 10, "orders": 11, "spend": 1})
        self.assertEqual(v.results({"reach": 100, "clicks": 10, "orders": 2, "spend": "5.5"})["spend"], 5.5)

    def test_control_characters_are_stripped(self):
        self.assertEqual(v.product({"name": "a\x00b\x07c"})["name"], "abc")

    def test_generate_request_whitelists_fields(self):
        parsed = v.generate_request({"mode": "offers", "product_id": "3", "business": {"name": "injected"}, "evil": 1})
        self.assertNotIn("business", parsed)
        self.assertEqual(parsed["product_id"], 3)
        with self.assertRaises(v.ValidationError):
            v.generate_request({"mode": "rm -rf"})


if __name__ == "__main__":
    unittest.main()
