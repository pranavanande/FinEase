"""
FinEase test suite. Run from the project folder:  python -m pytest tests -q
Expected values are hand-computed from tests/fixtures.py (synthetic 'TestCo', not real data).
"""
import json, pytest
from tests.fixtures import screener_raw
from compute.screener_fetch import structure_from_raw
from compute.financial_engine import run_full_computation, ratios_to_table
from compute.financial_modelling import compute_dcf
from compute.smart_analysis import run_smart_analysis, compute_pat_bridge
from compute.benchmark import run_benchmark
from compute.csv_parser import parse_financial_csv
from compute.schema import validate_structured
from compute.grounding import check_grounding
from compute.router import detect_intent


@pytest.fixture(scope="module")
def data():
    return structure_from_raw(screener_raw(), "TESTCO", 5)


@pytest.fixture(scope="module")
def bare():
    """Screener page without any '+' breakdowns (as if the schedules endpoint failed)."""
    return structure_from_raw(screener_raw(with_schedules=False), "TESTCO", 5)


def R(d, p="FY2025"):
    return run_full_computation(d)["ratios_by_period"][p]


# ---------- Agent 2: fetcher / mapping ----------
def test_takes_latest_five_years(data):
    assert data["reporting_periods"] == ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025"]
    assert data["detail"]["periods"][0] == "FY2020"                 # opening balance sheet year

def test_tax_is_implied_exactly_from_net_profit(data):
    pl = data["statements"]["income_statement"]["FY2025"]
    assert pl["profit_before_tax"] == 240 and pl["tax_expense"] == 60.0   # 240 - 180

def test_equity_ebit_shares(data):
    assert data["statements"]["balance_sheet"]["FY2025"]["total_shareholders_equity"] == 700
    assert data["statements"]["income_statement"]["FY2025"]["ebit"] == 250   # PBT 240 + interest 10
    assert data["market_data"]["shares_outstanding_cr"] == 10                # 3600 / 360

def test_breakdowns_mapped(data):
    pl = data["statements"]["income_statement"]["FY2025"]; bs = data["statements"]["balance_sheet"]["FY2025"]
    assert pl["cost_of_materials_cogs"] == 650 and pl["employee_benefit_expense"] == 130
    assert pl["other_expenses"] == 260                                       # 1040 - 650 - 130
    assert bs["inventories"] == 150 and bs["trade_receivables"] == 160 and bs["trade_payables"] == 100

def test_missing_breakdowns_are_none_not_zero(bare):
    pl = bare["statements"]["income_statement"]["FY2025"]; bs = bare["statements"]["balance_sheet"]["FY2025"]
    assert pl["cost_of_materials_cogs"] is None and bs["trade_receivables"] is None
    assert bare["statements"]["cash_flow"]["FY2025"]["capex"] is None
    assert any("breakdowns" in e for e in bare["validation"]["errors"])
    assert R(bare)["efficiency"]["receivable_days"]["value"] is None         # N/A, not a perfect 0 days

def test_balance_sheet_checked(data):
    assert data["validation"]["balance_sheet_balances"] is True

def test_year_end_change_is_flagged():
    raw = screener_raw()
    raw["html"] = raw["html"].replace("Mar 2023", "Mar 2023 15m")
    d = structure_from_raw(raw, "TESTCO", 5)
    assert any("not comparable" in e for e in d["validation"]["errors"])


# ---------- Agent 4: ratios ----------
def test_ratios(data):
    r = R(data)
    assert r["profitability"]["ebitda_margin_pct"]["value"] == pytest.approx(20.0)           # 260/1300
    assert r["profitability"]["net_profit_margin_pct"]["value"] == pytest.approx(13.85, abs=0.01)
    assert r["profitability"]["return_on_equity_pct"]["value"] == pytest.approx(26.67, abs=0.01)   # 180/avg(650,700)
    assert r["profitability"]["return_on_capital_employed_pct"]["value"] == pytest.approx(31.25, abs=0.01)
    assert r["leverage"]["debt_to_equity"]["value"] == pytest.approx(0.14, abs=0.01)
    assert r["efficiency"]["receivable_days"]["value"] == pytest.approx(44.9, abs=0.1)        # 160/1300*365
    assert r["efficiency"]["inventory_days"]["value"] == pytest.approx(84.2, abs=0.1)         # 150/650*365
    assert r["cash_flow"]["free_cash_flow"]["value"] == 145                                    # 200 - 55
    assert r["liquidity"]["current_ratio"]["value"] is None          # not on screener -> N/A, never guessed

def test_dupont_equals_roe(data):
    c = run_full_computation(data)
    assert c["dupont"]["FY2025"]["roe_pct"] == pytest.approx(
        c["ratios_by_period"]["FY2025"]["profitability"]["return_on_equity_pct"]["value"], abs=0.01)

def test_table_hides_unavailable_rows(data):
    assert "Not available from the source data" in ratios_to_table(run_full_computation(data)["ratios_by_period"])


# ---------- DCF (used by the fallback Excel builder only) ----------
def test_dcf_capex_and_weights(bare):
    d = compute_dcf(bare, {})
    # no reported capex -> proxy: (420+20) - (400+10) + 30 = 60 ; FCFF = 200 + 10*(1-0.25) - 60 = 147.5
    assert d["base_inputs"]["capex"] == 60 and d["base_fcff"] == 147.5
    assert d["wacc"]["equity_weight_pct"] == pytest.approx(97.30, abs=0.01)

def test_dcf_refuses_without_capital_structure():
    d = {"reporting_periods": ["FY1"], "statements": {"income_statement": {"FY1": {}},
         "balance_sheet": {"FY1": {"total_borrowings": 10}}, "cash_flow": {"FY1": {}}}}
    assert "error" in compute_dcf(d, {})


# ---------- Agent 8: smart analysis ----------
def test_profit_bridge_reconciles(data):
    b = compute_pat_bridge(data, "FY2025", "FY2024")
    assert sum(c["impact_on_pat"] for c in b["components"]) == pytest.approx(b["total_change"], abs=0.01)
    assert b["residual"] == pytest.approx(0, abs=0.01)

def test_bridge_shows_residual_when_lines_missing(bare):
    d = json.loads(json.dumps(bare))
    for p in ("FY2024", "FY2025"): d["statements"]["income_statement"][p]["total_expenses"] = None
    b = compute_pat_bridge(d, "FY2025", "FY2024")
    assert b["components"][-1]["item"].startswith("Not attributable")
    assert sum(c["impact_on_pat"] for c in b["components"]) == pytest.approx(b["total_change"], abs=0.01)

def test_zero_debt_is_a_value_not_missing(data):
    d = json.loads(json.dumps(data))
    d["statements"]["balance_sheet"]["FY2024"]["total_borrowings"] = 200
    d["statements"]["balance_sheet"]["FY2025"]["total_borrowings"] = 0
    s = run_smart_analysis(d, run_full_computation(d))
    assert any(c["finding"] == "Borrowings decreased" for c in s["root_causes"])

def test_findings_use_correct_verbs():
    d = structure_from_raw(screener_raw(), "TESTCO", 5)
    d = json.loads(json.dumps(d))
    d["statements"]["income_statement"]["FY2025"]["revenue_from_operations"] = 1100   # revenue falls
    s = run_smart_analysis(d, run_full_computation(d))
    text = " ".join(c["detail"] for c in s["root_causes"])
    assert "revenue fell" in text.lower() or "revenue fell" in text

def test_coverage_reported(data):
    s = run_smart_analysis(data, run_full_computation(data))
    assert s["metric_coverage"]["total"] == 11


# ---------- Sector benchmark (deterministic) ----------
def test_benchmark_verdicts(data):
    b = run_benchmark(run_full_computation(data), "Auto")
    v = {x["ratio"]: (x["verdict"], x["favourable"]) for x in b["rows"]}
    assert v["Net profit margin"] == ("Above range", True)       # 13.85% vs 5-10%
    assert v["Debt / equity"] == ("Below range", True)           # 0.14x vs 0.3-0.8x, lower is better
    assert "error" in run_benchmark(run_full_computation(data), "Banking")


# ---------- Agent 3: CSV ----------
def test_csv_does_not_invent_values():
    csv = "Ticker,Company,Year,Revenue,Net_Income,EBITDA,Total_Assets,Total_Liabilities,Total_Equity,Current_Ratio\n" \
          "ABC,Abc Ltd,FY2024,1000,100,200,900,400,500,1.5\nABC,Abc Ltd,FY2025,1100,120,220,950,420,530,1.6\n"
    d = parse_financial_csv(csv)
    bs = d["statements"]["balance_sheet"]["FY2025"]; pl = d["statements"]["income_statement"]["FY2025"]
    assert bs["current_liabilities"] is None and bs["current_assets"] is None
    assert pl["ebit"] is None and pl["ebitda"] == 220


# ---------- Schema validation (LLM extraction path) ----------
def test_schema_rejects_malformed():
    data, errs = validate_structured({"company_name": "X", "reporting_periods": [], "statements": {}})
    assert data is None and errs

def test_schema_flags_accounting_errors():
    bad = {"company_name": "X", "reporting_periods": ["FY1"], "statements": {
        "income_statement": {"FY1": {"revenue_from_operations": 100, "profit_before_tax": 10, "profit_after_tax": 50}},
        "balance_sheet": {"FY1": {"total_assets": 100, "total_liabilities": 30, "total_shareholders_equity": 20}}}}
    data, problems = validate_structured(bad)
    assert data is not None and any("PAT" in p for p in problems) and any("assets" in p for p in problems)


# ---------- Groundedness ----------
def test_grounding_catches_invented_number():
    ctx = "Net Profit Margin: 15.42\nRevenue: 39310\nFY2019"
    good = check_grounding("In FY2019 net margin was 15.4% on revenue of ₹39,310 Cr.", ctx)
    bad = check_grounding("Net margin was 16.8% on revenue of ₹39,310 Cr.", ctx)
    assert good["unmatched"] == [] and good["checked"] == 2
    assert bad["unmatched"] == [16.8]

def test_grounding_accepts_prompt_thresholds():
    assert check_grounding("Safe above 2.99.", "ROE 12", extra_allowed="threshold 2.99")["unmatched"] == []


# ---------- Agent 1: router ----------
@pytest.mark.parametrize("msg,action,symbol,sector", [
    ("Analyse HINDUNILVR sector fmcg", "full_analysis", "HINDUNILVR", "FMCG"),
    ("Analyse TCS sector IT", "full_analysis", "TCS", "IT Services"),
    ("check the quality of profit for TITAN", "full_analysis", "TITAN", None),
    ("check it again", "full_analysis", None, None),                 # 'it' is not the IT sector
    ("Download Excel for INFY", "excel", "INFY", None),
    ("value MARUTI", "valuation_request", "MARUTI", None),
])
def test_router(msg, action, symbol, sector):
    i = detect_intent(msg)
    assert (i["action"], i["symbol"], i["sector"]) == (action, symbol, sector)
