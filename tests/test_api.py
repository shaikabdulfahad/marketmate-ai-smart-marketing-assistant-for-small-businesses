import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from marketmate import ai
from marketmate.app import create_app
from marketmate.config import Config


def make_client(**overrides):
    path = Path(tempfile.mkdtemp()) / "test.sqlite3"
    app = create_app(Config(db_path=path, gemini_key=overrides.pop("gemini_key", ""), **overrides))
    return app.test_client()


CAMPAIGN = {"name": "Test push", "product_id": 1, "goal": "Build awareness", "channel": "Instagram",
            "start_date": "2026-12-10", "end_date": "2026-12-12", "status": "planned", "budget": 25}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = make_client()

    def test_board_contains_everything_the_ui_needs(self):
        data = self.client.get("/api/board").get_json()
        for key in ("business", "products", "campaigns", "insights", "defaults"):
            self.assertIn(key, data)
        self.assertEqual(len(data["defaults"]["audiences"]["segments"]), 3)
        self.assertTrue(data["defaults"]["offers"]["offers"][0]["recommended"])

    def test_product_crud(self):
        created = self.client.post("/api/products", json={"name": "Scone", "price": 4, "cost": 1})
        self.assertEqual(created.status_code, 201)
        pid = created.get_json()["id"]
        self.assertEqual(self.client.put(f"/api/products/{pid}", json={"name": "Scone 2", "price": 5}).get_json()["name"], "Scone 2")
        self.assertEqual(self.client.delete(f"/api/products/{pid}").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/products/{pid}").status_code, 404)

    def test_campaign_edit_persists_product_change(self):
        """Regression: the old serverless handlers silently dropped product changes on edit."""
        cid = self.client.post("/api/campaigns", json=CAMPAIGN).get_json()["id"]
        updated = self.client.put(f"/api/campaigns/{cid}", json={**CAMPAIGN, "product_id": 2}).get_json()
        self.assertEqual(updated["product_id"], 2)
        self.assertEqual(updated["product_name"], "Seasonal toast & soup")

    def test_editing_a_campaign_keeps_its_results(self):
        cid = self.client.post("/api/campaigns", json=CAMPAIGN).get_json()["id"]
        self.client.post(f"/api/results/{cid}", json={"reach": 100, "clicks": 10, "orders": 2, "spend": 5})
        edited = self.client.put(f"/api/campaigns/{cid}", json={**CAMPAIGN, "name": "Renamed"}).get_json()
        self.assertEqual((edited["reach"], edited["orders"]), (100, 2))

    def test_validation_errors_are_400_with_safe_messages(self):
        for path, payload in (("/api/products", {"name": ""}), ("/api/campaigns", {"name": "x"}),
                              ("/api/business", {"name": "S", "currency": "ZZZ"}),
                              ("/api/results/1", {"reach": -5})):
            response = self.client.post(path, json=payload)
            self.assertEqual(response.status_code, 400, path)
            self.assertNotIn("Traceback", response.get_data(as_text=True))

    def test_non_json_body_rejected(self):
        self.assertEqual(self.client.post("/api/products", data="name=x").status_code, 400)

    def test_oversized_body_rejected(self):
        self.assertEqual(self.client.post("/api/products", json={"name": "x", "description": "y" * 70000}).status_code, 413)

    def test_unknown_and_static_traversal(self):
        self.assertEqual(self.client.get("/api/nope").status_code, 404)
        self.assertEqual(self.client.get("/marketmate.sqlite3").status_code, 404)
        self.assertEqual(self.client.get("/server.py").status_code, 404)
        with self.client.get("/") as response:
            self.assertEqual(response.status_code, 200)

    def test_security_headers_everywhere(self):
        for path in ("/", "/app.js", "/api/health", "/api/nope"):
            with self.client.get(path) as response:
                headers = response.headers
            self.assertIn("default-src 'self'", headers["Content-Security-Policy"], path)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["X-Frame-Options"], "DENY")

    def test_generate_modes_work_without_a_key(self):
        for mode in ("content", "campaign", "audiences", "offers", "insights"):
            data = self.client.post("/api/generate", json={"mode": mode, "product_id": 1}).get_json()
            self.assertEqual(data["source"], "local-rules", mode)
        self.assertEqual(self.client.post("/api/generate", json={"mode": "bogus"}).status_code, 400)

    def test_generate_ignores_client_supplied_context(self):
        data = self.client.post("/api/generate", json={"mode": "content", "product_id": 1, "business": {"name": "HACKED"}}).get_json()
        self.assertNotIn("HACKED", data["text"])

    def test_csv_export_neutralises_formulas(self):
        self.client.post("/api/campaigns", json={**CAMPAIGN, "name": "=HYPERLINK(\"http://evil\")"})
        body = self.client.get("/api/export.csv").get_data(as_text=True)
        self.assertIn("\"'=HYPERLINK", body)
        self.assertNotIn(",\"=HYPERLINK", body)

    def test_write_rate_limit(self):
        client = make_client(rate_limit=3)
        codes = [client.post("/api/products", json={"name": f"p{i}"}).status_code for i in range(5)]
        self.assertEqual(codes[:3], [201, 201, 201])
        self.assertEqual(codes[3:], [429, 429])

    def test_ai_rate_limit_is_separate_and_tighter(self):
        client = make_client(ai_rate_limit=2)
        codes = [client.post("/api/generate", json={"mode": "content"}).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(client.post("/api/products", json={"name": "ok"}).status_code, 201)


class GeminiLayerTests(unittest.TestCase):
    def test_valid_model_output_improves_wording_only(self):
        client = make_client(gemini_key="k")
        reply = {"variants": ["Fresh and flaky.", "Come in.", "Treat time."], "text": "Fresh and flaky.", "hashtags": ["#Bakery", "bad tag"]}
        with mock.patch.object(ai, "_call_gemini", return_value=reply):
            data = client.post("/api/generate", json={"mode": "content", "product_id": 1}).get_json()
        self.assertEqual(data["source"], "gemini")
        self.assertEqual(data["text"], "Fresh and flaky.")
        self.assertEqual(data["hashtags"], ["#Bakery"])

    def test_offers_are_never_rewritten_by_the_model(self):
        client = make_client(gemini_key="k")
        with mock.patch.object(ai, "_call_gemini", side_effect=AssertionError("must not be called")):
            data = client.post("/api/generate", json={"mode": "offers", "product_id": 1}).get_json()
        self.assertEqual(data["source"], "local-rules")

    def test_garbage_or_failed_model_output_falls_back(self):
        client = make_client(gemini_key="k")
        with mock.patch.object(ai, "_call_gemini", return_value={"variants": [1, None, {}], "text": 5}):
            data = client.post("/api/generate", json={"mode": "content", "product_id": 1}).get_json()
        self.assertTrue(data["text"])
        with mock.patch.object(ai, "_call_gemini", side_effect=TimeoutError):
            data = client.post("/api/generate", json={"mode": "content", "product_id": 1}).get_json()
        self.assertEqual(data["source"], "local-rules")
        self.assertIn("warning", data)
        http_error = urllib.error.HTTPError("https://example.invalid", 403, "Forbidden", {}, None)
        with mock.patch.object(ai, "_call_gemini", side_effect=http_error):
            with self.assertLogs("marketmate.ai", level="WARNING") as captured:
                data = client.post("/api/generate", json={"mode": "content", "product_id": 1}).get_json()
        self.assertEqual(data["source"], "local-rules")
        self.assertIn("HTTP 403", " ".join(captured.output))

    def test_key_is_never_exposed(self):
        client = make_client(gemini_key="super-secret-key")
        for path in ("/api/board", "/api/health"):
            self.assertNotIn("super-secret-key", client.get(path).get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
