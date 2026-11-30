"""
FinEase web server (FastAPI). Replaces the Chainlit chat UI with a web app:
  /          landing page
  /app       the application (dashboard, analyse, report, peers)
  /api/...   JSON API used by the pages

All numbers come from the Python engine in compute/. Gemini is used only to write the
explanation (compute/narration.py), and every number it writes is checked.

Run locally:   uvicorn server:app --reload --port 8000
On Render:     uvicorn server:app --host 0.0.0.0 --port $PORT
"""
import logging, os, re, secrets, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from typing import List

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from compute.screener_fetch import fetch_and_structure
from compute.csv_parser import parse_financial_csv
from compute import annual_report
from compute.financial_engine import run_full_computation, RATIO_LABELS, CATEGORY_LABELS
from compute.smart_analysis import run_smart_analysis
from compute.benchmark import run_benchmark, SECTOR_RANGES
from compute.finease_excel import build_workbook
from compute.excel_builder import build_excel
from compute import narration, saved_narratives

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("finease")
logging.getLogger("pycel").setLevel(logging.WARNING)       # pycel logs every cell at INFO

BASE = os.path.dirname(os.path.abspath(__file__))

# Local runs: read KEY=value lines from .env (gitignored) so the Gemini key need not be exported
# in every new terminal. On Render the key comes from the Environment settings instead.
_env = os.path.join(BASE, ".env")
if os.path.exists(_env):
    for _line in open(_env, encoding="utf-8"):
        _k, _, _v = _line.strip().partition("=")
        if _k and not _k.startswith("#") and _v and not os.getenv(_k.strip()):
            os.environ[_k.strip()] = _v.strip().strip('"').strip("'")
WEB = os.path.join(BASE, "web")
CACHE_SECONDS = 60 * 60          # re-fetch a company from screener after an hour
MAX_PEERS = 4

app = FastAPI(title="FinEase", docs_url="/api/docs", redoc_url=None)
app.mount("/static", StaticFiles(directory=os.path.join(WEB, "static")), name="static")

_cache = {}                      # id -> {"structured", "computation", "smart", "report", "t", "narr": {}}
_lock = Lock()

# ratios shown as % in the UI (stored as numbers like 23.67 meaning 23.67%)
PCT_KEYS = {k for k in RATIO_LABELS if k.endswith("_pct")}
UNIT = {**{k: "%" for k in PCT_KEYS}, "debt_to_equity": "x", "net_debt_to_ebitda": "x", "interest_coverage": "x",
        "asset_turnover": "x", "fixed_asset_turnover": "x", "current_ratio": "x", "quick_ratio": "x",
        "inventory_days": "days", "receivable_days": "days", "payable_days": "days",
        "cash_conversion_cycle_days": "days", "free_cash_flow": "₹ Cr", "eps": "₹", "book_value_per_share": "₹"}


# ----------------------------------------------------------------- building the report
def _clean_symbol(s):
    s = (s or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9&\-]{1,20}", s):
        raise HTTPException(400, "Enter an NSE/BSE symbol such as INFY, TCS or ASIANPAINT.")
    return s


def _val(R, p, cat, key):
    return R.get(p, {}).get(cat, {}).get(key, {}).get("value")


def _cagr(first, last, years):
    if not first or not last or first <= 0 or last <= 0 or years <= 0: return None
    return round(((last / first) ** (1 / years) - 1) * 100, 2)


def build_report(rid, structured, computation, smart):
    R = computation["ratios_by_period"]; periods = computation["periods_analysed"]
    S = structured.get("statements", {})
    latest = periods[-1]; prev = periods[-2] if len(periods) > 1 else None
    pl = lambda p, k: S.get("income_statement", {}).get(p, {}).get(k)
    cf = lambda p, k: S.get("cash_flow", {}).get(p, {}).get(k)

    from compute.financial_engine import _ebitda
    ebitda = [_ebitda(S.get("income_statement", {}).get(p, {}), structured.get("is_financial")) for p in periods]
    revenue = [pl(p, "revenue_from_operations") for p in periods]
    netp = [pl(p, "profit_after_tax") for p in periods]

    def kpi(label, value, unit, prev_value=None, kind="pct_change"):
        delta = None
        if value is not None and prev_value is not None:
            if kind == "pp": delta = {"value": round(value - prev_value, 2), "unit": "pp"}
            elif kind == "abs": delta = {"value": round(value - prev_value, 2), "unit": unit}
            elif prev_value: delta = {"value": round((value - prev_value) / abs(prev_value) * 100, 1), "unit": "%"}
        return {"label": label, "value": value, "unit": unit, "delta": delta}

    kp = lambda cat, key: (_val(R, latest, cat, key), _val(R, prev, cat, key) if prev else None)
    kpis = [kpi(f"Revenue {latest}", revenue[-1], "₹ Cr", revenue[-2] if len(revenue) > 1 else None)]
    for label, cat, key, unit, kind in [("EBITDA margin", "profitability", "ebitda_margin_pct", "%", "pp"),
                                        ("Return on equity", "profitability", "return_on_equity_pct", "%", "pp"),
                                        ("ROCE", "profitability", "return_on_capital_employed_pct", "%", "pp"),
                                        ("Debt / equity", "leverage", "debt_to_equity", "x", "abs"),
                                        ("CFO / EBITDA", "cash_flow", "cfo_to_ebitda_pct", "%", "pp")]:
        c, p = kp(cat, key)
        kpis.append(kpi(label, c, unit, p, kind))

    table = []
    for cat, label in CATEGORY_LABELS.items():
        rows = []
        for key in R.get(latest, {}).get(cat, {}):
            vals = [_val(R, p, cat, key) for p in periods]
            if all(v is None for v in vals): continue
            rows.append({"key": key, "label": RATIO_LABELS.get(key, key), "values": vals,
                         "unit": UNIT.get(key, ""), "formula": R[latest][cat][key]["formula"]})
        if rows: table.append({"category": cat, "label": label.title(), "rows": rows})
    unavailable = [RATIO_LABELS.get(k, k) for cat in CATEGORY_LABELS for k in R.get(latest, {}).get(cat, {})
                   if all(_val(R, p, cat, k) is None for p in periods)]

    v = structured.get("validation", {})
    notes = list(v.get("errors", [])) + list(v.get("balancing_items", []))
    if structured.get("is_financial"):
        notes.insert(0, "Bank / NBFC: margin, working-capital and EBITDA ratios do not apply.")
    md = structured.get("market_data") or {}

    return {
        "id": rid, "symbol": structured.get("symbol") or rid, "company": structured.get("company_name"),
        "source": structured.get("source"), "source_url": structured.get("source_url"),
        "periods": periods, "latest": latest, "previous": prev, "is_financial": bool(structured.get("is_financial")),
        "market": {"market_cap_cr": md.get("market_cap_cr"), "price": md.get("current_price")},
        "excel_available": True, "notes": notes, "kpis": kpis,
        "series": {"periods": periods, "revenue": revenue, "ebitda": ebitda, "net_profit": netp,
                   "cfo": [cf(p, "cash_from_operations") for p in periods],
                   "ebitda_margin": [_val(R, p, "profitability", "ebitda_margin_pct") for p in periods],
                   "net_margin": [_val(R, p, "profitability", "net_profit_margin_pct") for p in periods],
                   "roe": [_val(R, p, "profitability", "return_on_equity_pct") for p in periods],
                   "roce": [_val(R, p, "profitability", "return_on_capital_employed_pct") for p in periods]},
        "revenue_cagr_pct": _cagr(revenue[0], revenue[-1], len(periods) - 1),
        "ratio_table": table, "unavailable": unavailable,
        "dupont": {p: computation.get("dupont", {}).get(p) for p in [prev, latest] if p},
        "scorecard": smart.get("traffic_lights", []), "bridge": smart.get("pat_bridge"),
        "findings": smart.get("root_causes", []), "contradictions": smart.get("contradictions", []),
        "actions": smart.get("action_items", []),
        "sectors": list(SECTOR_RANGES.keys()),
    }


def _store(rid, structured):
    computation = run_full_computation(structured)
    smart = run_smart_analysis(structured, computation)
    if smart.get("error"):
        raise HTTPException(422, f"{smart['error']}. FinEase needs at least two years of data.")
    entry = {"structured": structured, "computation": computation, "smart": smart,
             "report": build_report(rid, structured, computation, smart), "t": time.time(), "narr": {}}
    with _lock:
        _cache[rid] = entry
    return entry


def get_entry(rid, refresh=False):
    with _lock:
        e = _cache.get(rid)
    if e and not refresh and (rid.startswith("upload-") or time.time() - e["t"] < CACHE_SECONDS):
        return e
    if rid.startswith("upload-"):
        raise HTTPException(404, "This uploaded file is no longer in memory. Upload it again.")
    sym = _clean_symbol(rid)
    try:
        structured = fetch_and_structure(sym, 5)
    except Exception as ex:
        msg = str(ex).strip().splitlines()[0] if str(ex).strip() else "unknown error"
        raise HTTPException(404, msg if sym in msg else f"Could not fetch {sym}: {msg}")
    if not structured.get("reporting_periods"):
        raise HTTPException(404, f"No financial data found for {sym}.")
    return _store(sym, structured)


def _benchmark_payload(entry, sector):
    return run_benchmark(entry["computation"], sector) if sector else None


# ----------------------------------------------------------------- API
@app.get("/api/health")
def health():
    return {"ok": True, "gemini_key_set": bool(os.getenv("GEMINI_API_KEY")), "model": narration.MODEL}


@app.get("/api/report/{rid}")
def report(rid: str, sector: str = Query(None), refresh: bool = False):
    e = get_entry(rid if rid.startswith("upload-") else _clean_symbol(rid), refresh)
    out = dict(e["report"])
    out["benchmark"] = _benchmark_payload(e, sector)
    return out


@app.post("/api/upload")
async def upload(files: List[UploadFile] = File(...)):
    """CSV (one row per year) or one or more annual report PDFs (each gives two years;
    several reports are merged, the later report winning where years overlap)."""
    names = [(f.filename or "").lower() for f in files]
    if all(n.endswith(".pdf") for n in names):
        if len(files) > 4:
            raise HTTPException(400, "Upload at most 4 annual reports at a time.")
        reports = []
        for f in files:
            raw = await f.read()
            if len(raw) > 60_000_000:
                raise HTTPException(413, f"{f.filename} is too large (60 MB limit per PDF).")
            try:
                r = await run_in_threadpool(annual_report.extract, raw)
            except ValueError as ex:
                raise HTTPException(400, f"{f.filename}: {ex}")
            except Exception as ex:
                log.exception("annual report extraction failed")
                raise HTTPException(400, f"Could not read {f.filename}: {ex}")
            r.pop("rows", None)
            reports.append(r)
        structured = annual_report.merge(reports) if len(reports) > 1 else reports[0]
    elif len(files) == 1 and names[0].endswith(".csv"):
        raw = await files[0].read()
        if len(raw) > 5_000_000:
            raise HTTPException(413, "File too large (5 MB limit for CSV).")
        try:
            structured = parse_financial_csv(raw.decode("utf-8", errors="ignore"))
        except Exception as ex:
            raise HTTPException(400, f"Could not read the CSV: {ex}")
    else:
        raise HTTPException(400, "Upload annual report PDFs, or a single CSV (one row per year).")
    if not structured or not structured.get("reporting_periods"):
        raise HTTPException(400, "No usable data found in the upload.")
    rid = "upload-" + secrets.token_hex(4)
    structured["symbol"] = rid
    e = _store(rid, structured)
    return e["report"]


@app.get("/api/narrative/{rid}")
def narrative(rid: str):
    """The written ratio analysis (Gemini). Cached per company so reloading the page is free."""
    e = get_entry(rid if rid.startswith("upload-") else _clean_symbol(rid))
    if "analysis" in e["narr"]:
        return e["narr"]["analysis"]
    saved = saved_narratives.get(rid.upper(), "analysis", e["structured"].get("snapshot_date"))
    if saved:                                   # study companies: the same checked text for everyone
        e["narr"]["analysis"] = saved
        return saved
    ctx = narration.build_context(e["structured"], e["computation"], e["smart"])
    res = narration.narrate(narration.ANALYSIS_PROMPT, ctx)
    if res["text"]:
        e["narr"]["analysis"] = res
    return res


@app.get("/api/benchmark-narrative/{rid}")
def benchmark_narrative(rid: str, sector: str):
    e = get_entry(rid if rid.startswith("upload-") else _clean_symbol(rid))
    key = f"bench:{sector}"
    if key in e["narr"]:
        return e["narr"][key]
    saved = saved_narratives.get(rid.upper(), key, e["structured"].get("snapshot_date"))
    if saved:
        e["narr"][key] = saved
        return saved
    b = run_benchmark(e["computation"], sector)
    ctx = narration.benchmark_context(e["structured"], e["computation"], b)
    if not ctx:
        raise HTTPException(400, b.get("error", "No benchmark available."))
    res = narration.narrate(narration.BENCHMARK_PROMPT, ctx)
    if res["text"]:
        e["narr"][key] = res
    return res


@app.get("/api/excel/{rid}")
def excel(rid: str):
    e = get_entry(rid if rid.startswith("upload-") else _clean_symbol(rid))
    name = f"{e['report']['symbol']}_FinEase_Model.xlsx"
    path = os.path.join(tempfile.gettempdir(), name)
    if e["structured"].get("detail"):
        build_workbook(e["structured"], path)
    else:
        build_excel(e["structured"], path)
    return FileResponse(path, filename=name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


PEER_COLUMNS = [("revenue", "Revenue (₹ Cr)", "₹ Cr", None),          # size: no "best" ("revenue_cagr", "Revenue CAGR", "%", True),
                ("ebitda_margin", "EBITDA margin", "%", True), ("net_margin", "Net profit margin", "%", True),
                ("roe", "Return on equity", "%", True), ("roce", "ROCE", "%", True),
                ("de", "Debt / equity", "x", False), ("nd_ebitda", "Net debt / EBITDA", "x", False),
                ("coverage", "Interest coverage", "x", True), ("asset_turnover", "Asset turnover", "x", True),
                ("receivable_days", "Receivable days", "days", False), ("cfo_ebitda", "CFO / EBITDA", "%", True)]


@app.get("/api/peers")
def peers(symbols: str):
    syms = []
    for s in symbols.split(","):
        s = s.strip()
        if s and _clean_symbol(s) not in syms: syms.append(_clean_symbol(s))
    if not 2 <= len(syms) <= MAX_PEERS:
        raise HTTPException(400, f"Enter between 2 and {MAX_PEERS} symbols.")

    def one(sym):
        try:
            e = get_entry(sym)
        except HTTPException as ex:
            return {"symbol": sym, "error": ex.detail}
        r = e["report"]; R = e["computation"]["ratios_by_period"]; p = r["latest"]
        g = lambda cat, k: _val(R, p, cat, k)
        return {"symbol": sym, "company": r["company"], "period": p, "is_financial": r["is_financial"], "values": {
            "revenue": r["series"]["revenue"][-1], "revenue_cagr": r["revenue_cagr_pct"],
            "ebitda_margin": g("profitability", "ebitda_margin_pct"), "net_margin": g("profitability", "net_profit_margin_pct"),
            "roe": g("profitability", "return_on_equity_pct"), "roce": g("profitability", "return_on_capital_employed_pct"),
            "de": g("leverage", "debt_to_equity"), "nd_ebitda": g("leverage", "net_debt_to_ebitda"),
            "coverage": g("leverage", "interest_coverage"), "asset_turnover": g("efficiency", "asset_turnover"),
            "receivable_days": g("efficiency", "receivable_days"), "cfo_ebitda": g("cash_flow", "cfo_to_ebitda_pct")}}

    with ThreadPoolExecutor(max_workers=MAX_PEERS) as pool:
        rows = list(pool.map(one, syms))
    cols = [{"key": k, "label": l, "unit": u, "higher_is_better": h} for k, l, u, h in PEER_COLUMNS]
    for c in cols:   # best value per column (ignoring missing values and failed fetches)
        vals = [(r["values"].get(c["key"]), r["symbol"]) for r in rows if "values" in r and r["values"].get(c["key"]) is not None]
        if len(vals) >= 2 and c["higher_is_better"] is not None:
            c["best"] = (max if c["higher_is_better"] else min)(vals)[1]
    periods = {r.get("period") for r in rows if r.get("period")}
    return {"columns": cols, "rows": rows,
            "note": None if len(periods) <= 1 else "Latest years differ across companies: " + ", ".join(
                f"{r['symbol']} {r['period']}" for r in rows if r.get("period"))}


# ----------------------------------------------------------------- pages
@app.get("/")
def landing():
    return FileResponse(os.path.join(WEB, "index.html"))


@app.get("/app")
def application():
    return FileResponse(os.path.join(WEB, "app.html"))
