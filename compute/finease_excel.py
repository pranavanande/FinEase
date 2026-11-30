"""
FinEase Excel builder — writes every company in the same layout as the
Varnika Coatings DCF case: Instructions, Summary, Income_Statement, Balance_Sheet,
Cash_Flow, Ratios, Assumptions, Forecast_FCFF, Valuation.

Historical numbers are typed in (blue). Everything else is a live Excel formula
(black; green = link to another sheet), so editing a yellow assumption reflows
the forecast and valuation.

Usage:
    from finease_excel import build_workbook
    build_workbook(structured_data, "MARUTI_FinEase_Model.xlsx")
"""
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter as L

FONT = "Arial"
NAVY = "1F3864"
F_TITLE = Font(name=FONT, size=13, bold=True, color=NAVY)
F_HDR = Font(name=FONT, bold=True, color="FFFFFF")
F_BOLD = Font(name=FONT, bold=True)
F_NORMAL = Font(name=FONT)
F_INPUT = Font(name=FONT, color="0000FF")
F_LINK = Font(name=FONT, color="008000")
F_CHECK = Font(name=FONT, color="FF0000", italic=True)
F_NOTE = Font(name=FONT, italic=True, color="595959", size=9)
FILL_HDR = PatternFill("solid", fgColor=NAVY)
FILL_SECTION = PatternFill("solid", fgColor="D9E1F2")
FILL_YELLOW = PatternFill("solid", fgColor="FFFF00")
FILL_GREEN = PatternFill("solid", fgColor="C6EFCE")
THIN_TOP = Border(top=Side(style="thin", color="808080"))

NUM = '#,##0.0;(#,##0.0);"-"'
PCT = '0.0%;(0.0%);"-"'
DAYS = '#,##0;(#,##0);"-"'
MULT = '0.0"x";(0.0"x");"-"'
RS = '"₹"#,##0.0;("₹"#,##0.0);"-"'


# ----------------------------------------------------------------- helpers
def _header(ws, r, labels, first="Particulars"):
    ws.cell(row=r, column=1, value=first)
    for i, lab in enumerate(labels):
        ws.cell(row=r, column=i + 2, value=lab)
    for c in range(1, len(labels) + 2):
        cell = ws.cell(row=r, column=c)
        cell.font = F_HDR; cell.fill = FILL_HDR
        cell.alignment = Alignment(horizontal="left" if c == 1 else "right")


def _section(ws, r, text, ncols):
    ws.cell(row=r, column=1, value=text).font = F_BOLD
    for c in range(1, ncols + 2):
        ws.cell(row=r, column=c).fill = FILL_SECTION


def _data_row(ws, r, label, values, fmt=NUM, bold=False):
    ws.cell(row=r, column=1, value=label).font = F_BOLD if bold else F_NORMAL
    for i, v in enumerate(values):
        cell = ws.cell(row=r, column=i + 2, value=None if v is None else round(float(v), 2))
        cell.font = F_INPUT; cell.number_format = fmt


def _formula_row(ws, r, label, fn, ncols, fmt=NUM, bold=False, font=None, start=0, border=False):
    """fn(col_letter, i) -> formula string (or None to leave blank)."""
    ws.cell(row=r, column=1, value=label).font = F_BOLD if bold else F_NORMAL
    for i in range(start, ncols):
        col = L(i + 2)
        f = fn(col, i)
        if f is None: continue
        cell = ws.cell(row=r, column=i + 2, value=f)
        is_link = "!" in f
        cell.font = font or (F_LINK if is_link else (F_BOLD if bold else F_NORMAL))
        cell.number_format = fmt
    if border:
        for c in range(1, ncols + 2):
            ws.cell(row=r, column=c).border = THIN_TOP


def _check_row(ws, r, label, fn, ncols, start=0):
    ws.cell(row=r, column=1, value=label).font = F_CHECK
    for i in range(start, ncols):
        cell = ws.cell(row=r, column=i + 2, value=fn(L(i + 2), i))
        cell.font = F_CHECK; cell.number_format = '#,##0.0;(#,##0.0);0.0'


def _widths(ws, first=52, other=13, n=8, extra=None):
    ws.column_dimensions["A"].width = first
    for c in range(2, n + 2):
        ws.column_dimensions[L(c)].width = other
    for col, w in (extra or {}).items():
        ws.column_dimensions[col].width = w
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "B4"


def _note(ws, r, text, col=1):
    ws.cell(row=r, column=col, value=text).font = F_NOTE


# ----------------------------------------------------------------- main
def build_workbook(data, path):
    det = data["detail"]["by_year"]
    fy_all = data["detail"]["periods"]          # Y0 .. Y5 (Y0 = opening balance sheet only)
    fy = fy_all[1:]                              # Y1 .. Y5
    n = len(fy)
    last_fy = fy[-1]
    try:
        last_year = int(last_fy[2:6])
    except ValueError:
        last_year = 2026
    fc_labels = [f"FY{str(last_year + k)[-2:]}E" for k in range(1, 6)]
    hist_labels = [f"FY{f[4:6]}" if f.startswith("FY") and len(f) == 6 else f for f in fy]
    hist_all_labels = [f"FY{f[4:6]}" if f.startswith("FY") and len(f) == 6 else f for f in fy_all]
    name = data["company_name"]
    md = data.get("market_data", {})
    val = data.get("validation", {})

    P = lambda f, k: det[f]["pl"].get(k)
    B = lambda f, k: det[f]["bs"].get(k)
    C = lambda f, k: det[f]["cf"].get(k)

    wb = Workbook()
    ws_ins = wb.active; ws_ins.title = "Instructions"
    ws_sum = wb.create_sheet("Summary")
    IS = wb.create_sheet("Income_Statement")
    BS = wb.create_sheet("Balance_Sheet")
    CF = wb.create_sheet("Cash_Flow")
    RT = wb.create_sheet("Ratios")
    AS = wb.create_sheet("Assumptions")
    FC = wb.create_sheet("Forecast_FCFF")
    VA = wb.create_sheet("Valuation")
    SD = wb.create_sheet("Screener_Data")

    # ================================================= Screener_Data: screener's tables as shown on the site
    # Columns B..G = Y0..Y5. Every number in the three statements links here.
    view = data.get("screener_view") or {"sections": []}
    ws = SD; ns = len(fy_all)
    ws["A1"] = f"{name} — screener.in data as displayed ({data.get('source', 'screener.in')}, ₹ crore)"
    ws["A1"].font = F_TITLE
    _note(ws, 2, "Same row names and order as the screener website, with every '+' row expanded (indented). "
                 "Tick any number here against the site; the statement sheets link to these cells.")
    _header(ws, 3, [p for p in view.get("periods", hist_all_labels)], first="Screener row")
    sd_row = {}                     # (section, parent_key or None, key) -> row
    r = 4
    for sec in view["sections"]:
        _section(ws, r, sec["title"], ns); r += 1
        for row in sec["rows"]:
            is_child = row["parent"] is not None
            ws.cell(row=r, column=1, value=("      " if is_child else "") + row["label"]).font = F_NORMAL if is_child else F_BOLD
            pct = row["label"].strip().endswith("%")
            for i, vv in enumerate(row["values"]):
                c = ws.cell(row=r, column=i + 2, value=None if vv is None else (vv / 100 if pct else vv))
                c.font = F_INPUT; c.number_format = PCT if pct else NUM
            sd_row[(sec["section"], row["parent"], row["key"])] = r
            r += 1
        r += 1
    _widths(ws, first=46, n=ns)

    def sd(sec, key, parent=None, col=None):
        """Reference to a Screener_Data cell, or None if screener did not report that row."""
        rr = sd_row.get((sec, parent, key.lower()))
        return None if rr is None else f"Screener_Data!{col}{rr}"
    def sdz(sec, key, parent=None, col=None):
        ref = sd(sec, key, parent, col)
        return ref if ref else "0"
    nxt = lambda c: L(ord(c) - 64 + 1)        # IS/CF column -> matching Screener_Data / BS column
    PLs, BSs, CFs = "profit-loss", "balance-sheet", "cash-flow"
    def exp_item(col, words):
        """Sum of expense breakdown rows whose name contains any of `words` (₹ crore)."""
        refs = [f"Screener_Data!{col}{rr}" for (s_, p_, k_), rr in sd_row.items()
                if s_ == PLs and p_ == "expenses" and any(w in k_ for w in words)]
        return "+".join(refs) if refs else "0"

    def link_row(ws, r, label, fn, ncols, bold=False, border=False):
        _formula_row(ws, r, label, fn, ncols, bold=bold, border=border, font=None)

    # ================================================= Income statement (B..F = Y1..Y5)
    ws = IS
    ws["A1"] = f"{name} — Income statement (year ended 31 March, ₹ crore)"; ws["A1"].font = F_TITLE
    _note(ws, 2, f"Source: {data.get('source', 'screener.in')}. Green = linked to Screener_Data; black = formula.")
    _header(ws, 3, hist_labels)
    link_row(ws, 4, "Revenue from operations (screener: Sales)", lambda c, i: f"={sdz(PLs, 'sales', col=nxt(c))}", n, bold=True)
    link_row(ws, 5, "Cost of materials (COGS)", lambda c, i: f"={exp_item(nxt(c), ['material', 'manufactur'])}", n)
    _formula_row(ws, 6, "Gross profit", lambda c, i: f"={c}4-{c}5", n, bold=True)
    link_row(ws, 7, "Employee benefit expenses", lambda c, i: f"={exp_item(nxt(c), ['employee'])}", n)
    link_row(ws, 8, "Other operating expenses (screener Expenses − COGS − employee)",
             lambda c, i: f"={sdz(PLs, 'expenses', col=nxt(c))}-{c}5-{c}7", n)
    _formula_row(ws, 9, "EBITDA (screener: Operating Profit)", lambda c, i: f"={c}6-{c}7-{c}8", n, bold=True, border=True)
    link_row(ws, 10, "Depreciation & amortisation", lambda c, i: f"={sdz(PLs, 'depreciation', col=nxt(c))}", n)
    _formula_row(ws, 11, "EBIT (operating profit)", lambda c, i: f"={c}9-{c}10", n, bold=True)
    link_row(ws, 12, "Other income (recurring)", lambda c, i:
             f"={sdz(PLs, 'other income', col=nxt(c))}-{sdz(PLs, 'exceptional items', 'other income', nxt(c))}", n)
    link_row(ws, 13, "Exceptional items", lambda c, i: f"={sdz(PLs, 'exceptional items', 'other income', nxt(c))}", n)
    link_row(ws, 14, "Finance costs (screener: Interest)", lambda c, i: f"={sdz(PLs, 'interest', col=nxt(c))}", n)
    _formula_row(ws, 15, "Profit before tax", lambda c, i: f"={c}11+{c}12+{c}13-{c}14", n, bold=True, border=True)
    link_row(ws, 16, "Tax expense (PBT + associates + minority − net profit)", lambda c, i:
             f"={sdz(PLs, 'profit before tax', col=nxt(c))}+{c}18-{sdz(PLs, 'net profit', col=nxt(c))}", n)
    _formula_row(ws, 17, "Profit after tax (before associates & minority)", lambda c, i: f"={c}15-{c}16", n)
    link_row(ws, 18, "Share of associates + minority share", lambda c, i:
             f"={sdz(PLs, 'profit from associates', 'net profit', nxt(c))}+{sdz(PLs, 'minority share', 'net profit', nxt(c))}", n)
    _formula_row(ws, 19, "Net profit", lambda c, i: f"={c}17+{c}18", n, bold=True, border=True)
    link_row(ws, 21, "Dividends paid (memo, from cash flow)", lambda c, i:
             f"=-{sdz(CFs, 'dividends paid', 'cash from financing activity', nxt(c))}", n)
    _data_row(ws, 22, "Shares outstanding (crore)", [P(f, "shares_cr") for f in fy], fmt='#,##0.00')
    ws.cell(row=22, column=1).comment = Comment("Profit for EPS ÷ EPS from screener; years with very small "
                                                "profit use the nearest later year. Latest = market cap ÷ price.", "FinEase")
    link_row(ws, 23, "EPS (₹, screener)", lambda c, i: f"={sdz(PLs, 'eps in rs', col=nxt(c))}", n)
    for cc in range(2, n + 2): ws.cell(row=23, column=cc).number_format = '#,##0.00'
    _check_row(ws, 24, "Check: EBITDA vs screener Operating Profit",
               lambda c, i: f"=ROUND({c}9-{sdz(PLs, 'operating profit', col=nxt(c))},0)", n)
    _check_row(ws, 25, "Check: PBT vs screener Profit before tax",
               lambda c, i: f"=ROUND({c}15-{sdz(PLs, 'profit before tax', col=nxt(c))},0)", n)
    _check_row(ws, 26, "Check: net profit vs screener Net Profit",
               lambda c, i: f"=ROUND({c}19-{sdz(PLs, 'net profit', col=nxt(c))},0)", n)
    _note(ws, 28, "Screener rounds every row to whole crores, so a check can read ±1 when the pieces are added up.")
    _widths(ws, n=n)

    # ================================================= Balance sheet (B..G = Y0..Y5)
    ws = BS; nb = len(fy_all)
    ws["A1"] = f"{name} — Balance sheet (as at 31 March, ₹ crore)"; ws["A1"].font = F_TITLE
    _note(ws, 2, "Every line links to Screener_Data. (balancing) = screener total minus its listed breakdown.")
    _header(ws, 3, hist_all_labels)
    OA, OL, BR = "other assets", "other liabilities", "borrowings"
    _section(ws, 4, "ASSETS", nb)
    link_row(ws, 5, "Cash & equivalents", lambda c, i: f"={sdz(BSs, 'cash equivalents', OA, c)}", nb)
    link_row(ws, 6, "Trade receivables", lambda c, i: f"={sdz(BSs, 'trade receivables', OA, c)}", nb)
    link_row(ws, 7, "Inventories", lambda c, i: f"={sdz(BSs, 'inventories', OA, c)}", nb)
    link_row(ws, 8, "Loans & advances", lambda c, i: f"={sdz(BSs, 'loans n advances', OA, c)}", nb)
    link_row(ws, 9, "Other asset items", lambda c, i: f"={sdz(BSs, OA, col=c)}-SUM({c}5:{c}8)", nb)
    _formula_row(ws, 10, "Other Assets (screener)", lambda c, i: f"=SUM({c}5:{c}9)", nb, bold=True, border=True)
    link_row(ws, 11, "Fixed Assets (net block)", lambda c, i: f"={sdz(BSs, 'fixed assets', col=c)}", nb)
    link_row(ws, 12, "CWIP", lambda c, i: f"={sdz(BSs, 'cwip', col=c)}", nb)
    link_row(ws, 13, "Investments", lambda c, i: f"={sdz(BSs, 'investments', col=c)}", nb)
    _formula_row(ws, 14, "TOTAL ASSETS", lambda c, i: f"={c}10+{c}11+{c}12+{c}13", nb, bold=True, border=True)
    _section(ws, 16, "EQUITY AND LIABILITIES", nb)
    link_row(ws, 17, "Trade payables", lambda c, i: f"={sdz(BSs, 'trade payables', OL, c)}", nb)
    link_row(ws, 18, "Advance from customers", lambda c, i: f"={sdz(BSs, 'advance from customers', OL, c)}", nb)
    link_row(ws, 19, "Other liability items", lambda c, i: f"={sdz(BSs, OL, col=c)}-SUM({c}17:{c}18)-{c}20", nb)
    link_row(ws, 20, "Non-controlling interest", lambda c, i: f"={sdz(BSs, 'non controlling int', OL, c)}", nb)
    _formula_row(ws, 21, "Other Liabilities (screener)", lambda c, i: f"=SUM({c}17:{c}20)", nb, bold=True, border=True)
    link_row(ws, 22, "Long-term borrowings", lambda c, i: f"={sdz(BSs, 'long term borrowings', BR, c)}", nb)
    link_row(ws, 23, "Short-term borrowings", lambda c, i: f"={sdz(BSs, 'short term borrowings', BR, c)}", nb)
    link_row(ws, 24, "Lease liabilities", lambda c, i: f"={sdz(BSs, 'lease liabilities', BR, c)}", nb)
    link_row(ws, 25, "Other borrowings", lambda c, i: f"={sdz(BSs, BR, col=c)}-SUM({c}22:{c}24)", nb)
    _formula_row(ws, 26, "Borrowings (screener)", lambda c, i: f"=SUM({c}22:{c}25)", nb, bold=True, border=True)
    link_row(ws, 27, "Equity Capital", lambda c, i: f"={sdz(BSs, 'equity capital', col=c)}", nb)
    link_row(ws, 28, "Reserves", lambda c, i: f"={sdz(BSs, 'reserves', col=c)}", nb)
    _formula_row(ws, 29, "Total equity", lambda c, i: f"={c}27+{c}28", nb, bold=True)
    _formula_row(ws, 30, "TOTAL EQUITY AND LIABILITIES (screener: Total Liabilities)",
                 lambda c, i: f"={c}21+{c}26+{c}29", nb, bold=True, border=True)
    _check_row(ws, 31, "Check: assets − (equity + liabilities)", lambda c, i: f"=ROUND({c}14-{c}30,0)", nb)
    _check_row(ws, 32, "Check: total assets vs screener Total Assets",
               lambda c, i: f"=ROUND({c}14-{sdz(BSs, 'total assets', col=c)},0)", nb)
    _check_row(ws, 33, "Check: total liabilities vs screener Total Liabilities",
               lambda c, i: f"=ROUND({c}30-{sdz(BSs, 'total liabilities', col=c)},0)", nb)
    _note(ws, 35, "Screener rounds every row to whole crores, so a check can read ±1 when the pieces are added up.")
    _widths(ws, n=nb)

    # ================================================= Cash flow (B..F = Y1..Y5)
    ws = CF
    ws["A1"] = f"{name} — Cash flow statement (₹ crore)"; ws["A1"].font = F_TITLE
    _note(ws, 2, "Sign convention: outflows negative. Every line links to Screener_Data.")
    _header(ws, 3, hist_labels)
    OP, IV, FN = "cash from operating activity", "cash from investing activity", "cash from financing activity"
    cfo_lines = [(4, "Profit before tax", ["profit before tax"]), (5, "Depreciation", ["depreciation"]),
                 (6, "Interest", ["interest"]), (7, "Provisions & other adjustments", ["provisions", "other adjustments"]),
                 (8, "Receivables", ["receivables"]), (9, "Inventory", ["inventory"]), (10, "Payables", ["payables"]),
                 (11, "Loans & advances", ["loans advances"]), (12, "Other WC items", ["other wc items"]),
                 (13, "Direct taxes", ["direct taxes"])]
    def sum_refs(parent, keys, col):
        refs = [sd(CFs, k, parent, col) for k in keys]
        refs = [x for x in refs if x]
        return "+".join(refs) if refs else "0"
    for r_, lab, keys in cfo_lines:
        link_row(ws, r_, lab, lambda c, i, keys=keys: f"={sum_refs(OP, keys, nxt(c))}", n)
    link_row(ws, 14, "Other operating items (e.g. exceptional CF items)",
             lambda c, i: f"={sdz(CFs, OP, col=nxt(c))}-SUM({c}4:{c}13)", n)
    _formula_row(ws, 15, "Cash from Operating Activity", lambda c, i: f"=SUM({c}4:{c}14)", n, bold=True, border=True)
    cfi_lines = [(17, "Fixed assets purchased (capex)", ["fixed assets purchased"]),
                 (18, "Fixed assets sold", ["fixed assets sold"]),
                 (19, "Investments purchased", ["investments purchased"]), (20, "Investments sold", ["investments sold"]),
                 (21, "Interest & dividends received", ["interest received", "dividends received"])]
    for r_, lab, keys in cfi_lines:
        link_row(ws, r_, lab, lambda c, i, keys=keys: f"={sum_refs(IV, keys, nxt(c))}", n)
    link_row(ws, 22, "Other investing items (acquisitions, group cos, other)",
             lambda c, i: f"={sdz(CFs, IV, col=nxt(c))}-SUM({c}17:{c}21)", n)
    _formula_row(ws, 23, "Cash from Investing Activity", lambda c, i: f"=SUM({c}17:{c}22)", n, bold=True, border=True)
    cff_lines = [(25, "Proceeds from shares", ["proceeds from shares"]),
                 (26, "Proceeds from borrowings", ["proceeds from borrowings"]),
                 (27, "Repayment of borrowings", ["repayment of borrowings"]),
                 (28, "Interest paid", ["interest paid fin"]), (29, "Dividends paid", ["dividends paid"]),
                 (30, "Lease / financial liabilities", ["financial liabilities"])]
    for r_, lab, keys in cff_lines:
        link_row(ws, r_, lab, lambda c, i, keys=keys: f"={sum_refs(FN, keys, nxt(c))}", n)
    link_row(ws, 31, "Other financing items", lambda c, i: f"={sdz(CFs, FN, col=nxt(c))}-SUM({c}25:{c}30)", n)
    _formula_row(ws, 32, "Cash from Financing Activity", lambda c, i: f"=SUM({c}25:{c}31)", n, bold=True, border=True)
    _formula_row(ws, 34, "Net Cash Flow", lambda c, i: f"={c}15+{c}23+{c}32", n, bold=True)
    _formula_row(ws, 35, "Free cash flow (CFO + capex)", lambda c, i: f"={c}15+{c}17", n)
    _check_row(ws, 36, "Check: net cash flow vs screener Net Cash Flow",
               lambda c, i: f"=ROUND({c}34-{sdz(CFs, 'net cash flow', col=nxt(c))},0)", n)
    _note(ws, 38, "No closing-cash vs balance-sheet check: screener's balance-sheet 'Cash Equivalents' includes bank "
                  "balances that the cash-flow statement's cash definition excludes, so the two rarely match.")
    _widths(ws, n=n)

    # ================================================= Ratios (B..F = Y1..Y5, G = average)
    ws = RT
    ws["A1"] = "Historical drivers and ratio analysis"; ws["A1"].font = F_TITLE
    _note(ws, 2, "Column G = 5-year average; it feeds the default assumptions. Balance-sheet items use year-end values "
                 "(BS column = IS column + 1).")
    _header(ws, 3, hist_labels + ["Average"], first="Driver")
    ws.cell(row=3, column=9, value="Formula").font = F_HDR
    ws.cell(row=3, column=9).fill = FILL_HDR
    prev_rev = P(fy_all[0], "revenue") or 0
    iS, bS, cF = "Income_Statement!", "Balance_Sheet!", "Cash_Flow!"
    nb_ = lambda c: L(ord(c) - 64 + 1)            # matching balance-sheet column (one to the right)
    pb_ = lambda c: c                              # opening balance-sheet column
    def g(c, i):
        if i == 0:
            ref = sd(PLs, "sales", col="B")
            return f"=IF({ref}=0,0,{iS}B4/{ref}-1)" if ref else f"={iS}B4/{prev_rev}-1"
        return f"={iS}{c}4/{iS}{L(ord(c)-65)}4-1"
    def guard(num, den):
        return f"=IF({den}=0,0,{num}/{den})"
    drivers = [
        (4, "Revenue growth", g, PCT, f"Revenue ÷ previous-year revenue − 1 ({fy_all[0]} revenue ₹{prev_rev:,.0f} cr)"),
        (5, "COGS % of revenue", lambda c, i: guard(f"{iS}{c}5", f"{iS}{c}4"), PCT, "COGS ÷ revenue"),
        (6, "Gross margin", lambda c, i: guard(f"{iS}{c}6", f"{iS}{c}4"), PCT, "Gross profit ÷ revenue"),
        (7, "Employee cost % of revenue", lambda c, i: guard(f"{iS}{c}7", f"{iS}{c}4"), PCT, "Employee expenses ÷ revenue"),
        (8, "Other opex % of revenue", lambda c, i: guard(f"{iS}{c}8", f"{iS}{c}4"), PCT, "Other operating expenses ÷ revenue"),
        (9, "EBITDA margin", lambda c, i: guard(f"{iS}{c}9", f"{iS}{c}4"), PCT, "EBITDA ÷ revenue"),
        (10, "D&A % of opening net fixed assets", lambda c, i: guard(f"{iS}{c}10", f"{bS}{pb_(c)}11"), PCT, "D&A ÷ previous year-end net fixed assets"),
        (11, "Capex % of revenue", lambda c, i: guard(f"-{cF}{c}17", f"{iS}{c}4"), PCT, "− Capex ÷ revenue"),
        (12, "Inventory days (on COGS)", lambda c, i: f"=IF({iS}{c}5=0,0,{bS}{nb_(c)}7/{iS}{c}5*365)", DAYS, "Inventory ÷ COGS × 365"),
        (13, "Receivable days (on revenue)", lambda c, i: f"=IF({iS}{c}4=0,0,{bS}{nb_(c)}6/{iS}{c}4*365)", DAYS, "Receivables ÷ revenue × 365"),
        (14, "Payable days (on COGS)", lambda c, i: f"=IF({iS}{c}5=0,0,{bS}{nb_(c)}17/{iS}{c}5*365)", DAYS, "Payables ÷ COGS × 365"),
        (15, "Advances from customers % of revenue", lambda c, i: guard(f"{bS}{nb_(c)}18", f"{iS}{c}4"), PCT, "Customer advances ÷ revenue"),
        (16, "Effective tax rate", lambda c, i: guard(f"{iS}{c}16", f"{iS}{c}15"), PCT, "Tax ÷ PBT"),
        (17, "Return on capital employed (ROCE)", lambda c, i: guard(f"({iS}{c}15+{iS}{c}14)", f"({bS}{nb_(c)}26+{bS}{nb_(c)}29)"), PCT, "(PBT + finance costs) ÷ (borrowings + total equity), year-end"),
    ]
    _section(ws, 19, "Ratio analysis", 6)
    analysis = [
        (20, "Net profit margin", lambda c, i: guard(f"{iS}{c}19", f"{iS}{c}4"), PCT, "Net profit ÷ revenue"),
        (21, "Return on equity (avg equity)", lambda c, i: guard(f"{iS}{c}19", f"AVERAGE({bS}{pb_(c)}29,{bS}{nb_(c)}29)"), PCT, "Net profit ÷ average total equity"),
        (22, "Return on assets (avg assets)", lambda c, i: guard(f"{iS}{c}19", f"AVERAGE({bS}{pb_(c)}14,{bS}{nb_(c)}14)"), PCT, "Net profit ÷ average total assets"),
        (23, "Asset turnover (x)", lambda c, i: guard(f"{iS}{c}4", f"AVERAGE({bS}{pb_(c)}14,{bS}{nb_(c)}14)"), MULT, "Revenue ÷ average total assets"),
        (24, "Fixed asset turnover (x)", lambda c, i: guard(f"{iS}{c}4", f"{bS}{nb_(c)}11"), MULT, "Revenue ÷ net fixed assets"),
        (25, "Debt / equity (x)", lambda c, i: guard(f"{bS}{nb_(c)}26", f"{bS}{nb_(c)}29"), '0.00"x";(0.00"x");"-"', "Total borrowings ÷ total equity"),
        (26, "Net debt / EBITDA (x)", lambda c, i: guard(f"({bS}{nb_(c)}26-{bS}{nb_(c)}5-{bS}{nb_(c)}13)", f"{iS}{c}9"), MULT, "(Borrowings − cash − investments) ÷ EBITDA; negative = net cash"),
        (27, "Interest coverage (x)", lambda c, i: guard(f"({iS}{c}15+{iS}{c}14)", f"{iS}{c}14"), MULT, "(PBT + finance costs) ÷ finance costs"),
        (28, "Cash conversion cycle (days)", lambda c, i: f"={c}12+{c}13-{c}14", DAYS, "Inventory days + receivable days − payable days"),
        (29, "CFO / EBITDA", lambda c, i: guard(f"{cF}{c}15", f"{iS}{c}9"), PCT, "Cash from operations ÷ EBITDA"),
        (30, "Free cash flow (₹ cr)", lambda c, i: f"={cF}{c}35", NUM, "CFO − capex"),
        (31, "Dividend payout", lambda c, i: guard(f"{iS}{c}21", f"{iS}{c}19"), PCT, "Dividends paid ÷ net profit"),
    ]
    for r, lab, fn, fmt, hint in drivers + analysis:
        _formula_row(ws, r, lab, fn, n, fmt=fmt)
        cell = ws.cell(row=r, column=n + 2, value=f"=AVERAGE(B{r}:{L(n+1)}{r})"); cell.number_format = fmt; cell.font = F_BOLD
        ws.cell(row=r, column=9, value=hint).font = F_NOTE
    _note(ws, 33, "Current ratio is not shown: screener does not split current and non-current assets/liabilities.")
    _widths(ws, n=6, extra={"H": 3, "I": 60})

    # ================================================= Assumptions (B = last actual, C..G = forecast)
    ws = AS
    ws["A1"] = f"Forecast drivers {fc_labels[0]}–{fc_labels[-1]}"; ws["A1"].font = F_TITLE
    _note(ws, 2, "Yellow cells default to the 5-year historical average (Ratios column G). Overwrite any of them "
                 "with your own view; the forecast and valuation update automatically.")
    _header(ws, 3, [f"{hist_labels[-1]}A"] + fc_labels, first="Driver")
    ws.cell(row=3, column=9, value="Basis").font = F_HDR; ws.cell(row=3, column=9).fill = FILL_HDR
    def assume(r, label, ratio_row, fmt, basis):
        ws.cell(row=r, column=1, value=label).font = F_NORMAL
        c = ws.cell(row=r, column=2, value=f"=Ratios!{L(n+1)}{ratio_row}"); c.font = F_LINK; c.number_format = fmt
        for k in range(5):
            c = ws.cell(row=r, column=3 + k, value=f"=Ratios!${L(n+2)}${ratio_row}")
            c.font = F_LINK; c.fill = FILL_YELLOW; c.number_format = fmt
        ws.cell(row=r, column=9, value=basis).font = F_NOTE
    _section(ws, 4, "Revenue & costs", 6)
    assume(5, "Revenue growth", 4, PCT, "5-yr average growth")
    assume(6, "COGS % of revenue", 5, PCT, "5-yr average")
    assume(7, "Employee cost % of revenue", 7, PCT, "5-yr average")
    assume(8, "Other opex % of revenue", 8, PCT, "5-yr average")
    _section(ws, 9, "Depreciation & capex", 6)
    assume(10, "D&A % of opening net fixed assets", 10, PCT, "5-yr average")
    assume(11, "Capex % of revenue", 11, PCT, "5-yr average (maintenance + routine growth)")
    ws.cell(row=12, column=1, value="Additional project capex (₹ cr)").font = F_NORMAL
    for k in range(5):
        c = ws.cell(row=12, column=3 + k, value=0); c.font = F_INPUT; c.fill = FILL_YELLOW; c.number_format = NUM
    ws.cell(row=12, column=9, value="Enter any announced plant / project capex").font = F_NOTE
    _section(ws, 13, "Working capital", 6)
    assume(14, "Inventory days (on COGS)", 12, DAYS, "5-yr average")
    assume(15, "Receivable days (on revenue)", 13, DAYS, "5-yr average")
    assume(16, "Payable days (on COGS)", 14, DAYS, "5-yr average")
    assume(17, "Advances from customers % of revenue", 15, PCT, "5-yr average")
    _section(ws, 18, "Tax", 6)
    assume(19, "Tax rate", 16, PCT, "5-yr average effective rate; 25.17% if that average is below 0% or above 40%")
    for k in range(5):
        ws.cell(row=19, column=3 + k, value=f"=IF(OR(Ratios!${L(n+2)}$16<0,Ratios!${L(n+2)}$16>0.4),0.2517,Ratios!${L(n+2)}$16)")

    _section(ws, 21, "Valuation inputs", 6)
    mcap = md.get("market_cap_cr") or 0
    price = md.get("current_price") or 0
    inputs = [
        (22, "Risk-free rate (10-yr G-Sec)", 0.071, PCT, F_INPUT, False, "Default 7.1% (same as the FinEase DCF agent): update to the current 10-yr G-Sec yield"),
        (23, "Equity beta", 1.0, '0.00', F_INPUT, True, "Not on screener: enter from NSE / Bloomberg / your own regression"),
        (24, "Equity risk premium (India)", 0.065, PCT, F_INPUT, False, "Default 6.5% (same as the FinEase DCF agent)"),
        (25, "Pre-tax cost of debt", 0.09, PCT, F_INPUT, True, "Default 9.0% (same as the FinEase DCF agent): replace with the company's borrowing rate"),
        (26, "Target debt / (debt + equity)", f"=IF(B30>0,Balance_Sheet!{L(nb+1)}26/(B30+Balance_Sheet!{L(nb+1)}26),"
                                              f"IF(Balance_Sheet!{L(nb+1)}26+Balance_Sheet!{L(nb+1)}29=0,0,"
                                              f"Balance_Sheet!{L(nb+1)}26/(Balance_Sheet!{L(nb+1)}26+Balance_Sheet!{L(nb+1)}29)))",
         PCT, F_LINK, True, "Default: market weights (book equity if market cap is blank)"),
        (27, "Terminal growth rate", 0.05, PCT, F_INPUT, True, "Default 5.0% (long-run nominal GDP-type growth)"),
        (28, "Shares outstanding (crore)", (md.get("shares_outstanding_cr") or f"=Income_Statement!{L(n+1)}22"),
         '#,##0.00', F_INPUT if md.get("shares_outstanding_cr") else F_LINK, False, "Market cap ÷ current price (screener)"),
        (29, "Current share price (₹)", price, '#,##0.00', F_INPUT, False, "screener.in, at time of fetch"),
        (30, "Market capitalisation (₹ cr)", mcap, NUM, F_INPUT, False, "screener.in, at time of fetch"),
    ]
    for r, lab, v, fmt, font, yellow, basis in inputs:
        ws.cell(row=r, column=1, value=lab).font = F_NORMAL
        c = ws.cell(row=r, column=2, value=v); c.font = font; c.number_format = fmt
        if yellow: c.fill = FILL_YELLOW
        ws.cell(row=r, column=9, value=basis).font = F_NOTE
    _widths(ws, n=6, extra={"H": 3, "I": 58})

    # ================================================= Forecast FCFF (B = last actual, C..G = forecast)
    ws = FC
    ws["A1"] = "Forecast and free cash flow to the firm (₹ crore)"; ws["A1"].font = F_TITLE
    _note(ws, 2, "Column B links to the latest actuals; C–G are driven by the Assumptions sheet (same column letters).")
    _header(ws, 3, [f"{hist_labels[-1]}A"] + fc_labels)
    lc = L(n + 1)            # last historical IS/CF column
    lb = L(nb + 1)           # last historical BS column
    A = "Assumptions!"
    def fr(r, label, actual, fn, fmt=NUM, bold=False, border=False):
        ws.cell(row=r, column=1, value=label).font = F_BOLD if bold else F_NORMAL
        if actual is not None:
            c = ws.cell(row=r, column=2, value=actual); c.number_format = fmt
            c.font = F_LINK if "!" in actual else (F_BOLD if bold else F_NORMAL)
        for k in range(5):
            col = L(3 + k); prev = L(2 + k)
            c = ws.cell(row=r, column=3 + k, value=fn(col, prev)); c.number_format = fmt
            c.font = F_BOLD if bold else F_NORMAL
        if border:
            for cc in range(1, 8): ws.cell(row=r, column=cc).border = THIN_TOP
    fr(4, "Revenue", f"=Income_Statement!{lc}4", lambda c, p: f"={p}4*(1+{A}{c}5)", bold=True)
    fr(5, "COGS", f"=Income_Statement!{lc}5", lambda c, p: f"={c}4*{A}{c}6")
    fr(6, "Gross profit", f"=Income_Statement!{lc}6", lambda c, p: f"={c}4-{c}5")
    fr(7, "Employee expenses", f"=Income_Statement!{lc}7", lambda c, p: f"={c}4*{A}{c}7")
    fr(8, "Other operating expenses", f"=Income_Statement!{lc}8", lambda c, p: f"={c}4*{A}{c}8")
    fr(9, "EBITDA", f"=Income_Statement!{lc}9", lambda c, p: f"={c}6-{c}7-{c}8", bold=True, border=True)
    fr(10, "  EBITDA margin", "=IF(B4=0,0,B9/B4)", lambda c, p: f"=IF({c}4=0,0,{c}9/{c}4)", fmt=PCT)
    _section(ws, 11, "Depreciation and capex", 6)
    fr(12, "Opening net fixed assets", None, lambda c, p: f"={p}15")
    fr(13, "Depreciation & amortisation", f"=Income_Statement!{lc}10", lambda c, p: f"={c}12*{A}{c}10")
    fr(14, "Capex", f"=-Cash_Flow!{lc}17", lambda c, p: f"={c}4*{A}{c}11+{A}{c}12")
    fr(15, "Closing net fixed assets", f"=Balance_Sheet!{lb}11", lambda c, p: f"={c}12+{c}14-{c}13")
    _section(ws, 16, "Operating profit after tax", 6)
    fr(17, "EBIT", f"=Income_Statement!{lc}11", lambda c, p: f"={c}9-{c}13", bold=True)
    fr(18, "Tax on EBIT", None, lambda c, p: f"={c}17*{A}{c}19")
    fr(19, "NOPAT", None, lambda c, p: f"={c}17-{c}18", bold=True)
    _section(ws, 20, "Working capital", 6)
    fr(21, "Trade receivables", f"=Balance_Sheet!{lb}6", lambda c, p: f"={c}4*{A}{c}15/365")
    fr(22, "Inventories", f"=Balance_Sheet!{lb}7", lambda c, p: f"={c}5*{A}{c}14/365")
    fr(23, "Trade payables", f"=Balance_Sheet!{lb}17", lambda c, p: f"={c}5*{A}{c}16/365")
    fr(24, "Advances from customers", f"=Balance_Sheet!{lb}18", lambda c, p: f"={c}4*{A}{c}17")
    fr(25, "Net working capital", "=B21+B22-B23-B24", lambda c, p: f"={c}21+{c}22-{c}23-{c}24", bold=True, border=True)
    fr(26, "Change in net working capital", None, lambda c, p: f"={c}25-{p}25")
    _section(ws, 27, "FCFF", 6)
    fr(28, "NOPAT", None, lambda c, p: f"={c}19")
    fr(29, "+ Depreciation & amortisation", None, lambda c, p: f"={c}13")
    fr(30, "− Capex", None, lambda c, p: f"=-{c}14")
    fr(31, "− Increase in net working capital", None, lambda c, p: f"=-{c}26")
    fr(32, "Free cash flow to the firm (FCFF)", None, lambda c, p: f"=SUM({c}28:{c}31)", bold=True, border=True)
    for cc in range(3, 8): ws.cell(row=32, column=cc).fill = FILL_GREEN
    _note(ws, 34, "Working capital uses core operating items only (receivables, inventory, payables, customer advances). "
                  "Other income is excluded from EBIT; investments are added back in the equity bridge instead.")
    _widths(ws, n=6)

    # ================================================= Valuation
    ws = VA
    ws["A1"] = "WACC, discounting and value per share"; ws["A1"].font = F_TITLE
    _section(ws, 3, "A. Cost of capital", 6)
    def v(r, label, f, fmt=PCT, bold=False, green=False):
        ws.cell(row=r, column=1, value=label).font = F_BOLD if bold else F_NORMAL
        c = ws.cell(row=r, column=2, value=f); c.number_format = fmt
        c.font = F_LINK if "!" in str(f) else (F_BOLD if bold else F_NORMAL)
        if green: c.fill = FILL_GREEN
    v(4, "Cost of equity = Rf + β × ERP", f"={A}B22+{A}B23*{A}B24")
    v(5, "After-tax cost of debt = Kd × (1 − t)", f"={A}B25*(1-{A}G19)")
    v(6, "Weight of equity", f"=1-{A}B26")
    v(7, "Weight of debt", f"={A}B26")
    v(8, "WACC", "=B4*B6+B5*B7", bold=True, green=True)
    v(9, "Terminal growth rate", f"={A}B27")
    _section(ws, 10, "B. Discounting (end-of-year)", 6)
    _header(ws, 11, [""] + fc_labels, first="")
    for k in range(5):
        col = L(3 + k)
        ws.cell(row=12, column=3 + k, value=f"=Forecast_FCFF!{col}32").font = F_LINK
        ws.cell(row=13, column=3 + k, value=k + 1).font = F_NORMAL
        ws.cell(row=14, column=3 + k, value=f"=1/(1+$B$8)^{col}13").font = F_NORMAL
        ws.cell(row=15, column=3 + k, value=f"={col}12*{col}14").font = F_NORMAL
        for r, fmt in [(12, NUM), (13, '0'), (14, '0.0000'), (15, NUM)]:
            ws.cell(row=r, column=3 + k).number_format = fmt
    for r, lab in [(12, "FCFF"), (13, "Year (n)"), (14, "Discount factor = 1 ÷ (1 + WACC)^n"), (15, "PV of FCFF")]:
        ws.cell(row=r, column=1, value=lab).font = F_NORMAL
    _section(ws, 17, "C. Terminal value and equity value", 6)
    v(18, f"Sum of PV of FCFF ({fc_labels[0]}–{fc_labels[-1]})", "=SUM(C15:G15)", NUM)
    v(19, f"Terminal value at {fc_labels[-1]} = FCFF × (1 + g) ÷ (WACC − g)", '=IF(B8<=B9,0,G12*(1+B9)/(B8-B9))', NUM)
    v(20, "PV of terminal value", "=B19*G14", NUM)
    v(21, "Enterprise value", "=B18+B20", NUM, bold=True, green=True)
    v(22, "  Terminal value as % of EV", "=IF(B21=0,0,B20/B21)", PCT)
    v(23, f"+ Cash & equivalents ({hist_labels[-1]})", f"=Balance_Sheet!{lb}5", NUM)
    v(24, f"+ Investments ({hist_labels[-1]})", f"=Balance_Sheet!{lb}13", NUM)
    v(25, f"− Borrowings incl. leases ({hist_labels[-1]})", f"=-Balance_Sheet!{lb}26", NUM)
    v(26, f"− Non-controlling interest ({hist_labels[-1]})", f"=-Balance_Sheet!{lb}20", NUM)
    v(27, "Equity value", "=SUM(B21,B23:B26)", NUM, bold=True)
    v(28, "Value per share (₹)", f"=IF({A}B28=0,0,B27/{A}B28)", RS, bold=True, green=True)
    v(29, "Current share price (₹)", f"={A}B29", RS)
    v(30, "Upside / (downside)", "=IF(B29=0,0,B28/B29-1)", PCT, bold=True, green=True)
    v(31, f"Implied EV / {fc_labels[0]} EBITDA", "=IF(Forecast_FCFF!C9=0,0,B21/Forecast_FCFF!C9)", MULT)
    v(32, f"Implied P/E on {hist_labels[-1]} EPS", f"=IF(Income_Statement!{lc}23=0,0,B28/Income_Statement!{lc}23)", MULT)
    _section(ws, 34, "D. Market multiples (at current price)", 6)
    v(35, "Market capitalisation (₹ cr)", f"={A}B30", NUM)
    v(36, "Market enterprise value (₹ cr)", "=B35-B25-B23-B24-B26", NUM)
    v(37, f"EV / EBITDA ({hist_labels[-1]})", f"=IF(Income_Statement!{lc}9=0,0,B36/Income_Statement!{lc}9)", MULT)
    v(38, f"P / E ({hist_labels[-1]})", f"=IF(Income_Statement!{lc}19=0,0,B35/Income_Statement!{lc}19)", MULT)
    v(39, f"P / B ({hist_labels[-1]})", f"=IF(Balance_Sheet!{lb}29=0,0,B35/Balance_Sheet!{lb}29)", MULT)

    _section(ws, 41, "E. Sensitivity: value per share (₹) — WACC (down) × terminal growth (across)", 6)
    ws.cell(row=42, column=1, value="WACC \\ g").font = F_BOLD
    g_steps = [-0.01, -0.005, 0, 0.005, 0.01]
    w_steps = [-0.01, -0.005, 0, 0.005, 0.01]
    for k, dg in enumerate(g_steps):
        c = ws.cell(row=42, column=2 + k, value=f"=$B$9+({dg})"); c.number_format = PCT; c.font = F_BOLD
    for j, dw in enumerate(w_steps):
        r = 43 + j
        c = ws.cell(row=r, column=1, value=f"=$B$8+({dw})"); c.number_format = PCT; c.font = F_BOLD
        c.alignment = Alignment(horizontal="right")
        for k in range(5):
            col = L(2 + k)
            w, gg = f"$A{r}", f"{col}$42"
            f = (f"=IF(OR({w}<={gg},{A}$B$28=0),\"n/a\",(SUMPRODUCT($C$12:$G$12,1/(1+{w})^$C$13:$G$13)"
                 f"+$G$12*(1+{gg})/({w}-{gg})/(1+{w})^5+$B$23+$B$24+$B$25+$B$26)/{A}$B$28)")
            cell = ws.cell(row=r, column=2 + k, value=f); cell.number_format = RS; cell.font = F_NORMAL
            if j == 2 and k == 2: cell.fill = FILL_GREEN
    _widths(ws, n=6)
    ws.freeze_panes = None

    # ================================================= Summary
    ws = ws_sum
    ws["A1"] = f"{name} — key outputs"; ws["A1"].font = F_TITLE
    _header(ws, 3, ["Value", "Comment"], first="Output")
    out = [
        (f"Revenue {hist_labels[-1]} (₹ cr)", f"=Income_Statement!{lc}4", NUM, "Latest reported year"),
        (f"Revenue CAGR {hist_labels[0]}–{hist_labels[-1]}", f"=IF(Income_Statement!B4<=0,0,(Income_Statement!{lc}4/Income_Statement!B4)^(1/{max(n-1,1)})-1)", PCT, ""),
        (f"EBITDA margin {hist_labels[-1]}", f"=Ratios!{lc}9", PCT, ""),
        (f"Return on equity {hist_labels[-1]}", f"=Ratios!{lc}21", PCT, ""),
        (f"Debt / equity {hist_labels[-1]}", f"=Ratios!{lc}25", '0.00"x"', ""),
        (f"FCFF {fc_labels[0]} (₹ cr)", "=Forecast_FCFF!C32", NUM, ""),
        ("WACC", "=Valuation!B8", PCT, "Check the beta and cost of debt on Assumptions"),
        ("Enterprise value (₹ cr)", "=Valuation!B21", NUM, ""),
        ("Terminal value % of EV", "=Valuation!B22", PCT, "Above ~80% means the value rests mostly on the terminal assumption"),
        ("Value per share (₹)", "=Valuation!B28", RS, ""),
        ("Upside / (downside) vs current price", "=Valuation!B30", PCT, ""),
    ]
    for i, (lab, f, fmt, com) in enumerate(out):
        r = 4 + i
        ws.cell(row=r, column=1, value=lab).font = F_NORMAL
        c = ws.cell(row=r, column=2, value=f); c.number_format = fmt; c.font = F_LINK
        ws.cell(row=r, column=3, value=com).font = F_NOTE
    r = 4 + len(out)
    ws.cell(row=r, column=1, value="Largest check difference vs screener (₹ cr)").font = F_NORMAL
    c = ws.cell(row=r, column=2, value=(f"=MAX(MAX(Income_Statement!B24:{lc}26),-MIN(Income_Statement!B24:{lc}26),"
                                        f"MAX(Balance_Sheet!B31:{lb}33),-MIN(Balance_Sheet!B31:{lb}33),"
                                        f"MAX(Cash_Flow!B36:{lc}36),-MIN(Cash_Flow!B36:{lc}36))"))
    c.number_format = '0'; c.font = F_LINK
    ws.cell(row=r, column=3, value="0 or 1 = ties to screener (screener rounds to whole crores)").font = F_NOTE
    r += 1
    ws.cell(row=r, column=1, value="DCF status").font = F_NORMAL
    c = ws.cell(row=r, column=2, value='=IF(Assumptions!B29=0,"Enter share price and market cap on Assumptions",IF(OR(Valuation!B21<=0,Valuation!B28<=0),"Not meaningful","OK"))'); c.font = F_LINK
    ws.cell(row=r, column=3, value="Not meaningful = forecast free cash flow is negative: review capex %, margins "
                                   "and growth on Assumptions").font = F_NOTE
    r += 2
    ws.cell(row=r, column=1, value="Data validation").font = F_BOLD
    msgs = (val.get("errors") or []) + (val.get("balancing_items") or [])
    if not val.get("dcf_template_supported", True):
        msgs.insert(0, "Bank / NBFC: the FCFF DCF does not apply. Use the statements and ratios only.")
    if not msgs:
        msgs = ["No issues: screener's line items tie to its totals within tolerance."]
    for k, m in enumerate(msgs):
        ws.cell(row=r + 1 + k, column=1, value="• " + m).font = F_CHECK if "No issues" not in m else F_NORMAL
    ws.column_dimensions["A"].width = 48; ws.column_dimensions["B"].width = 16; ws.column_dimensions["C"].width = 62
    ws.sheet_view.showGridLines = False

    # ================================================= Instructions
    ws = ws_ins
    ws["A1"] = f"{name} — financial model"; ws["A1"].font = F_TITLE
    ws["A2"] = (f"Built by FinEase from {data.get('source', 'screener.in')}. All figures in ₹ crore unless stated. "
                f"Historical years {hist_labels[0]}–{hist_labels[-1]}; forecast {fc_labels[0]}–{fc_labels[-1]}.")
    ws["A2"].font = F_NORMAL
    _header(ws, 4, ["Sheet", "What it contains"], first="#")
    sheets = [("Summary", "Key outputs and data-validation flags"),
              ("Income_Statement", "Revenue to net profit, with check rows against screener"),
              ("Balance_Sheet", "Assets, liabilities and equity; opening year included for averages"),
              ("Cash_Flow", "Operating, investing and financing cash flows with check rows"),
              ("Screener_Data", "screener.in tables exactly as shown on the site, every '+' row expanded"),
              ("Ratios", "Historical forecast drivers plus profitability, leverage, efficiency and cash ratios"),
              ("Assumptions", "Forecast drivers (yellow, default = 5-yr average) and valuation inputs"),
              ("Forecast_FCFF", "Five-year forecast and free cash flow to the firm"),
              ("Valuation", "WACC, DCF, equity bridge, market multiples and sensitivity table")]
    for i, (s, d) in enumerate(sheets):
        ws.cell(row=5 + i, column=1, value=str(i + 1)).font = F_NORMAL
        ws.cell(row=5 + i, column=2, value=s).font = F_BOLD
        ws.cell(row=5 + i, column=3, value=d).font = F_NORMAL
    r = 5 + len(sheets) + 1
    ws.cell(row=r, column=2, value="Colour legend").font = F_BOLD
    legend = [("Blue text = data from screener / given input", F_INPUT, None),
              ("Black text = formula", F_NORMAL, None),
              ("Green text = link to another sheet", F_LINK, None),
              ("Yellow cell = assumption you can change", F_NORMAL, FILL_YELLOW),
              ("Green fill = key output", F_NORMAL, FILL_GREEN),
              ("Red italic = check row (should read 0)", F_CHECK, None)]
    for k, (t, f, fill) in enumerate(legend):
        c = ws.cell(row=r + 1 + k, column=2, value=t); c.font = f
        if fill: c.fill = fill
    r = r + len(legend) + 2
    ws.cell(row=r, column=2, value="Notes").font = F_BOLD
    notes = ["• Lines marked (balancing) hold the difference between screener's total and its listed breakdown.",
             "• Default assumptions are mechanical 5-year averages, not a forecast view: review every yellow cell.",
             "• Beta and cost of debt are not on screener: the defaults (1.0 and 9.0%) are placeholders, matching the chat DCF.",
             "• Use end-of-year discounting: the first forecast year is discounted one full year."]
    for k, t in enumerate(notes):
        ws.cell(row=r + 1 + k, column=2, value=t).font = F_NORMAL
    ws.column_dimensions["A"].width = 6; ws.column_dimensions["B"].width = 26; ws.column_dimensions["C"].width = 80
    ws.sheet_view.showGridLines = False

    wb.move_sheet("Screener_Data", offset=-4)       # place it right after Cash_Flow
    for sh in wb.worksheets:                       # print each sheet on one page width
        sh.page_setup.orientation = "landscape"
        sh.sheet_properties.pageSetUpPr.fitToPage = True
        sh.page_setup.fitToWidth = 1
        sh.page_setup.fitToHeight = 0

    if data.get("data_sheet") == "annual report":
        _relabel_for_annual_report(wb)
    # An empty-string cell is saved as an inline string with no text, which Excel treats as corrupt
    # ("We found a problem with some content... repair?"). Store those cells as truly empty.
    for sh in wb.worksheets:
        for row in sh.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value == "":
                    c.value = None

    wb.calculation.fullCalcOnLoad = True           # Excel / Numbers / LibreOffice recalculate on open
    wb.save(path)
    try:
        add_cached_values(path)                    # so previews (Quick Look, browser, Drive) show numbers too
    except Exception as e:                         # never fail the download over this
        print(f"  (cached values not added: {e})")
    return path


# Same workbook, built from an uploaded annual report: the data sheet holds the report's figures in
# screener's layout, so only the wording changes (sheet name in formulas, notes and labels).
_AR_TEXT = [
    ("Same row names and order as the screener website, with every '+' row expanded (indented). "
     "Tick any number here against the site; the statement sheets link to these cells.",
     "Figures copied from the annual report's financial statements, grouped like screener.in (breakdowns "
     "indented). Tick any number here against the PDF; the statement sheets link to these cells."),
    ("screener.in data as displayed", "annual report data"),
    ("Screener rounds every row to whole crores, so a check can read ±1 when the pieces are added up.",
     "Checks compare totals rebuilt from the line items with the totals printed in the report: they should read 0."),
    ("Current ratio is not shown: screener does not split current and non-current assets/liabilities.",
     "Current and quick ratios are in the FinEase app (the annual report splits current and non-current items)."),
    ("screener.in, at time of fetch", "Not in the annual report: enter the current figure"),
    ("Market cap ÷ current price (screener)", "Profit ÷ EPS from the annual report"),
    ("0 or 1 = ties to screener (screener rounds to whole crores)", "0 = ties to the annual report"),
    ("No issues: screener's line items tie to its totals within tolerance.", "No issues: the report's statements tie out."),
    ("Screener_Data", "Report_Data"), ("screener.in", "the annual report"),
    ("Screener", "Report"), ("screener", "report"),
]


def _relabel_for_annual_report(wb):
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and ("creener" in c.value):
                    v = c.value
                    for a_, b_ in _AR_TEXT:
                        v = v.replace(a_, b_)
                    c.value = v
    if "Screener_Data" in wb.sheetnames:
        wb["Screener_Data"].title = "Report_Data"


def add_cached_values(path):
    """openpyxl saves formulas without results, so any viewer that does not recalculate shows blanks.
    Evaluate every formula with pycel and write the result into the file next to its formula."""
    import re, zipfile, shutil, os, tempfile
    from xml.sax.saxutils import escape
    from pycel import ExcelCompiler
    from openpyxl import load_workbook

    wb = load_workbook(path)
    xl = ExcelCompiler(filename=path)
    values = {}
    for ws in wb.worksheets:
        vals = {}
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    v = xl.evaluate(f"'{ws.title}'!{c.coordinate}")
                    vals[c.coordinate] = v
        values[ws.title] = vals

    z = zipfile.ZipFile(path)
    wbxml = z.read("xl/workbook.xml").decode()
    rels = z.read("xl/_rels/workbook.xml.rels").decode()
    rid_target = dict(re.findall(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', rels))
    rid_target.update({a: b for b, a in re.findall(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"', rels)})
    sheet_file = {}
    for name, rid in re.findall(r'<sheet[^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', wbxml):
        t = rid_target[rid].lstrip("/")
        sheet_file["xl/" + t if not t.startswith("xl/") else t] = name.replace("&amp;", "&")

    cell_re = re.compile(r'<c r="([A-Z]+[0-9]+)"([^>]*)><f>(.*?)</f>(?:<v>.*?</v>|<v\s*/>)?</c>', re.S)
    def fill(sheet_vals):
        def rep(m):
            ref, attrs, f = m.group(1), re.sub(r'\s+t="[^"]*"', "", m.group(2)), m.group(3)
            v = sheet_vals.get(ref)
            if v is None or (isinstance(v, float) and v != v):
                return f'<c r="{ref}"{attrs}><f>{f}</f></c>'
            if isinstance(v, bool):
                return f'<c r="{ref}"{attrs} t="b"><f>{f}</f><v>{int(v)}</v></c>'
            if isinstance(v, (int, float)):
                return f'<c r="{ref}"{attrs}><f>{f}</f><v>{repr(float(v))}</v></c>'
            sv = str(v)
            if sv.startswith("#"):
                return f'<c r="{ref}"{attrs} t="e"><f>{f}</f><v>{escape(sv)}</v></c>'
            return f'<c r="{ref}"{attrs} t="str"><f>{f}</f><v>{escape(sv)}</v></c>'
        return rep

    fd, tmp = tempfile.mkstemp(suffix=".xlsx"); os.close(fd)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for item in z.infolist():
            data = z.read(item.filename)
            if item.filename in sheet_file:
                xml = data.decode()
                xml = cell_re.sub(fill(values.get(sheet_file[item.filename], {})), xml)
                # belt and braces: an inline-string cell with no text makes Excel offer a "repair"
                xml = re.sub(r'(<c r="[A-Z]+\d+"[^>]*?)\s+t="inlineStr"\s*(?:></c>|/>)', r'\1/>', xml)
                data = xml.encode()
            out.writestr(item, data)
    z.close()
    shutil.move(tmp, path)
