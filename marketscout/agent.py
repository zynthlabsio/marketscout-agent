"""MarketScout agent: fetch -> analyse -> brief + alerts.

One run makes four data calls (listings, global metrics, quotes, info) plus
a free key/info budget check, and produces:

* a Markdown market brief a human can act on, and
* a JSON alert list other automations can consume.

With ``--watch SECONDS`` the agent keeps polling on an interval and writes a
fresh brief each cycle — the workflow-automation mode. Narrative is generated
deterministically from the computed signals; if an OpenAI-compatible LLM
endpoint is configured via env (``LLM_BASE_URL``/``LLM_API_KEY``/``LLM_MODEL``)
the brief's opening paragraph is polished by the model, but the agent never
depends on it.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from . import signals
from .client import CMCClient, CMCError, fixture_transport, quote_of

DEFAULT_WATCHLIST = ["BTC", "ETH", "SOL"]


def fmt_usd(value: float) -> str:
    if value >= 1e12:
        return f"${value / 1e12:.2f}T"
    if value >= 1e9:
        return f"${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"${value / 1e6:.2f}M"
    return f"${value:,.2f}"


def fmt_pct(value: float) -> str:
    return f"{value:+.2f}%"


def fmt_price(value: float) -> str:
    if value >= 1:
        return f"${value:,.2f}"
    if value >= 0.01:
        return f"${value:,.4f}"
    return "$" + f"{value:.8f}".rstrip("0").rstrip(".")


def build_brief(client: CMCClient, watchlist: list[str] = None,
                listings_limit: int = 200) -> tuple[str, list[dict]]:
    """Run one analysis cycle. Returns (markdown_brief, alerts)."""
    watchlist = watchlist or DEFAULT_WATCHLIST
    listings = client.listings_latest(limit=listings_limit)
    metrics = client.global_metrics()
    quotes = client.quotes_latest(watchlist)
    info = client.metadata(watchlist)

    regime = signals.market_regime(metrics)
    gainers = signals.top_movers(listings, direction="gainers")
    losers = signals.top_movers(listings, direction="losers")
    surges = signals.volume_surges(listings)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    alerts: list[dict] = []
    lines = [
        f"# MarketScout Brief — {now}",
        "",
        f"**Regime: {regime['label'].upper()}** · total market cap "
        f"{fmt_usd(regime['total_market_cap'])} "
        f"({fmt_pct(regime['total_market_cap_change_24h_pct'])} 24h) · "
        f"24h volume {fmt_usd(regime['total_volume_24h'])} · "
        f"BTC dominance {regime['btc_dominance']:.1f}% "
        f"({fmt_pct(regime['btc_dominance_change_24h_pct'])}) · "
        f"rotation: {regime['rotation']}.",
        "",
        "## Top movers (liquid, 24h)",
        "",
        "| # | Asset | Price | 24h | 7d | Volume 24h |",
        "|---|-------|-------|-----|----|------------|",
    ]
    for row in gainers + losers:
        lines.append(
            f"| {row['rank']} | {row['symbol']} | {fmt_price(row['price'])} | "
            f"{fmt_pct(row['percent_change_24h'])} | "
            f"{fmt_pct(row['percent_change_7d'])} | {fmt_usd(row['volume_24h'])} |")
        if abs(row["percent_change_24h"]) >= 10:
            alerts.append({
                "type": "big_move",
                "symbol": row["symbol"],
                "percent_change_24h": row["percent_change_24h"],
                "volume_24h": row["volume_24h"],
            })
    lines += ["", "## Volume surges (24h volume change)", ""]
    if surges:
        for row in surges:
            lines.append(
                f"- **{row['symbol']}** volume {fmt_pct(row['volume_change_24h'])} "
                f"to {fmt_usd(row['volume_24h'])}, price "
                f"{fmt_pct(row['percent_change_24h'])} "
                f"({'confirmed by price' if row['confirmed'] else 'NOT confirmed by price — watch for a fade'})")
            alerts.append({
                "type": "volume_surge",
                "symbol": row["symbol"],
                "volume_change_24h": row["volume_change_24h"],
                "percent_change_24h": row["percent_change_24h"],
                "confirmed": row["confirmed"],
            })
    else:
        lines.append("- None above the liquidity/volume thresholds this cycle.")

    lines += ["", "## Watchlist", ""]
    for symbol in watchlist:
        asset = (quotes.get(symbol) or [{}])
        asset = asset[0] if isinstance(asset, list) else asset
        q = quote_of(asset)
        meta = (info.get(symbol) or [{}])
        meta = meta[0] if isinstance(meta, list) else meta
        tags = ", ".join((meta.get("tags") or [])[:4])
        lines.append(
            f"- **{symbol}** ${q.get('price', 0):,.2f} "
            f"({fmt_pct(q.get('percent_change_24h') or 0)} 24h, "
            f"{fmt_pct(q.get('percent_change_7d') or 0)} 7d)"
            + (f" — tags: {tags}" if tags else ""))
        for flag in signals.asset_risk_flags(asset):
            lines.append(f"  - ⚠ {flag}")
            alerts.append({"type": "risk_flag", "symbol": symbol, "flag": flag})

    budget_line = ""
    try:
        info = client.key_info()
        month = (info.get("usage") or {}).get("current_month") or {}
        plan = (info.get("plan") or {}).get("plan_name") or "?"
        if month:
            budget_line = (f" Plan: {plan}; credits left this month: "
                           f"{month.get('credits_left')} "
                           f"(used {month.get('credits_used')}).")
    except Exception:
        pass  # budget reporting is best-effort; the brief must still ship
    lines += [
        "",
        f"_Data: CoinMarketCap Pro API — {client.calls_made} calls, "
        f"{client.credits_used} credits this run.{budget_line} "
        "Signals are deterministic heuristics, not financial advice._",
    ]
    brief = "\n".join(lines) + "\n"
    brief = maybe_polish(brief)
    return brief, alerts


def maybe_polish(brief: str) -> str:
    """Optionally polish the brief's lead with an LLM, if one is configured.

    Fully optional: any failure (or no config) returns the brief unchanged.
    """
    base = os.environ.get("LLM_BASE_URL")
    key = os.environ.get("LLM_API_KEY")
    model = os.environ.get("LLM_MODEL")
    if not (base and key and model):
        return brief
    try:
        import requests
        resp = requests.post(
            base.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "messages": [
                {"role": "system",
                 "content": "You polish crypto market briefs. Keep every number "
                            "exactly as given; only improve readability."},
                {"role": "user", "content": brief[:6000]},
            ], "temperature": 0.2},
            timeout=30)
        text = resp.json()["choices"][0]["message"]["content"]
        return text if text and len(text) > 200 else brief
    except Exception:
        return brief


def load_fixtures(demo_dir: Path) -> CMCClient:
    fixtures = {}
    mapping = {
        "/v1/cryptocurrency/listings/latest": "fixture_listings.json",
        "/v1/global-metrics/quotes/latest": "fixture_global_metrics.json",
        "/v1/cryptocurrency/quotes/latest": "fixture_quotes.json",
        "/v2/cryptocurrency/info": "fixture_info.json",
        "/v1/key/info": "fixture_key_info.json",
    }
    for path, filename in mapping.items():
        fixtures[path] = json.loads((demo_dir / filename).read_text())
    return CMCClient(transport=fixture_transport(fixtures))


def main(argv: list[str] = None) -> int:
    parser = argparse.ArgumentParser(prog="marketscout-agent")
    parser.add_argument("--watch", type=int, default=0,
                        help="poll every N seconds (0 = run once)")
    parser.add_argument("--out", default="out",
                        help="output directory for brief + alerts")
    parser.add_argument("--symbols", default=",".join(DEFAULT_WATCHLIST),
                        help="comma-separated watchlist symbols")
    parser.add_argument("--limit", type=int, default=200,
                        help="listings depth to scan")
    parser.add_argument("--offline", action="store_true",
                        help="run against bundled fixtures (no API key needed)")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    watchlist = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]

    while True:
        if args.offline:
            client = load_fixtures(Path(__file__).resolve().parent.parent / "demo")
        else:
            client = CMCClient()
        try:
            brief, alerts = build_brief(client, watchlist, args.limit)
        except CMCError as exc:
            print(f"MarketScout error: {exc}")
            return 1
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        (out_dir / f"brief-{stamp}.md").write_text(brief)
        (out_dir / "brief-latest.md").write_text(brief)
        (out_dir / f"alerts-{stamp}.json").write_text(json.dumps(alerts, indent=2))
        print(brief)
        print(f"[marketscout] {len(alerts)} alert(s); brief written to {out_dir}")
        if not args.watch:
            return 0
        time.sleep(args.watch)


if __name__ == "__main__":
    raise SystemExit(main())
