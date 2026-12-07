#!/usr/bin/env python3
"""Capture visible evidence of real CoinMarketCap API calls.

Run this once with a real key (free Basic tier is enough):

    CMC_API_KEY=... python3 scripts/capture_evidence.py

It performs the same calls the agent makes (plus the free key/info budget
check) and writes them — request
line (key redacted, the key is never written) and the full JSON responses —
into evidence/, plus a summary the submission form can link to.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from marketscout.client import BASE_URL, CMCClient  # noqa: E402

CALLS = [
    ("/v1/key/info", {}),
    ("/v1/cryptocurrency/listings/latest",
     {"start": 1, "limit": 5, "convert": "USD"}),
    ("/v1/global-metrics/quotes/latest", {"convert": "USD"}),
    ("/v1/cryptocurrency/quotes/latest", {"symbol": "BTC,ETH,SOL"}),
    ("/v2/cryptocurrency/info", {"symbol": "BTC,ETH,SOL"}),
]


def main() -> int:
    if not os.environ.get("CMC_API_KEY"):
        print("Set CMC_API_KEY first (free key: https://coinmarketcap.com/api/)")
        return 1
    out = Path(__file__).resolve().parent.parent / "evidence"
    out.mkdir(exist_ok=True)
    client = CMCClient()
    summary = [f"# Evidence of real CoinMarketCap API calls\n",
               f"Captured: {datetime.now(timezone.utc).isoformat()}\n",
               f"Base URL: {BASE_URL} (header `X-CMC_PRO_API_KEY`, key redacted)\n"]
    for i, (path, params) in enumerate(CALLS, 1):
        payload = client._request(path, params)
        name = f"call-{i}" + path.replace("/", "_") + ".json"
        (out / name).write_text(json.dumps(payload, indent=2))
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        summary.append(f"- `GET {path}?{qs}` -> `{name}` "
                       f"(credits: {payload.get('status', {}).get('credit_count')})")
    summary.append(f"\nTotal: {client.calls_made} calls, "
                   f"{client.credits_used} credits.")
    (out / "EVIDENCE.md").write_text("\n".join(summary) + "\n")
    print("\n".join(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
