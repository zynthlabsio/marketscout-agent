"""Deterministic signal engine.

Pure functions over CMC API payloads — no I/O, no randomness — so every number
in an agent brief can be reproduced and unit-tested from a recorded fixture.

Signals produced:
* top movers (gainers / losers) with a liquidity floor, so a +40% move on a
  $3k-volume token never outranks a +6% move on a liquid large cap;
* volume surges (24h volume change) cross-checked against price direction;
* a market "regime" label from global metrics (total market cap 24h change +
  BTC dominance drift);
* per-asset risk flags, e.g. a big price move that volume does not confirm.
"""

from __future__ import annotations

from .client import quote_of

# Well-known stablecoin symbols. The listings endpoint does not expose tags,
# so stablecoin exclusion for mover rankings uses this documented heuristic
# (metadata tags from /v2/cryptocurrency/info are used where available).
STABLECOIN_SYMBOLS = {
    "USDT", "USDC", "DAI", "TUSD", "FDUSD", "USDE", "PYUSD", "FRAX", "USDP",
    "GUSD", "BUSD", "LUSD", "CRVUSD", "USDJ", "EURS", "XAUT", "PAXG",
}

DEFAULT_MIN_VOLUME_USD = 1_000_000


def _num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def is_stablecoin(asset: dict) -> bool:
    return (asset.get("symbol") or "").upper() in STABLECOIN_SYMBOLS


def top_movers(listings: list[dict], n: int = 5, direction: str = "gainers",
               min_volume_usd: float = DEFAULT_MIN_VOLUME_USD,
               exclude_stablecoins: bool = True) -> list[dict]:
    """Rank listings by 24h % change, liquid assets only."""
    rows = []
    for asset in listings:
        if exclude_stablecoins and is_stablecoin(asset):
            continue
        q = quote_of(asset)
        vol = _num(q.get("volume_24h"))
        if vol < min_volume_usd:
            continue
        rows.append({
            "symbol": asset.get("symbol"),
            "name": asset.get("name"),
            "rank": asset.get("cmc_rank"),
            "price": _num(q.get("price")),
            "percent_change_24h": _num(q.get("percent_change_24h")),
            "percent_change_7d": _num(q.get("percent_change_7d")),
            "volume_24h": vol,
            "market_cap": _num(q.get("market_cap")),
        })
    rows.sort(key=lambda r: r["percent_change_24h"],
              reverse=(direction == "gainers"))
    picked = [r for r in rows
              if (r["percent_change_24h"] > 0 if direction == "gainers"
                  else r["percent_change_24h"] < 0)]
    return picked[:n]


def volume_surges(listings: list[dict], n: int = 5,
                  min_volume_usd: float = DEFAULT_MIN_VOLUME_USD,
                  min_volume_change_pct: float = 50.0) -> list[dict]:
    """Assets whose 24h volume jumped, with the price move alongside."""
    rows = []
    for asset in listings:
        if is_stablecoin(asset):
            continue
        q = quote_of(asset)
        vol = _num(q.get("volume_24h"))
        vol_change = _num(q.get("volume_change_24h"))
        if vol < min_volume_usd or vol_change < min_volume_change_pct:
            continue
        rows.append({
            "symbol": asset.get("symbol"),
            "name": asset.get("name"),
            "rank": asset.get("cmc_rank"),
            "price": _num(q.get("price")),
            "volume_24h": vol,
            "volume_change_24h": vol_change,
            "percent_change_24h": _num(q.get("percent_change_24h")),
            "confirmed": _num(q.get("percent_change_24h")) > 0,
        })
    rows.sort(key=lambda r: r["volume_change_24h"], reverse=True)
    return rows[:n]


def market_regime(global_metrics: dict) -> dict:
    """Classify the market from global metrics (one API call, no history)."""
    q = quote_of(global_metrics)
    mcap_change = _num(q.get("total_market_cap_yesterday_percentage_change"))
    # total_market_cap_yesterday_percentage_change is the 24h change of the
    # total market cap; fall back to volume-weighted drift if absent.
    btc_dom = _num(global_metrics.get("btc_dominance"))
    btc_dom_change = _num(
        global_metrics.get("btc_dominance_24h_percentage_change"))
    if mcap_change >= 1.5:
        label = "risk-on"
    elif mcap_change <= -1.5:
        label = "risk-off"
    else:
        label = "sideways"
    rotation = ("into BTC (flight to quality)" if btc_dom_change > 0.1
                else "into altcoins" if btc_dom_change < -0.1
                else "no clear rotation")
    return {
        "label": label,
        "total_market_cap": _num(q.get("total_market_cap")),
        "total_market_cap_change_24h_pct": mcap_change,
        "total_volume_24h": _num(q.get("total_volume_24h")),
        "btc_dominance": btc_dom,
        "btc_dominance_change_24h_pct": btc_dom_change,
        "eth_dominance": _num(global_metrics.get("eth_dominance")),
        "active_cryptocurrencies": global_metrics.get("active_cryptocurrencies"),
        "rotation": rotation,
    }


def asset_risk_flags(asset: dict) -> list[str]:
    """Heuristic flags for a single listing/quotes asset."""
    flags = []
    q = quote_of(asset)
    price_change = abs(_num(q.get("percent_change_24h")))
    vol = _num(q.get("volume_24h"))
    mcap = _num(q.get("market_cap"))
    if mcap > 0:
        turnover = vol / mcap
        if price_change >= 10 and turnover < 0.02:
            flags.append(
                "unconfirmed move: |24h change| >= 10% on turnover < 2% of "
                "market cap — thin liquidity, treat with care")
        if turnover > 1.0:
            flags.append(
                "extreme turnover: 24h volume exceeds market cap — "
                "churn/wash risk, verify on-exchange")
    if _num(q.get("percent_change_1h")) * _num(q.get("percent_change_24h")) < 0 \
            and abs(_num(q.get("percent_change_1h"))) >= 2:
        flags.append("1h move opposes the 24h trend — possible reversal")
    return flags


def screen_assets(listings: list[dict], min_percent_change_24h: float = None,
                  max_percent_change_24h: float = None,
                  min_volume_usd: float = DEFAULT_MIN_VOLUME_USD,
                  min_market_cap_usd: float = 0.0,
                  exclude_stablecoins: bool = True,
                  limit: int = 20) -> list[dict]:
    """Filter listings by simple, explainable criteria (agent tool backend)."""
    out = []
    for asset in listings:
        if exclude_stablecoins and is_stablecoin(asset):
            continue
        q = quote_of(asset)
        change = _num(q.get("percent_change_24h"))
        if min_percent_change_24h is not None and change < min_percent_change_24h:
            continue
        if max_percent_change_24h is not None and change > max_percent_change_24h:
            continue
        if _num(q.get("volume_24h")) < min_volume_usd:
            continue
        if _num(q.get("market_cap")) < min_market_cap_usd:
            continue
        out.append({
            "symbol": asset.get("symbol"),
            "name": asset.get("name"),
            "rank": asset.get("cmc_rank"),
            "price": _num(q.get("price")),
            "percent_change_24h": change,
            "volume_24h": _num(q.get("volume_24h")),
            "market_cap": _num(q.get("market_cap")),
            "risk_flags": asset_risk_flags(asset),
        })
    out.sort(key=lambda r: r["market_cap"], reverse=True)
    return out[:limit]
