"""
FinEase Ratio Engine — Agent 4
Pure Python. No LLM. Computes 20+ financial ratios, YoY growth, trend flags.
"""
import json, sys
from typing import Optional


def safe_divide(a: Optional[float], b: Optional[float], as_pct=False) -> Optional[float]:
    if a is None or b is None or b == 0: return None
    r = a / b
    return round(r * 100, 2) if as_pct else round(r, 4)

def safe_avg(curr, prev):
    if curr is None: return None
    if prev is None: return curr
    return (curr + prev) / 2

def yoy_growth(curr, prev):
    if curr is None or prev is None or prev == 0: return None
    return round(((curr - prev) / abs(prev)) * 100, 2)


def compute_ratios(bs, pl, bs_prev=None, pl_prev=None):
    rev = pl.get("revenue_from_operations")
    cogs = pl.get("cost_of_materials_cogs")
    pat = pl.get("profit_after_tax")
    pbt = pl.get("profit_before_tax")
    fc = pl.get("finance_costs")
    dep = pl.get("depreciation_amortization")

    ebit = pl.get("ebit")
    if ebit is None and pbt is not None and fc is not None:
        ebit = pbt + fc

    ta = bs.get("total_assets"); ca = bs.get("current_assets")
    cl_ = bs.get("current_liabilities"); inv = bs.get("inventories")
    eq = bs.get("total_shareholders_equity"); debt = bs.get("total_borrowings")
    rec = bs.get("trade_receivables"); pay = bs.get("trade_payables")
    shares = bs.get("number_of_shares")

    pe = bs_prev.get("total_shareholders_equity") if bs_prev else None
    pa = bs_prev.get("total_assets") if bs_prev else None
    pi = bs_prev.get("inventories") if bs_prev else None
    pr = bs_prev.get("trade_receivables") if bs_prev else None
    pp = bs_prev.get("trade_payables") if bs_prev else None

    ae = safe_avg(eq, pe); aa = safe_avg(ta, pa)
    ai = safe_avg(inv, pi); ar = safe_avg(rec, pr); ap = safe_avg(pay, pp)

    ce = (ta - cl_) if ta and cl_ else None
    gp = (rev - cogs) if rev and cogs else None

    return {
        "profitability": {
            "gross_profit_margin_pct": {"value": safe_divide(gp, rev, True), "formula": "(Revenue - COGS) / Revenue x 100", "inputs": {"revenue": rev, "cogs": cogs}},
            "operating_profit_margin_pct": {"value": safe_divide(ebit, rev, True), "formula": "EBIT / Revenue x 100", "inputs": {"ebit": ebit, "revenue": rev}},
            "net_profit_margin_pct": {"value": safe_divide(pat, rev, True), "formula": "PAT / Revenue x 100", "inputs": {"pat": pat, "revenue": rev}},
            "return_on_equity_pct": {"value": safe_divide(pat, ae, True), "formula": "PAT / Avg Equity x 100", "inputs": {"pat": pat, "avg_equity": ae}},
            "return_on_assets_pct": {"value": safe_divide(pat, aa, True), "formula": "PAT / Avg Assets x 100", "inputs": {"pat": pat, "avg_assets": aa}},
            "return_on_capital_employed_pct": {"value": safe_divide(ebit, ce, True), "formula": "EBIT / Capital Employed x 100", "inputs": {"ebit": ebit, "capital_employed": ce}},
        },
        "liquidity": {
            "current_ratio": {"value": safe_divide(ca, cl_), "formula": "Current Assets / Current Liabilities", "inputs": {"ca": ca, "cl": cl_}},
            "quick_ratio": {"value": safe_divide((ca - inv) if ca and inv else None, cl_), "formula": "(CA - Inventory) / CL", "inputs": {"ca": ca, "inv": inv, "cl": cl_}},
        },
        "leverage": {
            "debt_to_equity": {"value": safe_divide(debt, eq), "formula": "Total Debt / Equity", "inputs": {"debt": debt, "equity": eq}},
            "interest_coverage": {"value": safe_divide(ebit, fc), "formula": "EBIT / Finance Costs", "inputs": {"ebit": ebit, "fc": fc}},
            "debt_to_assets": {"value": safe_divide(debt, ta), "formula": "Total Debt / Total Assets", "inputs": {"debt": debt, "ta": ta}},
        },
        "efficiency": {
            "inventory_turnover": {"value": safe_divide(cogs, ai), "formula": "COGS / Avg Inventory", "inputs": {"cogs": cogs, "avg_inv": ai}},
            "receivables_turnover": {"value": safe_divide(rev, ar), "formula": "Revenue / Avg Receivables", "inputs": {"rev": rev, "avg_rec": ar}},
            "asset_turnover": {"value": safe_divide(rev, aa), "formula": "Revenue / Avg Assets", "inputs": {"rev": rev, "avg_assets": aa}},
            "payables_turnover": {"value": safe_divide(cogs, ap), "formula": "COGS / Avg Payables", "inputs": {"cogs": cogs, "avg_pay": ap}},
        },
        "per_share": {
            "eps_basic": {"value": pl.get("eps_basic"), "formula": "From statement", "inputs": {}},
            "eps_diluted": {"value": pl.get("eps_diluted"), "formula": "From statement", "inputs": {}},
            "book_value_per_share": {"value": safe_divide(eq, shares), "formula": "Equity / Shares", "inputs": {"eq": eq, "shares": shares}},
        },
    }


def compute_trends(data):
    periods = sorted(data.get("reporting_periods", []))
    if len(periods) < 2: return {"note": "Need 2+ periods for trends."}
    stmts = data.get("statements", {})
    trends = {"period_comparisons": [], "significant_changes": []}

    track = {
        "income_statement": [("revenue_from_operations","Revenue"),("profit_after_tax","Net Profit (PAT)"),
            ("ebit","EBIT"),("finance_costs","Finance Costs"),("depreciation_amortization","Depreciation"),
            ("employee_benefit_expense","Employee Costs"),("total_expenses","Total Expenses"),("total_income","Total Income")],
        "balance_sheet": [("total_assets","Total Assets"),("total_shareholders_equity","Shareholders' Equity"),
            ("total_borrowings","Total Borrowings"),("inventories","Inventories"),
            ("trade_receivables","Trade Receivables"),("cash_and_equivalents","Cash & Equivalents"),
            ("current_assets","Current Assets"),("current_liabilities","Current Liabilities")],
        "cash_flow": [("cash_from_operations","Cash from Operations"),("cash_from_investing","Cash from Investing"),
            ("cash_from_financing","Cash from Financing"),("net_change_in_cash","Net Change in Cash")],
    }

    for i in range(1, len(periods)):
        cur_p, prev_p = periods[i], periods[i-1]
        comp = {"current": cur_p, "previous": prev_p, "growth_metrics": {}}
        for st, items in track.items():
            cs = stmts.get(st, {}).get(cur_p, {}); ps = stmts.get(st, {}).get(prev_p, {})
            for fk, dn in items:
                g = yoy_growth(cs.get(fk), ps.get(fk))
                comp["growth_metrics"][dn] = {"current_value": cs.get(fk), "previous_value": ps.get(fk), "yoy_growth_pct": g}
                if g is not None and abs(g) > 20:
                    trends["significant_changes"].append({"item": dn, "period": f"{prev_p} \u2192 {cur_p}",
                        "change_pct": g, "direction": "increased" if g > 0 else "decreased",
                        "flag": "SIGNIFICANT" if abs(g) > 50 else "NOTABLE"})
        trends["period_comparisons"].append(comp)

    if len(periods) >= 3:
        trends["multi_year_trends"] = {}
        for st, items in track.items():
            for fk, dn in items:
                vals = [stmts.get(st,{}).get(p,{}).get(fk) for p in periods]
                vals = [v for v in vals if v is not None]
                if len(vals) >= 3:
                    diffs = [vals[j]-vals[j-1] for j in range(1,len(vals))]
                    if all(d>0 for d in diffs): d="Consistently Improving"
                    elif all(d<0 for d in diffs): d="Consistently Declining"
                    else: d="Volatile"
                    trends["multi_year_trends"][dn] = d
    return trends


def run_full_computation(data):
    periods = sorted(data.get("reporting_periods",[])); stmts = data.get("statements",{})
    all_ratios = {}
    for i, p in enumerate(periods):
        bs = stmts.get("balance_sheet",{}).get(p,{}); pl = stmts.get("income_statement",{}).get(p,{})
        bp = stmts.get("balance_sheet",{}).get(periods[i-1],{}) if i>0 else None
        pp = stmts.get("income_statement",{}).get(periods[i-1],{}) if i>0 else None
        all_ratios[p] = compute_ratios(bs, pl, bp, pp)
    return {"company_name": data.get("company_name"), "currency_unit": data.get("currency_unit"),
            "periods_analysed": periods, "ratios_by_period": all_ratios, "trends": compute_trends(data)}


def ratios_to_table(rbp):
    periods = sorted(rbp.keys())
    lines = [f"{'Ratio':<40} " + " ".join(f"{p:>12}" for p in periods)]
    lines.append("-" * (40 + 13 * len(periods)))
    cats = {"profitability":"PROFITABILITY","liquidity":"LIQUIDITY","leverage":"LEVERAGE / SOLVENCY",
            "efficiency":"EFFICIENCY / ACTIVITY","per_share":"PER SHARE"}
    for cat, label in cats.items():
        lines.append(f"\n  {label}")
        first = rbp[periods[0]].get(cat, {})
        for rk in first:
            dn = rk.replace("_"," ").replace(" pct"," (%)").title()
            vals = [f"{rbp[p].get(cat,{}).get(rk,{}).get('value',None):>12.2f}" if rbp[p].get(cat,{}).get(rk,{}).get('value') is not None else f"{'N/A':>12}" for p in periods]
            lines.append(f"  {dn:<38} " + " ".join(vals))
    return "\n".join(lines)


def significant_changes_to_text(trends):
    ch = trends.get("significant_changes", [])
    if not ch: return "No line items moved by more than 20% year-on-year."
    lines = ["Significant YoY Changes (>20% movement):"]
    for c in sorted(ch, key=lambda x: abs(x.get("change_pct",0)), reverse=True):
        f = "\u26a0\ufe0f" if c["flag"]=="SIGNIFICANT" else "\U0001f4cc"
        lines.append(f"  {f} {c['item']}: {c['direction']} by {abs(c['change_pct']):.1f}% ({c['period']})")
    return "\n".join(lines)
