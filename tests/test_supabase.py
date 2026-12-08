import tempfile
import unittest
from pathlib import Path
from unittest import mock

from marketmate.app import create_app
from marketmate.config import Config
from marketmate.supabase import SupabaseDatabase


SUPABASE_URL = "https://marketmate-test.supabase.co"
SUPABASE_KEY = "sb_publishable_test"


def make_supabase_client(**overrides):
    path = Path(tempfile.mkdtemp()) / "must-not-be-created.sqlite3"
    values = {"db_path": path, "supabase_url": SUPABASE_URL, "supabase_anon_key": SUPABASE_KEY}
    values.update(overrides)
    config = Config(**values)
    return create_app(config).test_client(), path


class SupabaseAuthTests(unittest.TestCase):
    def test_api_data_requires_a_bearer_token(self):
        client, _ = make_supabase_client()
        self.assertEqual(client.get("/api/board").status_code, 401)
        self.assertEqual(client.post("/api/products", json={"name": "Tea"}).status_code, 401)

    def test_signed_out_users_get_read_only_demo_without_gemini(self):
        client, _ = make_supabase_client(gemini_key="must-not-be-used")
        response = client.get("/api/demo/board")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["business"]["name"], "Bloom & Bean")
        self.assertTrue(response.get_json()["demoMode"])
        self.assertFalse(response.get_json()["aiConfigured"])

        with mock.patch("marketmate.ai._call_gemini", side_effect=AssertionError("demo must stay offline")):
            generated = client.post("/api/demo/generate", json={"mode": "content", "product_id": 1})
        self.assertEqual(generated.status_code, 200)
        self.assertEqual(generated.get_json()["source"], "local-rules")
        self.assertEqual(client.get("/api/demo/export.csv").status_code, 200)
        self.assertEqual(client.post("/api/business", json={"name": "Shared edit"}).status_code, 401)

    def test_verified_user_token_is_passed_to_the_database_adapter(self):
        client, local_path = make_supabase_client()
        database = mock.Mock()
        database.business.return_value = {"id": "business-1", "name": "Example", "goal": ""}
        database.products.return_value = []
        database.campaigns.return_value = []
        with (
            mock.patch("marketmate.app.verify_access_token", return_value={"id": "user-1"}) as verify,
            mock.patch("marketmate.app.SupabaseDatabase", return_value=database) as adapter,
        ):
            response = client.get("/api/board", headers={"Authorization": "Bearer user-jwt"})
        self.assertEqual(response.status_code, 200)
        verify.assert_called_once_with(SUPABASE_URL, SUPABASE_KEY, "user-jwt")
        adapter.assert_called_once_with(SUPABASE_URL, SUPABASE_KEY, "user-jwt", "user-1")
        self.assertFalse(local_path.exists())

    def test_vercel_fails_closed_without_supabase_configuration(self):
        client, local_path = make_supabase_client(supabase_url="", supabase_anon_key="", vercel=True)
        config = client.get("/api/public-config").get_json()
        self.assertEqual(config["mode"], "unconfigured")
        self.assertEqual(client.get("/api/board").status_code, 503)
        self.assertFalse(local_path.exists())

    def test_public_config_exposes_only_the_publishable_key(self):
        client, _ = make_supabase_client()
        response = client.get("/api/public-config")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {
            "mode": "supabase",
            "supabaseUrl": SUPABASE_URL,
            "supabaseAnonKey": SUPABASE_KEY,
        })


class SupabaseDatabaseTests(unittest.TestCase):
    def test_new_business_is_owned_by_the_verified_user(self):
        database = SupabaseDatabase(SUPABASE_URL, SUPABASE_KEY, "user-jwt", "verified-user")
        values = {
            "name": "My Shop", "category": "", "location": "", "description": "",
            "goal": "", "channels": "", "voice": "", "monthly_goal": 5000, "currency": "USD",
        }
        created = {"id": "business-1", "owner_id": "verified-user", **values}
        with mock.patch.object(database, "_request", side_effect=[[], [created]]) as request:
            self.assertEqual(database.update_business(values), created)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[1], mock.call(
            "POST", "businesses", payload={**values, "owner_id": "verified-user"}
        ))

    def test_product_lookup_is_scoped_to_the_current_business(self):
        database = SupabaseDatabase(SUPABASE_URL, SUPABASE_KEY, "user-jwt", "user-1")
        database._business = {"id": "business-1"}
        database._business_loaded = True
        with mock.patch.object(database, "_request", return_value=[]) as request:
            self.assertIsNone(database.product(23))
        request.assert_called_once_with(
            "GET",
            "products",
            {
                "id": "eq.23",
                "business_id": "eq.business-1",
                "select": "*",
                "limit": "1",
            },
        )


if __name__ == "__main__":
    unittest.main()
