"""
FinEase Sector Benchmark — deterministic.
Compares the latest ratios with indicative sector ranges. No LLM: the verdicts are
computed here, so they cannot be mis-stated.

The ranges are FinEase's indicative bands for large listed Indian companies, set for
this study. They are rules of thumb, not an official industry benchmark: say so
wherever they are shown.
"""

# sector -> ratio key -> (low, high)
SECTOR_RANGES = {
    "FMCG":        {"net_profit_margin_pct": (12, 18), "return_on_equity_pct": (25, 40), "debt_to_equity": (0, 0.2)},
    "IT Services": {"net_profit_margin_pct": (15, 22), "return_on_equity_pct": (25, 35), "debt_to_equity": (0, 0.1)},
    "Pharma":      {"net_profit_margin_pct": (12, 20), "return_on_equity_pct": (12, 20), "debt_to_equity": (0.1, 0.5)},
    "Auto":        {"net_profit_margin_pct": (5, 10), "return_on_equity_pct": (10, 18), "debt_to_equity": (0.3, 0.8)},
    "Cement":      {"net_profit_margin_pct": (8, 15), "return_on_equity_pct": (10, 18), "debt_to_equity": (0.3, 1.0)},
    "Metals":      {"net_profit_margin_pct": (5, 12), "return_on_equity_pct": (10, 18), "debt_to_equity": (0.3, 1.0)},
}
LABELS = {"net_profit_margin_pct": ("Net profit margin", "%", "profitability"),
          "return_on_equity_pct": ("Return on equity", "%", "profitability"),
          "debt_to_equity": ("Debt / equity", "x", "leverage")}
LOWER_IS_BETTER = {"debt_to_equity"}


def run_benchmark(computation, sector):
    periods = computation.get("periods_analysed", [])
    if not periods: return {"error": "No ratios computed."}
    if sector not in SECTOR_RANGES:
        return {"error": f"No benchmark ranges for '{sector}'. Available: {', '.join(SECTOR_RANGES)}."}
    latest = periods[-1]
    r = computation["ratios_by_period"][latest]
    rows = []
    for key, (lo, hi) in SECTOR_RANGES[sector].items():
        name, unit, cat = LABELS[key]
        v = r.get(cat, {}).get(key, {}).get("value")
        if v is None: verdict = "N/A"
        elif v < lo: verdict = "Below range"
        elif v > hi: verdict = "Above range"
        else: verdict = "Within range"
        good = None
        if verdict in ("Below range", "Above range"):
            better_if_low = key in LOWER_IS_BETTER
            good = (verdict == "Below range") == better_if_low
        rows.append({"ratio": name, "value": v, "unit": unit, "low": lo, "high": hi, "verdict": verdict,
                     "favourable": good})
    return {"sector": sector, "period": latest, "rows": rows}


def format_benchmark(b):
    if b.get("error"): return b["error"]
    L = [f"**Sector comparison: {b['sector']} ({b['period']})**", "",
         "| Ratio | Company | Indicative range | Verdict |", "|---|---|---|---|"]
    for x in b["rows"]:
        val = "N/A" if x["value"] is None else f"{x['value']}{x['unit'] if x['unit'] == '%' else 'x'}"
        rng = f"{x['low']}–{x['high']}{x['unit'] if x['unit'] == '%' else 'x'}"
        tag = "" if x["favourable"] is None else (" (favourable)" if x["favourable"] else " (unfavourable)")
        L.append(f"| {x['ratio']} | {val} | {rng} | {x['verdict']}{tag} |")
    L += ["", "*Ranges are FinEase's indicative bands for large listed Indian companies, not an official benchmark.*"]
    return "\n".join(L)
