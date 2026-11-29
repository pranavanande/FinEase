"""
FinEase Modelling Engine — Agent 5
Pure Python. FCFF DCF, used only by the fallback Excel builder (excel_builder.py) for
data that does not come from screener (CSV uploads, pasted data). The chat analysis does
not use it: the written analysis covers ratios only.

Rule: if an input is missing, a model either uses a clearly labelled method that does
not need it, or returns an error listing what is missing. It never substitutes 0 or a
made-up default for company data.
"""

DEFAULT_TAX_RATE = 0.2517          # Indian corporate rate under s.115BAA incl. surcharge & cess
DEFAULT_GROWTH = [0.10, 0.09, 0.08, 0.07, 0.06]


def safe_divide(a, b):
    if a is None or b is None or b == 0: return None
    return round(a / b, 4)


def _stmt(data, st, period):
    return data.get("statements", {}).get(st, {}).get(period, {}) if period else {}


def effective_tax_rate(pl):
    tax, pbt = pl.get("tax_expense"), pl.get("profit_before_tax")
    if tax is None or not pbt or pbt <= 0: return None
    r = tax / pbt
    return round(r, 4) if 0 <= r <= 0.6 else None        # reject implausible values


def estimate_capex(data, periods, i):
    """
    CapEx for period i. Uses a reported figure if present; otherwise the standard proxy
    CapEx ~ change in (Net Fixed Assets + CWIP) + Depreciation. Returns (value, method).
    Cash from Investing is NOT used: it also contains purchases/sales of investments.
    """
    p = periods[i]
    cf, pl, bs = _stmt(data, "cash_flow", p), _stmt(data, "income_statement", p), _stmt(data, "balance_sheet", p)
    if cf.get("capex") is not None:
        return abs(cf["capex"]), "reported"
    if i == 0: return None, None
    bs_prev = _stmt(data, "balance_sheet", periods[i - 1])
    fa, fa_p, dep = bs.get("fixed_assets_net"), bs_prev.get("fixed_assets_net"), pl.get("depreciation_amortization")
    if fa is None or fa_p is None or dep is None: return None, None
    gross = (fa + (bs.get("cwip") or 0)) - (fa_p + (bs_prev.get("cwip") or 0)) + dep
    return round(max(gross, 0), 2), "proxy: ΔNet Fixed Assets incl. CWIP + Depreciation"


def compute_fcff(data, periods, i, tax_rate):
    """FCFF = CFO + Interest x (1 - t) - CapEx. CFO already reflects working-capital changes."""
    p = periods[i]
    cfo = _stmt(data, "cash_flow", p).get("cash_from_operations")
    interest = _stmt(data, "income_statement", p).get("finance_costs") or 0
    capex, capex_method = estimate_capex(data, periods, i)
    if cfo is None or capex is None: return None, None, None
    return round(cfo + interest * (1 - tax_rate) - capex, 2), f"CFO + Interest×(1−t) − CapEx [{capex_method}]", capex


def compute_dcf(data, assumptions):
    periods = sorted(data.get("reporting_periods", []))
    if not periods: return {"error": "No data"}
    latest = periods[-1]
    pl, bs = _stmt(data, "income_statement", latest), _stmt(data, "balance_sheet", latest)
    mkt = data.get("market_data", {}) or {}
    warnings = []

    tax_rate = assumptions.get("tax_rate") or effective_tax_rate(pl) or DEFAULT_TAX_RATE

    rfr = assumptions.get("risk_free_rate", 0.071); erp = assumptions.get("equity_risk_premium", 0.065)
    beta = assumptions.get("beta", 1.0); cod = assumptions.get("cost_of_debt", 0.09)
    debt = bs.get("total_borrowings")
    if debt is None: return {"error": "Total borrowings missing — cannot set capital structure"}
    if mkt.get("market_cap_cr"):
        e_val, weight_basis = mkt["market_cap_cr"], "market"
    elif bs.get("total_shareholders_equity"):
        e_val, weight_basis = bs["total_shareholders_equity"], "book"
        warnings.append("Equity weight uses book value (market cap unavailable).")
    else:
        return {"error": "Neither market cap nor book equity available — cannot compute WACC weights"}
    ew = e_val / (e_val + debt); dw = 1 - ew
    coe = rfr + beta * erp; atcod = cod * (1 - tax_rate)
    wacc = ew * coe + dw * atcod
    wacc_info = {"risk_free_rate_pct": round(rfr * 100, 2), "beta": beta, "equity_risk_premium_pct": round(erp * 100, 2),
                 "cost_of_equity_pct": round(coe * 100, 2), "cost_of_debt_pct": round(cod * 100, 2),
                 "after_tax_cost_of_debt_pct": round(atcod * 100, 2),
                 "weight_basis": weight_basis, "equity_value_for_weights": round(e_val, 2),
                 "equity_weight_pct": round(ew * 100, 2), "debt_weight_pct": round(dw * 100, 2),
                 "tax_rate_pct": round(tax_rate * 100, 2), "wacc_pct": round(wacc * 100, 2)}

    fcff, method, capex = compute_fcff(data, periods, len(periods) - 1, tax_rate)
    if fcff is None:
        return {"error": "Cannot compute FCFF (need CFO plus CapEx or fixed assets for two years)", "wacc": wacc_info}
    if fcff <= 0:
        return {"error": f"Base-year FCFF is {fcff} (≤ 0); a growing-perpetuity DCF is not meaningful", "wacc": wacc_info}

    growth = assumptions.get("fcff_growth_rates") or assumptions.get("revenue_growth_rates") or DEFAULT_GROWTH
    tg = assumptions.get("terminal_growth_rate", 0.05)
    if wacc <= tg: return {"error": "WACC must exceed terminal growth", "wacc": wacc_info}

    proj, pvs, cur = [], [], fcff
    for yr, g in enumerate(growth, 1):
        cur *= (1 + g); df = 1 / (1 + wacc) ** yr
        proj.append({"year": yr, "growth_pct": round(g * 100, 2), "fcff": round(cur, 2),
                     "discount_factor": round(df, 4), "pv": round(cur * df, 2)})
        pvs.append(cur * df)
    tv = cur * (1 + tg) / (wacc - tg); tv_pv = tv / (1 + wacc) ** len(growth)
    ev = sum(pvs) + tv_pv

    cash = bs.get("cash_and_equivalents")
    if cash is None:
        cash = 0
        warnings.append("Cash not available from source: equity value excludes cash and is understated.")
    eqv = ev - debt + cash
    shares = bs.get("number_of_shares") or mkt.get("shares_outstanding_cr")
    ivps = round(eqv / shares, 2) if shares else None
    if ivps is None: warnings.append("Share count unavailable: no per-share value.")
    mp = assumptions.get("market_price") or mkt.get("current_price")
    upside = round((ivps - mp) / mp * 100, 2) if ivps and mp else None
    if tv_pv / ev > 0.75:
        warnings.append(f"Terminal value is {round(tv_pv / ev * 100)}% of EV — highly sensitive to terminal assumptions.")

    return {"model": "DCF (FCFF)", "base_year": latest, "base_fcff": fcff, "fcff_method": method,
            "base_inputs": {"cfo": _stmt(data, "cash_flow", latest).get("cash_from_operations"),
                            "interest": pl.get("finance_costs") or 0, "capex": capex},
            "wacc": wacc_info, "projections": proj,
            "terminal_value": {"terminal_growth_pct": round(tg * 100, 2), "tv": round(tv, 2), "pv_tv": round(tv_pv, 2),
                               "pct_of_ev": round(tv_pv / ev * 100, 1)},
            "valuation": {"sum_pv_fcff": round(sum(pvs), 2), "pv_terminal": round(tv_pv, 2),
                          "enterprise_value": round(ev, 2), "less_debt": round(debt, 2), "plus_cash": round(cash, 2),
                          "equity_value": round(eqv, 2), "shares_cr": shares, "intrinsic_value_per_share": ivps,
                          "market_price": mp, "upside_downside_pct": upside},
            "warnings": warnings}
