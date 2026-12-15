"""Pure analysis: raw API payloads in, metrics + flags + verdict out.

No I/O, no clocks except the fetch timestamp handed in — the same bundle always
produces the same analysis, so any memo can be re-derived from its saved raw
snapshot (the token-radar reproducibility rule).

Every metric is a (value, source_tag) pair: the memo prints the tag next to the
figure, and anything missing becomes an explicit gap, never an estimate.
"""

from __future__ import annotations

import math
import statistics

SEVERE_FLAGS = {"thin_liquidity", "single_pool", "holder_concentration"}


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v) or v > 1e15:  # guard absurd API strings
        return None
    return v


def _pct_change(prices: list[list[float]], days: int):
    """% change from the last point at or before (end - days) to the last point."""
    if not prices:
        return None
    end_ts, end_px = prices[-1]
    target = end_ts - days * 86_400_000
    start_px = None
    for ts, px in prices:
        if ts <= target:
            start_px = px
        else:
            break
    if start_px is None:
        # chart window may start a hair inside the requested range; accept the
        # earliest point if it is within 2 days of the target
        first_ts, first_px = prices[0]
        if 0 <= first_ts - target <= 2 * 86_400_000:
            start_px = first_px
    if start_px is None or start_px == 0:
        return None
    return (end_px / start_px - 1.0) * 100.0


def _daily_volatility(prices: list[list[float]]):
    """Stdev of daily log returns (%), using the last close per UTC day."""
    by_day: dict[int, float] = {}
    for ts, px in prices:
        by_day[int(ts // 86_400_000)] = px
    closes = [by_day[d] for d in sorted(by_day)]
    if len(closes) < 8:
        return None
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    if len(rets) < 7:
        return None
    return statistics.pstdev(rets) * 100.0


def analyze(bundle: dict) -> dict:
    coin = bundle["coin"]
    md = coin.get("market_data") or {}
    usd = lambda k: _num((md.get(k) or {}).get("usd"))  # noqa: E731

    metrics: dict[str, tuple] = {}
    gaps: list[str] = []

    def put(key, value, source):
        if value is None:
            gaps.append(key)
        else:
            metrics[key] = (value, source)

    put("price_usd", usd("current_price"), "GET /coins/{id}")
    put("market_cap_usd", usd("market_cap"), "GET /coins/{id}")
    put("fdv_usd", usd("fully_diluted_valuation"), "GET /coins/{id}")
    put("volume_24h_usd", usd("total_volume"), "GET /coins/{id}")
    put("ath_change_pct", _num(md.get("ath_change_percentage", {}).get("usd")),
        "GET /coins/{id}")
    put("circ_supply", _num(md.get("circulating_supply")), "GET /coins/{id}")
    put("total_supply", _num(md.get("total_supply")), "GET /coins/{id}")

    chart = (bundle.get("chart") or {}).get("prices") or []
    for d in (7, 30, 90):
        put(f"change_{d}d_pct", _pct_change(chart, d),
            "GET /coins/{id}/market_chart?days=90")
    put("volatility_daily_pct", _daily_volatility(chart),
        "GET /coins/{id}/market_chart?days=90")

    mcap = metrics.get("market_cap_usd", (None,))[0]
    vol24 = metrics.get("volume_24h_usd", (None,))[0]
    if mcap and vol24 is not None:
        metrics["volume_mcap_ratio"] = (vol24 / mcap, "derived: volume_24h / market_cap")

    # --- Solana onchain liquidity from pools (reserve summed over top pools) ---
    pools = ((bundle.get("gt_pools") or {}).get("data")) or []
    pool_rows = []
    total_reserve = 0.0
    for p in pools[:10]:
        a = p.get("attributes") or {}
        reserve = _num(a.get("reserve_in_usd"))
        if reserve is None:
            continue
        total_reserve += reserve
        pool_rows.append({
            "name": a.get("name"),
            "dex": ((p.get("relationships") or {}).get("dex") or {}).get("data", {}).get("id"),
            "reserve_usd": reserve,
            "volume_24h_usd": _num(((a.get("volume_usd") or {}).get("h24"))),
        })
    pool_rows.sort(key=lambda r: r["reserve_usd"], reverse=True)
    if pool_rows:
        metrics["dex_reserve_top_pools_usd"] = (
            total_reserve, "GET /networks/solana/tokens/{mint}/pools (sum of top pools)")
        top_share = pool_rows[0]["reserve_usd"] / total_reserve * 100.0
        metrics["top_pool_share_pct"] = (
            top_share, "derived: largest pool / summed top-pool reserve")
    else:
        gaps.append("dex_liquidity")

    # --- Holder concentration (only if the data actually came back) ---
    holders = bundle.get("gt_holders")
    top10_share = None
    if holders and holders.get("data"):
        data = holders["data"]
        # Pro onchain shape: data.attributes.holders[]; public shape: data[]
        if isinstance(data, dict):
            rows = (data.get("attributes") or {}).get("holders") or []
        else:
            rows = data
        pcts = []
        for h in rows[:10]:
            a = h.get("attributes") or h
            pct = _num(a.get("percentage"))
            if pct is not None:
                pcts.append(pct)
        if pcts:
            top10_share = sum(pcts)
    if top10_share is not None:
        metrics["top10_holder_share_pct"] = (
            top10_share, "GET /networks/solana/tokens/{mint}/top_holders")
    else:
        gaps.append("holder_concentration (requires Analyst/Pro onchain access; "
                    "free public tier answers 401)")

    # --- Comparables ---
    comparables = []
    for c in (bundle.get("category_markets") or []):
        if c.get("id") == coin.get("id"):
            continue
        comparables.append({
            "name": c.get("name"), "symbol": (c.get("symbol") or "").upper(),
            "market_cap_usd": _num(c.get("market_cap")),
            "change_30d_pct": _num(c.get("price_change_percentage_30d_in_currency")),
        })
        if len(comparables) >= 5:
            break
    if not comparables:
        gaps.append("category_comparables")

    # --- Rule-based flags (each cites its figures) ---
    flags = []
    fdv = metrics.get("fdv_usd", (None,))[0]
    if fdv and mcap and mcap > 0 and fdv / mcap > 3:
        flags.append(("unlock_overhang",
                      f"FDV is {fdv / mcap:.1f}x market cap — large supply overhang"))
    if total_reserve and total_reserve < 100_000:
        flags.append(("thin_liquidity",
                      f"Top-pool DEX reserve sums to only ${total_reserve:,.0f}"))
    ts = metrics.get("top_pool_share_pct", (None,))[0]
    if ts is not None and ts > 70:
        flags.append(("single_pool",
                      f"Largest pool holds {ts:.0f}% of top-pool liquidity"))
    vmr = metrics.get("volume_mcap_ratio", (None,))[0]
    if vmr is not None and vmr > 1:
        flags.append(("volume_anomaly",
                      f"24h volume is {vmr:.1f}x market cap (churn / wash risk)"))
    dv = metrics.get("volatility_daily_pct", (None,))[0]
    if dv is not None and dv > 8:
        flags.append(("extreme_volatility",
                      f"Daily volatility {dv:.1f}% over the last 90 days"))
    athc = metrics.get("ath_change_pct", (None,))[0]
    if athc is not None and athc < -80:
        flags.append(("far_from_ath", f"Down {abs(athc):.0f}% from all-time high"))
    if top10_share is not None and top10_share > 50:
        flags.append(("holder_concentration",
                      f"Top 10 holders control {top10_share:.0f}% of supply"))

    severe = sum(1 for k, _ in flags if k in SEVERE_FLAGS)
    if severe >= 2 or len(flags) >= 4:
        verdict = "AVOID"
    elif flags:
        verdict = "WATCH"
    else:
        verdict = "PASS"

    return {
        "coin_id": coin.get("id"), "name": coin.get("name"),
        "symbol": (coin.get("symbol") or "").upper(),
        "categories": coin.get("categories") or [],
        "mint": bundle.get("mint"),
        "metrics": metrics, "pools": pool_rows, "comparables": comparables,
        "flags": flags, "verdict": verdict, "gaps": gaps,
        "fetched_at": bundle["fetched_at"], "sources": bundle["sources"],
    }
