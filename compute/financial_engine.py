"""
FinEase Ratio Engine — Agent 4
Pure Python. No LLM. Computes the ratios, year-on-year changes and trend flags that
the written analysis is allowed to talk about.

Definitions are the same as the Excel workbook's Ratios sheet, so the chat and the
workbook never show two different values for the same ratio:
  - EBITDA            = screener 'Operating Profit' (revenue − operating expenses)
  - EBIT              = PBT + finance costs (includes other income), used for ROCE and coverage
  - ROE, ROA, asset turnover use the AVERAGE of opening and closing balances
  - Working-capital days, D/E, ROCE use YEAR-END balances (as screener does)
"""
from typing import Optional

DAYS_IN_YEAR = 365


def safe_divide(a: Optional[float], b: Optional[float], as_pct=False) -> Optional[float]:
    if a is None or b is None or b == 0: return None
    r = a / b
    return round(r * 100, 2) if as_pct else round(r, 2)


def safe_avg(curr, prev):
    if curr is None: return None
    if prev is None: return curr
    return (curr + prev) / 2


def yoy_growth(curr, prev):
    if curr is None or prev is None or prev == 0: return None
    return round(((curr - prev) / abs(prev)) * 100, 2)


def _ebitda(pl, is_financial=False):
    if pl.get("ebitda") is not None: return pl["ebitda"]
    if is_financial: return None                      # banks: 'revenue − expenses' is not EBITDA
    rev, opex = pl.get("revenue_from_operations"), pl.get("operating_expenses") or pl.get("total_expenses")
    return rev - opex if rev is not None and opex is not None else None


def _ebit(pl):
    pbt, fc = pl.get("profit_before_tax"), pl.get("finance_costs")
    if pbt is not None and fc is not None: return pbt + fc
    return pl.get("ebit")


def _days(balance, flow):
    if balance is None or not flow: return None
    return round(balance / flow * DAYS_IN_YEAR, 1)


def compute_ratios(bs, pl, cf=None, bs_prev=None, is_financial=False):
    cf = cf or {}
    rev = pl.get("revenue_from_operations")
    cogs = pl.get("cost_of_materials_cogs") or None          # 0 = not reported (e.g. IT services)
    pat = pl.get("profit_after_tax")
    fc = pl.get("finance_costs")
    ebitda = _ebitda(pl, is_financial)
    ebit = _ebit(pl)

    ta = bs.get("total_assets"); ca = bs.get("current_assets"); cl_ = bs.get("current_liabilities")
    inv = bs.get("inventories"); eq = bs.get("total_shareholders_equity"); debt = bs.get("total_borrowings")
    rec = bs.get("trade_receivables"); pay = bs.get("trade_payables"); cash = bs.get("cash_and_equivalents")
    invest = bs.get("investments"); fa = bs.get("fixed_assets_net"); shares = bs.get("number_of_shares")

    pe = bs_prev.get("total_shareholders_equity") if bs_prev else None
    pa = bs_prev.get("total_assets") if bs_prev else None
    ae, aa = safe_avg(eq, pe), safe_avg(ta, pa)

    gp = (rev - cogs) if rev is not None and cogs is not None else None
    ce = (eq + debt) if eq is not None and debt is not None else None
    net_debt = (debt - (cash or 0) - (invest or 0)) if debt is not None and cash is not None else None
    inv_d, rec_d, pay_d = _days(inv, cogs), _days(rec, rev), _days(pay, cogs)
    ccc = round(inv_d + rec_d - pay_d, 1) if None not in (inv_d, rec_d, pay_d) else None
    cfo = cf.get("cash_from_operations"); capex = cf.get("capex")
    # screener reports capex as a negative outflow, the CSV parser as a positive number: use its size
    fcf = round(cfo - abs(capex), 2) if cfo is not None and capex is not None else None
    div = cf.get("dividends_paid")
    quick_num = (ca - inv) if ca is not None and inv is not None else None

    R = lambda v, f, i: {"value": v, "formula": f, "inputs": i}
    return {
        "profitability": {
            "gross_margin_pct": R(safe_divide(gp, rev, True), "(Revenue − COGS) ÷ Revenue × 100", {"revenue": rev, "cogs": cogs}),
            "ebitda_margin_pct": R(safe_divide(ebitda, rev, True), "EBITDA (screener Operating Profit) ÷ Revenue × 100", {"ebitda": ebitda, "revenue": rev}),
            "net_profit_margin_pct": R(safe_divide(pat, rev, True), "Net profit ÷ Revenue × 100", {"pat": pat, "revenue": rev}),
            "return_on_equity_pct": R(safe_divide(pat, ae, True), "Net profit ÷ Average equity × 100", {"pat": pat, "avg_equity": ae}),
            "return_on_assets_pct": R(safe_divide(pat, aa, True), "Net profit ÷ Average total assets × 100", {"pat": pat, "avg_assets": aa}),
            "return_on_capital_employed_pct": R(safe_divide(ebit, ce, True), "(PBT + finance costs) ÷ (Equity + Borrowings) × 100", {"ebit": ebit, "capital_employed": ce}),
        },
        "leverage": {
            "debt_to_equity": R(safe_divide(debt, eq), "Borrowings ÷ Equity", {"debt": debt, "equity": eq}),
            "net_debt_to_ebitda": R(safe_divide(net_debt, ebitda), "(Borrowings − cash − investments) ÷ EBITDA; negative = net cash", {"net_debt": net_debt, "ebitda": ebitda}),
            "interest_coverage": R(safe_divide(ebit, fc), "(PBT + finance costs) ÷ Finance costs", {"ebit": ebit, "fc": fc}),
        },
        "efficiency": {
            "asset_turnover": R(safe_divide(rev, aa), "Revenue ÷ Average total assets", {"rev": rev, "avg_assets": aa}),
            "fixed_asset_turnover": R(safe_divide(rev, fa), "Revenue ÷ Net fixed assets", {"rev": rev, "fa": fa}),
            "inventory_days": R(inv_d, "Inventory ÷ COGS × 365", {"inv": inv, "cogs": cogs}),
            "receivable_days": R(rec_d, "Receivables ÷ Revenue × 365", {"rec": rec, "rev": rev}),
            "payable_days": R(pay_d, "Payables ÷ COGS × 365", {"pay": pay, "cogs": cogs}),
            "cash_conversion_cycle_days": R(ccc, "Inventory days + Receivable days − Payable days", {}),
        },
        "cash_flow": {
            "cfo_to_ebitda_pct": R(safe_divide(cfo, ebitda, True), "Cash from operations ÷ EBITDA × 100", {"cfo": cfo, "ebitda": ebitda}),
            "free_cash_flow": R(fcf, "Cash from operations − Capex (₹ Cr)", {"cfo": cfo, "capex": capex}),
            "dividend_payout_pct": R(safe_divide(-div if div is not None else None, pat, True) if pat and pat > 0 else None,
                                     "Dividends paid ÷ Net profit × 100", {"dividends": div, "pat": pat}),
        },
        "liquidity": {
            "current_ratio": R(safe_divide(ca, cl_), "Current assets ÷ Current liabilities", {"ca": ca, "cl": cl_}),
            "quick_ratio": R(safe_divide(quick_num, cl_), "(Current assets − Inventory) ÷ Current liabilities", {"ca": ca, "inv": inv, "cl": cl_}),
        },
        "per_share": {
            "eps": R(pl.get("eps_basic"), "As reported", {}),
            "book_value_per_share": R(safe_divide(eq, shares), "Equity ÷ Shares outstanding", {"eq": eq, "shares": shares}),
        },
    }


TRACK = {
    "income_statement": [("revenue_from_operations", "Revenue"), ("ebitda", "EBITDA"),
                         ("cost_of_materials_cogs", "Raw material / COGS"), ("employee_benefit_expense", "Employee cost"),
                         ("other_expenses", "Other expenses"), ("other_income", "Other income"),
                         ("depreciation_amortization", "Depreciation"), ("finance_costs", "Finance costs"),
                         ("profit_before_tax", "Profit before tax"), ("profit_after_tax", "Net profit")],
    "balance_sheet": [("total_assets", "Total assets"), ("total_shareholders_equity", "Equity"),
                      ("total_borrowings", "Borrowings"), ("inventories", "Inventories"),
                      ("trade_receivables", "Trade receivables"), ("trade_payables", "Trade payables"),
                      ("cash_and_equivalents", "Cash & equivalents")],
    "cash_flow": [("cash_from_operations", "Cash from operations"), ("capex", "Capex (outflow)"),
                  ("cash_from_investing", "Cash from investing"), ("cash_from_financing", "Cash from financing")],
}


def compute_trends(data):
    periods = sorted(data.get("reporting_periods", []))
    if len(periods) < 2: return {"note": "Need 2+ periods for trends."}
    stmts = data.get("statements", {})
    trends = {"period_comparisons": [], "significant_changes": []}
    for i in range(1, len(periods)):
        cur_p, prev_p = periods[i], periods[i - 1]
        comp = {"current": cur_p, "previous": prev_p, "growth_metrics": {}}
        for st, items in TRACK.items():
            cs = stmts.get(st, {}).get(cur_p, {}); ps = stmts.get(st, {}).get(prev_p, {})
            for fk, dn in items:
                cv, pv = cs.get(fk), ps.get(fk)
                if fk == "ebitda": cv, pv = _ebitda(cs, data.get("is_financial")), _ebitda(ps, data.get("is_financial"))
                if fk == "capex": cv, pv = (abs(cv) if cv is not None else None), (abs(pv) if pv is not None else None)
                g = yoy_growth(cv, pv)
                comp["growth_metrics"][dn] = {"current_value": cv, "previous_value": pv, "yoy_growth_pct": g}
                if g is not None and abs(g) > 20:
                    trends["significant_changes"].append({"item": dn, "period": f"{prev_p} → {cur_p}",
                        "change_pct": g, "direction": "increased" if g > 0 else "decreased",
                        "flag": "SIGNIFICANT" if abs(g) > 50 else "NOTABLE"})
        trends["period_comparisons"].append(comp)
    return trends


def run_full_computation(data):
    periods = sorted(data.get("reporting_periods", [])); stmts = data.get("statements", {})
    fin = bool(data.get("is_financial"))
    all_ratios = {}
    for i, p in enumerate(periods):
        bs = stmts.get("balance_sheet", {}).get(p, {}); pl = stmts.get("income_statement", {}).get(p, {})
        cf = stmts.get("cash_flow", {}).get(p, {})
        bp = stmts.get("balance_sheet", {}).get(periods[i - 1], {}) if i > 0 else None
        all_ratios[p] = compute_ratios(bs, pl, cf, bp, fin)
    return {"company_name": data.get("company_name"), "currency_unit": data.get("currency_unit"),
            "periods_analysed": periods, "ratios_by_period": all_ratios, "trends": compute_trends(data),
            "dupont": compute_dupont(data)}


def compute_dupont(data):
    """ROE = Net margin × Asset turnover × Equity multiplier, all on AVERAGE balances, so the
    product equals the ROE in the ratio table exactly."""
    periods = sorted(data.get("reporting_periods", [])); S = data.get("statements", {})
    out = {}
    for i, p in enumerate(periods):
        pl = S.get("income_statement", {}).get(p, {}); bs = S.get("balance_sheet", {}).get(p, {})
        bp = S.get("balance_sheet", {}).get(periods[i - 1], {}) if i > 0 else {}
        rev, pat = pl.get("revenue_from_operations"), pl.get("profit_after_tax")
        aa = safe_avg(bs.get("total_assets"), bp.get("total_assets"))
        ae = safe_avg(bs.get("total_shareholders_equity"), bp.get("total_shareholders_equity"))
        if None in (rev, pat, aa, ae) or 0 in (rev, aa, ae):
            out[p] = None; continue
        npm, at, em = pat / rev, rev / aa, aa / ae
        out[p] = {"net_margin_pct": round(npm * 100, 2), "asset_turnover": round(at, 2),
                  "equity_multiplier": round(em, 2), "roe_pct": round(npm * at * em * 100, 2)}
    return out


CATEGORY_LABELS = {"profitability": "PROFITABILITY", "leverage": "LEVERAGE / SOLVENCY",
                   "efficiency": "EFFICIENCY / WORKING CAPITAL", "cash_flow": "CASH FLOW",
                   "liquidity": "LIQUIDITY", "per_share": "PER SHARE"}
RATIO_LABELS = {
    "gross_margin_pct": "Gross margin (%)", "ebitda_margin_pct": "EBITDA margin (%)",
    "net_profit_margin_pct": "Net profit margin (%)", "return_on_equity_pct": "Return on equity (%)",
    "return_on_assets_pct": "Return on assets (%)", "return_on_capital_employed_pct": "ROCE (%)",
    "debt_to_equity": "Debt / equity (x)", "net_debt_to_ebitda": "Net debt / EBITDA (x)",
    "interest_coverage": "Interest coverage (x)", "asset_turnover": "Asset turnover (x)",
    "fixed_asset_turnover": "Fixed asset turnover (x)", "inventory_days": "Inventory days",
    "receivable_days": "Receivable days", "payable_days": "Payable days",
    "cash_conversion_cycle_days": "Cash conversion cycle (days)", "cfo_to_ebitda_pct": "CFO / EBITDA (%)",
    "free_cash_flow": "Free cash flow (₹ Cr)", "dividend_payout_pct": "Dividend payout (%)",
    "current_ratio": "Current ratio (x)", "quick_ratio": "Quick ratio (x)",
    "eps": "EPS (₹)", "book_value_per_share": "Book value per share (₹)",
}


def ratios_to_table(rbp):
    """Plain-text table. Rows with no value in any year are left out and listed once at the end."""
    periods = sorted(rbp.keys())
    lines = [f"{'Ratio':<34} " + " ".join(f"{p:>10}" for p in periods)]
    lines.append("-" * (34 + 11 * len(periods)))
    skipped = []
    for cat, label in CATEGORY_LABELS.items():
        rows = []
        for rk in rbp[periods[0]].get(cat, {}):
            vals = [rbp[p].get(cat, {}).get(rk, {}).get("value") for p in periods]
            name = RATIO_LABELS.get(rk, rk)
            if all(v is None for v in vals):
                skipped.append(name); continue
            rows.append(f"  {name:<32} " + " ".join(f"{v:>10,.2f}" if v is not None else f"{'N/A':>10}" for v in vals))
        if rows:
            lines.append(f"\n  {label}"); lines.extend(rows)
    if skipped:
        lines.append(f"\n  Not available from the source data: {', '.join(skipped)}")
    return "\n".join(lines)
