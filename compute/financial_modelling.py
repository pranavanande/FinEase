"""
FinEase Modelling Engine — Agent 5
Pure Python. DCF, DuPont decomposition, Altman Z-Score.
"""
import json, sys
from typing import Optional

def safe_divide(a, b):
    if a is None or b is None or b == 0: return None
    return round(a / b, 4)


def compute_dcf(data, assumptions):
    periods = sorted(data.get("reporting_periods",[]));
    if not periods: return {"error": "No data"}
    latest = periods[-1]
    pl = data["statements"].get("income_statement",{}).get(latest,{})
    bs = data["statements"].get("balance_sheet",{}).get(latest,{})
    cf = data["statements"].get("cash_flow",{}).get(latest,{})

    ebit = pl.get("ebit")
    if ebit is None:
        pbt=pl.get("profit_before_tax"); fc=pl.get("finance_costs")
        if pbt and fc: ebit = pbt + fc

    pat=pl.get("profit_after_tax"); dep=pl.get("depreciation_amortization")
    cfo=cf.get("cash_from_operations"); capex=cf.get("cash_from_investing")
    tax_rate = assumptions.get("tax_rate", 0.2517)

    # WACC
    rfr=assumptions.get("risk_free_rate",0.071); erp=assumptions.get("equity_risk_premium",0.065)
    beta=assumptions.get("beta",1.0); cod=assumptions.get("cost_of_debt",0.09)
    eq_val=bs.get("total_shareholders_equity"); debt_val=bs.get("total_borrowings")
    if eq_val and debt_val is not None:
        tc = eq_val + debt_val; ew = eq_val/tc if tc>0 else 1; dw = debt_val/tc if tc>0 else 0
    else: ew=0.85; dw=0.15
    coe = rfr + beta*erp; atcod = cod*(1-tax_rate)
    wacc = ew*coe + dw*atcod
    wacc_info = {"risk_free_rate_pct":round(rfr*100,2),"beta":beta,"cost_of_equity_pct":round(coe*100,2),
                 "wacc_pct":round(wacc*100,2),"equity_weight_pct":round(ew*100,2),"debt_weight_pct":round(dw*100,2)}

    # FCFF
    fcff = None; method = ""
    if ebit and dep and capex: fcff = ebit*(1-tax_rate)+dep+capex; method="NOPAT+Dep+CapEx"
    elif cfo and capex: fcff = cfo+capex; method="CFO+CapEx"
    elif pat and dep: fcff = pat+dep; method="PAT+Dep (proxy)"
    if fcff is None: return {"error":"Cannot compute FCFF","wacc":wacc_info}

    growth = assumptions.get("revenue_growth_rates",[0.10,0.09,0.08,0.07,0.06])
    tg = assumptions.get("terminal_growth_rate",0.05)
    proj=[]; pvs=[]; cur=fcff
    for i,g in enumerate(growth):
        cur *= (1+g); df = 1/((1+wacc)**(i+1)); pv=cur*df
        proj.append({"year":i+1,"growth_pct":round(g*100,2),"fcff":round(cur,2),"pv":round(pv,2)})
        pvs.append(pv)

    if wacc <= tg: return {"error":"WACC must exceed terminal growth","wacc":wacc_info}
    tv = cur*(1+tg)/(wacc-tg); tv_pv = tv/((1+wacc)**len(growth))
    ev = sum(pvs)+tv_pv
    d = bs.get("total_borrowings",0) or 0; c = bs.get("cash_and_equivalents",0) or 0
    eqv = ev-d+c; shares = bs.get("number_of_shares")
    ivps = round(eqv/shares,2) if shares and shares>0 else None
    mp = assumptions.get("market_price")
    upside = round(((ivps-mp)/mp)*100,2) if ivps and mp else None

    return {"model":"DCF","base_year":latest,"base_fcff":round(fcff,2),"fcff_method":method,
            "wacc":wacc_info,"projections":proj,
            "terminal_value":{"terminal_growth_pct":round(tg*100,2),"tv":round(tv,2),"pv_tv":round(tv_pv,2)},
            "valuation":{"sum_pv_fcff":round(sum(pvs),2),"pv_terminal":round(tv_pv,2),
                "enterprise_value":round(ev,2),"less_debt":round(d,2),"plus_cash":round(c,2),
                "equity_value":round(eqv,2),"shares":shares,"intrinsic_value_per_share":ivps,
                "market_price":mp,"upside_downside_pct":upside}}


def compute_dupont(data):
    periods = sorted(data.get("reporting_periods",[])); results={}
    for p in periods:
        pl=data["statements"]["income_statement"].get(p,{}); bs=data["statements"]["balance_sheet"].get(p,{})
        pat=pl.get("profit_after_tax"); rev=pl.get("revenue_from_operations")
        ta=bs.get("total_assets"); eq=bs.get("total_shareholders_equity")
        npm=safe_divide(pat,rev); at=safe_divide(rev,ta); em=safe_divide(ta,eq)
        roe = round(npm*at*em*100,2) if npm and at and em else None
        results[p]={"net_profit_margin":round(npm,4) if npm else None,"asset_turnover":round(at,4) if at else None,
                    "equity_multiplier":round(em,4) if em else None,"roe_decomposed_pct":roe}
    return {"model":"DuPont","periods":results}


def compute_altman_z(data):
    periods = sorted(data.get("reporting_periods",[])); latest = periods[-1] if periods else None
    if not latest: return {"error":"No data"}
    pl=data["statements"]["income_statement"].get(latest,{}); bs=data["statements"]["balance_sheet"].get(latest,{})
    ca=bs.get("current_assets",0)or 0; cl_=bs.get("current_liabilities",0)or 0
    ta=bs.get("total_assets"); res=bs.get("reserves_and_surplus")
    ebit=pl.get("ebit"); eq=bs.get("total_shareholders_equity"); tl=bs.get("total_liabilities"); rev=pl.get("revenue_from_operations")
    if not ta or ta==0: return {"error":"Total Assets missing"}
    x1=(ca-cl_)/ta; x2=(res/ta) if res else 0; x3=(ebit/ta) if ebit else 0
    x4=(eq/tl) if eq and tl and tl>0 else 0; x5=(rev/ta) if rev else 0
    z = 1.2*x1 + 1.4*x2 + 3.3*x3 + 0.6*x4 + 1.0*x5
    zone = "Safe Zone" if z>2.99 else ("Grey Zone \u2014 monitor closely" if z>1.81 else "Distress Zone")
    return {"model":"Altman Z-Score","period":latest,"z_score":round(z,2),"assessment":zone,
            "components":{"X1":round(x1,4),"X2":round(x2,4),"X3":round(x3,4),"X4":round(x4,4),"X5":round(x5,4)}}


def run_full_modelling(data, assumptions=None):
    if assumptions is None: assumptions={}
    return {"company":data.get("company_name"),"models":{
        "dcf":compute_dcf(data,assumptions),"dupont":compute_dupont(data),"altman_z":compute_altman_z(data)}}
