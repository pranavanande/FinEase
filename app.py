import chainlit as cl
import json, os, re, traceback
from google import genai

from compute.financial_engine import run_full_computation, ratios_to_table, significant_changes_to_text
from compute.financial_modelling import run_full_modelling
from compute.screener_fetch import fetch_and_structure
from compute.csv_parser import parse_financial_csv
from compute.excel_builder import build_excel
from compute.smart_analysis import run_smart_analysis, format_smart_analysis

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
MODEL = "gemini-3.6-flash"


async def call_llm(system_prompt, user_message):
    def _call():
        return client.models.generate_content(
            model=MODEL, contents=f"{system_prompt}\n\n---\n\n{user_message}").text
    return await cl.make_async(_call)()


def build_compact_context(structured, computation, smart=None):
    ratios = computation.get("ratios_by_period", {})
    trends = computation.get("trends", {})
    company = structured.get("company_name", "Unknown")
    periods = computation.get("periods_analysed", [])
    latest = periods[-1] if periods else "N/A"
    prev = periods[-2] if len(periods) > 1 else "N/A"

    lines = [f"Company: {company}", f"Currency: {structured.get('currency_unit','Crores')}",
             f"Latest: {latest}, Previous: {prev}", ""]
    for cat in ["profitability","liquidity","leverage","efficiency","per_share"]:
        lines.append(f"{cat.upper()}:")
        lr = ratios.get(latest,{}).get(cat,{}); pr = ratios.get(prev,{}).get(cat,{})
        for k, d in lr.items():
            cv = d.get("value"); pv = pr.get(k,{}).get("value") if pr else None
            nm = k.replace("_"," ").replace(" pct","").title()
            if cv is not None:
                l = f"  {nm}: {cv}"
                if pv is not None: l += f" ({'up' if cv>pv else 'down'} from {pv})"
                lines.append(l)

    lines.append("\nKEY LINE ITEMS:")
    for fy in [latest, prev]:
        pl=structured.get("statements",{}).get("income_statement",{}).get(fy,{})
        bs=structured.get("statements",{}).get("balance_sheet",{}).get(fy,{})
        cf=structured.get("statements",{}).get("cash_flow",{}).get(fy,{})
        lines.append(f"\n  {fy}:")
        for k,lbl in [("revenue_from_operations","Revenue"),("profit_after_tax","PAT"),("ebit","EBIT")]:
            if pl.get(k): lines.append(f"    {lbl}: {pl[k]}")
        for k,lbl in [("total_assets","Total Assets"),("total_shareholders_equity","Equity"),("total_borrowings","Debt")]:
            if bs.get(k): lines.append(f"    {lbl}: {bs[k]}")
        if cf.get("cash_from_operations"): lines.append(f"    Cash from Ops: {cf['cash_from_operations']}")

    if smart:
        lines.append("\n" + format_smart_analysis(smart))

    return "\n".join(lines)


INSIGHT_PROMPT = """You are a financial analyst writing for MBA students. You receive financial data AND a pre-computed smart analysis (traffic lights, root causes, PAT bridge, contradictions, action items).

Your job: take the smart analysis and write it as a clear, engaging narrative. DO NOT recompute anything. Use the exact numbers, traffic lights, root causes, and action items from the data.

Structure your report as:

1. **Company Snapshot** — name, periods, currency (2 sentences)

2. **Health Scorecard** — present the traffic light ratings in a clean format. Group the greens, yellows, and reds. For each red/yellow, explain WHY using the root cause analysis provided.

3. **What Drove Profits** — use the PAT Bridge data to explain exactly what increased or decreased profits. Walk through each component: "Revenue added ₹X Cr, but raw material costs ate ₹Y Cr of that..."

4. **Root Causes** — for each finding in the root cause analysis, explain it in student-friendly language. Connect the dots: "Receivables grew faster than revenue BECAUSE..."

5. **Contradictions** — if any contradictions were detected, highlight them prominently. These are the most interesting findings.

6. **Key Findings** — 3-5 numbered findings, each with exact figures and plain-English meaning

7. **What Would an Analyst Do?** — present the action items as things a student should investigate if they were writing a report on this company

8. **Plain Summary** — one paragraph, no jargon, as if explaining to a friend who knows nothing about finance

Rules: Use exact numbers from the data. Never say "it is worth noting." Be direct. If something is bad, say it's bad. If something is good, say it's good. The traffic lights and root causes are pre-computed — your job is to EXPLAIN them, not recompute."""

BENCHMARK_PROMPT = """Compare ratios against Indian sector averages:
FMCG: Net Margin 12-18%, ROE 25-40%, D/E 0-0.2 | IT: Net Margin 15-22%, ROE 25-35%, D/E 0-0.1
Pharma: Net Margin 12-20%, ROE 12-20%, D/E 0.1-0.5 | Auto: Net Margin 5-10%, ROE 10-18%, D/E 0.3-0.8
Banking: NIM 2.5-4%, ROE 12-18%, D/E 4-8 | Cement: Net Margin 8-15%, ROE 10-18%, D/E 0.3-1.0
For each ratio: company value, sector range, verdict (Above/Within/Below). End with 2-3 sentence summary."""

MODELLING_PROMPT = """Explain valuation results to MBA students:
1. **DCF** — WACC used, intrinsic value per share, overvalued or undervalued
2. **DuPont** — what drives ROE: margins, efficiency, or leverage?
3. **Altman Z** — safe (>2.99), grey (1.81-2.99), distress (<1.81)
4. **Overall** — one paragraph tying it together. Use exact numbers. No investment advice."""


def detect_intent(message):
    msg = message.lower().strip(); original = message.strip()
    intent = {"action":"unknown","symbol":None,"sector":None,"market_price":None,"has_raw_data":len(message)>500}
    skip = {"ANALYSE","ANALYZE","ANALYSIS","CHECK","REVIEW","LOOK","SHOW","GET","FIND",
            "COMPARE","VALUE","MODEL","BENCHMARK","SECTOR","PRICE","MARKET","THE","FOR","AND","WITH","FROM","THIS","DATA","DOWNLOAD","EXCEL"}
    names = {"tata motors":"TATAMOTORS","tata steel":"TATASTEEL","tata power":"TATAPOWER",
        "tata consumer":"TATACONSUM","reliance":"RELIANCE","infosys":"INFY","wipro":"WIPRO",
        "hdfc bank":"HDFCBANK","icici bank":"ICICIBANK","sbi":"SBIN","bajaj finance":"BAJFINANCE",
        "asian paints":"ASIANPAINT","maruti":"MARUTI","sun pharma":"SUNPHARMA",
        "hul":"HINDUNILVR","hindustan unilever":"HINDUNILVR","itc":"ITC",
        "kotak":"KOTAKBANK","axis bank":"AXISBANK","mahindra":"M&M","tech mahindra":"TECHM",
        "britannia":"BRITANNIA","nestle":"NESTLEIND","ultratech":"ULTRACEMCO","titan":"TITAN",
        "cipla":"CIPLA","dr reddy":"DRREDDY","coal india":"COALINDIA","hindalco":"HINDALCO",
        "jsw steel":"JSWSTEEL","cams":"CAMS","ntpc":"NTPC","ongc":"ONGC",
        "irctc":"IRCTC","zomato":"ZOMATO","paytm":"PAYTM"}
    for nm, sym in names.items():
        if nm in msg: intent["symbol"]=sym; break
    if not intent["symbol"]:
        for w in re.findall(r'\b([A-Z][A-Z0-9&-]{2,19})\b', original):
            if w not in skip: intent["symbol"]=w; break
    sectors = {"fmcg":"FMCG","it":"IT Services","pharma":"Pharma","auto":"Auto",
               "banking":"Banking/NBFC","bank":"Banking/NBFC","cement":"Cement","metal":"Metals"}
    for k,v in sectors.items():
        if k in msg: intent["sector"]=v; break
    pm = re.search(r'(?:price|market|cmp)\s*[:=]?\s*(\d+[\d,]*\.?\d*)', msg)
    if pm: intent["market_price"]=float(pm.group(1).replace(",",""))
    if any(w in msg for w in ["analyse","analyze","analysis","look at","check"]): intent["action"]="full_analysis"
    elif any(w in msg for w in ["value","valuation","dcf","intrinsic","model"]): intent["action"]="modelling"
    elif any(w in msg for w in ["compare","benchmark","sector","peer"]): intent["action"]="benchmark"
    elif any(w in msg for w in ["excel","download","spreadsheet","xlsx"]): intent["action"]="excel"
    elif intent["has_raw_data"]: intent["action"]="parse_and_analyse"
    return intent


@cl.on_chat_start
async def start():
    await cl.Message(content="""## FinEase 📊

AI-Powered Financial Analysis for Indian Companies

**Try these:**
- `Analyse HINDUNILVR`
- `Analyse Titan sector fmcg`
- `Analyse TCS sector IT`
- `Download Excel for INFY`
- Upload a CSV or paste financial data""").send()
    cl.user_session.set("structured_data", None)
    cl.user_session.set("computation", None)
    cl.user_session.set("smart", None)


@cl.on_message
async def main(message: cl.Message):
    file_content = ""
    if message.elements:
        for el in message.elements:
            if hasattr(el, 'path') and el.path:
                try:
                    with open(el.path, 'r', errors='ignore') as f: file_content = f.read()
                    await cl.Message(content=f"📄 Read file: **{el.name}** ({len(file_content)} chars)").send()
                except Exception as e:
                    await cl.Message(content=f"Could not read file: {str(e)}").send(); return

    combined = message.content + ("\n\n" + file_content if file_content else "")
    intent = detect_intent(combined)

    try:
        if intent["symbol"] and not intent["has_raw_data"]:
            symbol = intent["symbol"]
            await cl.Message(content=f"📥 Fetching **{symbol}** from Screener.in...").send()
            try:
                structured = await cl.make_async(fetch_and_structure)(symbol, 5)
            except Exception as e:
                await cl.Message(content=f"Could not fetch **{symbol}**. Error: {str(e)}").send(); return
            company = structured.get("company_name", symbol)
            periods = structured.get("reporting_periods", [])
            await cl.Message(content=f"**{company}** — {', '.join(periods)} — ₹ {structured.get('currency_unit','Crores')}").send()
            cl.user_session.set("structured_data", structured)

            await cl.Message(content="🧮 Computing ratios...").send()
            computation = run_full_computation(structured)
            cl.user_session.set("computation", computation)
            await cl.Message(content=f"```\n{ratios_to_table(computation.get('ratios_by_period',{}))}\n```").send()

            await cl.Message(content="🔍 Running smart analysis...").send()
            smart = run_smart_analysis(structured, computation)
            cl.user_session.set("smart", smart)

            # Show traffic lights
            lights = smart.get("traffic_lights", [])
            light_text = "**Health Scorecard:**\n\n"
            for t in lights:
                if t["value"] is not None:
                    light_text += f"{t['emoji']} **{t['metric']}:** {t['value']} — {t['note']}\n"
            await cl.Message(content=light_text).send()

            if intent["action"] in ("modelling", "full_analysis"):
                await cl.Message(content="📈 Running financial models...").send()
                assumptions = {"market_price": intent["market_price"]} if intent["market_price"] else {}
                modelling = run_full_modelling(structured, assumptions)
                dcf=modelling.get("models",{}).get("dcf",{}); alt=modelling.get("models",{}).get("altman_z",{})
                dup=modelling.get("models",{}).get("dupont",{})
                s = "**Valuation Models:**\n\n"
                if "error" not in dcf:
                    v=dcf["valuation"]; s+=f"**DCF:** EV ₹{v.get('enterprise_value','N/A')} Cr | Equity ₹{v.get('equity_value','N/A')} Cr"
                    if v.get("intrinsic_value_per_share"): s+=f" | Intrinsic ₹{v['intrinsic_value_per_share']}/share"
                    s+="\n"
                if alt and "error" not in alt: s+=f"**Altman Z:** {alt.get('z_score','N/A')} → {alt.get('assessment','N/A')}\n"
                if dup and dup.get("periods"):
                    lp=sorted(dup["periods"].keys())[-1]; dp=dup["periods"][lp]
                    if dp.get("roe_decomposed_pct"): s+=f"**DuPont ROE ({lp}):** {dp['roe_decomposed_pct']}%\n"
                await cl.Message(content=s).send()

            if intent["action"] in ("excel", "full_analysis"):
                await cl.Message(content="📊 Building Excel model...").send()
                excel_path = f"/tmp/{symbol}_FinEase_Model.xlsx"
                await cl.make_async(build_excel)(structured, excel_path)
                elements = [cl.File(name=f"{symbol}_FinEase_Model.xlsx", path=excel_path, display="inline")]
                await cl.Message(content="📥 **Download your Excel model:**", elements=elements).send()

            if intent["action"] != "excel":
                await cl.Message(content="✍️ Writing insights...").send()
                ctx = build_compact_context(structured, computation, smart)
                insights = await call_llm(INSIGHT_PROMPT, ctx)
                await cl.Message(content=insights).send()

                if intent["sector"]:
                    await cl.Message(content=f"📊 Comparing against {intent['sector']}...").send()
                    bench = await call_llm(BENCHMARK_PROMPT, f"SECTOR: {intent['sector']}\n\n{ctx}")
                    await cl.Message(content=f"**Sector Benchmark: {intent['sector']}**\n\n{bench}").send()

                if intent["action"] == "full_analysis":
                    mod_data = run_full_modelling(structured, {})
                    mod_json = json.dumps({k:v for k,v in mod_data.get("models",{}).items()}, indent=2, default=str)
                    mod_ins = await call_llm(MODELLING_PROMPT, mod_json[:3000])
                    await cl.Message(content=f"**Valuation Analysis:**\n\n{mod_ins}").send()

        elif intent["has_raw_data"]:
            await cl.Message(content="🧹 Parsing your data...").send()
            structured = None; data_src = file_content if file_content else combined
            if "," in data_src.split("\n")[0]:
                try:
                    th = None
                    for w in message.content.upper().split():
                        if len(w)>=2 and w.isalpha() and w not in {"ANALYSE","ANALYZE","THIS","DATA","FROM","THE","DOWNLOAD","EXCEL"}: th=w; break
                    structured = parse_financial_csv(data_src, requested_ticker=th)
                    if not (structured and structured.get("reporting_periods")): structured = None
                except: structured = None
            if not structured:
                resp = await call_llm("Extract financial data. Return ONLY valid JSON with: company_name, reporting_periods, currency_unit, statements. No markdown.", data_src[:5000])
                jm = re.search(r'\{[\s\S]*\}', resp)
                if not jm: await cl.Message(content="Could not parse.").send(); return
                structured = json.loads(jm.group())
            cl.user_session.set("structured_data", structured)
            await cl.Message(content=f"**{structured.get('company_name','Unknown')}** — {', '.join(structured.get('reporting_periods',[]))}").send()
            computation = run_full_computation(structured)
            cl.user_session.set("computation", computation)
            await cl.Message(content=f"```\n{ratios_to_table(computation.get('ratios_by_period',{}))}\n```").send()
            smart = run_smart_analysis(structured, computation)
            cl.user_session.set("smart", smart)
            ctx = build_compact_context(structured, computation, smart)
            insights = await call_llm(INSIGHT_PROMPT, ctx)
            await cl.Message(content=insights).send()

        elif intent["action"] == "excel" and cl.user_session.get("structured_data"):
            sd = cl.user_session.get("structured_data")
            nm = sd.get("company_name","Company").replace(" ","_")
            ep = f"/tmp/{nm}_FinEase_Model.xlsx"
            await cl.make_async(build_excel)(sd, ep)
            elements = [cl.File(name=f"{nm}_FinEase_Model.xlsx", path=ep, display="inline")]
            await cl.Message(content="📥 **Download your Excel model:**", elements=elements).send()

        elif intent["action"] == "benchmark" and cl.user_session.get("computation"):
            sec = intent["sector"] or "FMCG"
            ctx = build_compact_context(cl.user_session.get("structured_data"), cl.user_session.get("computation"), cl.user_session.get("smart"))
            b = await call_llm(BENCHMARK_PROMPT, f"SECTOR: {sec}\n\n{ctx}")
            await cl.Message(content=b).send()

        elif intent["action"] == "modelling" and cl.user_session.get("structured_data"):
            a = {"market_price":intent["market_price"]} if intent["market_price"] else {}
            m = run_full_modelling(cl.user_session.get("structured_data"), a)
            mi = await call_llm(MODELLING_PROMPT, json.dumps(m.get("models",{}), indent=2, default=str)[:3000])
            await cl.Message(content=mi).send()

        else:
            await cl.Message(content="Try: `Analyse HINDUNILVR` or `Analyse Titan sector fmcg` or upload/paste data.").send()

    except Exception as e:
        await cl.Message(content=f"Error: {str(e)}\n\n```\n{traceback.format_exc()}\n```").send()
