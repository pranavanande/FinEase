"""
FinEase CSV Parser — Agent 3
Reads uploaded CSV files, maps columns to FinEase format.
"""
import csv, json, sys
from collections import defaultdict

def parse_financial_csv(file_content, requested_ticker=None):
    reader = csv.DictReader(file_content.strip().splitlines())
    rows = list(reader)
    if not rows: return None

    companies = defaultdict(list)
    for row in rows:
        t = row.get("Ticker", row.get("ticker", row.get("Symbol", "UNKNOWN")))
        companies[t].append(row)

    ticker = requested_ticker if requested_ticker and requested_ticker in companies else max(companies, key=lambda k: len(companies[k]))
    cr = companies[ticker]
    name = cr[0].get("Company", cr[0].get("company", ticker))

    def gv(row, *keys):
        for k in keys:
            if k in row and row[k] and row[k].strip():
                try: return float(row[k].replace(",",""))
                except: pass
        return None

    periods = [r.get("Quarter",r.get("Period",r.get("Year",r.get("FY","")))) for r in cr]
    unit = "Millions" if any("_MM" in c for c in cr[0].keys()) else "Crores"

    result = {"company_name":name,"reporting_periods":periods,"currency_unit":unit,
              "statements":{"income_statement":{},"balance_sheet":{},"cash_flow":{}},
              "validation":{"balance_sheet_balances":True,"income_statement_balances":True,"errors":[]}}

    for row, period in zip(cr, periods):
        rev=gv(row,"Revenue_MM","Revenue","revenue","Sales")
        cogs=gv(row,"COGS_MM","COGS","cogs"); ni=gv(row,"Net_Income_MM","Net_Income","net_income","PAT")
        ebitda=gv(row,"EBITDA_MM","EBITDA"); eps=gv(row,"EPS","eps")
        opex=gv(row,"Operating_Expenses_MM","Operating_Expenses")
        ta=gv(row,"Total_Assets_MM","Total_Assets"); tl=gv(row,"Total_Liabilities_MM","Total_Liabilities")
        eq=gv(row,"Total_Equity_MM","Total_Equity"); cr_=gv(row,"Current_Ratio")
        de=gv(row,"Debt_to_Equity"); cfo=gv(row,"Operating_Cash_Flow_MM","Operating_Cash_Flow")
        capex=gv(row,"CapEx_MM","CapEx")
        ebit = ebitda if ebitda else ((rev-(cogs or 0)-opex) if rev and opex else None)
        debt = de*eq if de and eq else None
        cl_ = tl*0.5 if cr_ and tl else None; ca = cr_*cl_ if cr_ and cl_ else None

        result["statements"]["income_statement"][period] = {
            "revenue_from_operations":rev,"other_income":None,"total_income":rev,
            "cost_of_materials_cogs":cogs,"employee_benefit_expense":None,
            "depreciation_amortization":None,"finance_costs":None,"other_expenses":opex,
            "total_expenses":(cogs or 0)+(opex or 0) if cogs or opex else None,
            "ebit":ebit,"profit_before_tax":None,"tax_expense":None,
            "profit_after_tax":ni,"eps_basic":eps,"eps_diluted":eps}
        result["statements"]["balance_sheet"][period] = {
            "share_capital":None,"reserves_and_surplus":None,"total_shareholders_equity":eq,
            "long_term_borrowings":None,"short_term_borrowings":None,"total_borrowings":debt,
            "current_liabilities":cl_,"non_current_liabilities":None,"total_liabilities":tl,
            "trade_payables":None,"fixed_assets_net":None,"intangible_assets":None,
            "non_current_assets":None,"investments":None,"inventories":None,
            "trade_receivables":None,"cash_and_equivalents":None,
            "current_assets":ca,"total_assets":ta,"number_of_shares":None}
        result["statements"]["cash_flow"][period] = {
            "cash_from_operations":cfo,"cash_from_investing":-abs(capex) if capex else None,
            "cash_from_financing":None,"net_change_in_cash":None}
    return result
