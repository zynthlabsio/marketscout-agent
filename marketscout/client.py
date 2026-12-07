"""CoinMarketCap Pro API client.

Thin, dependency-light wrapper (only ``requests``) around the CMC Pro API
endpoints MarketScout uses:

- ``GET /v1/cryptocurrency/listings/latest``   — ranked listings w/ quotes
- ``GET /v1/cryptocurrency/quotes/latest``     — quotes for chosen assets
- ``GET /v2/cryptocurrency/info``              — metadata (tags, links, blurb)
- ``GET /v1/global-metrics/quotes/latest``     — market-wide metrics
- ``GET /v1/key/info``                         — plan + credit budget (free)

Design notes
------------
* The API key is read from the ``CMC_API_KEY`` environment variable and is
  never logged, printed, or written to disk by this module.
* Every response's ``status.credit_count`` is accumulated so callers can see
  exactly how many API credits a run consumed, and ``key_info()`` (a free,
  0-credit call) reports the remaining monthly budget — together they make a
  polling agent safe to leave running (see API_FEEDBACK.md).
* A ``transport`` callable can be injected, which is how the offline demo and
  the unit tests run against recorded fixtures without a key.
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Optional

import requests

BASE_URL = "https://pro-api.coinmarketcap.com"

# transport(method, path, params) -> parsed JSON dict
Transport = Callable[[str, str, dict], dict]


class CMCError(Exception):
    """Raised when the CMC API returns an error envelope or HTTP failure."""

    def __init__(self, message: str, status_code: Optional[int] = None,
                 error_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


class CMCClient:
    def __init__(self, api_key: Optional[str] = None,
                 transport: Optional[Transport] = None,
                 timeout: float = 20.0, max_retries: int = 3):
        self._api_key = api_key if api_key is not None else os.environ.get("CMC_API_KEY")
        self._transport = transport
        self._timeout = timeout
        self._max_retries = max_retries
        self.credits_used = 0
        self.calls_made = 0
        self._session = requests.Session()
        if self._api_key:
            self._session.headers.update({
                "X-CMC_PRO_API_KEY": self._api_key,
                "Accept": "application/json",
            })

    # -- low level ---------------------------------------------------------

    def _request(self, path: str, params: dict) -> dict:
        if self._transport is not None:
            payload = self._transport("GET", path, params)
            self._account(payload)
            return payload
        if not self._api_key:
            raise CMCError(
                "No CMC API key. Set the CMC_API_KEY environment variable "
                "(free key: https://coinmarketcap.com/api/) or run with --offline."
            )
        url = BASE_URL + path
        last_exc: Optional[Exception] = None
        for attempt in range(self._max_retries):
            try:
                resp = self._session.get(url, params=params, timeout=self._timeout)
            except requests.RequestException as exc:  # network hiccup -> retry
                last_exc = exc
                time.sleep(2 ** attempt)
                continue
            if resp.status_code in (429, 500, 502, 503, 504):
                last_exc = CMCError(f"HTTP {resp.status_code}", resp.status_code)
                time.sleep(2 ** attempt)
                continue
            try:
                payload = resp.json()
            except ValueError:
                raise CMCError(f"Non-JSON response (HTTP {resp.status_code})",
                               resp.status_code)
            self._account(payload)
            status = payload.get("status", {})
            if status.get("error_code"):
                raise CMCError(status.get("error_message") or "CMC API error",
                               resp.status_code, status.get("error_code"))
            if resp.status_code >= 400:
                raise CMCError(f"HTTP {resp.status_code}", resp.status_code)
            return payload
        raise CMCError(f"Request failed after {self._max_retries} attempts: {last_exc}")

    def _account(self, payload: dict) -> None:
        self.calls_made += 1
        status = payload.get("status", {}) if isinstance(payload, dict) else {}
        self.credits_used += int(status.get("credit_count") or 0)

    # -- endpoints ---------------------------------------------------------

    def listings_latest(self, start: int = 1, limit: int = 100,
                        convert: str = "USD", sort: str = "market_cap",
                        sort_dir: str = "desc",
                        cryptocurrency_type: str = "coins") -> list[dict]:
        """GET /v1/cryptocurrency/listings/latest — ranked listings."""
        payload = self._request("/v1/cryptocurrency/listings/latest", {
            "start": start, "limit": limit, "convert": convert,
            "sort": sort, "sort_dir": sort_dir,
            "cryptocurrency_type": cryptocurrency_type,
        })
        return payload.get("data", [])

    def quotes_latest(self, symbols: list[str], convert: str = "USD") -> dict:
        """GET /v1/cryptocurrency/quotes/latest — keyed by symbol."""
        payload = self._request("/v1/cryptocurrency/quotes/latest", {
            "symbol": ",".join(symbols), "convert": convert,
        })
        return payload.get("data", {})

    def metadata(self, symbols: list[str]) -> dict:
        """GET /v2/cryptocurrency/info — keyed by symbol."""
        payload = self._request("/v2/cryptocurrency/info", {
            "symbol": ",".join(symbols),
        })
        return payload.get("data", {})

    def global_metrics(self, convert: str = "USD") -> dict:
        """GET /v1/global-metrics/quotes/latest."""
        payload = self._request("/v1/global-metrics/quotes/latest", {
            "convert": convert,
        })
        return payload.get("data", {})

    def key_info(self) -> dict:
        """GET /v1/key/info — plan details + credit usage (0 credits)."""
        payload = self._request("/v1/key/info", {})
        return payload.get("data", {})


def quote_of(asset: dict, convert: str = "USD") -> dict:
    """Extract the quote dict of a listing/quotes asset, tolerating shape."""
    quote = asset.get("quote", {})
    if isinstance(quote, dict):
        return quote.get(convert, {}) or {}
    return {}


def fixture_transport(fixtures: dict[str, dict]) -> Transport:
    """Build a transport that answers from recorded fixture payloads.

    ``fixtures`` maps API path -> full response payload (status + data).
    Used by the offline demo and the tests; clearly not live data.

    The quotes endpoint is synthesised per requested symbol: the dedicated
    quotes fixture wins, and any missing symbol falls back to the listings
    fixture (same response schema), so snapshots work for any listed asset.
    """
    def _transport(method: str, path: str, params: dict) -> dict:
        if path == "/v1/cryptocurrency/quotes/latest":
            wanted = [s for s in (params.get("symbol") or "").split(",") if s]
            data: dict = {}
            dedicated = fixtures.get(path, {}).get("data", {})
            for sym in wanted:
                if sym in dedicated:
                    data[sym] = dedicated[sym]
            listings = fixtures.get(
                "/v1/cryptocurrency/listings/latest", {}).get("data", [])
            for asset in listings:
                sym = asset.get("symbol")
                if sym in wanted and sym not in data:
                    data[sym] = asset
            return {"status": {"timestamp": None, "error_code": 0,
                               "error_message": None, "credit_count": 1},
                    "data": data}
        if path not in fixtures:
            raise CMCError(f"No fixture recorded for {path}")
        return fixtures[path]
    return _transport
