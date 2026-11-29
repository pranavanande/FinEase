"""
FinEase narration layer — Gemini writes the explanation; Python owns every number.

Shared by the web server (server.py) and the Chainlit app (app.py):
  - build_context / benchmark_context: everything the model may mention, with every change
    already computed, so it never does arithmetic
  - ANALYSIS_PROMPT / BENCHMARK_PROMPT: ratio-only instructions
  - narrate(): call Gemini with retries, check every number against the data, ask once for a
    corrected draft if any number is not in the data
"""
import os, time, logging
from google import genai
from google.genai import types

from compute.financial_engine import RATIO_LABELS, CATEGORY_LABELS
from compute.smart_analysis import format_smart_analysis
from compute.grounding import check_grounding

log = logging.getLogger("finease")

GEMINI_TIMEOUT_MS = 150_000                            # give up on one Gemini call after 150 s
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL")    # optional second model
RETRY_WAITS = [6, 20]                                  # seconds before the 2nd and 3rd attempts

_client = None


def _get_client():
    global _client
    if _client is None:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        _client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS))
    return _client


def _is_temporary(e):
    """Google's 'busy' errors (503 overloaded, 429 rate limit, 500) are worth retrying."""
    t = str(e)
    return any(c in t for c in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500 INTERNAL"))


def call_llm(system_prompt, user_message, temperature=0.1):
    """Blocking call. Returns (text, error). text is None on failure."""
    def _call(model):
        resp = _get_client().models.generate_content(
            model=model, contents=user_message,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt, temperature=temperature,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
        return resp.text

    attempts = [MODEL] * (len(RETRY_WAITS) + 1) + ([FALLBACK_MODEL] if FALLBACK_MODEL else [])
    err = None
    for i, model in enumerate(attempts):
        try:
            return _call(model), None
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:300]}"
            log.warning("Gemini call failed (attempt %d, %s): %s", i + 1, model, err)
            if not _is_temporary(e) or i == len(attempts) - 1:
                break
            if i < len(RETRY_WAITS):
                time.sleep(RETRY_WAITS[i])
    return None, err


def narrate(system_prompt, ctx):
    """Returns {"text", "grounding", "error"}. text is None if Gemini could not be reached."""
    text, err = call_llm(system_prompt, ctx)
    if text is None:
        busy = err and ("503" in err or "429" in err)
        msg = ("Gemini is overloaded right now (Google-side) and was retried 3 times. Try again in a minute."
               if busy else "The Gemini call failed.")
        return {"text": None, "grounding": None, "error": f"{msg} ({err})"}
    g = check_grounding(text, ctx, system_prompt)
    if g["unmatched"]:
        fix = (ctx + "\n\n---\nYOUR PREVIOUS DRAFT used these numbers, which are not in the DATA: "
               + ", ".join(str(x) for x in g["unmatched"])
               + ". Rewrite the full text. Remove or replace every one of them with a number that appears "
                 "in the DATA. Do not calculate anything.")
        text2, _ = call_llm(system_prompt, fix)
        if text2:
            g2 = check_grounding(text2, ctx, system_prompt)
            if len(g2["unmatched"]) < len(g["unmatched"]):
                text, g = text2, g2
    log.info("grounding %s", g)
    return {"text": text, "grounding": g, "error": None}


def _fmt(v):
    return "N/A" if v is None else (f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))


def build_context(structured, computation, smart):
    """Everything the narration may mention, with every change pre-computed, so the model
    never has to do arithmetic."""
    R = computation.get("ratios_by_period", {})
    periods = computation.get("periods_analysed", [])
    latest, prev = periods[-1], periods[-2] if len(periods) > 1 else None
    S = structured.get("statements", {})
    L = [f"Company: {structured.get('company_name', 'Unknown')}",
         f"Source: {structured.get('source', 'n/a')}", f"Currency: ₹ crore",
         f"Years: {', '.join(periods)} (latest {latest}, previous {prev})"]
    if structured.get("is_financial"):
        L.append("NOTE: bank / NBFC. Margin, working-capital and EBITDA ratios do not apply and are N/A.")

    L.append("\nRATIOS BY YEAR (change = latest minus previous; percentage points for % ratios):")
    for cat, label in CATEGORY_LABELS.items():
        block = []
        for key in R.get(latest, {}).get(cat, {}):
            vals = [R[p][cat][key]["value"] for p in periods]
            if all(v is None for v in vals): continue
            c, pv = vals[-1], (vals[-2] if len(vals) > 1 else None)
            chg = f"; change {'+' if c - pv >= 0 else '-'}{_fmt(round(abs(c - pv), 2))}" if c is not None and pv is not None else ""
            block.append(f"  {RATIO_LABELS.get(key, key)}: " + ", ".join(f"{p} {_fmt(v)}" for p, v in zip(periods, vals))
                         + chg + f"  [formula: {R[latest][cat][key]['formula']}]")
        if block:
            L.append(f" {label}:"); L.extend(block)

    dp = computation.get("dupont", {})
    if dp.get(latest):
        L.append("\nDUPONT (ROE = net margin × asset turnover × equity multiplier, average balances):")
        for p in [prev, latest]:
            if p and dp.get(p):
                d = dp[p]
                L.append(f"  {p}: net margin {d['net_margin_pct']}% × asset turnover {d['asset_turnover']}x × "
                         f"equity multiplier {d['equity_multiplier']}x = ROE {d['roe_pct']}%")

    comp = next((c for c in computation.get("trends", {}).get("period_comparisons", [])
                 if c["current"] == latest), None)
    if comp:
        L.append(f"\nKEY LINE ITEMS (₹ crore, {prev} → {latest}, year-on-year change):")
        for name, m in comp["growth_metrics"].items():
            if m["current_value"] is None and m["previous_value"] is None: continue
            g = "" if m["yoy_growth_pct"] is None else f" ({m['yoy_growth_pct']:+}%)"
            L.append(f"  {name}: {_fmt(m['previous_value'])} → {_fmt(m['current_value'])}{g}")

    if smart and not smart.get("error"):
        L.append("\n" + format_smart_analysis(smart))
    return "\n".join(L)


ANALYSIS_PROMPT = """You are a financial analyst writing a RATIO ANALYSIS of an Indian listed company for MBA students.

You receive DATA: ratios for each year with the change already worked out, a DuPont split, key line items with
year-on-year changes, a health scorecard, a profit bridge, findings, contradictions and checks. All of it was
computed in Python from the company's reported statements.

Hard rules:
- Use only numbers that appear in the DATA. Copy them exactly (rounding to one decimal place is fine).
- Never calculate a new number: no new percentages, differences, ratios, averages or growth rates.
  If a change you want is not in the DATA, describe it in words ("rose", "fell") without a number.
- Currency is ₹ crore. Never use $ or "dollar".
- Cover ratios only. Do NOT discuss valuation, DCF, intrinsic value, share price, targets, forecasts,
  assumptions, Altman Z-score, credit ratings, or anything not in the DATA. No investment advice.
- Do not invent causes. Where the DATA shows a movement but not its cause, say what to check instead.
- Ratios marked N/A or missing from the DATA are not available: do not estimate or discuss them beyond one
  line noting they are unavailable.
- Words such as "strong", "weak", "healthy" must match the scorecard colour of that metric.
- Be direct and concise (about 450 words). Do not write "it is worth noting".

Structure (markdown, ### headings):
### Snapshot
Two sentences: company, years covered, and the single most important change in the latest year.
### Scorecard
Group the scorecard metrics into green, yellow and red with their values.
### Profitability
Margins, ROE, ROCE and the DuPont split: which of the three DuPont parts moved ROE.
### Leverage and solvency
Debt / equity, net debt / EBITDA, interest coverage.
### Efficiency and working capital
Asset turnover and the working-capital days, including the cash conversion cycle.
### Cash flow quality
CFO / EBITDA and free cash flow.
### What changed net profit
Walk through the profit bridge from the starting to the ending net profit, largest items first.
### Contradictions
Only if the DATA lists any; otherwise leave this section out.
### What to check next
Up to four points, taken from the DATA's checks.
### In plain words
One short paragraph with no jargon."""


BENCHMARK_PROMPT = """You explain a sector comparison of financial ratios to MBA students.

You receive DATA: the company's ratios by year and a table of its latest ratios against indicative sector
ranges, with the verdict (below / within / above range, favourable or not) already decided in Python.

Hard rules:
- Use only numbers that appear in the DATA, copied exactly. Never calculate a new number.
- Never change a verdict. If the DATA says "Below range (favourable)", say exactly that in words.
- Currency is ₹ crore. Never use $.
- Ratios only: no valuation, share price, forecasts or investment advice.
- Say once that the ranges are FinEase's indicative bands, not an official industry benchmark.
- Do not name peer companies or quote industry figures that are not in the DATA.

Write about 150 words: one sentence per ratio (verdict and what it means for this company, using the
multi-year values to say whether it is moving toward or away from the range), then two sentences on the overall
picture. No headings."""


def benchmark_context(structured, computation, b):
    if b.get("error"): return None
    R = computation["ratios_by_period"]; periods = computation["periods_analysed"]
    keys = {"Net profit margin": ("profitability", "net_profit_margin_pct"),
            "Return on equity": ("profitability", "return_on_equity_pct"),
            "Debt / equity": ("leverage", "debt_to_equity")}
    L = [f"Company: {structured.get('company_name')}", f"Sector: {b['sector']}", f"Latest year: {b['period']}",
         "Ranges: FinEase indicative bands for large listed Indian companies (not an official benchmark).", "",
         "COMPARISON (latest year):"]
    for x in b["rows"]:
        tag = "" if x["favourable"] is None else (" (favourable)" if x["favourable"] else " (unfavourable)")
        L.append(f"  {x['ratio']}: company {_fmt(x['value'])}{x['unit']}; range {x['low']}–{x['high']}{x['unit']}; "
                 f"verdict {x['verdict']}{tag}")
    L.append("\nHISTORY:")
    for name, (cat, k) in keys.items():
        L.append(f"  {name}: " + ", ".join(f"{p} {_fmt(R[p][cat][k]['value'])}" for p in periods))
    return "\n".join(L)
