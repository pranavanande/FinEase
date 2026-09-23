"""
FinEase Smart Analysis — Agent 8
Root cause tracing, traffic lights, contradiction detection,
PAT bridge, action items. Pure Python, no LLM.
"""


def traffic_light(value, green_range, yellow_range, name, higher_is_better=True):
    """Rate a metric as green/yellow/red with explanation."""
    if value is None:
        return {"emoji": "⚪", "rating": "N/A", "metric": name, "value": None, "note": "Data not available"}

    g_low, g_high = green_range
    y_low, y_high = yellow_range

    if higher_is_better:
        if value >= g_low:
            return {"emoji": "🟢", "rating": "Good", "metric": name, "value": value,
                    "note": f"{value} is healthy (green zone: above {g_low})"}
        elif value >= y_low:
            return {"emoji": "🟡", "rating": "Watch", "metric": name, "value": value,
                    "note": f"{value} is moderate (yellow zone: {y_low}-{g_low})"}
        else:
            return {"emoji": "🔴", "rating": "Concern", "metric": name, "value": value,
                    "note": f"{value} is concerning (below {y_low})"}
    else:
        if value <= g_high:
            return {"emoji": "🟢", "rating": "Good", "metric": name, "value": value,
                    "note": f"{value} is healthy (green zone: below {g_high})"}
        elif value <= y_high:
            return {"emoji": "🟡", "rating": "Watch", "metric": name, "value": value,
                    "note": f"{value} is moderate (yellow zone: {g_high}-{y_high})"}
        else:
            return {"emoji": "🔴", "rating": "Concern", "metric": name, "value": value,
                    "note": f"{value} is high (above {y_high})"}


def compute_traffic_lights(ratios, latest_period):
    """Score all key ratios with traffic lights."""
    r = ratios.get(latest_period, {})

    def rv(cat, key):
        return r.get(cat, {}).get(key, {}).get("value")

    return [
        traffic_light(rv("profitability", "net_profit_margin_pct"), (12, 100), (5, 12), "Net Profit Margin (%)", True),
        traffic_light(rv("profitability", "return_on_equity_pct"), (15, 100), (8, 15), "Return on Equity (%)", True),
        traffic_light(rv("profitability", "return_on_capital_employed_pct"), (12, 100), (8, 12), "ROCE (%)", True),
        traffic_light(rv("profitability", "gross_profit_margin_pct"), (25, 100), (15, 25), "Gross Margin (%)", True),
        traffic_light(rv("liquidity", "current_ratio"), (1.5, 10), (1.0, 1.5), "Current Ratio", True),
        traffic_light(rv("liquidity", "quick_ratio"), (1.0, 10), (0.5, 1.0), "Quick Ratio", True),
        traffic_light(rv("leverage", "debt_to_equity"), (0, 0.5), (0, 1.0), "Debt-to-Equity", False),
        traffic_light(rv("leverage", "interest_coverage"), (3.0, 100), (1.5, 3.0), "Interest Coverage", True),
        traffic_light(rv("efficiency", "receivables_turnover"), (6, 100), (3, 6), "Receivables Turnover", True),
        traffic_light(rv("efficiency", "inventory_turnover"), (4, 100), (2, 4), "Inventory Turnover", True),
    ]


def compute_pat_bridge(structured, latest, previous):
    """Decompose PAT change into contributing line items."""
    pl_curr = structured.get("statements", {}).get("income_statement", {}).get(latest, {})
    pl_prev = structured.get("statements", {}).get("income_statement", {}).get(previous, {})

    if not pl_curr or not pl_prev:
        return None

    pat_curr = pl_curr.get("profit_after_tax")
    pat_prev = pl_prev.get("profit_after_tax")
    if pat_curr is None or pat_prev is None:
        return None

    bridge = {"period": f"{previous} → {latest}", "starting_pat": pat_prev, "ending_pat": pat_curr,
              "total_change": round(pat_curr - pat_prev, 2), "components": []}

    items = [
        ("revenue_from_operations", "Revenue Change", True),
        ("cost_of_materials_cogs", "Raw Material / COGS Change", False),
        ("employee_benefit_expense", "Employee Cost Change", False),
        ("depreciation_amortization", "Depreciation Change", False),
        ("finance_costs", "Interest / Finance Cost Change", False),
        ("other_expenses", "Other Expenses Change", False),
        ("tax_expense", "Tax Expense Change", False),
    ]

    for key, label, is_income in items:
        curr = pl_curr.get(key)
        prev = pl_prev.get(key)
        if curr is not None and prev is not None:
            diff = round(curr - prev, 2)
            # For income items, increase is positive for PAT
            # For expense items, increase is negative for PAT
            impact = diff if is_income else -diff
            pct_change = round(((curr - prev) / abs(prev)) * 100, 1) if prev != 0 else None

            if diff == 0:
                verdict = "flat"
            elif is_income:
                verdict = "helped profits" if diff > 0 else "hurt profits"
            else:
                verdict = "hurt profits" if diff > 0 else "helped profits"

            bridge["components"].append({
                "item": label, "previous": prev, "current": curr,
                "change": diff, "impact_on_pat": impact,
                "pct_change": pct_change, "verdict": verdict
            })

    return bridge


def detect_root_causes(structured, computation, latest, previous):
    """Trace why key ratios changed — connect ratio movements to line item changes."""
    causes = []
    pl_c = structured.get("statements", {}).get("income_statement", {}).get(latest, {})
    pl_p = structured.get("statements", {}).get("income_statement", {}).get(previous, {})
    bs_c = structured.get("statements", {}).get("balance_sheet", {}).get(latest, {})
    bs_p = structured.get("statements", {}).get("balance_sheet", {}).get(previous, {})

    if not pl_c or not pl_p:
        return causes

    def pct(curr, prev):
        if curr is None or prev is None or prev == 0: return None
        return round(((curr - prev) / abs(prev)) * 100, 1)

    def g(d, k): return d.get(k)

    # 1. Margin compression/expansion
    rev_c = g(pl_c, "revenue_from_operations"); rev_p = g(pl_p, "revenue_from_operations")
    cogs_c = g(pl_c, "cost_of_materials_cogs"); cogs_p = g(pl_p, "cost_of_materials_cogs")
    pat_c = g(pl_c, "profit_after_tax"); pat_p = g(pl_p, "profit_after_tax")

    if rev_c and rev_p and cogs_c and cogs_p:
        rev_growth = pct(rev_c, rev_p)
        cogs_growth = pct(cogs_c, cogs_p)
        if cogs_growth and rev_growth and cogs_growth > rev_growth + 5:
            causes.append({
                "finding": "Margin Compression",
                "detail": f"Revenue grew {rev_growth}% but raw material/COGS grew {cogs_growth}%.",
                "explanation": "Input costs are rising faster than the company can raise prices. This squeezes profit margins.",
                "severity": "🔴" if (cogs_growth - rev_growth) > 15 else "🟡"
            })
        elif rev_growth and cogs_growth and rev_growth > cogs_growth + 5:
            causes.append({
                "finding": "Margin Expansion",
                "detail": f"Revenue grew {rev_growth}% while COGS grew only {cogs_growth}%.",
                "explanation": "The company is either raising prices, improving efficiency, or benefiting from lower input costs.",
                "severity": "🟢"
            })

    # 2. Revenue vs PAT divergence
    if rev_c and rev_p and pat_c and pat_p:
        rev_g = pct(rev_c, rev_p); pat_g = pct(pat_c, pat_p)
        if rev_g and pat_g and rev_g > 0 and pat_g < 0:
            causes.append({
                "finding": "Revenue Growing but Profits Falling",
                "detail": f"Revenue grew {rev_g}% but PAT fell {pat_g}%.",
                "explanation": "The company is selling more but keeping less. Costs are eating into the topline growth. Check which cost line grew the most.",
                "severity": "🔴"
            })
        elif rev_g and pat_g and pat_g > rev_g * 1.5 and rev_g > 0:
            causes.append({
                "finding": "Profit Growth Outpacing Revenue — Operating Leverage",
                "detail": f"Revenue grew {rev_g}% but PAT grew {pat_g}%.",
                "explanation": "Fixed costs stayed stable while revenue grew, so extra revenue dropped straight to the bottom line. This is operating leverage working well.",
                "severity": "🟢"
            })

    # 3. Debt change
    debt_c = g(bs_c, "total_borrowings"); debt_p = g(bs_p, "total_borrowings")
    fc_c = g(pl_c, "finance_costs"); fc_p = g(pl_p, "finance_costs")
    if debt_c and debt_p:
        debt_g = pct(debt_c, debt_p)
        if debt_g and debt_g > 30:
            reason = ""
            if fc_c and fc_p:
                fc_g = pct(fc_c, fc_p)
                if fc_g and fc_g > 20:
                    reason = f" Interest costs also rose {fc_g}%, adding pressure on profits."
            causes.append({
                "finding": "Significant Debt Increase",
                "detail": f"Total borrowings grew {debt_g}% (₹{debt_p} Cr → ₹{debt_c} Cr).{reason}",
                "explanation": "Check if this funded expansion (capex went up) or covered operating losses. Expansion debt is acceptable, survival debt is a red flag.",
                "severity": "🟡" if debt_g < 50 else "🔴"
            })
        elif debt_g and debt_g < -20:
            causes.append({
                "finding": "Debt Reduction",
                "detail": f"Total borrowings fell {abs(debt_g)}% (₹{debt_p} Cr → ₹{debt_c} Cr).",
                "explanation": "The company is paying down debt, which reduces interest burden and financial risk.",
                "severity": "🟢"
            })

    # 4. Receivables buildup
    rec_c = g(bs_c, "trade_receivables"); rec_p = g(bs_p, "trade_receivables")
    if rec_c and rec_p and rev_c and rev_p:
        rec_g = pct(rec_c, rec_p); rev_g2 = pct(rev_c, rev_p)
        if rec_g and rev_g2 and rec_g > rev_g2 + 15:
            causes.append({
                "finding": "Receivables Growing Faster than Revenue",
                "detail": f"Revenue grew {rev_g2}% but receivables grew {rec_g}%.",
                "explanation": "The company is booking sales but customers are paying slower. This could signal aggressive revenue recognition, weaker customers, or extended credit terms. Cash flow will be pressured.",
                "severity": "🔴" if rec_g > rev_g2 + 30 else "🟡"
            })

    # 5. Inventory buildup
    inv_c = g(bs_c, "inventories"); inv_p = g(bs_p, "inventories")
    if inv_c and inv_p and rev_c and rev_p:
        inv_g = pct(inv_c, inv_p); rev_g3 = pct(rev_c, rev_p)
        if inv_g and rev_g3 and inv_g > rev_g3 + 20:
            causes.append({
                "finding": "Inventory Piling Up",
                "detail": f"Revenue grew {rev_g3}% but inventory grew {inv_g}%.",
                "explanation": "The company is producing or buying more than it can sell. Risk of obsolescence write-downs. Could signal a demand slowdown.",
                "severity": "🟡"
            })

    # 6. Cash flow vs profit divergence
    cf_c = structured.get("statements", {}).get("cash_flow", {}).get(latest, {})
    cf_p = structured.get("statements", {}).get("cash_flow", {}).get(previous, {})
    cfo_c = g(cf_c, "cash_from_operations"); cfo_p = g(cf_p, "cash_from_operations")
    if cfo_c and pat_c and pat_c > 0 and cfo_c < pat_c * 0.5:
        causes.append({
            "finding": "Weak Cash Conversion",
            "detail": f"PAT is ₹{pat_c} Cr but cash from operations is only ₹{cfo_c} Cr ({round(cfo_c/pat_c*100)}% conversion).",
            "explanation": "The company reports profits on paper but is not converting them to cash. This is often caused by rising receivables, inventory buildup, or non-cash income items. Earnings quality is questionable.",
            "severity": "🔴"
        })
    elif cfo_c and pat_c and pat_c > 0 and cfo_c > pat_c * 1.2:
        causes.append({
            "finding": "Strong Cash Conversion",
            "detail": f"Cash from operations (₹{cfo_c} Cr) exceeds PAT (₹{pat_c} Cr) by {round((cfo_c/pat_c-1)*100)}%.",
            "explanation": "The company converts its accounting profits into real cash efficiently. This is a sign of high earnings quality.",
            "severity": "🟢"
        })

    return causes


def detect_contradictions(structured, computation, latest, previous):
    """Flag when different metrics tell conflicting stories."""
    contradictions = []
    pl_c = structured.get("statements", {}).get("income_statement", {}).get(latest, {})
    pl_p = structured.get("statements", {}).get("income_statement", {}).get(previous, {})
    bs_c = structured.get("statements", {}).get("balance_sheet", {}).get(latest, {})
    cf_c = structured.get("statements", {}).get("cash_flow", {}).get(latest, {})

    def pct(c, p):
        if c is None or p is None or p == 0: return None
        return round(((c - p) / abs(p)) * 100, 1)

    # Revenue up but cash from ops down
    rev_g = pct(pl_c.get("revenue_from_operations"), pl_p.get("revenue_from_operations"))
    cfo = cf_c.get("cash_from_operations")
    cf_p_data = structured.get("statements", {}).get("cash_flow", {}).get(previous, {})
    cfo_p = cf_p_data.get("cash_from_operations") if cf_p_data else None
    cfo_g = pct(cfo, cfo_p)
    if rev_g and cfo_g and rev_g > 10 and cfo_g < -10:
        contradictions.append({
            "flag": "⚠️ CONTRADICTION",
            "finding": f"Revenue grew {rev_g}% but Cash from Operations fell {abs(cfo_g)}%.",
            "what_it_means": "The company is booking sales but not collecting cash. Check if receivables spiked — that would confirm customers aren't paying.",
        })

    # Profits up but equity down (heavy dividends or buybacks)
    pat_c = pl_c.get("profit_after_tax"); eq_c = bs_c.get("total_shareholders_equity")
    eq_p = structured.get("statements", {}).get("balance_sheet", {}).get(previous, {}).get("total_shareholders_equity")
    if pat_c and pat_c > 0 and eq_c and eq_p and eq_c < eq_p:
        contradictions.append({
            "flag": "⚠️ CONTRADICTION",
            "finding": f"Company earned ₹{pat_c} Cr profit but equity fell from ₹{eq_p} Cr to ₹{eq_c} Cr.",
            "what_it_means": "Profits should increase equity. If equity fell despite profits, the company paid out more in dividends/buybacks than it earned, or had significant other comprehensive losses.",
        })

    # Low debt but high interest costs
    debt = bs_c.get("total_borrowings"); fc = pl_c.get("finance_costs")
    if debt and fc and debt > 0 and fc > 0:
        implied_rate = round(fc / debt * 100, 1)
        if implied_rate > 15:
            contradictions.append({
                "flag": "⚠️ UNUSUAL",
                "finding": f"Implied interest rate is {implied_rate}% (finance costs ₹{fc} Cr on debt of ₹{debt} Cr).",
                "what_it_means": "This is unusually high. Either the debt figure is understated (off-balance-sheet liabilities), or finance costs include lease payments, bank charges, or forex losses beyond just interest.",
            })

    return contradictions


def generate_action_items(root_causes, contradictions, traffic_lights):
    """Generate analyst-style action items based on findings."""
    actions = []

    reds = [t for t in traffic_lights if t["emoji"] == "🔴"]
    for r in reds:
        if "Debt" in r["metric"]:
            actions.append(f"Investigate what the debt funded — check if capex increased (expansion) or if the company borrowed to cover operating shortfalls.")
        elif "Interest" in r["metric"]:
            actions.append(f"Check the debt maturity schedule — if near-term debt is high and interest coverage is weak, refinancing risk is elevated.")
        elif "Current Ratio" in r["metric"]:
            actions.append(f"Review the current liabilities breakdown — are trade payables rising (suppliers pressing for payment) or is short-term debt maturing?")
        elif "Receivables" in r["metric"]:
            actions.append(f"Check the receivables ageing schedule — is it one large customer or broad slowdown in collections?")
        elif "Margin" in r["metric"]:
            actions.append(f"Compare input cost trends (raw material prices, commodity indices) against the company's pricing history — did they lose pricing power?")

    for c in root_causes:
        if "Inventory" in c["finding"]:
            actions.append(f"Check next quarter's inventory — if it's still building, demand may be structurally weakening, not just seasonal.")
        if "Cash Conversion" in c["finding"] and c["severity"] == "🔴":
            actions.append(f"Compare accrual profits to cash profits for the past 3 years — persistent weak conversion is a red flag for earnings manipulation.")
        if "Revenue Growing but Profits Falling" in c["finding"]:
            actions.append(f"Check if the company is discounting to protect market share — review gross margin trend and competitive landscape.")

    for ct in contradictions:
        if "Revenue grew" in ct["finding"] and "Cash" in ct["finding"]:
            actions.append(f"Check the receivables days outstanding trend — if it's extending quarter over quarter, the revenue quality is deteriorating.")

    if not actions:
        actions.append("No major red flags detected. Monitor quarterly results for consistency of current trends.")

    # Deduplicate
    seen = set()
    unique = []
    for a in actions:
        if a not in seen:
            seen.add(a)
            unique.append(a)

    return unique[:6]


def run_smart_analysis(structured, computation):
    """Main entry point — runs all smart analysis modules."""
    periods = computation.get("periods_analysed", [])
    ratios = computation.get("ratios_by_period", {})

    if len(periods) < 2:
        return {"error": "Need at least 2 periods for smart analysis"}

    latest = periods[-1]
    previous = periods[-2]

    lights = compute_traffic_lights(ratios, latest)
    bridge = compute_pat_bridge(structured, latest, previous)
    causes = detect_root_causes(structured, computation, latest, previous)
    contradictions = detect_contradictions(structured, computation, latest, previous)
    actions = generate_action_items(causes, contradictions, lights)

    return {
        "latest_period": latest,
        "previous_period": previous,
        "traffic_lights": lights,
        "pat_bridge": bridge,
        "root_causes": causes,
        "contradictions": contradictions,
        "action_items": actions,
    }


def format_smart_analysis(analysis):
    """Format the smart analysis into readable text for the LLM prompt."""
    lines = []

    # Traffic Lights
    lines.append("HEALTH SCORECARD:")
    for t in analysis.get("traffic_lights", []):
        if t["value"] is not None:
            lines.append(f"  {t['emoji']} {t['metric']}: {t['value']} — {t['note']}")

    # Root Causes
    causes = analysis.get("root_causes", [])
    if causes:
        lines.append("\nROOT CAUSE ANALYSIS:")
        for c in causes:
            lines.append(f"  {c['severity']} {c['finding']}")
            lines.append(f"     {c['detail']}")
            lines.append(f"     Why it matters: {c['explanation']}")

    # PAT Bridge
    bridge = analysis.get("pat_bridge")
    if bridge:
        lines.append(f"\nPROFIT BRIDGE ({bridge['period']}):")
        lines.append(f"  Starting PAT: ₹{bridge['starting_pat']} Cr")
        for comp in bridge["components"]:
            sign = "+" if comp["impact_on_pat"] > 0 else ""
            lines.append(f"  {sign}{comp['impact_on_pat']} Cr — {comp['item']} ({comp['verdict']})")
        lines.append(f"  Ending PAT: ₹{bridge['ending_pat']} Cr (change: ₹{bridge['total_change']} Cr)")

    # Contradictions
    contras = analysis.get("contradictions", [])
    if contras:
        lines.append("\nCONTRADICTIONS DETECTED:")
        for ct in contras:
            lines.append(f"  {ct['flag']}: {ct['finding']}")
            lines.append(f"     {ct['what_it_means']}")

    # Action Items
    actions = analysis.get("action_items", [])
    if actions:
        lines.append("\nIF YOU WERE AN ANALYST, YOU WOULD:")
        for i, a in enumerate(actions, 1):
            lines.append(f"  {i}. {a}")

    return "\n".join(lines)
