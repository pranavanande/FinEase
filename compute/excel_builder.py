"""
FinEase Excel Builder — Agent 7
Creates a downloadable .xlsx with 3 sheets and LIVE FORMULAS.
User changes an assumption -> entire model recalculates.
"""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, numbers
from openpyxl.utils import get_column_letter
import json, sys, os
try:
    from compute.financial_modelling import compute_dcf, DEFAULT_TAX_RATE
except ImportError:
    from financial_modelling import compute_dcf, DEFAULT_TAX_RATE


HEADER_FILL = PatternFill(start_color="1B4F72", end_color="1B4F72", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
SECTION_FILL = PatternFill(start_color="D6EAF8", end_color="D6EAF8", fill_type="solid")
SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="1B4F72")
INPUT_FILL = PatternFill(start_color="FFF9C4", end_color="FFF9C4", fill_type="solid")
NORMAL_FONT = Font(name="Calibri", size=11)
BOLD_FONT = Font(name="Calibri", size=11, bold=True)
PCT_FMT = '0.00"%"'
NUM_FMT = '#,##0.00'
RATIO_FMT = '0.00'
THIN_BORDER = Border(
    left=Side(style='thin'), right=Side(style='thin'),
    top=Side(style='thin'), bottom=Side(style='thin'))


def style_header_row(ws, row, max_col):
    for c in range(1, max_col+1):
        cell = ws.cell(row=row, column=c)
        cell.fill = HEADER_FILL; cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center"); cell.border = THIN_BORDER

def style_section_row(ws, row, max_col):
    for c in range(1, max_col+1):
        cell = ws.cell(row=row, column=c)
        cell.fill = SECTION_FILL; cell.font = SECTION_FONT; cell.border = THIN_BORDER

def style_data_cell(ws, row, col, fmt=None):
    cell = ws.cell(row=row, column=col)
    cell.font = NORMAL_FONT; cell.border = THIN_BORDER
    cell.alignment = Alignment(horizontal="right")
    if fmt: cell.number_format = fmt


def build_excel(structured_data, output_path="FinEase_Model.xlsx"):
    """Build complete Excel workbook with 3 sheets and live formulas."""
    wb = openpyxl.Workbook()
    periods = structured_data.get("reporting_periods", [])
    company = structured_data.get("company_name", "Company")
    currency = structured_data.get("currency_unit", "Crores")
    stmts = structured_data.get("statements", {})
    n = len(periods)

    # ================================================================
    # SHEET 1: FINANCIAL DATA
    # ================================================================
    ws1 = wb.active
    ws1.title = "Financial Data"
    ws1.sheet_properties.tabColor = "1B4F72"
    ws1.column_dimensions['A'].width = 35
    for i in range(n): ws1.column_dimensions[get_column_letter(i+2)].width = 16

    # Title
    ws1.cell(row=1, column=1, value=f"{company} — Financial Statements (₹ {currency})")
    ws1.cell(row=1,column=1).font = Font(name="Calibri", size=14, bold=True, color="1B4F72")

    # Headers
    r = 3
    ws1.cell(row=r, column=1, value="Particulars")
    for i, p in enumerate(periods): ws1.cell(row=r, column=i+2, value=p)
    style_header_row(ws1, r, n+1)

    # P&L section
    r = 4
    ws1.cell(row=r, column=1, value="INCOME STATEMENT"); style_section_row(ws1, r, n+1)
    pl_items = [
        ("Revenue from Operations", "revenue_from_operations"),
        ("Other Income", "other_income"),
        ("Total Income", "total_income"),
        ("Cost of Materials / COGS", "cost_of_materials_cogs"),
        ("Employee Expense", "employee_benefit_expense"),
        ("Depreciation & Amortization", "depreciation_amortization"),
        ("Finance Costs", "finance_costs"),
        ("Other Expenses", "other_expenses"),
        ("Total Expenses", "total_expenses"),
        ("EBIT", "ebit"),
        ("Profit Before Tax", "profit_before_tax"),
        ("Tax Expense", "tax_expense"),
        ("Profit After Tax (PAT)", "profit_after_tax"),
        ("EPS (Basic)", "eps_basic"),
    ]

    pl_row_map = {}
    for label, key in pl_items:
        r += 1
        ws1.cell(row=r, column=1, value=label).font = NORMAL_FONT
        if key in ("total_income","total_expenses","ebit","profit_after_tax"):
            ws1.cell(row=r, column=1).font = BOLD_FONT
        pl_row_map[key] = r
        for i, p in enumerate(periods):
            val = stmts.get("income_statement",{}).get(p,{}).get(key)
            if val is not None:
                ws1.cell(row=r, column=i+2, value=val)
            style_data_cell(ws1, r, i+2, NUM_FMT)

    # Balance Sheet section
    r += 2
    ws1.cell(row=r, column=1, value="BALANCE SHEET"); style_section_row(ws1, r, n+1)
    bs_items = [
        ("Share Capital", "share_capital"),
        ("Reserves & Surplus", "reserves_and_surplus"),
        ("Total Shareholders' Equity", "total_shareholders_equity"),
        ("Long-term Borrowings", "long_term_borrowings"),
        ("Short-term Borrowings", "short_term_borrowings"),
        ("Total Borrowings", "total_borrowings"),
        ("Current Liabilities", "current_liabilities"),
        ("Total Liabilities", "total_liabilities"),
        ("Fixed Assets (Net)", "fixed_assets_net"),
        ("Inventories", "inventories"),
        ("Trade Receivables", "trade_receivables"),
        ("Cash & Equivalents", "cash_and_equivalents"),
        ("Current Assets", "current_assets"),
        ("Total Assets", "total_assets"),
        ("Number of Shares (Cr)", "number_of_shares"),
    ]

    bs_row_map = {}
    for label, key in bs_items:
        r += 1
        ws1.cell(row=r, column=1, value=label).font = NORMAL_FONT
        if key in ("total_shareholders_equity","total_assets","total_borrowings"):
            ws1.cell(row=r, column=1).font = BOLD_FONT
        bs_row_map[key] = r
        for i, p in enumerate(periods):
            val = stmts.get("balance_sheet",{}).get(p,{}).get(key)
            if val is not None:
                ws1.cell(row=r, column=i+2, value=val)
            style_data_cell(ws1, r, i+2, NUM_FMT)

    # Cash Flow section
    r += 2
    ws1.cell(row=r, column=1, value="CASH FLOW STATEMENT"); style_section_row(ws1, r, n+1)
    cf_items = [
        ("Cash from Operations", "cash_from_operations"),
        ("Cash from Investing", "cash_from_investing"),
        ("Cash from Financing", "cash_from_financing"),
        ("Net Change in Cash", "net_change_in_cash"),
    ]
    cf_row_map = {}
    for label, key in cf_items:
        r += 1
        ws1.cell(row=r, column=1, value=label).font = NORMAL_FONT
        cf_row_map[key] = r
        for i, p in enumerate(periods):
            val = stmts.get("cash_flow",{}).get(p,{}).get(key)
            if val is not None:
                ws1.cell(row=r, column=i+2, value=val)
            style_data_cell(ws1, r, i+2, NUM_FMT)

    # ================================================================
    # SHEET 2: RATIO ANALYSIS (LIVE FORMULAS)
    # ================================================================
    ws2 = wb.create_sheet("Ratio Analysis")
    ws2.sheet_properties.tabColor = "2E86C1"
    ws2.column_dimensions['A'].width = 35
    for i in range(n): ws2.column_dimensions[get_column_letter(i+2)].width = 16

    ws2.cell(row=1, column=1, value=f"{company} — Ratio Analysis (Live Formulas)")
    ws2.cell(row=1,column=1).font = Font(name="Calibri", size=14, bold=True, color="2E86C1")

    r = 3
    ws2.cell(row=r, column=1, value="Ratio (year-end balances)"); 
    for i, p in enumerate(periods): ws2.cell(row=r, column=i+2, value=p)
    style_header_row(ws2, r, n+1)

    def add_ratio_section(ws, start_row, title, ratios):
        r = start_row
        ws.cell(row=r, column=1, value=title); style_section_row(ws, r, n+1)
        for label, formula_fn, fmt in ratios:
            r += 1
            ws.cell(row=r, column=1, value=label).font = NORMAL_FONT
            for i in range(n):
                col_letter = get_column_letter(i+2)
                formula = formula_fn(col_letter)
                if formula:
                    ws.cell(row=r, column=i+2, value=formula)
                style_data_cell(ws, r, i+2, fmt)
        return r + 1

    # Helper to build formulas referencing Sheet 1
    def ref(key, col):
        row_num = pl_row_map.get(key) or bs_row_map.get(key) or cf_row_map.get(key)
        if row_num: return f"'Financial Data'!{col}{row_num}"
        return None

    # Profitability
    r = add_ratio_section(ws2, 4, "PROFITABILITY", [
        ("Gross Profit Margin (%)", lambda c: f"=IF({ref('revenue_from_operations',c)}<>0,({ref('revenue_from_operations',c)}-{ref('cost_of_materials_cogs',c)})/{ref('revenue_from_operations',c)}*100,\"\")" if ref('revenue_from_operations',c) and ref('cost_of_materials_cogs',c) else None, PCT_FMT),
        ("Operating Profit Margin (%)", lambda c: f"=IF({ref('revenue_from_operations',c)}<>0,{ref('ebit',c)}/{ref('revenue_from_operations',c)}*100,\"\")" if ref('ebit',c) and ref('revenue_from_operations',c) else None, PCT_FMT),
        ("Net Profit Margin (%)", lambda c: f"=IF({ref('revenue_from_operations',c)}<>0,{ref('profit_after_tax',c)}/{ref('revenue_from_operations',c)}*100,\"\")" if ref('profit_after_tax',c) and ref('revenue_from_operations',c) else None, PCT_FMT),
        ("Return on Equity (%)", lambda c: f"=IF({ref('total_shareholders_equity',c)}<>0,{ref('profit_after_tax',c)}/{ref('total_shareholders_equity',c)}*100,\"\")" if ref('profit_after_tax',c) and ref('total_shareholders_equity',c) else None, PCT_FMT),
        ("Return on Assets (%)", lambda c: f"=IF({ref('total_assets',c)}<>0,{ref('profit_after_tax',c)}/{ref('total_assets',c)}*100,\"\")" if ref('profit_after_tax',c) and ref('total_assets',c) else None, PCT_FMT),
    ])

    # Liquidity
    r = add_ratio_section(ws2, r+1, "LIQUIDITY", [
        ("Current Ratio", lambda c: f"=IF({ref('current_liabilities',c)}<>0,{ref('current_assets',c)}/{ref('current_liabilities',c)},\"\")" if ref('current_assets',c) and ref('current_liabilities',c) else None, RATIO_FMT),
    ])

    # Leverage
    r = add_ratio_section(ws2, r+1, "LEVERAGE", [
        ("Debt-to-Equity", lambda c: f"=IF({ref('total_shareholders_equity',c)}<>0,{ref('total_borrowings',c)}/{ref('total_shareholders_equity',c)},\"\")" if ref('total_borrowings',c) and ref('total_shareholders_equity',c) else None, RATIO_FMT),
        ("Interest Coverage", lambda c: f"=IF({ref('finance_costs',c)}<>0,{ref('ebit',c)}/{ref('finance_costs',c)},\"\")" if ref('ebit',c) and ref('finance_costs',c) else None, RATIO_FMT),
    ])

    # Efficiency
    r = add_ratio_section(ws2, r+1, "EFFICIENCY", [
        ("Asset Turnover", lambda c: f"=IF({ref('total_assets',c)}<>0,{ref('revenue_from_operations',c)}/{ref('total_assets',c)},\"\")" if ref('revenue_from_operations',c) and ref('total_assets',c) else None, RATIO_FMT),
    ])

    # ================================================================
    # SHEET 3: DCF MODEL (EDITABLE ASSUMPTIONS)
    # ================================================================
    ws3 = wb.create_sheet("DCF Model")
    ws3.sheet_properties.tabColor = "27AE60"
    ws3.column_dimensions['A'].width = 30
    for i in range(8): ws3.column_dimensions[get_column_letter(i+2)].width = 16

    ws3.cell(row=1, column=1, value=f"{company} — DCF Valuation Model")
    ws3.cell(row=1,column=1).font = Font(name="Calibri", size=14, bold=True, color="27AE60")

    # Get latest data for defaults
    latest = periods[-1] if periods else None
    latest_pl = stmts.get("income_statement",{}).get(latest,{}) if latest else {}
    latest_bs = stmts.get("balance_sheet",{}).get(latest,{}) if latest else {}
    latest_cf = stmts.get("cash_flow",{}).get(latest,{}) if latest else {}

    # Use the SAME inputs and method as the Python DCF, so app and workbook agree.
    dcf = compute_dcf(structured_data, {})
    base = dcf.get("base_inputs", {}) if "error" not in dcf else {}
    w = dcf.get("wacc", {})
    mkt = structured_data.get("market_data", {}) or {}
    cfo_val = base.get("cfo")
    int_val = base.get("interest")
    capex_val = base.get("capex")
    debt_val = latest_bs.get("total_borrowings")
    cash_val = latest_bs.get("cash_and_equivalents")
    equity_val = w.get("equity_value_for_weights")
    shares_val = latest_bs.get("number_of_shares") or mkt.get("shares_outstanding_cr")
    tax_default = w.get("tax_rate_pct", round(DEFAULT_TAX_RATE * 100, 2))
    price_default = mkt.get("current_price") or 0
    if "error" in dcf:
        ws3.cell(row=2, column=1, value=f"Note: DCF inputs incomplete — {dcf['error']}. Fill the blank base-year cells to use this sheet.")
        ws3.cell(row=2, column=1).font = Font(name="Calibri", size=10, italic=True, color="A32D2D")

    # ASSUMPTIONS SECTION (yellow = editable by user)
    r = 3
    ws3.cell(row=r, column=1, value="ASSUMPTIONS (edit yellow cells)")
    style_section_row(ws3, r, 3)

    assumptions = [
        (4, "Tax Rate (%)", tax_default),
        (5, "Risk-Free Rate (%)", 7.10),
        (6, "Equity Risk Premium (%)", 6.50),
        (7, "Beta", 1.00),
        (8, "Cost of Debt Pre-Tax (%)", 9.00),
        (9, "Terminal Growth Rate (%)", 5.00),
        (10, "Year 1 Growth (%)", 10.0),
        (11, "Year 2 Growth (%)", 9.0),
        (12, "Year 3 Growth (%)", 8.0),
        (13, "Year 4 Growth (%)", 7.0),
        (14, "Year 5 Growth (%)", 6.0),
        (15, "Current Market Price (per share)", price_default),
    ]
    for row_n, label, default in assumptions:
        ws3.cell(row=row_n, column=1, value=label).font = NORMAL_FONT
        c = ws3.cell(row=row_n, column=2, value=default)
        c.fill = INPUT_FILL; c.font = BOLD_FONT; c.border = THIN_BORDER

    # BASE DATA
    r = 17
    ws3.cell(row=r, column=1, value="BASE YEAR DATA"); style_section_row(ws3, r, 3)
    base_data = [(18,"Base Year",latest),(19,"Cash from Operations",cfo_val),(20,"Interest (Finance Costs)",int_val),
                 (21,"CapEx (" + ("reported" if "reported" in dcf.get("fcff_method","") else "proxy: ΔFixed Assets + Dep") + ")",capex_val),
                 (22,"Total Debt",debt_val),(23,"Cash & Equivalents (blank = not available)",cash_val),
                 (24,"Equity Value for Weights (" + w.get("weight_basis","n/a") + ")",equity_val),
                 (25,"Shares Outstanding (Cr)",shares_val)]
    for row_n, label, val in base_data:
        ws3.cell(row=row_n, column=1, value=label).font = NORMAL_FONT
        ws3.cell(row=row_n, column=2, value=val).font = NORMAL_FONT
        if val is None: ws3.cell(row=row_n, column=2).fill = INPUT_FILL
        ws3.cell(row=row_n, column=2).number_format = NUM_FMT
        ws3.cell(row=row_n, column=2).border = THIN_BORDER

    # WACC CALCULATION
    r = 27
    ws3.cell(row=r, column=1, value="WACC CALCULATION"); style_section_row(ws3, r, 3)
    ws3.cell(row=28, column=1, value="Equity Weight").font = NORMAL_FONT
    ws3.cell(row=28, column=2, value="=B24/(B24+B22)*100"); style_data_cell(ws3,28,2,PCT_FMT)
    ws3.cell(row=29, column=1, value="Debt Weight").font = NORMAL_FONT
    ws3.cell(row=29, column=2, value="=B22/(B24+B22)*100"); style_data_cell(ws3,29,2,PCT_FMT)
    ws3.cell(row=30, column=1, value="Cost of Equity (%)").font = NORMAL_FONT
    ws3.cell(row=30, column=2, value="=B5+B7*B6"); style_data_cell(ws3,30,2,PCT_FMT)
    ws3.cell(row=31, column=1, value="After-Tax Cost of Debt (%)").font = NORMAL_FONT
    ws3.cell(row=31, column=2, value="=B8*(1-B4/100)"); style_data_cell(ws3,31,2,PCT_FMT)
    ws3.cell(row=32, column=1, value="WACC (%)").font = BOLD_FONT
    ws3.cell(row=32, column=2, value="=(B28*B30+B29*B31)/100")
    ws3.cell(row=32, column=2).font = BOLD_FONT; style_data_cell(ws3,32,2,PCT_FMT)

    # FCFF PROJECTION
    r = 34
    ws3.cell(row=r, column=1, value="FCFF PROJECTION"); style_section_row(ws3, r, 7)
    ws3.cell(row=35, column=1, value="Base FCFF = CFO + Interest×(1−t) − CapEx").font = BOLD_FONT
    ws3.cell(row=35, column=2, value="=B19+B20*(1-B4/100)-B21")
    ws3.cell(row=35, column=2).font = BOLD_FONT; ws3.cell(row=35,column=2).number_format = NUM_FMT

    # Year headers
    for yr in range(1, 6):
        col = yr + 1
        ws3.cell(row=36, column=1, value=""); 
        ws3.cell(row=36, column=col, value=f"Year {yr}")
    style_header_row(ws3, 36, 7)

    # Growth rates row
    ws3.cell(row=37, column=1, value="Growth Rate (%)").font = NORMAL_FONT
    for yr in range(1, 6):
        ws3.cell(row=37, column=yr+1, value=f"=B{9+yr}")
        style_data_cell(ws3, 37, yr+1, PCT_FMT)

    # Projected FCFF row
    ws3.cell(row=38, column=1, value="Projected FCFF").font = BOLD_FONT
    ws3.cell(row=38, column=2, value="=B35*(1+B37/100)")
    for yr in range(2, 6):
        col = yr + 1; prev_col = get_column_letter(col-1)
        ws3.cell(row=38, column=col, value=f"={prev_col}38*(1+{get_column_letter(col)}37/100)")
    for c in range(2, 7): style_data_cell(ws3, 38, c, NUM_FMT)

    # Discount factor row
    ws3.cell(row=39, column=1, value="Discount Factor").font = NORMAL_FONT
    for yr in range(1, 6):
        ws3.cell(row=39, column=yr+1, value=f"=1/(1+B32/100)^{yr}")
        style_data_cell(ws3, 39, yr+1, '0.0000')

    # PV of FCFF row
    ws3.cell(row=40, column=1, value="PV of FCFF").font = NORMAL_FONT
    for yr in range(1, 6):
        col = yr + 1; cl = get_column_letter(col)
        ws3.cell(row=40, column=col, value=f"={cl}38*{cl}39")
        style_data_cell(ws3, 40, col, NUM_FMT)

    # TERMINAL VALUE & VALUATION
    r = 42
    ws3.cell(row=r, column=1, value="VALUATION"); style_section_row(ws3, r, 3)
    val_rows = [
        (43, "Sum of PV of FCFF", "=SUM(B40:F40)"),
        (44, "Terminal FCFF", "=F38*(1+B9/100)"),
        (45, "Terminal Value", "=B44/(B32/100-B9/100)"),
        (46, "PV of Terminal Value", "=B45/(1+B32/100)^5"),
        (47, "Enterprise Value", "=B43+B46"),
        (48, "Less: Debt", "=B22"),
        (49, "Plus: Cash", "=B23"),
        (50, "Equity Value", "=B47-B48+B49"),
        (51, "Shares Outstanding (Cr)", "=B25"),
        (52, "Intrinsic Value per Share", '=IF(B51>0,B50/B51,"N/A — enter shares in B25")'),
    ]
    for row_n, label, formula in val_rows:
        ws3.cell(row=row_n, column=1, value=label).font = NORMAL_FONT
        if label in ("Enterprise Value","Equity Value","Intrinsic Value per Share"):
            ws3.cell(row=row_n, column=1).font = BOLD_FONT
        ws3.cell(row=row_n, column=2, value=formula)
        ws3.cell(row=row_n, column=2).number_format = NUM_FMT
        ws3.cell(row=row_n, column=2).border = THIN_BORDER

    # Upside/Downside
    ws3.cell(row=54, column=1, value="MARKET COMPARISON").font = BOLD_FONT
    ws3.cell(row=55, column=1, value="Current Market Price").font = NORMAL_FONT
    ws3.cell(row=55, column=2, value="=B15"); ws3.cell(row=55,column=2).number_format = NUM_FMT
    ws3.cell(row=56, column=1, value="Upside / Downside (%)").font = BOLD_FONT
    ws3.cell(row=56, column=2, value='=IF(B55>0,(B52-B55)/B55*100,"Enter market price in B15")')
    ws3.cell(row=56, column=2).number_format = PCT_FMT

    wb.save(output_path)
    return output_path


if __name__ == "__main__":
    with open(sys.argv[1]) as f: data = json.load(f)
    out = sys.argv[2] if len(sys.argv)>2 else "FinEase_Model.xlsx"
    build_excel(data, out)
    print(f"Excel saved: {out}")
