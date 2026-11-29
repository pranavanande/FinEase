# FinEase v2.0 — web app, ratio-only analysis (29 Nov 2026)

| Area | Change |
|---|---|
| Interface | FastAPI web app (server.py, web/) replaces the Chainlit chat as the main interface; Chainlit kept |
| Fetcher | Playwright removed; plain HTTP plus screener's schedules endpoint fills every '+' breakdown; runs on Render |
| Study data | 15 study companies saved in data/snapshots/ so all testers see identical numbers |
| Missing data | A breakdown screener does not return is N/A, never 0; year-end changes and 15-month years are flagged |
| Tax | Implied exactly: PBT + associates + minority − net profit (was PBT × rounded Tax %) |
| Ratios | Same definitions in chat and Excel; EBITDA margin = screener OPM; working-capital days; DuPont on average balances |
| Analysis | Written analysis covers ratios only (no DCF, no Altman Z); every change pre-computed so Gemini does no arithmetic |
| Benchmark | Sector verdicts decided in Python; Gemini only explains them |
| Grounding | Prompt thresholds accepted; a draft with unmatched numbers is rewritten once |
| Gemini | 150 s timeout, retries on 503/429, optional fallback model |
| Excel | Varnika-format workbook: statements linked to a Screener_Data sheet, check rows, ratios, forecast, DCF, sensitivity |
| Tests | 34 tests (tests/), updated for the current engine |

# FinEase v1.1 — reliability fixes (25 Oct 2026)

Principle: missing data is reported as N/A with a reason; it is never replaced by 0 or an estimate.

| Area | Before | After |
|---|---|---|
| Fetcher | Took the 5 OLDEST years; tax = PBT; equity never mapped; no share count | Latest 5 years; tax = PBT x Tax %; equity = Equity Capital + Reserves; shares = market cap / price; balance-sheet check; missing fields declared |
| CSV parser | Invented current liabilities (50% of total) and set EBIT = EBITDA | Missing fields stay empty; EBIT only from EBITDA - D&A or Revenue - COGS - Opex |
| Ratio engine | Zero treated as missing in places; ROCE needed current liabilities | Explicit None checks; ROCE falls back to Equity + Debt (formula labelled) |
| DCF | Cash from investing used as CapEx; silent 85/15 weights; no per-share value | FCFF = CFO + Interest(1-t) - CapEx (proxy: ΔFixed Assets + CWIP + Dep); market-cap weights; per-share value and upside vs price; warnings |
| Altman Z | Scored with missing inputs set to 0 ("Safe Zone") | Refuses to score and lists missing inputs |
| Smart analysis | Profit bridge did not add up; zero debt ignored; causal claims stated as fact; "no red flags" on 2/10 metrics | Bridge always reconciles (explicit residual); None-safe; hedged explanations; metric coverage reported |
| Excel | DCF used different method; 0% equity weight; shares defaulted to 1; % format wrong | Same inputs/method as Python DCF (verified by LibreOffice recalculation test) |
| Router | Substring matching ('it' in 'profit') | Word-boundary matching; moved to compute/router.py |
| LLM | No system instruction/temperature; no failure handling; model JSON cut at 3,000 chars | System instruction, temperature 0.2, graceful failure; compact model summary |
| LLM extraction | Unvalidated JSON into the engines | Pydantic schema + accounting checks (compute/schema.py); rejected if invalid |
| Groundedness | None | Every number in LLM text checked against computed context (compute/grounding.py) |
| Errors | Full traceback shown to users | Logged server-side; friendly message |
| Tests | None | 22 tests (tests/), incl. Excel-vs-Python reconciliation |

Known limitations (not fixed):
- Grounding verifies a number exists in the context, not that it is attached to the right metric.
- Sector benchmark verdicts are still produced by the LLM.
- Screener summary tables lack current assets/liabilities, so liquidity ratios and Altman Z are N/A on that source.
- Live Screener parsing verified only against a saved-page fixture; run one real ticker before relying on it.
