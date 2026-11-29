"""
FinEase Smart Analysis — Agent 8
Traffic lights, profit bridge, root causes and contradictions, all computed from the
ratios and statements. Pure Python, no LLM.

Every sentence produced here states only what the numbers show, with the verb that
matches the sign of the change ("rose" / "fell"). Interpretation is limited to the
standard reading of each ratio; causes that the data cannot prove are phrased as
things to check, never as findings.
"""


def _r(ratios, period, cat, key):
    return ratios.get(period, {}).get(cat, {}).get(key, {}).get("value")


def _pct(curr, prev):
    if curr is None or prev is None or prev == 0: return None
    return round((curr - prev) / abs(prev) * 100, 1)


def _move(p):
    """'rose 12.3%' / 'fell 4.0%' / 'was flat'."""
    if p is None: return "changed (not computable)"
    if abs(p) < 0.05: return "was flat"
    return f"{'rose' if p > 0 else 'fell'} {abs(p)}%"


def _n(v):
    """12345.0 -> '12,345'; 12.5 -> '12.5'."""
    if v is None: return "N/A"
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}".rstrip("0").rstrip(".")


def _pp(curr, prev):
    if curr is None or prev is None: return None
    return round(curr - prev, 2)


# ----------------------------------------------------------------- traffic lights
# Generic thresholds for non-financial companies. They are not sector-specific; the
# sector benchmark (benchmark.py) is the place for sector comparisons.
LIGHTS = [
    # (category, key, label, higher_is_better, green, yellow)
    ("profitability", "ebitda_margin_pct", "EBITDA margin (%)", True, 15, 8),
    ("profitability", "net_profit_margin_pct", "Net profit margin (%)", True, 10, 5),
    ("profitability", "return_on_equity_pct", "Return on equity (%)", True, 15, 10),
    ("profitability", "return_on_capital_employed_pct", "ROCE (%)", True, 15, 10),
    ("leverage", "debt_to_equity", "Debt / equity (x)", False, 0.5, 1.0),
    ("leverage", "net_debt_to_ebitda", "Net debt / EBITDA (x)", False, 1.0, 3.0),
    ("leverage", "interest_coverage", "Interest coverage (x)", True, 5, 2),
    ("efficiency", "receivable_days", "Receivable days", False, 60, 90),
    ("efficiency", "inventory_days", "Inventory days", False, 90, 150),
    ("cash_flow", "cfo_to_ebitda_pct", "CFO / EBITDA (%)", True, 70, 50),
    ("liquidity", "current_ratio", "Current ratio (x)", True, 1.5, 1.0),
]


def traffic_light(value, label, higher_is_better, green, yellow):
    if value is None:
        return {"emoji": "⚪", "rating": "N/A", "metric": label, "value": None, "note": "not available from the source data"}
    v = round(value, 2)
    if higher_is_better:
        if v >= green: return {"emoji": "🟢", "rating": "Good", "metric": label, "value": v, "note": f"at or above {green}"}
        if v >= yellow: return {"emoji": "🟡", "rating": "Watch", "metric": label, "value": v, "note": f"between {yellow} and {green}"}
        return {"emoji": "🔴", "rating": "Concern", "metric": label, "value": v, "note": f"below {yellow}"}
    if v <= green: return {"emoji": "🟢", "rating": "Good", "metric": label, "value": v, "note": f"at or below {green}"}
    if v <= yellow: return {"emoji": "🟡", "rating": "Watch", "metric": label, "value": v, "note": f"between {green} and {yellow}"}
    return {"emoji": "🔴", "rating": "Concern", "metric": label, "value": v, "note": f"above {yellow}"}


def compute_traffic_lights(ratios, latest):
    return [traffic_light(_r(ratios, latest, c, k), lab, hib, g, y) for c, k, lab, hib, g, y in LIGHTS]


# ----------------------------------------------------------------- profit bridge
def compute_pat_bridge(structured, latest, previous):
    """Net profit change split by line item. Always reconciles: anything the lines cannot
    explain is shown as an explicit residual."""
    st = structured.get("statements", {}).get("income_statement", {})
    c, p = st.get(latest, {}), st.get(previous, {})
    if c.get("profit_after_tax") is None or p.get("profit_after_tax") is None: return None
    granular = any(c.get(k) and p.get(k) for k in ("cost_of_materials_cogs", "employee_benefit_expense"))
    items = [("revenue_from_operations", "Revenue", True)]
    if granular:
        items += [("cost_of_materials_cogs", "Raw material / COGS", False),
                  ("employee_benefit_expense", "Employee cost", False),
                  ("other_expenses", "Other expenses", False)]
    else:
        items += [("total_expenses", "Operating expenses", False)]
    items += [("other_income", "Other income (incl. exceptional items)", True),
              ("depreciation_amortization", "Depreciation", False),
              ("finance_costs", "Finance costs", False), ("tax_expense", "Tax", False),
              ("associates_minority", "Associates & minority share", True)]
    total = round(c["profit_after_tax"] - p["profit_after_tax"], 2)
    bridge = {"period": f"{previous} → {latest}", "starting_pat": p["profit_after_tax"],
              "ending_pat": c["profit_after_tax"], "total_change": total, "components": []}
    for key, label, is_income in items:
        cv, pv = c.get(key), p.get(key)
        if cv is None or pv is None: continue
        diff = round(cv - pv, 2)
        if diff == 0: continue
        impact = diff if is_income else -diff
        bridge["components"].append({"item": label, "previous": pv, "current": cv, "change": diff,
                                     "impact_on_pat": round(impact, 2)})
    residual = round(total - sum(x["impact_on_pat"] for x in bridge["components"]), 2)
    bridge["residual"] = residual
    if abs(residual) > max(2.0, abs(total) * 0.02):
        bridge["components"].append({"item": "Not attributable with the available line items", "previous": None,
                                     "current": None, "change": None, "impact_on_pat": residual})
    elif residual:
        bridge["components"].append({"item": "Rounding", "previous": None, "current": None,
                                     "change": None, "impact_on_pat": residual})
    return bridge


# ----------------------------------------------------------------- root causes
def detect_root_causes(structured, computation, latest, previous):
    out = []
    S = structured.get("statements", {})
    pl_c, pl_p = S.get("income_statement", {}).get(latest, {}), S.get("income_statement", {}).get(previous, {})
    bs_c, bs_p = S.get("balance_sheet", {}).get(latest, {}), S.get("balance_sheet", {}).get(previous, {})
    cf_c = S.get("cash_flow", {}).get(latest, {})
    R = computation.get("ratios_by_period", {})
    rv = lambda per, cat, k: _r(R, per, cat, k)

    rev_c, rev_p = pl_c.get("revenue_from_operations"), pl_p.get("revenue_from_operations")
    rev_g = _pct(rev_c, rev_p)

    # 1. Gross margin
    gm_c, gm_p = rv(latest, "profitability", "gross_margin_pct"), rv(previous, "profitability", "gross_margin_pct")
    d = _pp(gm_c, gm_p)
    if d is not None and abs(d) >= 2:
        cogs_g = _pct(pl_c.get("cost_of_materials_cogs"), pl_p.get("cost_of_materials_cogs"))
        out.append({"finding": "Gross margin " + ("compressed" if d < 0 else "expanded"),
                    "detail": f"Gross margin moved from {gm_p}% to {gm_c}% ({d:+} percentage points): "
                              f"revenue {_move(rev_g)} while raw material / COGS {_move(cogs_g)}.",
                    "check": "Compare input-cost trends with the company's price changes and product mix for the year.",
                    "severity": "🔴" if d <= -5 else ("🟡" if d < 0 else "🟢")})

    # 2. Net profit vs revenue
    pat_c, pat_p = pl_c.get("profit_after_tax"), pl_p.get("profit_after_tax")
    pat_g = _pct(pat_c, pat_p)
    if rev_g is not None and pat_g is not None and (rev_g >= 0) != (pat_g >= 0) or (
            rev_g is not None and pat_g is not None and abs(pat_g - rev_g) >= 25):
        out.append({"finding": "Net profit and revenue moved differently",
                    "detail": f"Revenue {_move(rev_g)} (₹{_n(rev_p)} Cr → ₹{_n(rev_c)} Cr) while net profit {_move(pat_g)} "
                              f"(₹{_n(pat_p)} Cr → ₹{_n(pat_c)} Cr).",
                    "check": "The profit bridge shows which lines account for the gap.",
                    "severity": "🔴" if pat_g < rev_g else "🟢"})

    # 3. Debt
    debt_c, debt_p = bs_c.get("total_borrowings"), bs_p.get("total_borrowings")
    debt_g = _pct(debt_c, debt_p)
    if debt_g is not None and abs(debt_g) >= 25 and max(debt_c or 0, debt_p or 0) >= 0.02 * (bs_c.get("total_assets") or 1):
        capex = cf_c.get("capex"); cfo = cf_c.get("cash_from_operations")
        extra = ""
        if capex is not None and cfo is not None:
            extra = f" In {latest}, capex was ₹{_n(abs(capex))} Cr against cash from operations of ₹{_n(cfo)} Cr."
        out.append({"finding": "Borrowings " + ("increased" if debt_g > 0 else "decreased"),
                    "detail": f"Borrowings {_move(debt_g)} (₹{_n(debt_p)} Cr → ₹{_n(debt_c)} Cr).{extra}",
                    "check": "Read the annual report's borrowings note to see what the debt financed." if debt_g > 0
                             else "Lower debt reduces interest cost and financial risk.",
                    "severity": ("🔴" if debt_g > 50 else "🟡") if debt_g > 0 else "🟢"})

    # 4. Working-capital days
    for key, label, limit in [("receivable_days", "Receivable days", 15), ("inventory_days", "Inventory days", 20),
                              ("payable_days", "Payable days", 20)]:
        a, b = rv(latest, "efficiency", key), rv(previous, "efficiency", key)
        dd = _pp(a, b)
        if dd is not None and abs(dd) >= limit:
            worse = dd > 0 if key != "payable_days" else dd < 0
            out.append({"finding": f"{label} {'rose' if dd > 0 else 'fell'}",
                        "detail": f"{label} moved from {b} to {a} ({dd:+} days).",
                        "check": {"receivable_days": "Check customer credit terms and the receivables ageing note.",
                                  "inventory_days": "Check whether inventory build-up is planned (new capacity, seasonality) or slow-moving stock.",
                                  "payable_days": "Check whether supplier credit terms changed."}[key],
                        "severity": "🟡" if worse else "🟢"})

    # 5. Cash conversion
    cte = rv(latest, "cash_flow", "cfo_to_ebitda_pct"); fcf = rv(latest, "cash_flow", "free_cash_flow")
    if cte is not None:
        txt = f"Cash from operations was {cte}% of EBITDA in {latest}."
        if fcf is not None:
            txt += f" Free cash flow (CFO − capex) was ₹{_n(fcf)} Cr."
        sev = "🟢" if cte >= 70 and (fcf is None or fcf >= 0) else ("🔴" if cte < 50 else "🟡")
        out.append({"finding": "Cash conversion", "detail": txt,
                    "check": "Compare with earlier years: one-off working-capital releases can lift a single year's cash flow.",
                    "severity": sev})

    # 6. Reliance on other income
    oi, pbt = pl_c.get("other_income"), pl_c.get("profit_before_tax")
    if oi is not None and pbt and pbt > 0 and oi / pbt >= 0.3:
        exc = pl_c.get("exceptional_items")
        out.append({"finding": "Profit relies on other income",
                    "detail": f"Other income of ₹{_n(oi)} Cr was {round(oi / pbt * 100, 1)}% of profit before tax in {latest}"
                              + (f", including exceptional items of ₹{_n(exc)} Cr." if exc else "."),
                    "check": "Separate recurring treasury income from one-off gains before judging core profitability.",
                    "severity": "🟡"})
    return out


# ----------------------------------------------------------------- contradictions
def detect_contradictions(structured, computation, latest, previous):
    out = []
    S = structured.get("statements", {})
    pl_c, pl_p = S.get("income_statement", {}).get(latest, {}), S.get("income_statement", {}).get(previous, {})
    bs_c, bs_p = S.get("balance_sheet", {}).get(latest, {}), S.get("balance_sheet", {}).get(previous, {})
    cf_c, cf_p = S.get("cash_flow", {}).get(latest, {}), S.get("cash_flow", {}).get(previous, {})

    rev_g = _pct(pl_c.get("revenue_from_operations"), pl_p.get("revenue_from_operations"))
    pat_g = _pct(pl_c.get("profit_after_tax"), pl_p.get("profit_after_tax"))
    cfo_g = _pct(cf_c.get("cash_from_operations"), cf_p.get("cash_from_operations"))

    if rev_g is not None and cfo_g is not None and rev_g > 10 and cfo_g < -10:
        out.append({"flag": "⚠️ CONTRADICTION",
                    "finding": f"Revenue {_move(rev_g)} but cash from operations {_move(cfo_g)}.",
                    "what_it_means": "Sales growth did not turn into cash this year; receivable and inventory days show where the cash went."})
    if pat_g is not None and cfo_g is not None and pat_g < -20 and cfo_g > 20:
        out.append({"flag": "⚠️ CONTRADICTION",
                    "finding": f"Net profit {_move(pat_g)} but cash from operations {_move(cfo_g)}.",
                    "what_it_means": "Higher cash flow with lower profit usually comes from working capital being released "
                                     "(lower inventory or receivables). That is a one-time source of cash, not an earnings improvement."})
    pat, eq_c, eq_p = pl_c.get("profit_after_tax"), bs_c.get("total_shareholders_equity"), bs_p.get("total_shareholders_equity")
    if pat is not None and pat > 0 and eq_c is not None and eq_p is not None and eq_c < eq_p:
        out.append({"flag": "⚠️ CONTRADICTION",
                    "finding": f"Net profit was ₹{_n(pat)} Cr but equity fell from ₹{_n(eq_p)} Cr to ₹{_n(eq_c)} Cr.",
                    "what_it_means": "Payouts (dividends or buybacks) or other comprehensive losses exceeded the year's profit."})
    debt, fc, ta = bs_c.get("total_borrowings"), pl_c.get("finance_costs"), bs_c.get("total_assets")
    if debt and fc and ta and debt >= 0.02 * ta and fc / debt * 100 > 15:
        out.append({"flag": "⚠️ UNUSUAL",
                    "finding": f"Finance costs of ₹{_n(fc)} Cr are {round(fc / debt * 100, 1)}% of year-end borrowings of ₹{_n(debt)} Cr.",
                    "what_it_means": "Either debt was higher during the year than at year-end, or finance costs include items "
                                     "such as lease interest, bank charges or exchange losses."})
    return out


def generate_action_items(root_causes, contradictions, lights):
    items = [c["check"] for c in root_causes if c["severity"] in ("🔴", "🟡")]
    for t in lights:
        if t["emoji"] == "🔴" and t["metric"].startswith("Interest coverage"):
            items.append("Check the debt maturity profile: weak interest coverage raises refinancing risk.")
    na = [t["metric"] for t in lights if t["value"] is None]
    if na:
        items.append(f"Not scored for lack of source data: {', '.join(na)}. Use the annual report if these matter.")
    seen, out = set(), []
    for a in items:
        if a not in seen: seen.add(a); out.append(a)
    return out[:6] or ["No ratio moved enough to need follow-up; monitor the next quarterly results."]


def run_smart_analysis(structured, computation):
    periods = computation.get("periods_analysed", [])
    if len(periods) < 2: return {"error": "Need at least 2 periods for analysis"}
    latest, previous = periods[-1], periods[-2]
    ratios = computation.get("ratios_by_period", {})
    lights = compute_traffic_lights(ratios, latest)
    causes = detect_root_causes(structured, computation, latest, previous)
    contras = detect_contradictions(structured, computation, latest, previous)
    return {"metric_coverage": {"scored": sum(1 for t in lights if t["value"] is not None), "total": len(lights)},
            "latest_period": latest, "previous_period": previous, "traffic_lights": lights,
            "pat_bridge": compute_pat_bridge(structured, latest, previous),
            "root_causes": causes, "contradictions": contras,
            "action_items": generate_action_items(causes, contras, lights)}


def format_smart_analysis(a):
    if a.get("error"): return a["error"]
    L = []
    cov = a.get("metric_coverage", {})
    L.append(f"HEALTH SCORECARD ({a['latest_period']}; {cov.get('scored')} of {cov.get('total')} metrics computable; "
             "generic thresholds, not sector-specific):")
    for t in a["traffic_lights"]:
        if t["value"] is not None:
            L.append(f"  {t['emoji']} {t['metric']}: {t['value']} ({t['note']})")
    b = a.get("pat_bridge")
    if b:
        L.append(f"\nPROFIT BRIDGE ({b['period']}): net profit ₹{_n(b['starting_pat'])} Cr → ₹{_n(b['ending_pat'])} Cr "
                 f"(change ₹{_n(b['total_change'])} Cr)")
        for c in b["components"]:
            L.append(f"  {'+' if c['impact_on_pat'] > 0 else ''}{_n(c['impact_on_pat'])} Cr  {c['item']}"
                     + (f" (₹{_n(c['previous'])} Cr → ₹{_n(c['current'])} Cr)" if c["previous"] is not None else ""))
    if a.get("root_causes"):
        L.append("\nFINDINGS:")
        for c in a["root_causes"]:
            L.append(f"  {c['severity']} {c['finding']}: {c['detail']}")
    if a.get("contradictions"):
        L.append("\nCONTRADICTIONS:")
        for c in a["contradictions"]:
            L.append(f"  {c['flag']}: {c['finding']} {c['what_it_means']}")
    if a.get("action_items"):
        L.append("\nWHAT TO CHECK NEXT:")
        for i, x in enumerate(a["action_items"], 1):
            L.append(f"  {i}. {x}")
    return "\n".join(L)
