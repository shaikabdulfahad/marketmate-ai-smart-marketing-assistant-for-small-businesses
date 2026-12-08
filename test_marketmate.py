import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

os.environ["MARKETMATE_DB"] = tempfile.mktemp(prefix="marketmate-test-", suffix=".sqlite3")

import server


class MarketMateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.initialize()
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        try:
            os.unlink(server.DB_PATH)
        except FileNotFoundError:
            pass

    def call(self, path, method="GET", payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_health_and_seed_board(self):
        status, health = self.call("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])

        status, board = self.call("/api/board")
        self.assertEqual(status, 200)
        self.assertTrue(board["business"]["name"])
        self.assertGreaterEqual(len(board["products"]), 1)
        self.assertGreaterEqual(len(board["campaigns"]), 1)

    def test_product_create_update_and_delete(self):
        status, product = self.call("/api/products", "POST", {
            "name": "Test product",
            "category": "Test",
            "description": "Temporary test product",
            "price": 20,
            "cost": 8,
            "differentiator": "A test feature",
        })
        self.assertEqual(status, 201)

        status, updated = self.call(f"/api/products/{product['id']}", "PUT", {
            "name": "Updated test product",
            "category": "Test",
            "description": "Temporary test product",
            "price": 22,
            "cost": 9,
            "differentiator": "Updated test feature",
        })
        self.assertEqual(status, 200)
        self.assertEqual(updated["name"], "Updated test product")

        status, deleted = self.call(f"/api/products/{product['id']}", "DELETE")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["ok"])

    def test_campaign_validation_and_results(self):
        status, product = self.call("/api/products", "POST", {"name": "Campaign test product", "price": 10})
        self.assertEqual(status, 201)

        status, invalid = self.call("/api/campaigns", "POST", {
            "name": "Invalid dates",
            "product_id": product["id"],
            "start_date": "2026-12-10",
            "end_date": "2026-12-09",
        })
        self.assertEqual(status, 400)
        self.assertIn("End date", invalid["error"])

        status, campaign = self.call("/api/campaigns", "POST", {
            "name": "Campaign test",
            "product_id": product["id"],
            "goal": "Build awareness",
            "channel": "Instagram",
            "start_date": "2026-12-08",
            "end_date": "2026-12-12",
            "status": "planned",
        })
        self.assertEqual(status, 201)

        status, result = self.call(f"/api/results/{campaign['id']}", "POST", {
            "reach": 100,
            "clicks": 12,
            "orders": 3,
            "spend": 8,
        })
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])

        status, board = self.call("/api/board")
        saved = next(item for item in board["campaigns"] if item["id"] == campaign["id"])
        self.assertEqual(saved["reach"], 100)
        self.assertEqual(saved["clicks"], 12)

        self.call(f"/api/campaigns/{campaign['id']}", "DELETE")
        self.call(f"/api/products/{product['id']}", "DELETE")

    def test_all_local_ai_fallback_modes(self):
        payload = {
            "business": {"name": "Test Shop", "category": "Retail", "location": "Town", "voice": "friendly"},
            "product": {"name": "Test item", "price": 20, "cost": 8},
            "audience": "nearby shoppers",
            "goal": "Build awareness",
            "campaigns": [],
        }
        for mode, key in (("content", "text"), ("campaign", "idea"), ("audiences", "segments"), ("offers", "offers"), ("insights", "text")):
            result = server.fallback(mode, payload)
            self.assertIn(key, result)
            self.assertEqual(result["source"], "local-template")

    def test_security_headers_on_get(self):
        request = urllib.request.Request(self.base_url + "/", method="GET")
        with urllib.request.urlopen(request, timeout=10) as response:
            headers = response.headers
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("DENY", headers["X-Frame-Options"])
            self.assertIn("Content-Security-Policy", headers)

    def test_head_health_probe(self):
        request = urllib.request.Request(self.base_url + "/", method="HEAD")
        with urllib.request.urlopen(request, timeout=10) as response:
            self.assertEqual(response.status, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
