"""
FinEase Data Fetcher — Agent 2
Fetches screener.in with plain HTTP requests (no browser, so it runs on Render).
  1. The company page HTML holds the summary P&L / balance sheet / cash flow tables.
  2. Every '+' row is fetched from screener's schedules endpoint
     (/api/company/<id>/schedules/), which is what the '+' button calls.
Falls back to Yahoo Finance if screener fails.

All arithmetic here is deterministic Python. Where screener's breakdown does not
add up to the reported total, the difference goes into an explicit, labelled
"balancing" line and its size is reported in result["validation"].
"""
import json, os, sys, re, time

NAMES = {
    "TATAMOTORS":"TATAMOTORS","HINDUNILVR":"HINDUNILVR","TCS":"TCS",
    "RELIANCE":"RELIANCE","INFY":"INFY","HDFCBANK":"HDFCBANK",
    "ICICIBANK":"ICICIBANK","SBIN":"SBIN","WIPRO":"WIPRO","ITC":"ITC",
    "KOTAKBANK":"KOTAKBANK","LT":"LT","AXISBANK":"AXISBANK",
    "ASIANPAINT":"ASIANPAINT","MARUTI":"MARUTI","SUNPHARMA":"SUNPHARMA",
    "TITAN":"TITAN","BAJFINANCE":"BAJFINANCE","NESTLEIND":"NESTLEIND",
    "ULTRACEMCO":"ULTRACEMCO","BRITANNIA":"BRITANNIA","TECHM":"TECHM",
    "NTPC":"NTPC","ONGC":"ONGC","ADANIPORTS":"ADANIPORTS",
    "CIPLA":"CIPLA","DRREDDY":"DRREDDY","COALINDIA":"COALINDIA",
    "HINDALCO":"HINDALCO","JSWSTEEL":"JSWSTEEL","M&M":"M%26M",
    "TATACONSUM":"TATACONSUM","TATASTEEL":"TATASTEEL","TATAPOWER":"TATAPOWER",
    "CAMS":"CAMS","HEROMOTOCO":"HEROMOTOCO","BAJAJ-AUTO":"BAJAJ-AUTO",
    "HDFCLIFE":"HDFCLIFE","INDUSINDBK":"INDUSINDBK","GRASIM":"GRASIM",
    "EICHERMOT":"EICHERMOT","POWERGRID":"POWERGRID","HCLTECH":"HCLTECH",
    "BHARTIARTL":"BHARTIARTL","DIVISLAB":"DIVISLAB","APOLLOHOSP":"APOLLOHOSP",
    "DMART":"DMART","PIDILITIND":"PIDILITIND","HAVELLS":"HAVELLS",
    "DABUR":"DABUR","MARICO":"MARICO","COLPAL":"COLPAL",
    "IRCTC":"IRCTC","ZOMATO":"ZOMATO","PAYTM":"PAYTM",
}

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# The '+' rows we need: (parent row label, screener section)
SCHEDULES = [
    ("Expenses", "profit-loss"), ("Other Income", "profit-loss"), ("Net Profit", "profit-loss"),
    ("Borrowings", "balance-sheet"), ("Other Liabilities", "balance-sheet"), ("Other Assets", "balance-sheet"),
    ("Cash from Operating Activity", "cash-flow"), ("Cash from Investing Activity", "cash-flow"),
    ("Cash from Financing Activity", "cash-flow"),
]
MONTHS = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4}'


# ----------------------------------------------------------------- parsing helpers
def parse_number(text):
    if text is None: return None
    if isinstance(text, (int, float)): return float(text)
    text = str(text).replace("&nbsp;", " ").replace("₹", "").replace("Cr", "").strip()
    if text in ("", "-", "—"): return None
    neg = text.startswith("(") and text.endswith(")")
    if neg: text = text[1:-1]
    text = text.replace(",", "").replace("%", "").strip()
    try:
        v = float(text)
        return -v if neg else v
    except ValueError:
        return None


def normalize_label(raw):
    """'Sales&nbsp;<span>+</span>' -> 'sales'. Strips tags, entities, the expand '+', extra spaces."""
    s = re.sub(r'<[^>]+>', ' ', raw).replace("&nbsp;", " ").replace("&amp;", "&")
    s = s.replace("+", " ").strip().lower()
    return re.sub(r'\s+', ' ', s)


def extract_table_from_html(html, section_id):
    """Extract one Screener table. Row keys are NORMALISED labels (see normalize_label)."""
    idx = html.find(f'id="{section_id}"')
    if idx == -1: return {"headers": [], "rows": {}}
    table_start = html.find("<table", idx)
    table_end = html.find("</table>", table_start)
    if table_start == -1 or table_end == -1: return {"headers": [], "rows": {}}
    table_html = html[table_start:table_end + 8]

    headers, rows, display, order = [], {}, {}, []
    thead = re.search(r'<thead>(.*?)</thead>', table_html, re.DOTALL)
    if thead:
        ths = re.findall(r'<th[^>]*>(.*?)</th>', thead.group(1), re.DOTALL)
        headers = [re.sub(r'<[^>]+>', '', h).replace("&nbsp;", " ").strip() for h in ths[1:]]
    tbody = re.search(r'<tbody>(.*?)</tbody>', table_html, re.DOTALL)
    if tbody:
        for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', tbody.group(1), re.DOTALL):
            tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.DOTALL)
            if not tds: continue
            label = normalize_label(tds[0])
            if not label or label in rows: continue
            rows[label] = [parse_number(re.sub(r'<[^>]+>', '', td)) for td in tds[1:]]
            disp = re.sub(r'<[^>]+>', ' ', tds[0]).replace("&nbsp;", " ").replace("&amp;", "&").replace("+", " ")
            display[label] = re.sub(r'\s+', ' ', disp).strip()
            order.append(label)
    return {"headers": headers, "rows": rows, "display": display, "order": order}


def extract_top_ratios(html):
    """Screener's header box: Market Cap (Rs Cr), Current Price (Rs), Face Value, etc."""
    out = {}
    block = re.search(r'id="top-ratios"(.*?)</ul>', html, re.DOTALL)
    if not block: return out
    for li in re.findall(r'<li[^>]*>(.*?)</li>', block.group(1), re.DOTALL):
        name = re.search(r'class="name"[^>]*>(.*?)</span>', li, re.DOTALL)
        num = re.search(r'class="number"[^>]*>(.*?)</span>', li, re.DOTALL)
        if name and num:
            out[normalize_label(name.group(1))] = parse_number(re.sub(r'<[^>]+>', '', num.group(1)))
    return out


def to_fy(label):
    m = re.search(r'(\w+)\s+(\d{4})', label)
    if not m: return label
    month, year = m.groups()
    return f"FY{year}" if month == "Mar" else f"FY{year}({month})"


# ----------------------------------------------------------------- network (thin)
def fetch_screener_raw(symbol):
    """Returns {"html", "view", "url", "schedules"}. Only this function touches the network."""
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = UA
    url_symbol = NAMES.get(symbol.upper(), symbol.upper())
    views = [("consolidated", f"https://www.screener.in/company/{url_symbol}/consolidated/"),
             ("standalone",   f"https://www.screener.in/company/{url_symbol}/")]

    for view, url in views:
        try:
            print(f"  Trying {url}...")
            r = s.get(url, timeout=20)
        except Exception as e:
            print(f"  Failed: {e}"); continue
        html = r.text
        cid = re.search(r'data-company-id="(\d+)"', html)
        if r.status_code != 200 or not cid:
            print(f"  No company page at {url} (HTTP {r.status_code})"); continue
        if len(extract_table_from_html(html, "profit-loss")["rows"]) < 3:
            print(f"  No financial data at {url}"); continue

        schedules = {}
        for parent, section in SCHEDULES:
            params = {"parent": parent, "section": section}
            if view == "consolidated":
                params["consolidated"] = ""
            try:
                resp = s.get(f"https://www.screener.in/api/company/{cid.group(1)}/schedules/",
                             params=params, timeout=20)
                schedules[f"{section}::{parent}"] = resp.json() if resp.status_code == 200 else {}
            except Exception as e:
                print(f"  Schedule '{parent}' failed: {e}")
                schedules[f"{section}::{parent}"] = {}
            time.sleep(0.3)   # be polite to screener
        print(f"  Got data from {url}")
        return {"html": html, "view": view, "url": url, "schedules": schedules}

    raise Exception(f"Could not fetch {symbol} from screener.in. The company may not be listed "
                    f"under that symbol, or screener.in may be down.")


# ----------------------------------------------------------------- structuring (pure)
def sched_value(schedules, key, label, period, use_tooltip=False):
    """One value from a schedule. Labels matched case-insensitively. None if absent."""
    block = schedules.get(key) or {}
    for name, series in block.items():
        if name.strip().lower() != label.lower() or not isinstance(series, dict):
            continue
        if use_tooltip and isinstance(series.get("tooltips"), dict):
            v = parse_number(series["tooltips"].get(period))
            if v is not None: return v
        return parse_number(series.get(period))
    return None


def sched_items(schedules, key):
    """All row labels in a schedule block."""
    return [k for k, v in (schedules.get(key) or {}).items() if isinstance(v, dict)]


def is_financial_company(pl_rows):
    """Banks / NBFCs: screener shows 'Financing Profit' instead of 'Operating Profit'."""
    return "financing profit" in pl_rows or "financing margin %" in pl_rows


def build_detail(pl, bs, cf, schedules, periods):
    """Line-item detail for every period in `periods` (screener header labels).
    Returns (detail_by_fy, balancing_report)."""
    z = lambda v: 0.0 if v is None else v
    def main(table, label, hdr):
        hdrs, rows = table["headers"], table["rows"]
        if hdr not in hdrs or label not in rows: return None
        i = hdrs.index(hdr); vals = rows[label]
        return vals[i] if i < len(vals) else None

    detail, balancing = {}, []
    for hdr in periods:
        fy = to_fy(hdr)

        # ---------------- P&L
        sales = main(pl, "sales", hdr) or main(pl, "revenue", hdr)
        expenses = main(pl, "expenses", hdr)
        op_profit = main(pl, "operating profit", hdr)
        cogs = emp = oth = 0.0
        found_breakdown = False
        for item, series in (schedules.get("profit-loss::Expenses") or {}).items():
            if not isinstance(series, dict): continue
            tips = series.get("tooltips") if isinstance(series.get("tooltips"), dict) else {}
            amt = parse_number(tips.get(hdr))              # tooltip holds Rs crore, e.g. "₹35,615 Cr"
            if amt is None and "%" in item and sales:      # only a % was given: convert to Rs crore
                pct = parse_number(series.get(hdr))
                amt = sales * pct / 100 if pct is not None else None
            if amt is None: continue
            found_breakdown = True
            low = item.lower()
            if "material" in low or "manufactur" in low: cogs += amt
            elif "employee" in low: emp += amt
            else: oth += amt
        if expenses is not None:
            if not found_breakdown:
                oth = expenses                      # no breakdown at all: everything in 'other'
            gap = expenses - (cogs + emp + oth)
            oth += gap                              # rounding / unlisted cost heads
            if abs(gap) > max(5, 0.02 * abs(expenses)):
                balancing.append(f"{fy}: P&L expense heads differ from total expenses by {gap:,.0f} cr (added to other opex)")
        oi_total = main(pl, "other income", hdr)
        exceptional = sched_value(schedules, "profit-loss::Other Income", "Exceptional items", hdr)
        oi_normal = (oi_total - z(exceptional)) if oi_total is not None else None
        pbt = main(pl, "profit before tax", hdr)
        tax_pct = main(pl, "tax %", hdr)
        net_profit = main(pl, "net profit", hdr)
        eps = main(pl, "eps in rs", hdr)
        profit_for_eps = sched_value(schedules, "profit-loss::Net Profit", "Profit for EPS", hdr)
        assoc_adj = z(sched_value(schedules, "profit-loss::Net Profit", "Profit from Associates", hdr)) + \
                    z(sched_value(schedules, "profit-loss::Net Profit", "Minority share", hdr))
        # Net profit = PBT − tax + associates + minority share  =>  tax is implied exactly
        if pbt is not None and net_profit is not None:
            tax = round(pbt + assoc_adj - net_profit, 2)
        else:
            tax = round(pbt * tax_pct / 100, 2) if pbt is not None and tax_pct is not None else None
        shares = round(profit_for_eps / eps, 4) if profit_for_eps and eps else None

        # ---------------- Balance sheet
        oa_total = main(bs, "other assets", hdr)
        k = "balance-sheet::Other Assets"
        cash = sched_value(schedules, k, "Cash Equivalents", hdr)
        recv = sched_value(schedules, k, "Trade receivables", hdr)
        inv = sched_value(schedules, k, "Inventories", hdr)
        loans = sched_value(schedules, k, "Loans n Advances", hdr)
        oa_other = (oa_total - z(cash) - z(recv) - z(inv) - z(loans)) if oa_total is not None else None

        ol_total = main(bs, "other liabilities", hdr)
        k = "balance-sheet::Other Liabilities"
        pay = sched_value(schedules, k, "Trade Payables", hdr)
        adv = sched_value(schedules, k, "Advance from Customers", hdr)
        nci = sched_value(schedules, k, "Non controlling int", hdr)
        ol_other = (ol_total - z(pay) - z(adv) - z(nci)) if ol_total is not None else None

        b_total = main(bs, "borrowings", hdr)
        k = "balance-sheet::Borrowings"
        lt = sched_value(schedules, k, "Long term Borrowings", hdr)
        st = sched_value(schedules, k, "Short term Borrowings", hdr)
        lease = sched_value(schedules, k, "Lease Liabilities", hdr)
        b_other = (b_total - z(lt) - z(st) - z(lease)) if b_total is not None else None

        # ---------------- Cash flow
        k = "cash-flow::Cash from Operating Activity"
        cfo = main(cf, "cash from operating activity", hdr)
        cfo_items = {
            "pbt": sched_value(schedules, k, "Profit before tax", hdr),
            "depreciation": sched_value(schedules, k, "Depreciation", hdr),
            "interest": sched_value(schedules, k, "Interest", hdr),
            "noncash_adj": z(sched_value(schedules, k, "Provisions", hdr)) + z(sched_value(schedules, k, "Other adjustments", hdr)),
            "chg_receivables": sched_value(schedules, k, "Receivables", hdr),
            "chg_inventory": sched_value(schedules, k, "Inventory", hdr),
            "chg_payables": sched_value(schedules, k, "Payables", hdr),
            "chg_loans_adv": sched_value(schedules, k, "Loans Advances", hdr),
            "chg_other_wc": sched_value(schedules, k, "Other WC items", hdr),
            "taxes_paid": sched_value(schedules, k, "Direct taxes", hdr),
        }
        cfo_items = {kk: z(v) for kk, v in cfo_items.items()}
        cfo_items["other_operating"] = (cfo - sum(cfo_items.values())) if cfo is not None else 0.0

        k = "cash-flow::Cash from Investing Activity"
        cfi = main(cf, "cash from investing activity", hdr)
        cfi_items = {
            "capex": sched_value(schedules, k, "Fixed assets purchased", hdr),
            "fa_sold": sched_value(schedules, k, "Fixed assets sold", hdr),
            "inv_purchased": sched_value(schedules, k, "Investments purchased", hdr),
            "inv_sold": sched_value(schedules, k, "Investments sold", hdr),
            "int_div_received": z(sched_value(schedules, k, "Interest received", hdr)) + z(sched_value(schedules, k, "Dividends received", hdr)),
        }
        cfi_items = {kk: z(v) for kk, v in cfi_items.items()}
        cfi_items["other_investing"] = (cfi - sum(cfi_items.values())) if cfi is not None else 0.0

        k = "cash-flow::Cash from Financing Activity"
        cff = main(cf, "cash from financing activity", hdr)
        cff_items = {
            "borrow_proceeds": sched_value(schedules, k, "Proceeds from borrowings", hdr),
            "borrow_repaid": sched_value(schedules, k, "Repayment of borrowings", hdr),
            "interest_paid": sched_value(schedules, k, "Interest paid fin", hdr),
            "dividends_paid": sched_value(schedules, k, "Dividends paid", hdr),
            "lease_payments": sched_value(schedules, k, "Financial liabilities", hdr),
        }
        cff_items = {kk: z(v) for kk, v in cff_items.items()}
        cff_items["other_financing"] = (cff - sum(cff_items.values())) if cff is not None else 0.0

        # Reconciliation: do ALL of screener's breakdown rows add up to its reported total?
        # (The 'other' lines above legitimately group named-but-minor rows; only a true gap is flagged.)
        for name, key, total in [("CFO", "cash-flow::Cash from Operating Activity", cfo),
                                 ("CFI", "cash-flow::Cash from Investing Activity", cfi),
                                 ("CFF", "cash-flow::Cash from Financing Activity", cff)]:
            rows_ = [r for r in sched_items(schedules, key)
                     if r.lower() not in ("profit from operations", "working capital changes")]
            if total is None or not rows_: continue
            gap = total - sum(z(sched_value(schedules, key, r, hdr)) for r in rows_)
            if abs(gap) > max(10, 0.02 * abs(total)):
                balancing.append(f"{fy}: {name} breakdown misses {gap:,.0f} cr vs screener's total (kept in the balancing line)")

        detail[fy] = {
            "pl": {"revenue": sales, "cogs": cogs, "employee": emp, "other_opex": oth,
                   "expenses": expenses, "operating_profit": op_profit,
                   "depreciation": main(pl, "depreciation", hdr),
                   "other_income_normal": oi_normal, "exceptional_items": z(exceptional),
                   "other_income_total": oi_total, "finance_costs": main(pl, "interest", hdr),
                   "pbt": pbt, "tax_pct": tax_pct, "tax": tax, "associates_minority_adj": assoc_adj,
                   "net_profit": net_profit, "profit_for_eps": profit_for_eps, "eps": eps,
                   "shares_cr": shares, "dividends_paid": -z(cff_items["dividends_paid"])},
            "bs": {"cash": z(cash), "receivables": z(recv), "inventories": z(inv), "loans_advances": z(loans),
                   "other_asset_items": oa_other, "other_assets_total": oa_total,
                   "net_fixed_assets": main(bs, "fixed assets", hdr) or main(bs, "net block", hdr),
                   "cwip": z(main(bs, "cwip", hdr)), "investments": z(main(bs, "investments", hdr)),
                   "total_assets": main(bs, "total assets", hdr),
                   "trade_payables": z(pay), "advances_from_customers": z(adv), "nci": z(nci),
                   "other_liability_items": ol_other, "other_liabilities_total": ol_total,
                   "lt_borrowings": z(lt), "st_borrowings": z(st), "lease_liabilities": z(lease),
                   "other_borrowings": b_other, "borrowings_total": b_total,
                   "share_capital": main(bs, "equity capital", hdr) or main(bs, "share capital", hdr),
                   "reserves": main(bs, "reserves", hdr),
                   "total_liabilities": main(bs, "total liabilities", hdr)},
            "cf": {**cfo_items, "cfo": cfo, **cfi_items, "cfi": cfi, **cff_items, "cff": cff,
                   "net_cash_flow": main(cf, "net cash flow", hdr)},
        }
    return detail, balancing


def build_screener_view(pl, bs, cf, schedules, periods):
    """Screener's own tables, same row labels and order, with every '+' row expanded.
    Used for the Screener_Data sheet so each workbook line can be ticked against the website."""
    sched_for = {("profit-loss", "expenses"): "profit-loss::Expenses",
                 ("profit-loss", "other income"): "profit-loss::Other Income",
                 ("profit-loss", "net profit"): "profit-loss::Net Profit",
                 ("balance-sheet", "borrowings"): "balance-sheet::Borrowings",
                 ("balance-sheet", "other liabilities"): "balance-sheet::Other Liabilities",
                 ("balance-sheet", "other assets"): "balance-sheet::Other Assets",
                 ("cash-flow", "cash from operating activity"): "cash-flow::Cash from Operating Activity",
                 ("cash-flow", "cash from investing activity"): "cash-flow::Cash from Investing Activity",
                 ("cash-flow", "cash from financing activity"): "cash-flow::Cash from Financing Activity"}
    def main_vals(table, key):
        hdrs, vals = table["headers"], table["rows"][key]
        return [vals[hdrs.index(h)] if h in hdrs and hdrs.index(h) < len(vals) else None for h in periods]
    sections = []
    for sec, table, title in [("profit-loss", pl, "PROFIT & LOSS"), ("balance-sheet", bs, "BALANCE SHEET"),
                              ("cash-flow", cf, "CASH FLOWS")]:
        rows = []
        sales = main_vals(table, "sales") if sec == "profit-loss" and "sales" in table["rows"] else [None] * len(periods)
        for key in table.get("order", []):
            rows.append({"key": key, "label": table["display"].get(key, key), "parent": None,
                         "values": main_vals(table, key)})
            blk_key = sched_for.get((sec, key))
            for item, series in ((schedules.get(blk_key) or {}).items() if blk_key else []):
                if not isinstance(series, dict): continue
                tips = series.get("tooltips") if isinstance(series.get("tooltips"), dict) else None
                vals = []
                for i, h in enumerate(periods):
                    v = parse_number(tips.get(h)) if tips else None
                    if v is None and tips is not None and sales[i] is not None:   # % row without tooltip
                        pct = parse_number(series.get(h)); v = sales[i] * pct / 100 if pct is not None else None
                    if v is None and tips is None:
                        v = parse_number(series.get(h))
                    vals.append(v)
                label = (item.replace(" %", "") + " (₹ cr)") if tips is not None else item
                rows.append({"key": item.strip().lower(), "label": label, "parent": key, "values": vals,
                             "raw_label": item})
        sections.append({"section": sec, "title": title, "rows": rows})
    return {"periods": periods, "fy": [to_fy(p) for p in periods], "sections": sections}


def structure_from_raw(raw, symbol, num_years=5):
    """Pure function (no network): raw = output of fetch_screener_raw. Unit-testable."""
    html, schedules = raw["html"], raw["schedules"]
    name_match = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.DOTALL)
    company_name = re.sub(r'<[^>]+>', '', name_match.group(1)).strip() if name_match else symbol
    pl = extract_table_from_html(html, "profit-loss")
    bs = extract_table_from_html(html, "balance-sheet")
    cf = extract_table_from_html(html, "cash-flow")
    top = extract_top_ratios(html)
    print(f"  {company_name}: P&L rows {len(pl['rows'])}, BS rows {len(bs['rows'])}, CF rows {len(cf['rows'])}")

    annual = [h for h in pl["headers"] if re.search(MONTHS, h)]
    periods_all = annual[-(num_years + 1):]          # one extra year = opening balance sheet
    periods = periods_all[-num_years:]
    fy_all = [to_fy(p) for p in periods_all]
    fy_periods = [to_fy(p) for p in periods]

    financial_co = is_financial_company(pl["rows"])
    detail, balancing = build_detail(pl, bs, cf, schedules, periods_all)
    balancing = [b for b in balancing if not b.startswith(fy_all[0] + ":")]   # opening year is BS-only

    mcap, price = top.get("market cap"), top.get("current price")
    shares_now = round(mcap / price, 4) if mcap and price else None
    for f in fy_all:   # 'Profit for EPS' / EPS is unreliable when profit is tiny (rounding): drop those
        p_ = detail[f]["pl"]
        if p_.get("profit_for_eps") is not None and abs(p_["profit_for_eps"]) < 25:
            p_["shares_cr"] = None
    last_known = shares_now
    for f in reversed(fy_all):  # fill gaps from the nearest later year
        if detail[f]["pl"].get("shares_cr"): last_known = detail[f]["pl"]["shares_cr"]
        else: detail[f]["pl"]["shares_cr"] = last_known

    result = {"company_name": company_name, "symbol": symbol.upper(),
              "reporting_periods": fy_periods, "currency_unit": "Crores",
              "source": f"screener.in ({raw.get('view', 'consolidated')})", "source_url": raw.get("url"),
              "is_financial": financial_co,
              "statements": {"income_statement": {}, "balance_sheet": {}, "cash_flow": {}},
              "market_data": {"market_cap_cr": mcap, "current_price": price,
                              "shares_outstanding_cr": shares_now,
                              "book_value": top.get("book value"), "face_value": top.get("face value")},
              "detail": {"periods": fy_all, "by_year": detail},
              "screener_view": build_screener_view(pl, bs, cf, schedules, periods_all),
              "validation": {}}

    # A breakdown screener did not return is MISSING (None), never 0: a 0 would make ratios such as
    # receivable days look perfect instead of showing N/A.
    have = {k: bool(schedules.get(k)) for k in ("profit-loss::Expenses", "balance-sheet::Other Assets",
                                                 "balance-sheet::Other Liabilities", "cash-flow::Cash from Investing Activity",
                                                 "cash-flow::Cash from Financing Activity")}
    keep = lambda v, ok: v if ok else None

    errors, missing = [], set()
    for i, fy in enumerate(fy_periods):
        d = detail[fy]; p, b, c = d["pl"], d["bs"], d["cf"]
        ex, oa, ol = have["profit-loss::Expenses"], have["balance-sheet::Other Assets"], have["balance-sheet::Other Liabilities"]
        pbt, fc = p["pbt"], p["finance_costs"]
        result["statements"]["income_statement"][fy] = {
            "revenue_from_operations": p["revenue"], "operating_expenses": p["expenses"],
            "cost_of_materials_cogs": keep(p["cogs"], ex), "employee_benefit_expense": keep(p["employee"], ex),
            "other_expenses": keep(p["other_opex"], ex), "total_expenses": p["expenses"],
            "other_income": p["other_income_total"],
            "total_income": (p["revenue"] + p["other_income_total"]) if p["revenue"] is not None and p["other_income_total"] is not None else None,
            "finance_costs": fc, "depreciation_amortization": p["depreciation"],
            "profit_before_tax": pbt, "tax_expense": p["tax"],
            "ebit": round(pbt + fc, 2) if pbt is not None and fc is not None else None,
            "profit_after_tax": p["net_profit"], "eps_basic": p["eps"], "eps_diluted": p["eps"],
            "ebitda": p["operating_profit"],                       # screener 'Operating Profit'
            "exceptional_items": p["exceptional_items"],
            "associates_minority": p["associates_minority_adj"]}

        sc, rs = b["share_capital"], b["reserves"]
        eq = round(sc + rs, 2) if sc is not None and rs is not None else None
        ta = b["total_assets"]
        result["statements"]["balance_sheet"][fy] = {
            "share_capital": sc, "reserves_and_surplus": rs, "total_shareholders_equity": eq,
            "total_borrowings": b["borrowings_total"], "long_term_borrowings": b["lt_borrowings"],
            "short_term_borrowings": b["st_borrowings"], "other_liabilities": b["other_liabilities_total"],
            "total_liabilities": round(ta - eq, 2) if ta is not None and eq is not None else None,
            "fixed_assets_net": b["net_fixed_assets"], "cwip": b["cwip"], "investments": b["investments"],
            "other_assets": b["other_assets_total"], "total_assets": ta,
            "inventories": keep(b["inventories"], oa), "trade_receivables": keep(b["receivables"], oa),
            "trade_payables": keep(b["trade_payables"], ol), "cash_and_equivalents": keep(b["cash"], oa),
            "current_assets": None, "current_liabilities": None,   # screener does not split current/non-current
            "number_of_shares": p["shares_cr"] or (shares_now if i == len(fy_periods) - 1 else None)}
        tle = b["total_liabilities"]
        if tle is not None and ta is not None and abs(tle - ta) > 1:
            errors.append(f"{fy}: balance sheet does not balance (liabilities+equity {tle} vs assets {ta})")

        result["statements"]["cash_flow"][fy] = {
            "cash_from_operations": c["cfo"], "cash_from_investing": c["cfi"],
            "cash_from_financing": c["cff"], "net_change_in_cash": c["net_cash_flow"],
            "capex": keep(c["capex"], have["cash-flow::Cash from Investing Activity"]),
            "dividends_paid": keep(c["dividends_paid"], have["cash-flow::Cash from Financing Activity"])}

        for st in result["statements"].values():
            missing.update(k for k, v in st[fy].items() if v is None)

    # Year-end changes (e.g. December -> March with a 15-month year) and standalone years shown
    # inside the consolidated view make year-on-year comparisons misleading: flag them.
    odd = [to_fy(h) for h in periods_all if "15m" in h or "(S)" in h or not h.strip().startswith("Mar")]
    if odd:
        errors.append(f"Years not comparable: {', '.join(odd)} (different year-end, a 15/18-month year, or "
                      "standalone figures). Treat growth rates and averages across these years with caution.")

    if not any(schedules.get(f"{s}::{p}") for p, s in SCHEDULES):
        errors.append("No '+' breakdowns could be fetched; line items such as COGS, inventory and receivables are 0.")

    result["validation"] = {
        "balance_sheet_balances": not any("does not balance" in e for e in errors),
        "errors": errors,
        "balancing_items": balancing,
        "missing_fields": sorted(missing - {"current_assets", "current_liabilities"}),
        "dcf_template_supported": not financial_co,
        "notes": ["Line items come from screener's '+' breakdowns (schedules endpoint).",
                  "Where breakdowns do not add up to screener's totals, the difference is shown as a "
                  "labelled balancing line, never estimated.",
                  "Screener does not split current vs non-current assets/liabilities; current ratio is N/A.",
                  "Shares outstanding = 'Profit for EPS' / EPS by year (skipped when profit is under ₹25 cr); "
                  "latest = market cap / price."]
                 + (["Bank/NBFC detected: the FCFF DCF template does not apply to financial companies."]
                    if financial_co else []),
    }
    return result


def fetch_and_structure(symbol, num_years=5, save_raw=None, use_snapshot=True):
    """Saved study companies are read from data/snapshots/ (same data for every user, no network).
    Set FINEASE_LIVE=1 to always fetch live."""
    if use_snapshot and os.getenv("FINEASE_LIVE") != "1":
        from compute import snapshot
        raw = snapshot.load(symbol)
        if raw:
            print(f"Using saved screener data for {symbol} (fetched {raw.get('fetched_at')})")
            result = structure_from_raw(raw, symbol, num_years)
            result["source"] = f"screener.in ({raw.get('view', 'consolidated')}, saved {raw.get('fetched_at', '')[:10]})"
            result["snapshot_date"] = raw.get("fetched_at")
            return result
    print(f"Fetching {symbol} from screener.in ...")
    try:
        raw = fetch_screener_raw(symbol)
    except Exception as e:
        print(f"  Screener failed: {e}\n  Falling back to Yahoo Finance...")
        return fetch_from_yahoo(symbol, num_years)
    if save_raw:
        json.dump(raw, open(save_raw, "w"))
    return structure_from_raw(raw, symbol, num_years)


# ----------------------------------------------------------------- Yahoo fallback (unchanged)
def to_cr_static(v):
    return round(v/1e7, 2) if v else None


def fetch_from_yahoo(symbol, num_years=5):
    """Fallback: Yahoo Finance"""
    import yfinance as yf
    t = f"{symbol.upper()}.NS"
    print(f"  Trying Yahoo: {t}")
    stock = yf.Ticker(t)
    inc = stock.financials
    if inc is None or inc.empty:
        t = f"{symbol.upper()}.BO"
        print(f"  Trying Yahoo: {t}")
        stock = yf.Ticker(t)
        inc = stock.financials
    if inc is None or inc.empty:
        raise Exception(f"{symbol} not found on screener.in or Yahoo Finance.\n\nTry pasting the financial data directly or uploading a CSV.")

    bs = stock.balance_sheet; cf = stock.cashflow; info = stock.info or {}
    name = info.get("longName") or info.get("shortName") or symbol
    periods = list(inc.columns)[:num_years]
    fy = [f"FY{dt.year}" if dt.month<=6 else f"FY{dt.year+1}" for dt in periods]
    shares = info.get("sharesOutstanding")

    def grab(df, keys):
        if df is None: return None
        for k in keys:
            if k in df.index:
                v = df[k]
                if v is not None and str(v) not in ("nan","None",""): return round(float(v),2)
        return None
    def to_cr(v): return round(v/1e7,2) if v else None

    mcap = info.get("marketCap"); price = info.get("currentPrice") or info.get("regularMarketPrice")
    result = {"company_name":name,"reporting_periods":fy,"currency_unit":"Crores","source":"yahoo_finance",
              "statements":{"income_statement":{},"balance_sheet":{},"cash_flow":{}},
              "market_data":{"market_cap_cr":to_cr_static(mcap),"current_price":price,
                             "shares_outstanding_cr":round(shares/1e7,4) if shares else None},
              "validation":{"balance_sheet_balances":True,"errors":[],"missing_fields":[],
                            "dcf_template_supported": False,
                            "notes":["Yahoo Finance fallback: typically 4 years; share count is current and applied to all years.",
                                     "Excel DCF template needs screener line items; not built for Yahoo data."]}}
    for i,(dt,f) in enumerate(zip(periods,fy)):
        if inc is not None and dt in inc.columns:
            c=inc[dt]; rev=grab(c,["Total Revenue"]); cogs=grab(c,["Cost Of Revenue"])
            ebit=grab(c,["EBIT"]); pbt=grab(c,["Pretax Income"])
            pat=grab(c,["Net Income","Net Income Common Stockholders","Net Income From Continuing Operation Net Minority Interest"])
            tax=grab(c,["Tax Provision"]); interest=grab(c,["Interest Expense","Interest Expense Non Operating"])
            dep=grab(c,["Reconciled Depreciation"]); ebitda=grab(c,["Normalized EBITDA"])
            eps_v=grab(c,["Basic EPS"]); texp=grab(c,["Total Expenses"])
            if ebit is None and pbt and interest: ebit=round(pbt+abs(interest),2)
            if ebit is None and ebitda and dep: ebit=round(ebitda-dep,2)
            result["statements"]["income_statement"][f] = {
                "revenue_from_operations":to_cr(rev),"other_income":None,"total_income":to_cr(rev),
                "cost_of_materials_cogs":to_cr(cogs),"employee_benefit_expense":None,
                "depreciation_amortization":to_cr(dep),"finance_costs":to_cr(abs(interest)) if interest else None,
                "other_expenses":None,"total_expenses":to_cr(texp),"ebit":to_cr(ebit),
                "profit_before_tax":to_cr(pbt),"tax_expense":to_cr(tax),"profit_after_tax":to_cr(pat),
                "eps_basic":eps_v,"eps_diluted":eps_v}
        if bs is not None and dt in bs.columns:
            c=bs[dt]; eq=grab(c,["Stockholders Equity","Common Stock Equity"])
            ta=grab(c,["Total Assets"]); ca_=grab(c,["Current Assets"]); cl_=grab(c,["Current Liabilities"])
            td=grab(c,["Total Debt"]); inv=grab(c,["Inventory"]); rec=grab(c,["Receivables"])
            cash=grab(c,["Cash And Cash Equivalents"]); pay=grab(c,["Accounts Payable"])
            ppe=grab(c,["Net PPE"]); ret=grab(c,["Retained Earnings"])
            tl=round(ta-eq,2) if ta and eq else None
            result["statements"]["balance_sheet"][f] = {
                "share_capital":None,"reserves_and_surplus":to_cr(ret),"total_shareholders_equity":to_cr(eq),
                "long_term_borrowings":None,"short_term_borrowings":None,"total_borrowings":to_cr(td),
                "current_liabilities":to_cr(cl_),"non_current_liabilities":None,"total_liabilities":to_cr(tl),
                "trade_payables":to_cr(pay),"fixed_assets_net":to_cr(ppe),"intangible_assets":None,
                "non_current_assets":None,"investments":None,"inventories":to_cr(inv),
                "trade_receivables":to_cr(rec),"cash_and_equivalents":to_cr(cash),
                "current_assets":to_cr(ca_),"total_assets":to_cr(ta),
                "number_of_shares":round(shares/1e7,2) if shares else None}
        if cf is not None and dt in cf.columns:
            c=cf[dt]; cfo=grab(c,["Operating Cash Flow"]); cfi=grab(c,["Investing Cash Flow"])
            cff=grab(c,["Financing Cash Flow"]); net=grab(c,["Changes In Cash"])
            result["statements"]["cash_flow"][f] = {
                "cash_from_operations":to_cr(cfo),"cash_from_investing":to_cr(cfi),
                "cash_from_financing":to_cr(cff),"net_change_in_cash":to_cr(net)}
    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python screener_fetch.py SYMBOL [--years N] [--excel] [--save-raw]")
        sys.exit(1)
    sym = sys.argv[1]; ny = 5
    if "--years" in sys.argv: ny = int(sys.argv[sys.argv.index("--years")+1])
    try:
        raw_path = f"raw_{sym.upper()}.json" if "--save-raw" in sys.argv else None
        d = fetch_and_structure(sym, ny, save_raw=raw_path)
        json.dump(d, open("structured_data.json","w"), indent=2)
        print(f"Saved structured_data.json. Periods: {', '.join(d['reporting_periods'])}")
        for msg in d["validation"].get("errors", []) + d["validation"].get("balancing_items", []):
            print(f"  ! {msg}")
        if "--excel" in sys.argv:
            from finease_excel import build_workbook
            out = f"{sym.upper()}_FinEase_Model.xlsx"
            build_workbook(d, out)
            print(f"Saved {out}")
    except Exception as e:
        print(f"ERROR: {e}")
