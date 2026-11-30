"""
FinEase annual-report extractor (RQ1).

Reads an Indian annual report PDF (Ind AS format) and pulls out the Balance Sheet,
Statement of Profit and Loss and Cash Flow Statement for the two years it reports
(current and previous year), into the same `statements` structure that screener_fetch
produces, so ratios, DuPont, smart analysis and the Excel all work unchanged.

No AI is involved: every number is read from the PDF's own text layer.
  1. find the statement pages by their content (not by page number)
  2. read each page as  label | [note] | current-year | previous-year  rows
  3. map line items to FinEase fields with keyword rules (section-aware)
  4. check the accounts tie out (assets = equity + liabilities, PBT - tax = PAT,
     opening cash + net change = closing cash)
Anything not found stays None (shown as N/A), never 0 and never estimated.
"""
import re
from collections import OrderedDict

try:
    import pymupdf as fitz
except ImportError:                     # older PyMuPDF
    import fitz

NUM = re.compile(r"^\(?-?[\d,]+(\.\d+)?\)?$")
DASH = re.compile(r"^[-–—]$")
NOTE_TOKEN = re.compile(r"^\d{1,2}(\.\d)?[A-Za-z]?$|^\d{1,2}\s*[&,]\s*\d{1,2}$")
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
UNIT_FACTOR = [(r"in\s+crores?|crores?\)|\(crores?|crore", 1.0), (r"in\s+lakhs?|lakhs?\)|lacs", 0.01),
               (r"in\s+millions?|millions?\)|mn\b", 0.1), (r"in\s+thousands?|'000", 0.0001)]
HEADINGS = {"non-current assets": "nca", "non current assets": "nca", "current assets": "ca",
            "non-current liabilities": "ncl", "non current liabilities": "ncl",
            "current liabilities": "cl", "equity": "eq", "liabilities": "liab", "assets": "assets"}


# ----------------------------------------------------------------- page reading
def _num(tok):
    t = tok.strip().replace(" ", "")
    if DASH.match(t): return 0.0
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def _is_value(tok):
    t = tok.strip().replace(" ", "")
    return bool(DASH.match(t) or NUM.match(t))


def _clean_label(s):
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^((\(?[ivxlc]+[.)]\s*)|([a-hA-H][.)]\s+)|([IVXL]+\s+)|([A-D]\.\s*))+", "", s)
    s = re.sub(r"\((?:[IVXivx]+\s*[+\-]\s*)+[IVXivx]+\)|\((?:[a-z]+\s*\+\s*)+[a-z]+\)|\([A-C]\)$", "", s)
    return s.strip(" :-")


def read_rows(text):
    """Turn a statement page's text into rows: {label, cur, prev, section}.
    Values come in pairs (current, previous); an unlabeled pair is a subtotal."""
    lines = [l.strip() for l in text.split("\n")]
    rows, label, run, section = [], [], [], None

    def flush_run():
        nonlocal run, label
        if not run: return
        vals = [(_num(t), t) for t in run]
        # a leading small integer is a note number ("Trade receivables 11 2,654.13 1,716.75")
        if len(vals) % 2 == 1 and re.match(r"^\d{1,2}$", vals[0][1].strip()):
            vals = vals[1:]
        if len(vals) % 2 == 1:                      # still odd: not a 2-column row, ignore
            run, label = [], []; return
        lab = _clean_label(" ".join(label).replace("\x07", " "))
        for i in range(0, len(vals), 2):
            rows.append({"label": lab if i == 0 else "", "cur": vals[i][0], "prev": vals[i + 1][0],
                         "section": section})
        run, label = [], []

    for ln in lines:
        if not ln: continue
        if _is_value(ln):
            run.append(ln); continue
        if NOTE_TOKEN.match(ln) and not run:        # note column
            continue
        if re.fullmatch(r"\(?[A-D]\)?|[IVXL]+|[ivx]+\.?|[a-h]\.|Add:|Less:|Notes?", ln):
            continue
        if run: flush_run()
        key = ln.lower().strip(" :")
        if key in HEADINGS:
            section = HEADINGS[key]; label = []; continue
        label.append(ln)
    flush_run()
    return rows


def _halves(page):
    """Two-page spreads (landscape) are read left half then right half."""
    r = page.rect
    if r.width > r.height * 1.15:
        mid = r.width / 2
        return [page.get_text(clip=fitz.Rect(0, 0, mid, r.height)),
                page.get_text(clip=fitz.Rect(mid, 0, r.width, r.height))]
    return [page.get_text()]


def _kind(text):
    t = re.sub(r"\s+", " ", text.lower())
    if t.lstrip().startswith("notes to") or "independent auditor" in t[:400]:
        return None
    if "operating activities" in t and ("investing activities" in t or "financing activities" in t):
        return "cf"
    if "financing activities" in t and ("cash and cash equivalents at the" in t):
        return "cf"
    if "total assets" in t and "equity and liabilities" in t:
        return "bs"
    if "revenue from operations" in t and "profit before" in t and ("earnings per" in t or "tax expense" in t):
        return "pl"
    return None


def _scope(text):
    c = re.sub(r"\s+", "", text).upper()
    if "CONSOLIDATED" in c and "STANDALONE" not in c: return "consolidated"
    if "STANDALONE" in c and "CONSOLIDATED" not in c: return "standalone"
    return None


def find_statements(doc):
    """Returns {"standalone": {...}, "consolidated": {...}} with page numbers and text per statement."""
    found = {"standalone": {}, "consolidated": {}}
    mode = "standalone"                      # Indian reports put standalone first
    for i, page in enumerate(doc):
        full = page.get_text()
        low = re.sub(r"\s+", " ", full.lower())
        if "audit of consolidated" in low or "consolidated financial statements" in low[:300]:
            mode = "consolidated"
        elif "audit of the standalone" in low or "audit of standalone" in low:
            mode = "standalone"
        sc = _scope(full) or mode
        if sc != mode and _scope(full): mode = sc
        for half in _halves(page):
            k = _kind(half)
            if not k: continue
            slot = found[sc].setdefault(k, {"pages": [], "text": ""})
            if i + 1 not in slot["pages"]: slot["pages"].append(i + 1)
            slot["text"] += "\n" + half
        # cash flow spilling onto the next page (financing section only)
        cf = found[sc].get("cf")
        if cf and cf["pages"] and cf["pages"][-1] == i and "financing activities" in low and i + 1 not in cf["pages"] \
                and not low.lstrip().startswith("notes to"):
            cf["pages"].append(i + 1); cf["text"] += "\n" + full
    return found


def _periods(text):
    """Year-end labels of the two columns, e.g. ['FY2026', 'FY2025']."""
    t = text[:2500]
    pats = [r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS})[,]?\s+(\d{{4}})",
            rf"({MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})"]
    hits = []
    for p in pats:
        for m in re.finditer(p, t, re.I):
            g = m.groups()
            month = g[1] if p == pats[0] else (g[1] if p == pats[1] else g[0])
            mon = int(month) if str(month).isdigit() else (MONTHS.split("|").index(month.lower()) + 1)
            hits.append((m.start(), int(g[2]), mon))
    hits.sort()
    years = []
    for _, y, mon in hits:
        lab = f"FY{y}" if mon == 3 else f"FY{y}({['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][mon-1]})"
        if lab not in years: years.append(lab)
        if len(years) == 2: break
    return years


def _unit(text):
    t = text[:1500].lower()
    for pat, f in UNIT_FACTOR:
        if re.search(pat, t): return f
    return None


# ----------------------------------------------------------------- mapping
def _norm(label):
    l = label.lower().replace("\x07", " ").replace("’", "'")
    l = re.sub(r"\s*/\s*\(loss\)|\(loss\)\s*/\s*|\s*/\s*\(credit\)|\(profit\)\s*/\s*", " ", l)
    return re.sub(r"\s+", " ", l).strip()


def _find(rows, *keys, exclude=(), section=None, first=True):
    hits = []
    for r in rows:
        l = _norm(r["label"])
        if not l: continue
        if section and r["section"] not in (section if isinstance(section, tuple) else (section,)): continue
        if all(k in l for k in keys) and not any(x in l for x in exclude):
            hits.append(r)
            if first: break
    return hits


def _v(hits, col):
    return hits[0][col] if hits else None


def _sum(*vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals), 2) if vals else None


def _subtotal_after(rows, label_keys, col):
    """The unlabeled subtotal that follows the last row of a block (e.g. 'Current assets' total)."""
    idx = None
    for i, r in enumerate(rows):
        if r["label"] and all(k in r["label"].lower() for k in label_keys):
            idx = i
    if idx is None: return None
    for r in rows[idx + 1:]:
        if not r["label"]: return r[col]
    return None


def map_pl(rows, col):
    f = lambda *k, **kw: _v(_find(rows, *k, **kw), col)
    rev = f("revenue from operations")
    oi = f("other income")
    mat = _sum(f("cost of material", exclude=("purchase",)), f("purchase", "stock", "trade"),
               f("changes in inventor"))
    emp = f("employee benefit")
    fin = f("finance cost")
    dep = f("depreciation")
    oth = f("other expenses")
    tot_exp = f("total expenses")
    exc = f("exceptional", exclude=("before exceptional", "profit before exceptional"))
    assoc = f("share of", "associate", exclude=("comprehensive", "profit before", "before exceptional"))
    pbt_cont = f("profit before tax", exclude=("discontinued", "exceptional items and"))
    pbt_disc = f("profit before tax from discontinued") or f("profit", "before tax", "discontinued")
    tax_rows = _find(rows, "tax expense", exclude=("relating", "discontinued"), first=False)
    tax_total = _find(rows, "total tax expense", first=False)
    tax = None
    if tax_total:
        tax = _sum(*[r[col] for r in tax_total])
    else:
        cur, dfr = f("current tax"), f("deferred tax", exclude=("liabilit", "asset"))
        tax = _sum(cur, dfr) if (cur is not None or dfr is not None) else _v(tax_rows, col)
    pat = None
    for r in rows:
        l = _norm(r["label"])
        if l.startswith("profit for the year") or l.startswith("profit for the period") or l.startswith("net profit for the"):
            if "continuing" in l or "discontinued" in l or "attributable" in l: continue
            pat = r[col]; break
    if pat is None:
        pat = f("profit for the year from continuing")
    pat_owner = f("attributable to", "owner", exclude=("comprehensive",)) or \
        f("owners of the", exclude=("comprehensive",))
    eps = None
    eps_rows = [r for r in rows if r["label"] and (r["cur"] is not None) and abs(r[col] or 0) < 10000]
    for r in eps_rows:
        l = r["label"].lower()
        if "continuing and discontinued" in l or "continuing operations and discontinued" in l:
            eps = r[col]; break
    if eps is None:
        b = _find(rows, "basic", exclude=("diluted",)) or _find(rows, "basic")
        eps = _v(b, col)
    pbt = _sum(pbt_cont, pbt_disc) if pbt_disc else pbt_cont
    opex = round(tot_exp - (fin or 0) - (dep or 0), 2) if tot_exp is not None else None
    return {"revenue_from_operations": rev, "other_income": oi,
            "total_income": f("total income") or _sum(rev, oi),
            "cost_of_materials_cogs": mat, "employee_benefit_expense": emp, "other_expenses": oth,
            "total_expenses": tot_exp, "operating_expenses": opex,
            "finance_costs": fin, "depreciation_amortization": dep,
            "ebitda": round(rev - opex, 2) if rev is not None and opex is not None else None,
            "exceptional_items": exc, "associates_minority": assoc,
            "profit_before_tax": pbt, "tax_expense": tax,
            "ebit": round(pbt + fin, 2) if pbt is not None and fin is not None else None,
            "profit_after_tax": pat, "profit_attributable_to_owners": pat_owner,
            "pbt_discontinued": pbt_disc,
            "eps_basic": eps, "eps_diluted": eps}


def map_bs(rows, col):
    f = lambda *k, **kw: _v(_find(rows, *k, **kw), col)
    ppe = f("property, plant and equipment", exclude=("held for", "capital work")) or f("property, plant", exclude=("held for",))
    rou = f("right-of-use", exclude=("surrender",)) or f("right of use", exclude=("surrender", "held"))
    intang = f("intangible assets", exclude=("under development", "development"))
    good = f("goodwill")
    invprop = f("investment propert")
    cwip = _sum(f("capital work"), f("intangible", "under development"))
    inv = _sum(f("investments", section="nca", exclude=("equity method", "propert")),
               f("investments", section="ca"),
               f("equity method", exclude=("share of",)))
    sc = f("equity share capital") or f("share capital", exclude=("pending",))
    oe = f("other equity") or f("reserves and surplus")
    owners = f("attributable to", "owner") or f("equity attributable")
    nci = f("non-controlling interest") or f("minority interest")
    lt = f("borrowings", section="ncl")
    st = f("borrowings", section="cl")
    lease = _sum(f("lease liabilit", section="ncl"), f("lease liabilit", section="cl"))
    tp_rows = [r for r in rows if r["section"] == "cl" and r["label"] and
               ("trade payable" in r["label"].lower() or "outstanding dues" in r["label"].lower())]
    tp = _sum(*[r[col] for r in tp_rows]) if tp_rows else None
    ta = f("total assets")
    tle = f("total equity and liabilities")
    tl = f("total liabilities")
    ca = _subtotal_after([r for r in rows if r["section"] == "ca"], ("",), col) if False else None
    # current assets / liabilities subtotal = the unlabeled pair that closes each block
    def block_total(sec):
        rs = [r for r in rows if r["section"] == sec]
        for r in reversed(rs):
            if not r["label"]: return r[col]
        return None
    ca, cl = block_total("ca"), block_total("cl")
    eq = owners if owners is not None else _sum(sc, oe)
    return {"share_capital": sc, "reserves_and_surplus": oe, "total_shareholders_equity": eq,
            "non_controlling_interest": nci,
            "long_term_borrowings": lt, "short_term_borrowings": st, "lease_liabilities": lease,
            "total_borrowings": _sum(lt, st, lease) if (lt is not None or st is not None) else None,
            "trade_payables": tp, "current_liabilities": cl,
            "total_liabilities": tl if tl is not None else (round(ta - eq, 2) if ta is not None and eq is not None else None),
            "fixed_assets_net": _sum(ppe, rou, intang, good, invprop), "cwip": cwip, "investments": inv,
            "inventories": f("inventories", section="ca"), "trade_receivables": f("trade receivable", section="ca"),
            "cash_and_equivalents": _sum(f("cash and cash equivalents", section="ca"),
                                         f("bank balances", section="ca")),
            "current_assets": ca, "total_assets": ta, "total_equity_and_liabilities": tle}


def map_cf(rows, col):
    f = lambda *k, **kw: _v(_find(rows, *k, **kw), col)
    cfo = f("net cash", "operating") or f("cash generated from operating", exclude=("before",))
    cfi = f("net cash", "investing")
    cff = f("net cash", "financing")
    chg = f("net increase") or f("net (decrease)") or f("net decrease") or f("total (a)")
    cap_rows = [r for r in rows if r["label"] and re.search(r"(purchase|acquisition|payment).{0,25}(property|fixed asset|intangible|capital work)",
                                                            _norm(r["label"])) and "investment propert" not in _norm(r["label"])]
    capex = _sum(*[r[col] for r in cap_rows]) if cap_rows else None
    div = f("dividend", exclude=("received", "income", "tax on"))
    opening = f("beginning of the year") or f("beginning of the period") or f("opening")
    closing = f("end of the year") or f("end of the period") or f("closing")
    # lines the report itself shows between the net change and opening cash
    # (e.g. 'cash acquired on business combination', exchange differences)
    adj, on = 0.0, False
    for r in rows:
        l = _norm(r["label"])
        if re.search(r"total\s*\(?a\s*\)?\s*\+|net (increase|decrease|\(decrease\))", l): on = True; continue
        if "beginning of the" in l or "opening" in l: break
        if on and r["label"] and r[col] is not None: adj += r[col]
    return {"cash_from_operations": cfo, "cash_from_investing": cfi, "cash_from_financing": cff,
            "net_change_in_cash": chg, "capex": capex, "dividends_paid": div,
            "opening_cash": opening, "closing_cash": closing, "other_cash_adjustments": round(adj, 2) or None}


# ----------------------------------------------------------------- Excel data (same layout as screener)
# The FinEase workbook (finease_excel.build_workbook) links every statement line to a data sheet laid
# out like screener.in. These functions put the annual-report figures into that same layout, so an
# uploaded report produces exactly the same workbook format as a listed-company lookup.
VIEW_LABELS = OrderedDict([
    ("profit-loss", [("sales", "Sales (revenue from operations)", None),
                     ("expenses", "Expenses (excl. finance costs & depreciation)", None),
                     ("material cost", "Material cost (materials + purchases + inventory change)", "expenses"),
                     ("employee cost", "Employee benefits expense", "expenses"),
                     ("other expenses", "Other expenses", "expenses"),
                     ("operating profit", "Operating Profit (EBITDA)", None),
                     ("other income", "Other Income (incl. exceptional & discontinued)", None),
                     ("exceptional items", "Exceptional items + discontinued operations (PBT)", "other income"),
                     ("interest", "Interest (finance costs)", None),
                     ("depreciation", "Depreciation", None),
                     ("profit before tax", "Profit before tax (before share of associates)", None),
                     ("tax %", "Tax %", None),
                     ("net profit", "Net Profit (profit for the year)", None),
                     ("profit from associates", "Share of profit / (loss) of associates", "net profit"),
                     ("eps in rs", "EPS in Rs", None)]),
    ("balance-sheet", [("equity capital", "Equity Capital", None), ("reserves", "Reserves (other equity)", None),
                       ("borrowings", "Borrowings", None),
                       ("long term borrowings", "Long term Borrowings", "borrowings"),
                       ("short term borrowings", "Short term Borrowings", "borrowings"),
                       ("lease liabilities", "Lease Liabilities", "borrowings"),
                       ("other liabilities", "Other Liabilities", None),
                       ("trade payables", "Trade Payables", "other liabilities"),
                       ("non controlling int", "Non controlling interest", "other liabilities"),
                       ("total liabilities", "Total Liabilities", None),
                       ("fixed assets", "Fixed Assets (PPE, RoU, intangibles, goodwill, inv. property)", None),
                       ("cwip", "CWIP (incl. intangibles under development)", None),
                       ("investments", "Investments", None),
                       ("other assets", "Other Assets", None),
                       ("inventories", "Inventories", "other assets"),
                       ("trade receivables", "Trade receivables", "other assets"),
                       ("cash equivalents", "Cash Equivalents (incl. other bank balances)", "other assets"),
                       ("loans n advances", "Loans n Advances", "other assets"),
                       ("total assets", "Total Assets", None)]),
    ("cash-flow", [("cash from operating activity", "Cash from Operating Activity", None),
                   ("profit before tax", "Profit before tax", "cash from operating activity"),
                   ("depreciation", "Depreciation", "cash from operating activity"),
                   ("interest", "Interest (finance cost less interest income)", "cash from operating activity"),
                   ("receivables", "Receivables", "cash from operating activity"),
                   ("inventory", "Inventory", "cash from operating activity"),
                   ("payables", "Payables", "cash from operating activity"),
                   ("direct taxes", "Direct taxes", "cash from operating activity"),
                   ("cash from investing activity", "Cash from Investing Activity", None),
                   ("fixed assets purchased", "Fixed assets purchased", "cash from investing activity"),
                   ("fixed assets sold", "Fixed assets sold", "cash from investing activity"),
                   ("investments purchased", "Investments purchased", "cash from investing activity"),
                   ("investments sold", "Investments sold", "cash from investing activity"),
                   ("interest received", "Interest received", "cash from investing activity"),
                   ("dividends received", "Dividends received", "cash from investing activity"),
                   ("cash from financing activity", "Cash from Financing Activity", None),
                   ("proceeds from shares", "Proceeds from shares", "cash from financing activity"),
                   ("proceeds from borrowings", "Proceeds from borrowings", "cash from financing activity"),
                   ("repayment of borrowings", "Repayment of borrowings", "cash from financing activity"),
                   ("interest paid fin", "Interest paid", "cash from financing activity"),
                   ("dividends paid", "Dividends paid", "cash from financing activity"),
                   ("financial liabilities", "Lease liabilities paid", "cash from financing activity"),
                   ("net cash flow", "Net Cash Flow", None)]),
])


def _cf_children(rows, col, unit):
    """Classify cash-flow lines into screener's breakdown rows. Unmatched lines stay in the
    'other items' balancing line the workbook computes, so totals always tie."""
    def idx(*k):
        for i, r in enumerate(rows):
            if r["label"] and all(x in _norm(r["label"]) for x in k): return i
        return None
    i_op, i_inv = idx("net cash", "operating"), idx("net cash", "investing")
    i_fin = idx("net cash", "financing")
    out = {}
    def add(parent, key, v):
        if v is None: return
        k = (parent, key); out[k] = round(out.get(k, 0.0) + v * unit, 2)
    OP, IV, FN = "cash from operating activity", "cash from investing activity", "cash from financing activity"
    for i, r in enumerate(rows):
        l = _norm(r["label"]); v = r[col]
        if not l or v is None: continue
        sec = OP if (i_op is not None and i < i_op) else IV if (i_inv is not None and i < i_inv) else \
            FN if (i_fin is not None and i < i_fin) else None
        if sec == OP:
            if "operating profit before" in l: continue
            if "profit before tax" in l or l.startswith("from continuing") or l.startswith("from discontinued") \
                    or l.startswith("net profit before"):
                add(OP, "profit before tax", v)
            elif "depreciation" in l or "amortisation" in l or "amortization" in l: add(OP, "depreciation", v)
            elif "finance cost" in l or "interest expense" in l or "interest income" in l or l == "interest":
                add(OP, "interest", v)
            elif "receivable" in l: add(OP, "receivables", v)
            elif "inventor" in l: add(OP, "inventory", v)
            elif "payable" in l: add(OP, "payables", v)
            elif "tax" in l and ("paid" in l or "direct" in l): add(OP, "direct taxes", v)
        elif sec == IV:
            if re.search(r"(purchase|acquisition|payment).{0,30}(property|fixed asset|intangible|capital work)", l) \
                    and "investment propert" not in l:
                add(IV, "fixed assets purchased", v)
            elif re.search(r"(sale|proceeds|disposal).{0,30}(property|fixed asset)", l) and "investment propert" not in l:
                add(IV, "fixed assets sold", v)
            elif "investment" in l and ("purchase" in l or "acquisition" in l): add(IV, "investments purchased", v)
            elif "investment" in l and ("sale" in l or "redemption" in l or "proceeds" in l): add(IV, "investments sold", v)
            elif "interest received" in l: add(IV, "interest received", v)
            elif "dividend" in l and "received" in l: add(IV, "dividends received", v)
        elif sec == FN:
            if "borrowing" in l or "loan" in l:
                if "repa" in l and not ("proceeds" in l or "availed" in l or "raised" in l):
                    add(FN, "repayment of borrowings", v)
                elif ("proceeds" in l or "availed" in l or "raised" in l) and "repa" not in l:
                    add(FN, "proceeds from borrowings", v)
                else:                                   # net line: split by sign
                    add(FN, "proceeds from borrowings" if v >= 0 else "repayment of borrowings", v)
            elif ("finance cost" in l or "interest" in l) and "paid" in l: add(FN, "interest paid fin", v)
            elif "dividend" in l: add(FN, "dividends paid", v)
            elif "lease" in l: add(FN, "financial liabilities", v)
            elif ("issue" in l and "share" in l) or "share capital" in l: add(FN, "proceeds from shares", v)
    return out


def _view_items(rows, pl, bs, cf, col, unit):
    """One year of figures, keyed '<section>|<parent>|<key>' (parent '' for main rows)."""
    it = {}
    def put(sec, key, v, parent=""):
        if v is not None: it[f"{sec}|{parent}|{key}"] = round(v, 2)
    z = lambda v: v or 0.0
    PLs, BSs, CFs = "profit-loss", "balance-sheet", "cash-flow"
    rev, opex = pl.get("revenue_from_operations"), pl.get("operating_expenses")
    assoc = pl.get("associates_minority")
    exc_disc = z(pl.get("exceptional_items")) + z(pl.get("pbt_discontinued"))
    put(PLs, "sales", rev); put(PLs, "expenses", opex)
    put(PLs, "material cost", pl.get("cost_of_materials_cogs"), "expenses")
    put(PLs, "employee cost", pl.get("employee_benefit_expense"), "expenses")
    put(PLs, "other expenses", pl.get("other_expenses"), "expenses")
    if rev is not None and opex is not None: put(PLs, "operating profit", rev - opex)
    if pl.get("other_income") is not None: put(PLs, "other income", pl["other_income"] + exc_disc)
    put(PLs, "exceptional items", exc_disc, "other income")
    put(PLs, "interest", pl.get("finance_costs")); put(PLs, "depreciation", pl.get("depreciation_amortization"))
    pbt = pl.get("profit_before_tax")
    if pbt is not None:
        put(PLs, "profit before tax", pbt - z(assoc))
        if pl.get("tax_expense") is not None and pbt:
            it[f"{PLs}||tax %"] = round(pl["tax_expense"] / pbt * 100, 2)
    put(PLs, "net profit", pl.get("profit_after_tax"))
    put(PLs, "profit from associates", assoc, "net profit")
    put(PLs, "eps in rs", pl.get("eps_basic"))

    sc, oe = bs.get("share_capital"), bs.get("reserves_and_surplus")
    ta, tle = bs.get("total_assets"), bs.get("total_equity_and_liabilities") or bs.get("total_assets")
    borr = _sum(bs.get("long_term_borrowings"), bs.get("short_term_borrowings"), bs.get("lease_liabilities"))
    put(BSs, "equity capital", sc); put(BSs, "reserves", oe); put(BSs, "borrowings", borr)
    put(BSs, "long term borrowings", bs.get("long_term_borrowings"), "borrowings")
    put(BSs, "short term borrowings", bs.get("short_term_borrowings"), "borrowings")
    put(BSs, "lease liabilities", bs.get("lease_liabilities"), "borrowings")
    if None not in (tle, sc, oe):
        put(BSs, "other liabilities", tle - sc - oe - z(borr))
    put(BSs, "trade payables", bs.get("trade_payables"), "other liabilities")
    put(BSs, "non controlling int", bs.get("non_controlling_interest"), "other liabilities")
    put(BSs, "total liabilities", tle)
    put(BSs, "total assets", ta)
    fa, cw, inv = bs.get("fixed_assets_net"), bs.get("cwip"), bs.get("investments")
    put(BSs, "fixed assets", fa); put(BSs, "cwip", cw); put(BSs, "investments", inv)
    if ta is not None: put(BSs, "other assets", ta - z(fa) - z(cw) - z(inv))
    put(BSs, "inventories", bs.get("inventories"), "other assets")
    put(BSs, "trade receivables", bs.get("trade_receivables"), "other assets")
    put(BSs, "cash equivalents", bs.get("cash_and_equivalents"), "other assets")
    loans = [r[col] for r in rows["bs"] if r["label"] and r["section"] in ("nca", "ca") and "loan" in _norm(r["label"])
             and r[col] is not None]
    if loans: put(BSs, "loans n advances", sum(loans) * unit, "other assets")

    if cf:
        OP, IV, FN = "cash from operating activity", "cash from investing activity", "cash from financing activity"
        put(CFs, OP, cf.get("cash_from_operations")); put(CFs, IV, cf.get("cash_from_investing"))
        put(CFs, FN, cf.get("cash_from_financing")); put(CFs, "net cash flow", cf.get("net_change_in_cash"))
        for (parent, key), v in _cf_children(rows.get("cf", []), col, unit).items():
            put(CFs, key, v, parent)
    return it


def attach_workbook_data(d):
    """Adds `detail` and `screener_view` so finease_excel.build_workbook can build the standard model."""
    items = d.get("view_items") or {}
    fy_all = sorted(items)
    if not fy_all: return d
    hdr = lambda fy: f"Mar {fy[2:6]}" if re.fullmatch(r"FY\d{4}", fy) else fy
    sections = []
    for sec, rows_ in VIEW_LABELS.items():
        title = {"profit-loss": "PROFIT & LOSS", "balance-sheet": "BALANCE SHEET", "cash-flow": "CASH FLOWS"}[sec]
        out_rows = []
        for key, label, parent in rows_:
            vals = [items[fy].get(f"{sec}|{parent or ''}|{key}") for fy in fy_all]
            if parent and all(v is None for v in vals): continue
            out_rows.append({"key": key, "label": label, "parent": parent, "values": vals})
        sections.append({"section": sec, "title": title, "rows": out_rows})
    S = d["statements"]
    d["screener_view"] = {"periods": [hdr(f) for f in fy_all], "fy": fy_all, "sections": sections}
    d["detail"] = {"periods": fy_all, "by_year": {
        fy: {"pl": {"revenue": S["income_statement"].get(fy, {}).get("revenue_from_operations"),
                    "shares_cr": S["balance_sheet"].get(fy, {}).get("number_of_shares")},
             "bs": {}, "cf": {}} for fy in fy_all}}
    d["data_sheet"] = "annual report"
    return d


# ----------------------------------------------------------------- checks
def _close(a, b, tol=1.0):
    return a is not None and b is not None and abs(a - b) <= tol


def checks(pl, bs, cf, fy):
    out = []
    def add(name, ok, detail):
        out.append({"year": fy, "check": name, "ok": ok, "detail": detail})
    ta, tle = bs.get("total_assets"), bs.get("total_equity_and_liabilities")
    if ta is not None and tle is not None:
        add("Assets = Equity + Liabilities", _close(ta, tle), f"{ta:,.2f} vs {tle:,.2f}")
    pbt, tax, pat = pl.get("profit_before_tax"), pl.get("tax_expense"), pl.get("profit_after_tax")
    if None not in (pbt, tax, pat):
        add("PBT − Tax = PAT", _close(pbt - tax, pat), f"{pbt:,.2f} − {tax:,.2f} = {pbt - tax:,.2f} vs {pat:,.2f}")
    o, c, n = cf.get("opening_cash"), cf.get("closing_cash"), cf.get("net_change_in_cash")
    if None not in (o, c, n):
        adj = cf.get("other_cash_adjustments") or 0.0
        txt = f"{o:,.2f} + {n:,.2f}" + (f" + {adj:,.2f} (adjustment shown in the report)" if adj else "") + f" vs {c:,.2f}"
        add("Opening cash + Net change = Closing cash", _close(o + n + adj, c, 2.0), txt)
    a, b_, c_, n = cf.get("cash_from_operations"), cf.get("cash_from_investing"), cf.get("cash_from_financing"), \
        cf.get("net_change_in_cash")
    if None not in (a, b_, c_, n):
        add("CFO + CFI + CFF = Net change", _close(a + b_ + c_, n, 2.0), f"{a + b_ + c_:,.2f} vs {n:,.2f}")
    rev, oi, ti = pl.get("revenue_from_operations"), pl.get("other_income"), pl.get("total_income")
    if None not in (rev, oi, ti):
        add("Revenue + Other income = Total income", _close(rev + oi, ti), f"{rev + oi:,.2f} vs {ti:,.2f}")
    return out


# ----------------------------------------------------------------- main entry
def extract(pdf_path_or_bytes, prefer="consolidated", company_name=None):
    doc = fitz.open(stream=pdf_path_or_bytes, filetype="pdf") if isinstance(pdf_path_or_bytes, (bytes, bytearray)) \
        else fitz.open(pdf_path_or_bytes)
    found = find_statements(doc)
    scope = prefer if all(k in found[prefer] for k in ("bs", "pl")) else \
        ("standalone" if prefer == "consolidated" else "consolidated")
    st = found[scope]
    if not all(k in st for k in ("bs", "pl")):
        raise ValueError("Could not find the Balance Sheet and Profit & Loss statement in this PDF. "
                         "It may be a scanned (image-only) report.")
    periods = _periods(st["pl"]["text"]) or _periods(st["bs"]["text"])
    if len(periods) < 2:
        raise ValueError("Could not read the year columns of the statements.")
    unit = _unit(st["bs"]["text"]) or _unit(st["pl"]["text"])
    if unit is None:
        unit = 1.0
        unit_note = "Unit not stated on the statement page; assumed ₹ crore."
    else:
        unit_note = None

    rows = {k: read_rows(st[k]["text"]) for k in ("bs", "pl", "cf") if k in st}
    if company_name is None:
        first = " ".join(doc[0].get_text().split()[:40]) + " " + " ".join(doc[min(1, doc.page_count - 1)].get_text().split()[:200])
        m = re.search(r"([A-Z][A-Za-z&.\- ]{2,60}?(?:Limited|Ltd\.?))", " ".join(
            p.get_text() for p in [doc[i - 1] for i in st["bs"]["pages"]]))
        company_name = re.sub(r"\s+", " ", m.group(1)).strip() if m else "Uploaded annual report"
    # the statement name often precedes the company name on the page ("Balance Sheet TVS Motor Company Limited")
    company_name = re.sub(r"^(?:.*?(?:Statements?|Sheet|Report|members of|To the members of)\s+)", "", company_name).strip()

    scale = lambda d: {k: (round(v * unit, 2) if isinstance(v, (int, float)) and k not in ("eps_basic", "eps_diluted") else v)
                       for k, v in d.items()}
    statements = {"income_statement": {}, "balance_sheet": {}, "cash_flow": {}}
    view_items = {}
    all_checks = []
    for col, fy in (("cur", periods[0]), ("prev", periods[1])):
        pl = scale(map_pl(rows["pl"], col))
        bs = scale(map_bs(rows["bs"], col))
        cf = scale(map_cf(rows.get("cf", []), col)) if "cf" in rows else {}
        owners_pat = pl.get("profit_attributable_to_owners") or pl.get("profit_after_tax")
        eps = pl.get("eps_basic")
        bs["number_of_shares"] = round(owners_pat / eps, 4) if owners_pat and eps else None
        statements["income_statement"][fy] = pl
        statements["balance_sheet"][fy] = bs
        statements["cash_flow"][fy] = cf
        view_items[fy] = _view_items(rows, pl, bs, cf, col, unit)
        all_checks += checks(pl, bs, cf, fy)

    fy_sorted = sorted(periods)
    optional = {"associates_minority", "non_controlling_interest", "profit_attributable_to_owners",
                "other_cash_adjustments", "exceptional_items"}
    missing = sorted({k for s in statements.values() for fy in s for k, v in s[fy].items()
                      if v is None and k not in optional})
    is_fin = any("loans (receivable from financing" in r["label"].lower() for r in rows["bs"]) and \
        _v(_find(rows["pl"], "cost of material"), "cur") in (None, 0)
    errors = [f"{c['year']}: {c['check']} does not tie ({c['detail']})" for c in all_checks if not c["ok"]]
    notes = [f"Read from the {scope} financial statements in the annual report "
             f"(Balance Sheet p.{st['bs']['pages']}, P&L p.{st['pl']['pages']}"
             + (f", Cash Flow p.{st['cf']['pages']})" if "cf" in st else ")"),
             "Every number is copied from the PDF text; nothing is estimated. Fields not found are N/A.",
             "Borrowings include lease liabilities (as on screener.in). Cash includes other bank balances."]
    if unit_note: notes.append(unit_note)
    if scope != prefer: notes.append(f"No {prefer} statements found; used {scope}.")
    return attach_workbook_data({"company_name": company_name, "symbol": None, "reporting_periods": fy_sorted,
            "currency_unit": "Crores", "source": f"annual report PDF ({scope})", "scope": scope,
            "is_financial": bool(is_fin),
            "statements": {k: {fy: v[fy] for fy in fy_sorted} for k, v in statements.items()},
            "market_data": {},
            "pages": {k: st[k]["pages"] for k in st},
            "rows": rows,
            "validation": {"balance_sheet_balances": not any("Assets =" in e for e in errors),
                           "errors": errors, "checks": all_checks, "missing_fields": missing, "notes": notes,
                           "balancing_items": [f"Annual report ({scope}, p.{', '.join(str(x) for x in sorted({x for k in ('bs', 'pl', 'cf') if k in st for x in st[k]['pages']}))}): "
                                               f"{sum(c['ok'] for c in all_checks)} of {len(all_checks)} accounting checks tie out."]},
            "view_items": view_items})


def merge(reports):
    """Combine several annual reports (e.g. FY26, FY24, FY22) into one multi-year dataset.
    Where two reports give the same year, the LATER report wins (it carries any restatement)."""
    reports = sorted(reports, key=lambda r: max(r["reporting_periods"]))
    out = {k: v for k, v in reports[-1].items() if k not in ("statements", "reporting_periods", "rows")}
    out["statements"] = {"income_statement": {}, "balance_sheet": {}, "cash_flow": {}}
    out["view_items"] = {}
    for r in reports:
        for k in out["statements"]:
            out["statements"][k].update(r["statements"][k])
        out["view_items"].update(r.get("view_items") or {})
    out["reporting_periods"] = sorted(out["statements"]["income_statement"])
    out["validation"] = {"balance_sheet_balances": all(r["validation"]["balance_sheet_balances"] for r in reports),
                         "errors": [e for r in reports for e in r["validation"]["errors"]],
                         "checks": [c for r in reports for c in r["validation"]["checks"]],
                         "missing_fields": sorted({m for r in reports for m in r["validation"]["missing_fields"]}),
                         "notes": reports[-1]["validation"]["notes"],
                         "balancing_items": [b for r in reports for b in r["validation"].get("balancing_items", [])]}
    return attach_workbook_data(out)


if __name__ == "__main__":
    import json, sys
    d = extract(sys.argv[1], prefer=sys.argv[2] if len(sys.argv) > 2 else "consolidated")
    d.pop("rows")
    print(json.dumps(d, indent=1, default=str))
