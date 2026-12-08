"""Supabase Auth verification and user-scoped PostgREST persistence."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .db import BUSINESS_COLUMNS, CAMPAIGN_COLUMNS, PRODUCT_COLUMNS

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 10


class SupabaseError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def verify_access_token(url: str, api_key: str, access_token: str) -> dict[str, Any] | None:
    request = urllib.request.Request(
        f"{url}/auth/v1/user",
        headers={"apikey": api_key, "Authorization": f"Bearer {access_token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            user = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403):
            return None
        log.warning("Supabase Auth verification failed (HTTP %s)", exc.code)
        raise SupabaseError(503, "Authentication service is temporarily unavailable.") from None
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError):
        log.warning("Supabase Auth verification failed due to a network or response error")
        raise SupabaseError(503, "Authentication service is temporarily unavailable.") from None
    if not isinstance(user, dict) or not isinstance(user.get("id"), str):
        return None
    return user


class SupabaseDatabase:
    """A request-scoped PostgREST client using the user's JWT so database RLS applies."""

    def __init__(self, url: str, api_key: str, access_token: str, user_id: str):
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.access_token = access_token
        self.user_id = user_id
        self._business_loaded = False
        self._business: dict[str, Any] | None = None

    def _request(
        self,
        method: str,
        table: str,
        query: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        path = f"{self.url}/rest/v1/{table}"
        if query:
            path = f"{path}?{urllib.parse.urlencode(query)}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            path,
            data=data,
            method=method,
            headers={
                "apikey": self.api_key,
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Prefer": "return=representation",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            log.warning("Supabase database request failed (HTTP %s)", exc.code)
            raise SupabaseError(503, "Data service is temporarily unavailable.") from None
        except (urllib.error.URLError, TimeoutError):
            log.warning("Supabase database request failed due to a network error")
            raise SupabaseError(503, "Data service is temporarily unavailable.") from None
        if not body:
            return []
        try:
            rows = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            log.warning("Supabase database returned an invalid response")
            raise SupabaseError(502, "Data service returned an invalid response.") from None
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            log.warning("Supabase database returned an unexpected response shape")
            raise SupabaseError(502, "Data service returned an invalid response.")
        return rows

    def _current_business_id(self) -> str | None:
        business = self.business()
        return business["id"] if business else None

    def business(self) -> dict[str, Any] | None:
        if not self._business_loaded:
            rows = self._request(
                "GET", "businesses",
                {"owner_id": f"eq.{self.user_id}", "select": "*", "limit": "1"},
            )
            self._business = rows[0] if rows else None
            self._business_loaded = True
        return self._business

    def update_business(self, values: dict[str, Any]) -> dict[str, Any]:
        current = self.business()
        payload = {key: values[key] for key in BUSINESS_COLUMNS}
        if current:
            rows = self._request(
                "PATCH", "businesses",
                {"id": f"eq.{current['id']}", "owner_id": f"eq.{self.user_id}"},
                payload,
            )
        else:
            payload["owner_id"] = self.user_id
            rows = self._request("POST", "businesses", payload=payload)
        if not rows:
            raise SupabaseError(409, "The business profile could not be saved.")
        self._business = rows[0]
        self._business_loaded = True
        return self._business

    def products(self) -> list[dict[str, Any]]:
        business_id = self._current_business_id()
        if not business_id:
            return []
        return self._request(
            "GET", "products",
            {"business_id": f"eq.{business_id}", "select": "*", "order": "id.desc"},
        )

    def product(self, product_id: int | None) -> dict[str, Any] | None:
        business_id = self._current_business_id()
        if product_id is None or not business_id:
            return None
        rows = self._request(
            "GET", "products",
            {"id": f"eq.{product_id}", "business_id": f"eq.{business_id}", "select": "*", "limit": "1"},
        )
        return rows[0] if rows else None

    def create_product(self, values: dict[str, Any]) -> dict[str, Any]:
        business_id = self._current_business_id()
        if not business_id:
            raise SupabaseError(409, "Create a business profile before adding products.")
        payload = {key: values[key] for key in PRODUCT_COLUMNS}
        rows = self._request("POST", "products", payload={**payload, "business_id": business_id})
        if not rows:
            raise SupabaseError(409, "The product could not be saved.")
        return rows[0]

    def update_product(self, product_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
        business_id = self._current_business_id()
        if not business_id:
            return None
        payload = {key: values[key] for key in PRODUCT_COLUMNS}
        rows = self._request(
            "PATCH", "products",
            {"id": f"eq.{product_id}", "business_id": f"eq.{business_id}"},
            payload,
        )
        return rows[0] if rows else None

    def delete_product(self, product_id: int) -> bool:
        business_id = self._current_business_id()
        if not business_id:
            return False
        rows = self._request(
            "DELETE", "products",
            {"id": f"eq.{product_id}", "business_id": f"eq.{business_id}", "select": "id"},
        )
        return bool(rows)

    def campaigns(self) -> list[dict[str, Any]]:
        business_id = self._current_business_id()
        if not business_id:
            return []
        return self._request(
            "GET", "campaigns",
            {"business_id": f"eq.{business_id}", "select": "*", "order": "start_date.desc,id.desc"},
        )

    def campaign(self, campaign_id: int) -> dict[str, Any] | None:
        business_id = self._current_business_id()
        if not business_id:
            return None
        rows = self._request(
            "GET", "campaigns",
            {"id": f"eq.{campaign_id}", "business_id": f"eq.{business_id}", "select": "*", "limit": "1"},
        )
        return rows[0] if rows else None

    def _with_product_name(self, values: dict[str, Any]) -> dict[str, Any]:
        result = dict(values)
        product = self.product(result.get("product_id"))
        result["product_id"] = product["id"] if product else None
        result["product_name"] = product["name"] if product else ""
        return result

    def create_campaign(self, values: dict[str, Any]) -> dict[str, Any]:
        business_id = self._current_business_id()
        if not business_id:
            raise SupabaseError(409, "Create a business profile before adding campaigns.")
        campaign = self._with_product_name(values)
        payload = {key: campaign[key] for key in CAMPAIGN_COLUMNS}
        rows = self._request("POST", "campaigns", payload={**payload, "business_id": business_id})
        if not rows:
            raise SupabaseError(409, "The campaign could not be saved.")
        return rows[0]

    def update_campaign(self, campaign_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
        business_id = self._current_business_id()
        if not business_id:
            return None
        campaign = self._with_product_name(values)
        payload = {key: campaign[key] for key in CAMPAIGN_COLUMNS}
        rows = self._request(
            "PATCH", "campaigns",
            {"id": f"eq.{campaign_id}", "business_id": f"eq.{business_id}"},
            payload,
        )
        return rows[0] if rows else None

    def delete_campaign(self, campaign_id: int) -> bool:
        business_id = self._current_business_id()
        if not business_id:
            return False
        rows = self._request(
            "DELETE", "campaigns",
            {"id": f"eq.{campaign_id}", "business_id": f"eq.{business_id}", "select": "id"},
        )
        return bool(rows)

    def save_results(self, campaign_id: int, values: dict[str, Any]) -> bool:
        business_id = self._current_business_id()
        if not business_id:
            return False
        rows = self._request(
            "PATCH", "campaigns",
            {"id": f"eq.{campaign_id}", "business_id": f"eq.{business_id}"},
            {key: values[key] for key in ("reach", "clicks", "orders", "spend")},
        )
        return bool(rows)
