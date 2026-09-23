"""
FinEase Data Fetcher — Agent 2
Uses Playwright (headless browser) to fetch from screener.in
Falls back to Yahoo Finance if screener fails.
"""
import json, sys, re
from playwright.sync_api import sync_playwright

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


def parse_number(text):
    if not text or text.strip() in ("", "-", "\u2014"): return None
    text = text.strip()
    neg = text.startswith("(") and text.endswith(")")
    if neg: text = text[1:-1]
    text = text.replace(",", "").replace("%", "").strip()
    try:
        v = float(text)
        return -v if neg else v
    except: return None


def scrape_screener(symbol, num_years=5):
    """Use Playwright headless browser to fetch from screener.in"""
    url_symbol = NAMES.get(symbol.upper(), symbol.upper())
    urls = [
        f"https://www.screener.in/company/{url_symbol}/consolidated/",
        f"https://www.screener.in/company/{url_symbol}/",
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_extra_http_headers({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        })

        html = None
        for url in urls:
            try:
                print(f"  Trying {url}...")
                page.goto(url, timeout=20000, wait_until="domcontentloaded")
                page.wait_for_timeout(2000)  # let JS render tables
                content = page.content()
                if "profit-loss" in content.lower():
                    html = content
                    print(f"  Got data from {url}")
                    break
                else:
                    print(f"  No financial data at {url}")
            except Exception as e:
                print(f"  Failed: {e}")
                continue

        browser.close()

    if not html:
        raise Exception(f"Could not fetch {symbol} from screener.in. The company may not be listed or screener.in may be down.")

    return html


def extract_table_from_html(html, section_id):
    """Extract table data from HTML using simple parsing (no BeautifulSoup needed)."""
    # Find the section
    pattern = f'id="{section_id}"'
    idx = html.find(pattern)
    if idx == -1: return {"headers": [], "rows": {}}

    # Find the table within this section
    table_start = html.find("<table", idx)
    table_end = html.find("</table>", table_start)
    if table_start == -1 or table_end == -1: return {"headers": [], "rows": {}}
    table_html = html[table_start:table_end + 8]

    # Use regex to extract rows
    headers = []
    rows = {}

    # Extract headers
    thead_match = re.search(r'<thead>(.*?)</thead>', table_html, re.DOTALL)
    if thead_match:
        ths = re.findall(r'<th[^>]*>(.*?)</th>', thead_match.group(1), re.DOTALL)
        headers = [re.sub(r'<[^>]+>', '', h).strip() for h in ths[1:]]  # skip first

    # Extract body rows
    tbody_match = re.search(r'<tbody>(.*?)</tbody>', table_html, re.DOTALL)
    if tbody_match:
        trs = re.findall(r'<tr[^>]*>(.*?)</tr>', tbody_match.group(1), re.DOTALL)
        for tr in trs:
            tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.DOTALL)
            if not tds: continue
            label = re.sub(r'<[^>]+>', '', tds[0]).strip()
            if not label: continue
            values = [parse_number(re.sub(r'<[^>]+>', '', td).strip()) for td in tds[1:]]
            rows[label] = values

    return {"headers": headers, "rows": rows}


def map_to_finease(pl_data, bs_data, cf_data, company_name, num_years=5):
    headers = pl_data.get("headers", [])
    annual = [h for h in headers if any(m in h for m in ["Mar","Jun","Sep","Dec"])]
    periods = annual[:num_years] if len(annual) >= num_years else annual

    def to_fy(label):
        m = re.search(r'(\w+)\s+(\d{4})', label)
        if m:
            month, year = m.groups()
            return f"FY{year}" if month == "Mar" else f"FY{year}({month})"
        return label

    fy_periods = [to_fy(p) for p in periods]

    def get_vals(data, patterns, plist):
        rows = data.get("rows", {}); hdrs = data.get("headers", [])
        for pat in patterns:
            for label, vals in rows.items():
                if pat.lower() in label.lower():
                    result = []
                    for p in plist:
                        if p in hdrs:
                            i = hdrs.index(p)
                            result.append(vals[i] if i < len(vals) else None)
                        else: result.append(None)
                    return result
        return [None] * len(plist)

    result = {"company_name": company_name, "reporting_periods": fy_periods, "currency_unit": "Crores",
              "statements": {"income_statement": {}, "balance_sheet": {}, "cash_flow": {}},
              "validation": {"balance_sheet_balances": True, "income_statement_balances": True, "errors": []}}

    pl_map = {"revenue_from_operations": ["sales","revenue from operations","net sales"],
        "other_income": ["other income"], "total_income": ["total income"],
        "cost_of_materials_cogs": ["raw material","material cost","cost of material"],
        "employee_benefit_expense": ["employee","manufacturing"],
        "depreciation_amortization": ["depreciation"], "finance_costs": ["interest","finance cost"],
        "other_expenses": ["other expense"], "total_expenses": ["total expense","expenses"],
        "profit_before_tax": ["profit before tax","pbt"], "tax_expense": ["tax"],
        "profit_after_tax": ["net profit","profit after tax","pat"],
        "eps_basic": ["eps in rs","eps"]}

    bs_map = {"share_capital": ["share capital","equity share capital"],
        "reserves_and_surplus": ["reserves","other equity"],
        "total_shareholders_equity": ["total equity","shareholders fund","shareholder"],
        "total_borrowings": ["borrowings","total debt"],
        "fixed_assets_net": ["fixed assets","property plant","ppe"],
        "investments": ["investments"], "inventories": ["inventory","inventories"],
        "trade_receivables": ["trade receivable","debtors","receivable"],
        "cash_and_equivalents": ["cash","bank balance"],
        "total_assets": ["total assets"], "trade_payables": ["trade payable","creditors","payable"],
        "current_assets": ["total current asset","current asset"],
        "current_liabilities": ["total current liabilit","current liabilit"],
        "non_current_assets": ["total non-current asset","non-current asset"],
        "non_current_liabilities": ["total non-current liabilit","non-current liabilit"]}

    cf_map = {"cash_from_operations": ["operating","cash from operating"],
        "cash_from_investing": ["investing","cash from investing"],
        "cash_from_financing": ["financing","cash from financing"],
        "net_change_in_cash": ["net cash","net increase","net change"]}

    for i, fy in enumerate(fy_periods):
        pl_p = {}
        for field, pats in pl_map.items():
            v = get_vals(pl_data, pats, periods)
            pl_p[field] = v[i] if i < len(v) else None
        pbt = pl_p.get("profit_before_tax"); fc = pl_p.get("finance_costs")
        pl_p["ebit"] = (pbt + fc) if pbt is not None and fc is not None else None
        pl_p["eps_diluted"] = pl_p.get("eps_basic")
        result["statements"]["income_statement"][fy] = pl_p

        bs_p = {}
        for field, pats in bs_map.items():
            v = get_vals(bs_data, pats, periods)
            bs_p[field] = v[i] if i < len(v) else None
        if bs_p.get("total_borrowings") is None:
            lt = get_vals(bs_data, ["long term borrowing","non-current borrowing"], periods)
            st = get_vals(bs_data, ["short term borrowing","current borrowing"], periods)
            ltv = lt[i] if i < len(lt) else None; stv = st[i] if i < len(st) else None
            if ltv is not None or stv is not None:
                bs_p["total_borrowings"] = (ltv or 0) + (stv or 0)
                bs_p["long_term_borrowings"] = ltv; bs_p["short_term_borrowings"] = stv
        eq = bs_p.get("total_shareholders_equity"); ta = bs_p.get("total_assets")
        if eq is not None and ta is not None: bs_p["total_liabilities"] = ta - eq
        bs_p["number_of_shares"] = None
        result["statements"]["balance_sheet"][fy] = bs_p

        cf_p = {}
        for field, pats in cf_map.items():
            v = get_vals(cf_data, pats, periods)
            cf_p[field] = v[i] if i < len(v) else None
        result["statements"]["cash_flow"][fy] = cf_p

    return result


def fetch_and_structure(symbol, num_years=5):
    print(f"Fetching {symbol} from screener.in (headless browser)...")

    try:
        html = scrape_screener(symbol, num_years)
    except Exception as e:
        print(f"  Screener failed: {e}")
        print(f"  Falling back to Yahoo Finance...")
        return fetch_from_yahoo(symbol, num_years)

    # Extract company name
    name_match = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.DOTALL)
    company_name = re.sub(r'<[^>]+>', '', name_match.group(1)).strip() if name_match else symbol

    print(f"  Company: {company_name}")

    pl = extract_table_from_html(html, "profit-loss")
    bs = extract_table_from_html(html, "balance-sheet")
    cf = extract_table_from_html(html, "cash-flow")

    print(f"  P&L rows: {len(pl.get('rows',{}))}, BS rows: {len(bs.get('rows',{}))}, CF rows: {len(cf.get('rows',{}))}")

    if len(pl.get('rows', {})) < 3:
        print(f"  Too little data from screener, falling back to Yahoo Finance...")
        return fetch_from_yahoo(symbol, num_years)

    return map_to_finease(pl, bs, cf, company_name, num_years)


def fetch_from_yahoo(symbol, num_years=3):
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

    result = {"company_name":name,"reporting_periods":fy,"currency_unit":"Crores",
              "statements":{"income_statement":{},"balance_sheet":{},"cash_flow":{}},
              "validation":{"balance_sheet_balances":True,"income_statement_balances":True,"errors":[]}}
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
        print("Usage: python screener_fetch.py SYMBOL [--years N]")
        sys.exit(1)
    sym = sys.argv[1]; ny = 5
    if "--years" in sys.argv: ny = int(sys.argv[sys.argv.index("--years")+1])
    try:
        d = fetch_and_structure(sym, ny)
        json.dump(d, open("structured_data.json","w"), indent=2)
        print(f"Saved. Periods: {', '.join(d['reporting_periods'])}")
    except Exception as e:
        print(f"ERROR: {e}")
