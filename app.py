import chainlit as cl
import asyncio, json, os, re, logging
from google import genai
from google.genai import types

from compute.financial_engine import run_full_computation, ratios_to_table, RATIO_LABELS, CATEGORY_LABELS
from compute.screener_fetch import fetch_and_structure
from compute.csv_parser import parse_financial_csv
from compute.excel_builder import build_excel
from compute.finease_excel import build_workbook
from compute.smart_analysis import run_smart_analysis, format_smart_analysis
from compute.benchmark import run_benchmark, format_benchmark
from compute.schema import validate_structured
from compute.grounding import check_grounding
from compute.router import detect_intent

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("finease")

GEMINI_TIMEOUT_MS = 150_000          # give up on a Gemini call after 150 seconds
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"),
                      http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS))
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL")   # optional, e.g. a lighter model from AI Studio
RETRY_WAITS = [4, 12]                                 # seconds to wait before 2nd and 3rd attempts
LAST_LLM_ERROR = {"msg": None}


def _is_temporary(e):
    """Google's 'busy' errors (503 overloaded, 429 rate limit, 500) are worth retrying."""
    txt = str(e)
    return any(code in txt for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500 INTERNAL"))


# ----------------------------------------------------------------- LLM
async def call_llm(system_prompt, user_message, temperature=0.1):
    """Returns None on failure so the app degrades gracefully (all numbers are already shown)."""
    def _call(model):
        resp = client.models.generate_content(
            model=model, contents=user_message,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt, temperature=temperature,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)))
        return resp.text

    attempts = [MODEL] * (len(RETRY_WAITS) + 1) + ([FALLBACK_MODEL] if FALLBACK_MODEL else [])
    for i, model in enumerate(attempts):
        try:
            return await cl.make_async(_call)(model)
        except Exception as e:
            LAST_LLM_ERROR["msg"] = f"{type(e).__name__}: {str(e)[:300]}"
            log.warning("Gemini call failed (attempt %d, %s): %s", i + 1, model, LAST_LLM_ERROR["msg"])
            if not _is_temporary(e) or i == len(attempts) - 1:
                return None
            if i < len(RETRY_WAITS):
                await asyncio.sleep(RETRY_WAITS[i])
    return None


async def narrate(system_prompt, ctx, title=None):
    """Write the analysis, then check every number against the data. If any number is not in
    the data, ask once for a corrected draft and keep whichever draft is better grounded."""
    text = await call_llm(system_prompt, ctx)
    if text is None:
        busy = LAST_LLM_ERROR["msg"] and ("503" in LAST_LLM_ERROR["msg"] or "429" in LAST_LLM_ERROR["msg"])
        why = ("Gemini is overloaded right now (Google-side). It was retried 3 times. "
               "Send the same request again in a minute." if busy else "Gemini call failed.")
        await cl.Message(content=f"The written analysis is unavailable: {why} "
                                 "All numbers above are computed and unaffected.\n\n"
                                 f"`{LAST_LLM_ERROR['msg']}`").send()
        return
    g = check_grounding(text, ctx, system_prompt)
    if g["unmatched"]:
        fix = (ctx + "\n\n---\nYOUR PREVIOUS DRAFT used these numbers, which are not in the DATA: "
               + ", ".join(str(x) for x in g["unmatched"])
               + ". Rewrite the full analysis. Remove or replace every one of them with a number that appears "
                 "in the DATA. Do not calculate anything.")
        text2 = await call_llm(system_prompt, fix)
        if text2:
            g2 = check_grounding(text2, ctx, system_prompt)
            if len(g2["unmatched"]) < len(g["unmatched"]):
                text, g = text2, g2
    log.info("grounding %s", g)
    note = f"\n\n---\n*Number check: {g['matched']} of {g['checked']} figures match the computed data.*"
    if g["unmatched"]:
        note += f" *Not found in the data: {', '.join(str(x) for x in g['unmatched'][:5])}. Treat these with caution.*"
    await cl.Message(content=(f"## {title}\n\n" if title else "") + text + note).send()


# ----------------------------------------------------------------- context for the LLM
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


async def send_benchmark(structured, computation, sector):
    b = run_benchmark(computation, sector)
    await cl.Message(content=format_benchmark(b)).send()
    ctx = benchmark_context(structured, computation, b)
    if ctx:
        await narrate(BENCHMARK_PROMPT, ctx, f"Sector view: {sector}")


# ----------------------------------------------------------------- helpers
def make_excel(structured, path):
    """Screener data carries line-item detail -> full workbook (statements, ratios, model).
    CSV / pasted / Yahoo data has no detail -> the simpler original builder."""
    if structured.get("detail"):
        return build_workbook(structured, path)
    return build_excel(structured, path)


def scorecard_text(smart):
    if smart.get("error"): return smart["error"]
    s = f"**Health scorecard ({smart['latest_period']})**\n\n"
    for t in smart["traffic_lights"]:
        if t["value"] is not None:
            s += f"{t['emoji']} **{t['metric']}:** {t['value']} ({t['note']})\n"
    return s + "\n*Generic thresholds for non-financial companies; add `sector <name>` for a sector comparison.*"


async def run_ratio_pipeline(structured, sector=None, write=True):
    computation = run_full_computation(structured)
    smart = run_smart_analysis(structured, computation)
    cl.user_session.set("structured_data", structured)
    cl.user_session.set("computation", computation)
    cl.user_session.set("smart", smart)
    await cl.Message(content=f"```\n{ratios_to_table(computation.get('ratios_by_period', {}))}\n```").send()
    await cl.Message(content=scorecard_text(smart)).send()
    if sector:
        await send_benchmark(structured, computation, sector)
    if write:
        await cl.Message(content="✍️ Writing the ratio analysis (usually 30–90 seconds)...").send()
        await narrate(ANALYSIS_PROMPT, build_context(structured, computation, smart), "Ratio analysis")


async def send_excel(structured, label):
    await cl.Message(content="📊 Building Excel model...").send()
    path = f"/tmp/{label}_FinEase_Model.xlsx"
    await cl.make_async(make_excel)(structured, path)
    await cl.Message(content="📥 **Download your Excel model:**",
                     elements=[cl.File(name=f"{label}_FinEase_Model.xlsx", path=path, display="inline")]).send()


# ----------------------------------------------------------------- chat
@cl.on_chat_start
async def start():
    await cl.Message(content="""## FinEase 📊

Ratio analysis for Indian listed companies, computed in Python from screener.in data.

**Try these:**
- `Analyse HINDUNILVR`
- `Analyse Titan sector fmcg`
- `Analyse TCS sector IT`
- `Download Excel for INFY`
- Upload a CSV or paste financial data""").send()
    for k in ("structured_data", "computation", "smart"):
        cl.user_session.set(k, None)


@cl.on_message
async def main(message: cl.Message):
    file_content = ""
    for el in (message.elements or []):
        if getattr(el, "path", None):
            try:
                with open(el.path, "r", errors="ignore") as f: file_content = f.read()
                await cl.Message(content=f"📄 Read file: **{el.name}** ({len(file_content)} chars)").send()
            except Exception as e:
                await cl.Message(content=f"Could not read file: {e}").send(); return

    combined = message.content + ("\n\n" + file_content if file_content else "")
    intent = detect_intent(combined)

    try:
        if intent["action"] == "valuation_request":
            await cl.Message(content="FinEase's written analysis covers financial ratios only. For a DCF, use "
                                     f"`Download Excel for {intent['symbol'] or 'SYMBOL'}`: its Assumptions and "
                                     "Valuation sheets are editable.").send()

        elif intent["symbol"] and not intent["has_raw_data"] and intent["action"] in ("full_analysis", "excel", "benchmark"):
            symbol = intent["symbol"]
            await cl.Message(content=f"📥 Fetching **{symbol}** from screener.in...").send()
            try:
                structured = await cl.make_async(fetch_and_structure)(symbol, 5)
            except Exception as e:
                await cl.Message(content=f"Could not fetch **{symbol}**. Error: {e}").send(); return
            await cl.Message(content=f"**{structured.get('company_name', symbol)}**: "
                                     f"{', '.join(structured.get('reporting_periods', []))} · ₹ crore · "
                                     f"source: {structured.get('source', 'n/a')}").send()
            v = structured.get("validation", {})
            issues = v.get("errors", []) + v.get("balancing_items", [])
            if structured.get("is_financial"):
                issues.insert(0, "Bank / NBFC: margin, working-capital and EBITDA ratios do not apply.")
            if issues:
                await cl.Message(content="**Data notes:**\n" + "\n".join(f"- {x}" for x in issues)).send()

            if intent["action"] == "excel":
                cl.user_session.set("structured_data", structured)
                await send_excel(structured, symbol)
            else:
                if intent["action"] == "full_analysis":
                    await send_excel(structured, symbol)          # ready before the slower writing step
                await run_ratio_pipeline(structured, intent["sector"], write=True)

        elif intent["has_raw_data"]:
            await cl.Message(content="🧹 Parsing your data...").send()
            structured = None; src = file_content or combined
            if "," in src.split("\n")[0]:
                try:
                    th = next((w for w in message.content.upper().split() if len(w) >= 2 and w.isalpha()
                               and w not in {"ANALYSE", "ANALYZE", "THIS", "DATA", "FROM", "THE", "DOWNLOAD", "EXCEL"}), None)
                    structured = parse_financial_csv(src, requested_ticker=th)
                    if not (structured and structured.get("reporting_periods")): structured = None
                except Exception:
                    structured = None
            if not structured:
                resp = await call_llm("Extract financial data. Return ONLY valid JSON with: company_name, "
                                      "reporting_periods, currency_unit, statements. No markdown.", src[:5000])
                jm = re.search(r'\{[\s\S]*\}', resp or "")
                if not jm:
                    await cl.Message(content="Could not extract financial data from that text.").send(); return
                try: candidate = json.loads(jm.group())
                except json.JSONDecodeError:
                    await cl.Message(content="The extracted data was not valid JSON. Try uploading a CSV instead.").send(); return
                structured, problems = validate_structured(candidate)
                if structured is None:
                    await cl.Message(content="Extracted data failed validation, so it was not used:\n"
                                             + "\n".join(f"- {p}" for p in problems)).send(); return
                structured["source"] = "llm_extraction"
                warn = "⚠️ These figures were extracted by an LLM and passed format checks, but please verify them against the source."
                if problems: warn += "\n" + "\n".join(f"- {p}" for p in problems)
                await cl.Message(content=warn).send()
            await cl.Message(content=f"**{structured.get('company_name', 'Unknown')}**: "
                                     f"{', '.join(structured.get('reporting_periods', []))}").send()
            await run_ratio_pipeline(structured, intent["sector"], write=True)

        elif intent["action"] == "excel" and cl.user_session.get("structured_data"):
            sd = cl.user_session.get("structured_data")
            await send_excel(sd, sd.get("symbol") or sd.get("company_name", "Company").replace(" ", "_"))

        elif intent["action"] == "benchmark" and cl.user_session.get("computation"):
            if not intent["sector"]:
                await cl.Message(content="Name the sector, e.g. `sector fmcg`, `sector IT`, `sector pharma`, "
                                         "`sector auto`, `sector cement`, `sector metals`.").send(); return
            await send_benchmark(cl.user_session.get("structured_data"), cl.user_session.get("computation"), intent["sector"])

        else:
            await cl.Message(content="Try: `Analyse HINDUNILVR`, `Analyse Titan sector fmcg`, or upload / paste data.").send()

    except Exception as e:
        log.exception("Request failed")
        await cl.Message(content=f"Something went wrong while processing that request ({type(e).__name__}). "
                                 "The details have been logged. Try again, or upload a CSV instead.").send()
