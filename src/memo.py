"""Render the due-diligence memo (Markdown). Every figure is printed with its
source tag; missing data is listed under Data gaps, never filled in."""

from __future__ import annotations


def fmt_usd(v: float) -> str:
    if v is None:
        return "n/a"
    if v >= 1000:
        return f"${v:,.0f}"
    if v >= 1:
        return f"${v:,.2f}"
    s = f"{v:.10f}".rstrip("0").rstrip(".")
    return f"${s}"


def fmt_pct(v: float) -> str:
    return "n/a" if v is None else f"{v:+.1f}%"


def fmt_num(v: float) -> str:
    return "n/a" if v is None else f"{v:,.0f}"


def render(a: dict) -> str:
    m = a["metrics"]

    def line(label, key, fmt=fmt_usd):
        if key not in m:
            return f"- **{label}:** unavailable"
        v, src = m[key]
        return f"- **{label}:** {fmt(v)}  ·  src: {src}"

    out = []
    out.append(f"# Due-diligence memo — {a['name']} ({a['symbol']})")
    out.append("")
    out.append(f"- **Verdict: {a['verdict']}**")
    out.append(f"- Fetched: {a['fetched_at']} (UTC)")
    if a.get("mint"):
        out.append(f"- Solana mint: `{a['mint']}`")
    if a["categories"]:
        out.append(f"- Categories: {', '.join(a['categories'])}")
    out.append("")
    out.append("## Market snapshot")
    out.append(line("Price", "price_usd"))
    out.append(line("Market cap", "market_cap_usd"))
    out.append(line("Fully diluted valuation", "fdv_usd"))
    out.append(line("24h volume", "volume_24h_usd"))
    out.append(line("Circulating supply", "circ_supply", fmt_num))
    out.append(line("Total supply", "total_supply", fmt_num))
    if "volume_mcap_ratio" in m:
        v, src = m["volume_mcap_ratio"]
        out.append(f"- **Volume / market cap:** {v:.2f}  ·  src: {src}")
    out.append("")
    out.append("## Price history (90d)")
    for d in (7, 30, 90):
        out.append(line(f"Change {d}d", f"change_{d}d_pct", fmt_pct))
    out.append(line("Distance from ATH", "ath_change_pct", fmt_pct))
    out.append(line("Daily volatility", "volatility_daily_pct",
                    lambda v: f"{v:.1f}%"))
    out.append("")
    out.append("## Liquidity — Solana DEX pools")
    if a["pools"]:
        out.append(line("Top-pool reserve (summed)", "dex_reserve_top_pools_usd"))
        out.append(line("Largest pool share", "top_pool_share_pct",
                        lambda v: f"{v:.0f}%"))
        out.append("")
        out.append("| Pool | Reserve | 24h volume |")
        out.append("|---|---|---|")
        for p in a["pools"][:5]:
            out.append(f"| {p['name']} | {fmt_usd(p['reserve_usd'])} | "
                       f"{fmt_usd(p['volume_24h_usd'])} |")
        out.append("")
        out.append("Pool data src: GET /networks/solana/tokens/{mint}/pools "
                   "(Coingecko Onchain / GeckoTerminal)")
    else:
        out.append("- unavailable (no Solana pool data returned)")
    out.append("")
    out.append("## Holder concentration")
    if "top10_holder_share_pct" in m:
        v, src = m["top10_holder_share_pct"]
        out.append(f"- **Top 10 holders:** {v:.1f}% of supply  ·  src: {src}")
    else:
        out.append("- unavailable on the free public tier (holder endpoint needs "
                   "Analyst/Pro onchain access) — not estimated")
    out.append("")
    out.append("## Risk flags")
    if a["flags"]:
        for key, text in a["flags"]:
            out.append(f"- ⚠️ **{key}:** {text}")
    else:
        out.append("- None fired.")
    out.append("")
    out.append("## Same-category comparables")
    if a["comparables"]:
        out.append("| Token | Market cap | 30d change |")
        out.append("|---|---|---|")
        for c in a["comparables"]:
            out.append(f"| {c['name']} ({c['symbol']}) | "
                       f"{fmt_usd(c['market_cap_usd'])} | {fmt_pct(c['change_30d_pct'])} |")
        out.append("")
        out.append("Comparables src: GET /coins/markets?category=… (Coingecko)")
    else:
        out.append("- unavailable")
    out.append("")
    out.append("## Sources & data gaps")
    out.append("Endpoints used:")
    for s in a["sources"]:
        out.append(f"- {s}")
    if a["gaps"]:
        out.append("")
        out.append("Data gaps (reported, not filled in):")
        for g in a["gaps"]:
            out.append(f"- {g}")
    out.append("")
    out.append("_Data: Coingecko API + Coingecko Onchain (GeckoTerminal). "
               "Attribution per the Coingecko attribution guide. "
               "Research only — not financial advice._")
    out.append("")
    return "\n".join(out)
