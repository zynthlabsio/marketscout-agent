"""Unit tests — run with: python3 -m unittest discover -s tests -v

Everything runs offline against the bundled fixtures, which follow the real
CoinMarketCap API response schema.
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from marketscout import signals  # noqa: E402
from marketscout.agent import build_brief, load_fixtures  # noqa: E402
from marketscout.client import CMCClient, CMCError, fixture_transport  # noqa: E402
from marketscout.mcp_server import handle_message  # noqa: E402

FIXTURES = {
    "/v1/cryptocurrency/listings/latest": "fixture_listings.json",
    "/v1/global-metrics/quotes/latest": "fixture_global_metrics.json",
    "/v1/cryptocurrency/quotes/latest": "fixture_quotes.json",
    "/v2/cryptocurrency/info": "fixture_info.json",
}


def make_client():
    payloads = {path: json.loads((ROOT / "demo" / name).read_text())
                for path, name in FIXTURES.items()}
    return CMCClient(transport=fixture_transport(payloads)), payloads


class TestClient(unittest.TestCase):
    def test_listings_shape_and_credit_accounting(self):
        client, _ = make_client()
        rows = client.listings_latest(limit=200)
        self.assertEqual(len(rows), 15)
        self.assertEqual(rows[0]["symbol"], "BTC")
        self.assertEqual(client.credits_used, 2)  # fixture declares 2 credits
        self.assertEqual(client.calls_made, 1)

    def test_missing_key_raises_clear_error(self):
        import os
        old = os.environ.pop("CMC_API_KEY", None)
        try:
            client = CMCClient(api_key="")
            with self.assertRaises(CMCError):
                client.global_metrics()
        finally:
            if old:
                os.environ["CMC_API_KEY"] = old


class TestSignals(unittest.TestCase):
    def setUp(self):
        self.client, self.payloads = make_client()
        self.listings = self.payloads["/v1/cryptocurrency/listings/latest"]["data"]

    def test_movers_exclude_stablecoins_and_illiquid(self):
        gainers = signals.top_movers(self.listings, direction="gainers")
        symbols = [r["symbol"] for r in gainers]
        self.assertNotIn("USDT", symbols)
        self.assertNotIn("USDC", symbols)
        # TINY is +44% but on $12k volume — must be filtered by the floor.
        self.assertNotIn("TINY", symbols)
        self.assertEqual(symbols[0], "PEPE")

    def test_losers_sorted_most_negative_first(self):
        losers = signals.top_movers(self.listings, direction="losers")
        changes = [r["percent_change_24h"] for r in losers]
        self.assertEqual(changes, sorted(changes))
        self.assertTrue(all(c < 0 for c in changes))

    def test_volume_surge_confirmation_flag(self):
        surges = {r["symbol"]: r for r in signals.volume_surges(self.listings)}
        self.assertIn("NEAR", surges)
        self.assertFalse(surges["NEAR"]["confirmed"])   # volume up, price down
        self.assertTrue(surges["LINK"]["confirmed"])

    def test_regime_risk_on_into_alts(self):
        regime = signals.market_regime(
            self.payloads["/v1/global-metrics/quotes/latest"]["data"])
        self.assertEqual(regime["label"], "risk-on")
        self.assertEqual(regime["rotation"], "into altcoins")
        self.assertAlmostEqual(regime["btc_dominance"], 57.21)

    def test_risk_flag_unconfirmed_move(self):
        fil = next(a for a in self.listings if a["symbol"] == "FIL")
        flags = signals.asset_risk_flags(fil)
        self.assertTrue(any("unconfirmed move" in f for f in flags))

    def test_screen(self):
        rows = signals.screen_assets(self.listings,
                                     min_percent_change_24h=10.0)
        symbols = {r["symbol"] for r in rows}
        self.assertEqual(symbols, {"LINK", "FIL", "PEPE"})


class TestAgent(unittest.TestCase):
    def test_brief_sections_and_alerts(self):
        client = load_fixtures(ROOT / "demo")
        brief, alerts = build_brief(client)
        for needle in ("Regime: RISK-ON", "Top movers", "Volume surges",
                       "Watchlist", "CoinMarketCap Pro API"):
            self.assertIn(needle, brief)
        types = {a["type"] for a in alerts}
        self.assertIn("big_move", types)
        self.assertIn("volume_surge", types)
        # 4 data calls + 1 free key/info budget check
        self.assertEqual(client.calls_made, 5)
        self.assertIn("credits left this month", brief)


class TestMCPServer(unittest.TestCase):
    def setUp(self):
        self.client, _ = make_client()

    def test_initialize_and_tools_list(self):
        resp = handle_message({"jsonrpc": "2.0", "id": 1,
                               "method": "initialize", "params": {}}, self.client)
        self.assertEqual(resp["result"]["serverInfo"]["name"], "marketscout")
        resp = handle_message({"jsonrpc": "2.0", "id": 2,
                               "method": "tools/list"}, self.client)
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(names, ["market_overview", "top_movers",
                                 "asset_snapshot", "screen_assets",
                                 "budget_status"])

    def test_tools_call_overview_and_snapshot(self):
        resp = handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                               "params": {"name": "market_overview",
                                          "arguments": {}}}, self.client)
        self.assertFalse(resp["result"]["isError"])
        data = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(data["label"], "risk-on")

        resp = handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                               "params": {"name": "asset_snapshot",
                                          "arguments": {"symbol": "FIL"}}},
                              self.client)
        self.assertFalse(resp["result"]["isError"])
        data = json.loads(resp["result"]["content"][0]["text"])
        self.assertTrue(any("unconfirmed" in f for f in data["risk_flags"]))

    def test_unknown_method_is_jsonrpc_error(self):
        resp = handle_message({"jsonrpc": "2.0", "id": 9,
                               "method": "nope/nope"}, self.client)
        self.assertEqual(resp["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
